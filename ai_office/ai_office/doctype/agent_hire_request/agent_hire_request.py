# Copyright (c) 2026, Oryx ERP and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class AgentHireRequest(Document):
	def validate(self):
		# Status moves only through the linked Agent Approval Request, so a hire always creates the agent.
		before = self.get_doc_before_save()
		changed = (self.is_new() and self.status != "Pending") or (before and before.status != self.status)
		if changed and not self.flags.from_runtime:
			frappe.throw(_("Approve or reject the linked Agent Approval Request instead of changing the status."))
