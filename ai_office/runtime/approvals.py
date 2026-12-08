"""Approval Requests: created when the policy says Needs Approval; executed as the approving human."""

import json

import frappe
from frappe import _
from frappe.utils import now_datetime

from ai_office.runtime import gate
from ai_office.runtime.identity import as_user

REALTIME_EVENT = "ai_office_agent_update"


def resolve_approver(agent) -> str:
	"""Twin → its own user; Independent → its manager, else the office owner."""
	if agent.agent_type == "Twin":
		return agent.twin_of
	approver = agent.manager or frappe.db.get_single_value("AI Office Settings", "owner_user")
	if not approver:
		frappe.throw(_("Agent {0} has no manager and AI Office Settings has no owner to approve its actions.").format(agent.name))
	return approver


def system_manager_approver() -> str:
	owner = frappe.db.get_single_value("AI Office Settings", "owner_user")
	if owner and "System Manager" in frappe.get_roles(owner):
		return owner
	return "Administrator"


def create_request(agent, action, summary, payload, reference_doctype=None, reference_name=None, task=None, approver=None):
	"""Bookkeeping, written by the runtime user (never as the agent)."""
	for dt in {reference_doctype, (payload or {}).get("doctype")} - {None}:
		if not frappe.db.exists("DocType", dt):
			frappe.throw(_("DocType {0} does not exist").format(dt))
	req = frappe.get_doc(
		{
			"doctype": "Agent Approval Request",
			"agent": agent.name,
			"agent_task": task,
			"requested_action": action,
			"reference_doctype": reference_doctype,
			"reference_name": reference_name,
			"summary": summary or _("{0} wants to {1} {2} {3}").format(agent.name, action, reference_doctype or "", reference_name or ""),
			"payload": json.dumps(payload, default=str),
			"approver": approver or resolve_approver(agent),
			"status": "Pending",
		}
	)
	req.insert()
	frappe.publish_realtime(
		REALTIME_EVENT,
		{"type": "approval_needed", "agent": agent.name, "approval": req.name},
		user=req.approver,
	)
	return req


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def _ensure_unchanged(doc, payload):
	expected = payload.get("modified")
	if expected and str(doc.modified) != str(expected):
		frappe.throw(_("{0} {1} changed after the request was made. Ask the agent to look again.").format(doc.doctype, doc.name))


def execute_payload(payload: dict, user: str):
	"""Run a document action exactly as described, as `user`, with Frappe's normal permission checks."""
	action = payload.get("action")
	doctype = payload.get("doctype")
	if doctype and gate.is_blocked(doctype):
		frappe.throw(_("{0} is off-limits to AI agents.").format(doctype), frappe.PermissionError)
	if action == "delete":
		frappe.throw(_("AI agents may not delete documents."), frappe.PermissionError)

	handler = _HANDLERS.get(action)
	if not handler:
		frappe.throw(_("Unknown action {0}").format(action))
	with as_user(user):
		return handler(payload)


# Keys a payload may never set, whatever built it.
_RESERVED = {"doctype", "name", "docstatus", "owner", "creation", "modified", "modified_by", "amended_from", "idx"}


def _safe_values(p) -> dict:
	values = p.get("values") or {}
	if not isinstance(values, dict):
		frappe.throw(_("Invalid payload values."))
	return {k: v for k, v in values.items() if k not in _RESERVED and not str(k).startswith("_")}


def _do_create(p):
	doc = frappe.get_doc({**_safe_values(p), "doctype": p["doctype"]})
	if doc.doctype != p["doctype"] or gate.is_blocked(doc.doctype):
		frappe.throw(_("{0} is off-limits to AI agents.").format(doc.doctype), frappe.PermissionError)
	doc.docstatus = 0
	doc.insert()
	return {"name": doc.name}


def _do_write(p):
	doc = frappe.get_doc(p["doctype"], p["name"])
	_ensure_unchanged(doc, p)
	if doc.docstatus != 0:
		frappe.throw(_("Only drafts can be edited."))
	doc.update(_safe_values(p))
	doc.save()
	return {"name": doc.name}


def _do_submit(p):
	doc = frappe.get_doc(p["doctype"], p["name"])
	_ensure_unchanged(doc, p)
	doc.submit()  # Frappe checks the submit permission for the session user
	return {"name": doc.name, "docstatus": doc.docstatus}


def _do_cancel(p):
	doc = frappe.get_doc(p["doctype"], p["name"])
	_ensure_unchanged(doc, p)
	doc.cancel()
	return {"name": doc.name, "docstatus": doc.docstatus}


def _do_amend(p):
	doc = frappe.get_doc(p["doctype"], p["name"])
	if doc.docstatus != 2:
		frappe.throw(_("Only cancelled documents can be amended."))
	if not frappe.has_permission(doc.doctype, "amend", doc):
		frappe.throw(_("No permission to amend {0}").format(doc.name), frappe.PermissionError)
	new = frappe.copy_doc(doc)
	new.amended_from = doc.name
	new.docstatus = 0
	new.insert()
	return {"name": new.name}


def _do_email(p):
	from frappe.core.doctype.communication.email import make

	if not frappe.has_permission(p["doctype"], "email", p["name"]):
		frappe.throw(_("No permission to email {0}").format(p["name"]), frappe.PermissionError)
	email = p.get("email") or {}
	result = make(
		doctype=p["doctype"],
		name=p["name"],
		content=email.get("message"),
		subject=email.get("subject"),
		recipients=email.get("recipients"),
		cc=email.get("cc"),
		send_email=True,
		print_format=email.get("print_format"),
		send_me_a_copy=False,
	)
	return {"communication": result.get("name") if isinstance(result, dict) else result}


def _do_print(p):
	if not frappe.has_permission(p["doctype"], "print", p["name"]):
		frappe.throw(_("No permission to print {0}").format(p["name"]), frappe.PermissionError)
	return {"url": f"/printview?doctype={p['doctype']}&name={p['name']}"}


_HANDLERS = {
	"create": _do_create,
	"write": _do_write,
	"submit": _do_submit,
	"cancel": _do_cancel,
	"amend": _do_amend,
	"email": _do_email,
	"print": _do_print,
}

# Registered by runtime/special.py: "hire" and "skill".
EXTRA_HANDLERS: dict = {}
EXTRA_REJECT_HANDLERS: dict = {}


def decide(name: str, decision: str, comment: str | None = None):
	"""Approve or reject a request. Only its approver may decide."""
	if decision not in ("Approved", "Rejected"):
		frappe.throw(_("Decision must be Approved or Rejected."))

	import ai_office.runtime.tools  # noqa: F401  (registers the special-agent handlers)

	req = frappe.get_doc("Agent Approval Request", name)
	user = frappe.session.user
	if user != req.approver:
		frappe.throw(_("Only {0} can decide this request.").format(req.approver), frappe.PermissionError)
	if req.status != "Pending":
		frappe.throw(_("This request is already {0}.").format(req.status))

	result = None
	if decision == "Approved":
		payload = json.loads(req.payload or "{}")
		if req.requested_action in EXTRA_HANDLERS:
			result = EXTRA_HANDLERS[req.requested_action](req, payload, user)
		else:
			# Runs as the approver: the human's own permissions are checked again, right now.
			result = execute_payload(payload, user)
	elif req.requested_action in EXTRA_REJECT_HANDLERS:
		EXTRA_REJECT_HANDLERS[req.requested_action](req, json.loads(req.payload or "{}"), user)

	req.status = decision
	req.decided_by = user
	req.decided_at = now_datetime()
	req.comment = comment
	req.execution_result = json.dumps(result, default=str) if result is not None else None
	req.flags.deciding = True
	req.save()

	frappe.publish_realtime(
		REALTIME_EVENT,
		{"type": "approval_decided", "agent": req.agent, "approval": req.name, "status": req.status},
	)
	return {"status": req.status, "result": result}
