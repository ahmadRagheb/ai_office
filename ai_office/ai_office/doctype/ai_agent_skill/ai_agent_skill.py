# Copyright (c) 2026, Oryx ERP and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class AIAgentSkill(Document):
	def validate(self):
		# Only a System Manager can make a skill live; only Approved skills reach agents' prompts.
		before = self.get_doc_before_save()
		becoming_approved = self.status == "Approved" and (self.is_new() or (before and before.status != "Approved"))
		if becoming_approved and "System Manager" not in frappe.get_roles():
			frappe.throw(_("Only a System Manager can approve a skill."), frappe.PermissionError)
