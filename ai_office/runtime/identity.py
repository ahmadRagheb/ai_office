"""Run code as a real Frappe User, so every permission check is Frappe's own."""

from contextlib import contextmanager

import frappe

AI_AGENT_ROLE = "AI Agent"


@contextmanager
def as_user(user: str):
	"""Switch the session user for the duration of the block, restoring it afterwards — even on error."""
	if not user or user in ("Guest",):
		frappe.throw(f"Cannot act as user {user!r}")
	previous = frappe.session.user
	frappe.set_user(user)
	try:
		yield user
	finally:
		frappe.set_user(previous)


def is_agent_user(user: str | None) -> bool:
	"""True for the User of an Independent agent (has the AI Agent role)."""
	if not user or user in ("Administrator", "Guest"):
		return False
	return AI_AGENT_ROLE in frappe.get_roles(user)


def acting_user_for(agent) -> str:
	"""The User an agent acts as: the twin's real user, or the Independent agent's own user."""
	if agent.agent_type == "Twin":
		return agent.twin_of
	return agent.agent_user
