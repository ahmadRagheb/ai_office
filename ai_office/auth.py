"""Independent agent users must never log in: they only act through the AI Office runtime."""

import frappe
from frappe import _

from ai_office.runtime.identity import is_agent_user


def _refuse():
	frappe.throw(_("AI agent users cannot log in."), frappe.AuthenticationError)


def block_agent_login(login_manager=None):
	"""Hooked on `on_login` and `on_session_creation`."""
	user = getattr(login_manager, "user", None) or frappe.session.user
	if is_agent_user(user):
		_refuse()


def block_agent_requests():
	"""Hooked on `before_request`: kills any session or API-key request that resolves to an agent user."""
	user = getattr(frappe.session, "user", None)
	if is_agent_user(user):
		if getattr(frappe.local, "login_manager", None):
			frappe.local.login_manager.logout()
		_refuse()
