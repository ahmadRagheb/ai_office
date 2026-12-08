// Approval inbox: opens on "Pending, for me".
frappe.listview_settings["Agent Approval Request"] = {
	add_fields: ["status", "approver", "requested_action", "agent"],
	filters: [
		["approver", "=", frappe.session.user],
		["status", "=", "Pending"],
	],
	get_indicator(doc) {
		const colors = { Pending: "orange", Approved: "green", Rejected: "red", Expired: "gray" };
		return [__(doc.status), colors[doc.status] || "gray", "status,=," + doc.status];
	},
	button: {
		show(doc) {
			return doc.status === "Pending" && doc.approver === frappe.session.user;
		},
		get_label() {
			return __("Review");
		},
		get_description(doc) {
			return __("Review {0}", [doc.name]);
		},
		action(doc) {
			frappe.set_route("Form", "Agent Approval Request", doc.name);
		},
	},
};
