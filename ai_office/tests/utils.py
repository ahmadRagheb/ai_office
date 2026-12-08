"""Shared fixtures for AI Office tests. Everything is rolled back by IntegrationTestCase."""

import frappe

TEST_DOMAIN = "aioffice-test.example"


def configure_settings(**extra):
	settings = frappe.get_single("AI Office Settings")
	settings.agent_email_domain = TEST_DOMAIN
	settings.update(extra)
	settings.save()
	return settings


def make_user(email: str, roles: list[str] | None = None, enabled: int = 1) -> str:
	if frappe.db.exists("User", email):
		user = frappe.get_doc("User", email)
	else:
		user = frappe.new_doc("User")
		user.update(
			{
				"email": email,
				"first_name": email.split("@")[0],
				"user_type": "System User",
				"send_welcome_email": 0,
			}
		)
		user.flags.no_welcome_mail = True
	user.enabled = enabled
	user.set("roles", [])
	for role in roles or []:
		user.append("roles", {"role": role})
	user.save() if not user.is_new() else user.insert()
	return user.name


def make_agent(name: str, agent_type: str = "Independent", **kw):
	doc = frappe.new_doc("AI Agent")
	doc.update(
		{
			"agent_name": name,
			"agent_type": agent_type,
			"policy": kw.pop("policy", "Standard"),
			"status": kw.pop("status", "Active"),
		}
	)
	roles = kw.pop("roles", [])
	doc.update(kw)
	for role in roles:
		doc.append("roles", {"role": role})
	return doc.insert()
