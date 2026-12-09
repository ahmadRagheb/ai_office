"""Demo data for the 3D office — no Claude calls, only records the office view reads.

	bench --site <site> execute ai_office.demo.setup      # create demo agents + tasks
	bench --site <site> execute ai_office.demo.shuffle    # move them around (new tasks / rooms)
	bench --site <site> execute ai_office.demo.teardown   # remove everything the demo created

All demo agents are Twins of existing users (no new users, no settings changed) and are named "Demo …".
"""

import random

import frappe

PREFIX = "Demo "
AGENTS = [
	# name, job, role kind, color, status, first task (title, place) or None for idle
	("Noor", "Collections", "Specialist", "#e4572e", "Active", ("Chasing overdue customer invoices", "Desk")),
	("Sami", "Stock keeper", "Specialist", "#29a3a3", "Active", ("Counting stock in Main Warehouse", "Desk")),
	("Lina", "Trainer", "Trainer", "#7a5cfa", "Active", ("Writing skill: month-end close", "Library")),
	("Omar", "General Manager", "General Manager", "#f2a541", "Active", ("Weekly office review", "Meeting")),
	("Huda", "Office Manager", "Office Manager", "#3d9a50", "Active", ("Planning two new hires", "Meeting")),
	("Karim", "Purchasing", "Specialist", "#2f6bff", "Active", None),
	("Rana", "HR helper", "Specialist", "#d6457a", "Paused", None),
]
IDEAS = [
	("Matching bank statement lines", "Desk"),
	("Drafting purchase orders for low stock", "Desk"),
	("Reviewing supplier quotations", "Desk"),
	("Stand-up with the team", "Meeting"),
	("Reading the costing manual", "Library"),
	("Preparing sales summary", "Desk"),
	("Checking delivery notes", "Desk"),
	("Budget meeting", "Meeting"),
]


def _names():
	return [PREFIX + a[0] for a in AGENTS]


def _publish(agent):
	frappe.publish_realtime("ai_office_agent_update", {"type": "demo", "agent": agent})


def _start(agent, title, place):
	frappe.get_doc(
		{
			"doctype": "Agent Task",
			"agent": agent,
			"title": title,
			"prompt": "(demo task — no AI call)",
			"source": "Manager",
			"place": place,
			"status": "Running",
			"started_at": frappe.utils.now_datetime(),
		}
	).insert()


def setup():
	frappe.set_user("Administrator")
	taken = set(frappe.get_all("AI Agent", {"agent_type": "Twin"}, pluck="twin_of"))
	users = [
		u
		for u in frappe.get_all(
			"User",
			{"enabled": 1, "user_type": "System User", "name": ["not in", ["Administrator", "Guest"]]},
			pluck="name",
			order_by="creation asc",
		)
		if u not in taken and "AI Agent" not in frappe.get_roles(u)
	]
	if len(users) < len(AGENTS):
		frappe.throw(f"Need {len(AGENTS)} free users for demo twins, found {len(users)}.")

	for i, (name, job, kind, color, status, task) in enumerate(AGENTS):
		full = PREFIX + name
		if frappe.db.exists("AI Agent", full):
			continue
		frappe.get_doc(
			{
				"doctype": "AI Agent",
				"agent_name": full,
				"agent_type": "Twin",
				"twin_of": users[i],
				"manager": "Administrator",
				"job_title": job,
				"role_kind": kind,
				"policy": "Standard",
				"status": status,
				"color": color,
				"desk_number": i + 1,
				"instructions": "Demo agent for the 3D office.",
			}
		).insert()
		if task:
			_start(full, *task)

	# Something waiting for Administrator in the side panel (approving it only opens a print view).
	todo = frappe.get_doc({"doctype": "ToDo", "description": "Demo: invoice follow-up list", "allocated_to": "Administrator"}).insert()
	frappe.get_doc(
		{
			"doctype": "Agent Approval Request",
			"agent": PREFIX + "Noor",
			"requested_action": "print",
			"reference_doctype": "ToDo",
			"reference_name": todo.name,
			"summary": "Demo Noor wants to print the invoice follow-up list.",
			"payload": frappe.as_json({"action": "print", "doctype": "ToDo", "name": todo.name}),
			"approver": "Administrator",
			"status": "Pending",
		}
	).insert()
	frappe.db.commit()
	for n in _names():
		_publish(n)
	print(f"Demo ready: {len(AGENTS)} agents. Open /app/ai-office-3d")


def shuffle():
	"""Finish some running tasks and start new ones, so agents walk between rooms."""
	frappe.set_user("Administrator")
	for full in _names():
		if not frappe.db.exists("AI Agent", full) or frappe.db.get_value("AI Agent", full, "status") != "Active":
			continue
		running = frappe.get_all("Agent Task", {"agent": full, "status": "Running"}, pluck="name")
		roll = random.random()
		if running and roll < 0.5:
			for t in running:
				frappe.db.set_value("Agent Task", t, {"status": "Done", "ended_at": frappe.utils.now_datetime(), "result_summary": "Demo: done."})
			if roll < 0.35:
				_start(full, *random.choice(IDEAS))
		elif not running and roll < 0.7:
			_start(full, *random.choice(IDEAS))
		_publish(full)
	frappe.db.commit()


def teardown():
	frappe.set_user("Administrator")
	names = [n for n in _names() if frappe.db.exists("AI Agent", n)]
	for req in frappe.get_all("Agent Approval Request", {"agent": ["in", names or ["-"]]}, ["name", "reference_doctype", "reference_name"]):
		frappe.delete_doc("Agent Approval Request", req.name, force=True)
		if req.reference_doctype == "ToDo" and frappe.db.exists("ToDo", req.reference_name):
			frappe.delete_doc("ToDo", req.reference_name, force=True)
	for t in frappe.get_all("Agent Task", {"agent": ["in", names or ["-"]]}, pluck="name"):
		frappe.delete_doc("Agent Task", t, force=True)
	for n in names:
		frappe.delete_doc("AI Agent", n, force=True)
		_publish(n)
	frappe.db.commit()
	print(f"Demo removed: {len(names)} agents.")
