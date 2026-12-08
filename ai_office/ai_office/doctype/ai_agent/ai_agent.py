# Copyright (c) 2026, Oryx ERP and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.permissions import AUTOMATIC_ROLES

from ai_office.runtime.identity import AI_AGENT_ROLE, is_agent_user

# Roles an Independent agent may never hold, whatever the System Manager picks.
FORBIDDEN_AGENT_ROLES = {"Administrator", "System Manager", "Guest", "All", "Desk User", AI_AGENT_ROLE}


def is_system_manager(user: str | None = None) -> bool:
	return "System Manager" in frappe.get_roles(user or frappe.session.user)


class AIAgent(Document):
	def validate(self):
		if not self.flags.twin_owner_status_change and not is_system_manager():
			frappe.throw(_("Only a System Manager can create or edit AI Agents."), frappe.PermissionError)

		if self.agent_type == "Twin":
			self.validate_twin()
		else:
			self.validate_independent()
		self.validate_assistant()
		self.validate_event_triggers()

	def validate_assistant(self):
		"""An Assistant helps the owner: a Twin of the owner, or an Independent agent the owner manages."""
		if self.role_kind != "Assistant":
			return
		owner = frappe.db.get_single_value("AI Office Settings", "owner_user")
		if not owner:
			return
		if (self.agent_type == "Twin" and self.twin_of != owner) or (
			self.agent_type == "Independent" and self.manager != owner
		):
			frappe.throw(_("An Assistant must be a Twin of the owner ({0}) or be managed by the owner.").format(owner))

	def validate_event_triggers(self):
		from ai_office.runtime.events import NEVER_TRIGGER
		from ai_office.runtime.gate import is_blocked

		for row in self.event_triggers or []:
			if row.document_type in NEVER_TRIGGER or frappe.get_meta(row.document_type).module == "AI Office":
				frappe.throw(_("Row {0}: AI Office's own documents cannot trigger agents.").format(row.idx))
			if is_blocked(row.document_type):
				frappe.throw(_("Row {0}: {1} is off-limits to AI agents.").format(row.idx, row.document_type))
			if row.event != "after_insert" and not frappe.get_meta(row.document_type).is_submittable:
				frappe.throw(_("Row {0}: {1} is not submittable.").format(row.idx, row.document_type))

	def validate_twin(self):
		if not self.twin_of:
			frappe.throw(_("Twin Of is required for a Twin agent."))
		if self.twin_of in ("Administrator", "Guest"):
			frappe.throw(_("A Twin cannot be made of {0}.").format(self.twin_of))

		user = frappe.db.get_value("User", self.twin_of, ["enabled", "user_type"], as_dict=True)
		if not user:
			frappe.throw(_("User {0} does not exist.").format(self.twin_of))
		if not user.enabled:
			frappe.throw(_("User {0} is disabled; a Twin needs an enabled user.").format(self.twin_of))
		if user.user_type != "System User":
			frappe.throw(_("A Twin can only be made of a System User."))
		if is_agent_user(self.twin_of):
			frappe.throw(_("{0} is itself an AI agent user.").format(self.twin_of))

		if self.status != "Disabled":
			other = frappe.db.get_value(
				"AI Agent",
				{
					"agent_type": "Twin",
					"twin_of": self.twin_of,
					"status": ("!=", "Disabled"),
					"name": ("!=", self.name or ""),
				},
			)
			if other:
				frappe.throw(_("{0} already has an active Twin: {1}.").format(self.twin_of, other))

		# A twin acts as the real user: nothing is copied, so role edits on the user apply immediately.
		self.agent_user = self.twin_of
		self.set("roles", [])

	def validate_independent(self):
		self.twin_of = None
		bad = sorted({r.role for r in self.roles} & FORBIDDEN_AGENT_ROLES)
		if bad:
			frappe.throw(_("These roles cannot be given to an AI agent: {0}").format(", ".join(bad)))
		seen = set()
		for row in self.roles:
			if row.role in seen:
				frappe.throw(_("Role {0} is listed twice.").format(row.role))
			seen.add(row.role)

	def after_insert(self):
		if self.agent_type == "Independent":
			user = create_agent_user(self)
			self.db_set("agent_user", user, update_modified=False)

	def on_update(self):
		if self.agent_type == "Independent" and self.agent_user and not self.flags.in_insert:
			sync_agent_user_roles(self)

	def on_trash(self):
		if not is_system_manager():
			frappe.throw(_("Only a System Manager can delete AI Agents."), frappe.PermissionError)
		if self.agent_type == "Independent" and self.agent_user and frappe.db.exists("User", self.agent_user):
			user = frappe.get_doc("User", self.agent_user)
			user.enabled = 0
			user.save()


def agent_email_domain() -> str:
	settings = frappe.get_single("AI Office Settings")
	domain = (settings.agent_email_domain or "").strip().lstrip("@")
	if not domain and settings.owner_user and "@" in settings.owner_user:
		domain = settings.owner_user.split("@", 1)[1]
	if not domain:
		frappe.throw(_("Set 'Agent Email Domain' in AI Office Settings before creating Independent agents."))
	return domain


def agent_user_email(agent_name: str) -> str:
	slug = re.sub(r"[^a-z0-9]+", "-", agent_name.lower()).strip("-") or "agent"
	return f"ai.{slug}@{agent_email_domain()}"


def create_agent_user(agent) -> str:
	email = agent_user_email(agent.agent_name)
	if frappe.db.exists("User", email):
		frappe.throw(_("User {0} already exists. Rename the agent or remove that user.").format(email))

	user = frappe.new_doc("User")
	user.update(
		{
			"email": email,
			"first_name": agent.agent_name,
			"last_name": "(AI)",
			"user_type": "System User",
			"send_welcome_email": 0,
			"enabled": 1,
		}
	)
	user.flags.no_welcome_mail = True
	for role in [AI_AGENT_ROLE] + [r.role for r in agent.roles]:
		user.append("roles", {"role": role})
	user.insert()
	return user.name


def sync_agent_user_roles(agent):
	"""Keep the Independent agent's User roles exactly = selected roles + AI Agent."""
	wanted = {AI_AGENT_ROLE} | {r.role for r in agent.roles}
	user = frappe.get_doc("User", agent.agent_user)
	current = {r.role for r in user.roles} - set(AUTOMATIC_ROLES)
	if current == wanted:
		return
	user.set("roles", [])
	for role in sorted(wanted):
		user.append("roles", {"role": role})
	user.save()


@frappe.whitelist()
def set_my_twin_status(agent: str, status: str):
	"""Let a user pause (or resume) their own Twin, without being able to edit anything else on it."""
	if status not in ("Paused", "Active"):
		frappe.throw(_("Status must be Paused or Active."))
	doc = frappe.get_doc("AI Agent", agent)
	if doc.agent_type != "Twin" or doc.twin_of != frappe.session.user:
		frappe.throw(_("You can only pause or resume your own Twin."), frappe.PermissionError)
	if doc.status == "Disabled":
		frappe.throw(_("This Twin is disabled by a System Manager."))
	doc.status = status
	doc.flags.twin_owner_status_change = True
	# Human action on one's own twin, checked just above; not an agent code path.
	doc.save(ignore_permissions=True)
	return doc.status


# ---------- permission hooks ----------


def has_permission(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if is_system_manager(user):
		return True
	if ptype not in (None, "read", "select", "report", "print"):
		return False
	return user in (doc.twin_of, doc.manager)


def get_permission_query_conditions(user=None):
	user = user or frappe.session.user
	if is_system_manager(user):
		return ""
	u = frappe.db.escape(user)
	return f"(`tabAI Agent`.twin_of = {u} or `tabAI Agent`.manager = {u})"
