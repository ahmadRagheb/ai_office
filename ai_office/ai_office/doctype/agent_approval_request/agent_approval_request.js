// Copyright (c) 2026, Oryx ERP and contributors
// For license information, please see license.txt

frappe.ui.form.on("Agent Approval Request", {
	refresh(frm) {
		frm.disable_save();
		frm.set_intro(
			`<div style="margin-bottom:6px"><b>${__("What will run if you approve")}</b></div>` +
				ai_office.payload_preview(frm.doc.payload),
			frm.doc.status === "Pending" ? "yellow" : "blue"
		);

		if (frm.doc.status !== "Pending" || frm.doc.approver !== frappe.session.user) return;

		frm.add_custom_button(__("Approve"), () => {
			frappe.confirm(__("This will run now, as you, with your own permissions. Continue?"), () =>
				ai_office.decide_approval(frm.doc.name, "Approved").then(() => frm.reload_doc())
			);
		}).addClass("btn-primary");

		frm.add_custom_button(__("Reject"), () => {
			frappe.prompt(
				{ fieldname: "comment", fieldtype: "Small Text", label: __("Why? (optional)") },
				(v) => ai_office.decide_approval(frm.doc.name, "Rejected", v.comment).then(() => frm.reload_doc()),
				__("Reject request"),
				__("Reject")
			);
		});
	},
});
