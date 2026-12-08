import frappe

# No agent may ever read or write these, whatever its roles (spec 3.1 and 4.3).
DEFAULT_BLOCKED_DOCTYPES = [
	"User",
	"Role",
	"Role Profile",
	"Module Profile",
	"User Permission",
	"Has Role",
	"DocShare",
	"DocType",
	"DocPerm",
	"Custom DocPerm",
	"Custom Field",
	"Property Setter",
	"Server Script",
	"Client Script",
	# Code-, query- or exfiltration-capable doctypes
	"Report",
	"Webhook",
	"Notification",
	"Print Format",
	"Auto Email Report",
	"Web Form",
	"Web Page",
	"System Console",
	"Data Import",
	"Data Export",
	"Workflow",
	"Scheduled Job Type",
	"Email Queue",
	"Communication",
	"Custom HTML Block",
	"Dashboard Chart Source",
	"Number Card",
	"Prepared Report",
	"File",
	"System Settings",
	"Session Default Settings",
	"Email Account",
	"OAuth Client",
	"Integration Request",
	"Access Log",
	"Activity Log",
	"Version",
	"Deleted Document",
	"AI Office Settings",
	"AI Agent",
	"AI Agent Skill",
	"Agent Policy",
	"Agent Task",
	"Agent Approval Request",
	"Agent Hire Request",
	"Agent Chat Message",
]


def after_install():
	seed_blocked_doctypes()


def seed_blocked_doctypes():
	settings = frappe.get_single("AI Office Settings")
	existing = {row.blocked_doctype for row in settings.blocked_doctypes}
	added = False
	for dt in DEFAULT_BLOCKED_DOCTYPES:
		if dt not in existing and frappe.db.exists("DocType", dt):
			settings.append("blocked_doctypes", {"blocked_doctype": dt})
			added = True
	if not settings.max_steps_per_run:
		settings.max_steps_per_run = 15
		added = True
	if added:
		settings.save()
