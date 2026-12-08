"""Whitelisted endpoints for the desk UI."""

from contextlib import contextmanager

import frappe
from frappe import _
from frappe.utils import cint

from ai_office.permissions import can_chat, is_system_manager
from ai_office.runtime import approvals, runner
from ai_office.runtime.identity import as_user


@contextmanager
def _runtime_bookkeeping():
	"""Write AI Office's own records (tasks, chat log) as the runtime user, after the caller was checked."""
	with as_user("Administrator"):
		yield


def _chat_agent(agent: str):
	doc = frappe.get_doc("AI Agent", agent)
	if not can_chat(doc):
		frappe.throw(_("You cannot chat with {0}.").format(agent), frappe.PermissionError)
	return doc


@frappe.whitelist(methods=["POST"])
def decide_approval(name: str, decision: str, comment: str | None = None):
	"""Approve or reject an Agent Approval Request addressed to the current user."""
	return approvals.decide(name, decision, comment)


@frappe.whitelist(methods=["POST"])
def send_message(agent: str, text: str):
	"""A human writes to an agent: log the message and start a Chat task."""
	text = (text or "").strip()
	if not text:
		frappe.throw(_("Message is empty."))
	doc = _chat_agent(agent)
	if not doc.desk_chat:
		frappe.throw(_("Desk chat is turned off for {0}.").format(agent))
	if doc.status != "Active":
		frappe.throw(_("{0} is {1}.").format(agent, doc.status))

	user = frappe.session.user
	with _runtime_bookkeeping():
		frappe.get_doc(
			{
				"doctype": "Agent Chat Message",
				"agent": doc.name,
				"user": user,
				"direction": "in",
				"channel": "desk_chat",
				"content": text,
			}
		).insert()
		task = runner.create_task(doc.name, text, title=text[:140], source="Chat", requested_by=user)
	return {"task": task}


@frappe.whitelist()
def get_chat(agent: str, limit: int = 50):
	"""The current user's own conversation with an agent, oldest first."""
	doc = _chat_agent(agent)
	rows = frappe.get_all(
		"Agent Chat Message",
		filters={"agent": doc.name, "user": frappe.session.user},
		fields=["name", "direction", "content", "creation", "agent_task"],
		order_by="creation desc",
		limit=min(cint(limit) or 50, 200),
	)
	return list(reversed(rows))


@frappe.whitelist(methods=["POST"])
def run_now(agent: str, prompt: str):
	"""System Manager: give an agent a one-off task."""
	if not is_system_manager():
		frappe.throw(_("Only a System Manager can assign tasks directly."), frappe.PermissionError)
	doc = frappe.get_doc("AI Agent", agent)
	with _runtime_bookkeeping():
		task = runner.create_task(doc.name, prompt, source="Manager", requested_by=frappe.session.user)
	return {"task": task}


# ---------------------------------------------------------------------------
# 3D office (spec 7.2)
# ---------------------------------------------------------------------------

_TASK_PLACE = {"Desk": "desk", "Meeting": "meeting", "Library": "library"}


def place_for(agent, running_task, sleeping: bool) -> tuple[str, str]:
	"""(place, state) for the 3D office, from real data only."""
	if agent.status == "Paused":
		return "desk", "paused"
	if running_task:
		return _TASK_PLACE.get(running_task.place, "desk"), "working"
	if sleeping:
		return "bed", "sleeping"
	if agent.role_kind == "Trainer":
		return "library", "idle"
	return "break_room", "idle"


def _private_title(task, user) -> bool:
	return task.source == "Chat" and task.agent_type == "Twin" and task.requested_by != user


@frappe.whitelist()
def office_state():
	from frappe.utils import add_days, nowdate

	from ai_office.runtime.scheduler import is_sleep_time

	user = frappe.session.user
	sleeping = is_sleep_time()

	# AI Agent permission hooks already limit this to what the user may see.
	agents = frappe.get_list(
		"AI Agent",
		filters={"status": ["!=", "Disabled"]},
		fields=[
			"name", "agent_name", "agent_type", "job_title", "role_kind", "status",
			"color", "desk_number", "twin_of", "manager",
		],
		order_by="desk_number asc, agent_name asc",
		limit=500,
	)
	names = [a.name for a in agents]
	tasks = []
	if names:
		tasks = frappe.get_all(
			"Agent Task",
			filters={"agent": ["in", names], "status": ["in", ["Running", "Waiting Approval"]]},
			fields=["name", "agent", "title", "place", "status", "source", "requested_by", "started_at"],
			order_by="started_at desc",
		)
	agent_types = {a.name: a.agent_type for a in agents}
	for t in tasks:
		t.agent_type = agent_types.get(t.agent)
		if _private_title(t, user):
			t.title = _("Chatting")

	today = {}
	if names:
		for row in frappe.get_all(
			"Agent Task",
			filters={"agent": ["in", names], "creation": [">=", nowdate()]},
			fields=["agent", "status", {"COUNT": "*", "as": "n"}],
			group_by="agent, status",
		):
			today.setdefault(row.agent, {})[row.status] = row.n

	roles = {}
	if names:
		for r in frappe.get_all(
			"AI Agent Role", {"parenttype": "AI Agent", "parent": ["in", names]}, ["parent", "role"], order_by="idx"
		):
			roles.setdefault(r.parent, []).append(r.role)

	out_agents = []
	for i, a in enumerate(agents):
		running = next((t for t in tasks if t.agent == a.name and t.status == "Running"), None)
		waiting = next((t for t in tasks if t.agent == a.name and t.status == "Waiting Approval"), None)
		place, state = place_for(a, running, sleeping)
		current = running or waiting
		out_agents.append(
			{
				"name": a.name,
				"agent_name": a.agent_name,
				"agent_type": a.agent_type,
				"job_title": a.job_title,
				"role_kind": a.role_kind,
				"status": a.status,
				"color": a.color or "#4f7cff",
				"desk": cint(a.desk_number) or (i + 1),
				"place": place,
				"state": state,
				"current_task": (
					{"name": current.name, "title": current.title, "status": current.status, "place": current.place}
					if current
					else None
				),
				"today": today.get(a.name, {}),
				"roles": roles.get(a.name) if a.agent_type == "Independent" else None,
				"twin_of": a.twin_of,
				"can_chat": can_chat(a, user),
			}
		)

	approvals_for_me = frappe.get_all(
		"Agent Approval Request",
		filters={"approver": user, "status": "Pending"},
		fields=["name", "agent", "requested_action", "reference_doctype", "reference_name", "summary", "creation"],
		order_by="creation desc",
		limit=50,
	)

	# Agent Task permission hooks hide other people's Twin chats and agents the user can't see.
	feed = frappe.get_list(
		"Agent Task",
		filters={"modified": [">=", add_days(nowdate(), -2)]},
		fields=["name", "agent", "title", "status", "source", "modified"],
		order_by="modified desc",
		limit=20,
	)

	return {
		"sleeping": sleeping,
		"agents": out_agents,
		"approvals": approvals_for_me,
		"feed": feed,
		"is_system_manager": is_system_manager(user),
	}
