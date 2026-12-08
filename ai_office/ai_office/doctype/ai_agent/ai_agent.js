// Copyright (c) 2026, Oryx ERP and contributors
// For license information, please see license.txt

frappe.ui.form.on("AI Agent", {
	refresh(frm) {
		if (frm.is_new()) return;
		const user = frappe.session.user;
		const is_sm = frappe.user.has_role("System Manager");
		const is_twin_owner = frm.doc.agent_type === "Twin" && frm.doc.twin_of === user;
		const can_chat =
			is_sm ||
			is_twin_owner ||
			(frm.doc.agent_type === "Independent" && frm.doc.manager === user);

		if (can_chat && frm.doc.desk_chat) {
			frm.add_custom_button(__("Chat"), () => ai_office.open_chat(frm.doc.name, frm.doc.agent_name));
		}

		if (is_twin_owner && frm.doc.status !== "Disabled") {
			const next = frm.doc.status === "Paused" ? "Active" : "Paused";
			frm.add_custom_button(next === "Paused" ? __("Pause my Twin") : __("Resume my Twin"), () =>
				frappe
					.call("ai_office.ai_office.doctype.ai_agent.ai_agent.set_my_twin_status", {
						agent: frm.doc.name,
						status: next,
					})
					.then(() => frm.reload_doc())
			);
		}

		if (is_sm && frm.doc.status === "Active") {
			frm.add_custom_button(__("Run now"), () => {
				frappe.prompt(
					{ fieldname: "prompt", fieldtype: "Small Text", label: __("What should the agent do?"), reqd: 1 },
					(v) =>
						frappe
							.call("ai_office.api.run_now", { agent: frm.doc.name, prompt: v.prompt })
							.then((r) => frappe.set_route("Form", "Agent Task", r.message.task)),
					__("Give {0} a task", [frm.doc.agent_name]),
					__("Start")
				);
			});
		}

		frm.add_custom_button(__("Tasks"), () => frappe.set_route("List", "Agent Task", { agent: frm.doc.name }), __("View"));
	},
});
