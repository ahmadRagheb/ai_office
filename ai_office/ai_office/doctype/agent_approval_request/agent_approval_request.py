# Copyright (c) 2026, Oryx ERP and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

# What will run must never change after the request is created.
IMMUTABLE = (
	"agent",
	"agent_task",
	"requested_action",
	"reference_doctype",
	"reference_name",
	"summary",
	"payload",
	"approver",
)


class AgentApprovalRequest(Document):
	def validate(self):
		if self.is_new():
			return
		before = self.get_doc_before_save()
		if not before:
			return
		for field in IMMUTABLE:
			if str(self.get(field) or "") != str(before.get(field) or ""):
				frappe.throw(_("{0} cannot be changed after the request is created.").format(self.meta.get_label(field)))
		if self.status != before.status and not (self.flags.deciding or self.flags.expiring):
			frappe.throw(_("Use Approve or Reject to change the status."))
		for field in ("decided_by", "decided_at", "execution_result"):
			if str(self.get(field) or "") != str(before.get(field) or "") and not (
				self.flags.deciding or self.flags.expiring
			):
				frappe.throw(_("{0} is set automatically.").format(self.meta.get_label(field)))


def _is_sm(user):
	return "System Manager" in frappe.get_roles(user)


def has_permission(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if user == doc.approver:
		return True
	if ptype in (None, "read", "select", "report", "print"):
		if _is_sm(user):
			return True
		agent = frappe.db.get_value("AI Agent", doc.agent, ["manager", "twin_of"], as_dict=True) or {}
		return user in (agent.get("manager"), agent.get("twin_of"))
	return False


def get_permission_query_conditions(user=None):
	user = user or frappe.session.user
	if _is_sm(user):
		return ""
	return f"`tabAgent Approval Request`.approver = {frappe.db.escape(user)}"
