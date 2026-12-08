"""The gate every agent tool passes through.

Order (spec 4.1):
  1. the doctype must not be blocked in AI Office Settings;
  2. Frappe's own `has_permission` must pass for the *acting user* (twin's user / agent's user);
  3. the Agent Policy must not Block it. It may downgrade Allow to Needs Approval.

The policy is a second layer that can only remove rights, never add them.
"""

import frappe
from frappe import _
from frappe.utils import flt

from ai_office.runtime.identity import acting_user_for

ACTIONS = ("read", "create", "write", "submit", "cancel", "amend", "delete", "email", "print")

ALLOW = "Allow"
NEEDS_APPROVAL = "Needs Approval"
BLOCK = "Block"
_RANK = {ALLOW: 0, NEEDS_APPROVAL: 1, BLOCK: 2}

# Used when no policy rule matches (spec 3.3).
DEFAULT_MODES = {
	"read": ALLOW,
	"create": ALLOW,
	"write": ALLOW,
	"print": ALLOW,
	"submit": NEEDS_APPROVAL,
	"cancel": NEEDS_APPROVAL,
	"amend": NEEDS_APPROVAL,
	"email": NEEDS_APPROVAL,
	"delete": BLOCK,
}

# Frappe permission type to check for each policy action.
PTYPE = {
	"read": "read",
	"create": "create",
	"write": "write",
	"submit": "submit",
	"cancel": "cancel",
	"amend": "amend",
	"delete": "delete",
	"email": "email",
	"print": "print",
}


class GateRefused(frappe.PermissionError):
	"""Raised when an agent is not allowed to do something. Message is safe to show the model."""


def blocked_doctypes() -> set[str]:
	settings = frappe.get_cached_doc("AI Office Settings")
	return {row.blocked_doctype for row in settings.blocked_doctypes}


def is_blocked(doctype: str) -> bool:
	if doctype in blocked_doctypes():
		return True
	# Child tables of blocked doctypes are blocked too.
	meta = frappe.get_meta(doctype)
	if meta.istable:
		parents = frappe.get_all("DocField", {"fieldtype": ["in", ["Table", "Table MultiSelect"]], "options": doctype}, pluck="parent")
		return any(p in blocked_doctypes() for p in parents)
	return False


def policy_mode(policy_name: str, doctype: str, action: str, doc=None) -> str:
	"""Resolve the policy's mode for this action. Specific-doctype rules beat `*`; the strictest wins."""
	rules = frappe.get_all(
		"Agent Policy Rule",
		filters={"parent": policy_name, "parenttype": "Agent Policy", "action": action},
		fields=["doctype_name", "mode", "amount_field", "amount_limit"],
	)
	specific = [r for r in rules if r.doctype_name == doctype]
	matching = specific or [r for r in rules if r.doctype_name == "*"]

	if not matching:
		mode = DEFAULT_MODES[action]
	else:
		mode = max((r.mode for r in matching), key=_RANK.__getitem__)

	# Amount limits: above the limit, an allowed action needs approval.
	if mode == ALLOW and doc is not None:
		for r in matching:
			if r.amount_field and r.amount_limit:
				value = doc.get(r.amount_field) if hasattr(doc, "get") else None
				if value is not None and flt(value) > flt(r.amount_limit):
					mode = NEEDS_APPROVAL
	return mode


def check(agent, doctype: str, action: str, doc=None) -> str:
	"""Return ALLOW or NEEDS_APPROVAL, or raise GateRefused.

	`doc` may be a Document, a document name, or a dict of values (for create).
	"""
	if action not in ACTIONS:
		raise GateRefused(_("Unknown action {0}").format(action))
	if not doctype or not frappe.db.exists("DocType", doctype):
		raise GateRefused(_("DocType {0} does not exist").format(doctype))

	# 1. Blocked doctypes: no agent, whatever its roles.
	if is_blocked(doctype):
		raise GateRefused(_("{0} is off-limits to AI agents.").format(doctype))

	# Delete is never available to agents.
	if action == "delete":
		raise GateRefused(_("AI agents may not delete documents."))

	# 2. Frappe's own permissions, for the real acting user.
	user = acting_user_for(agent)
	if not user or not frappe.db.get_value("User", user, "enabled"):
		raise GateRefused(_("The agent's user is missing or disabled."))

	perm_doc = doc if (doc is not None and not isinstance(doc, dict)) else None
	if not frappe.has_permission(doctype, PTYPE[action], doc=perm_doc, user=user):
		raise GateRefused(_("{0} does not have {1} permission on {2}.").format(user, PTYPE[action], doctype))

	# 3. Agent Policy: can only remove rights.
	values = doc
	if isinstance(doc, str):
		values = frappe.get_doc(doctype, doc)
	mode = policy_mode(agent.policy, doctype, action, values)
	# Assistants draft replies; sending always needs a human (spec 6.4).
	if agent.role_kind == "Assistant" and action == "email" and mode == ALLOW:
		mode = NEEDS_APPROVAL
	if mode == BLOCK:
		raise GateRefused(_("The agent's policy blocks {0} on {1}.").format(action, doctype))
	return mode


def require_allow(agent, doctype: str, action: str, doc=None) -> None:
	"""For tools that cannot be queued for approval: anything other than Allow is a refusal (fail closed)."""
	mode = check(agent, doctype, action, doc)
	if mode != ALLOW:
		raise GateRefused(
			_("The agent's policy requires approval for {0} on {1}, which this tool cannot request.").format(action, doctype)
		)


def policy_summary(policy_name: str) -> str:
	"""Plain-words summary of a policy for the system prompt."""
	lines = []
	rules = frappe.get_all(
		"Agent Policy Rule",
		filters={"parent": policy_name, "parenttype": "Agent Policy"},
		fields=["doctype_name", "action", "mode", "amount_field", "amount_limit"],
		order_by="idx",
	)
	covered = set()
	for r in rules:
		target = "any document" if r.doctype_name == "*" else r.doctype_name
		line = f"- {r.action} on {target}: {r.mode}"
		if r.amount_field and r.amount_limit:
			line += f" (needs approval when {r.amount_field} > {r.amount_limit})"
		lines.append(line)
		if r.doctype_name == "*":
			covered.add(r.action)
	for action, mode in DEFAULT_MODES.items():
		if action not in covered:
			lines.append(f"- {action} on any document: {mode} (default)")
	lines.append("- delete: always refused")
	return "\n".join(lines)
