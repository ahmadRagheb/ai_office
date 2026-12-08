"""Who may see / talk to which agent (spec 4.1, 7.2, 7.3)."""

import frappe


def is_system_manager(user: str | None = None) -> bool:
	return "System Manager" in frappe.get_roles(user or frappe.session.user)


def visible_agents(user: str | None = None) -> list[str] | None:
	"""Agent names the user may see; None means all (System Manager)."""
	user = user or frappe.session.user
	if is_system_manager(user):
		return None
	return _own_agent_names(user)


def _own_agent_names(user: str) -> list[str]:
	twins = frappe.get_all("AI Agent", {"twin_of": user}, pluck="name")
	managed = frappe.get_all("AI Agent", {"manager": user}, pluck="name")
	return sorted(set(twins) | set(managed))


def can_chat(agent, user: str | None = None) -> bool:
	"""Twin: its own user and System Managers. Independent: its manager and System Managers."""
	user = user or frappe.session.user
	if agent.agent_type == "Twin" and user == agent.twin_of:
		return True
	if agent.agent_type == "Independent" and user == agent.manager:
		return True
	return is_system_manager(user)


def _in(names: list[str]) -> str:
	return ", ".join(frappe.db.escape(n) for n in names) or "''"


# ---------- Agent Task ----------


def _is_private_twin_chat(doc, user) -> bool:
	"""A Twin's chat task holds the private conversation (prompt + reply): only its sender may see it."""
	return (
		doc.source == "Chat"
		and doc.requested_by != user
		and frappe.db.get_value("AI Agent", doc.agent, "agent_type") == "Twin"
	)


def task_has_permission(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if ptype not in (None, "read", "select", "report", "print"):
		return False
	if _is_private_twin_chat(doc, user):
		return False
	if is_system_manager(user):
		return True
	return doc.agent in _own_agent_names(user)


def task_query_conditions(user=None):
	user = user or frappe.session.user
	u = frappe.db.escape(user)
	hide_twin_chats = (
		"not (`tabAgent Task`.source = 'Chat'"
		" and `tabAgent Task`.agent in (select name from `tabAI Agent` where agent_type = 'Twin')"
		f" and ifnull(`tabAgent Task`.requested_by, '') != {u})"
	)
	if is_system_manager(user):
		return hide_twin_chats
	return f"(`tabAgent Task`.agent in ({_in(_own_agent_names(user))}) and {hide_twin_chats})"


# ---------- Agent Chat Message: a conversation is private to its human ----------


def chat_has_permission(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if ptype not in (None, "read", "select", "report", "print"):
		return False
	if doc.user == user:
		return True
	# System Managers may audit Independent agents' chats, never a Twin's (spec 7.3).
	if is_system_manager(user):
		return frappe.db.get_value("AI Agent", doc.agent, "agent_type") == "Independent"
	return False


def chat_query_conditions(user=None):
	user = user or frappe.session.user
	own = f"`tabAgent Chat Message`.user = {frappe.db.escape(user)}"
	if is_system_manager(user):
		return (
			f"({own} or `tabAgent Chat Message`.agent in "
			f"(select name from `tabAI Agent` where agent_type = 'Independent'))"
		)
	return own
