"""Phase 1: data model and identity."""

from types import SimpleNamespace

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils.password import check_password

from ai_office.auth import block_agent_login, block_agent_requests
from ai_office.runtime.identity import AI_AGENT_ROLE, as_user
from ai_office.tests.utils import TEST_DOMAIN, configure_settings, make_agent, make_user

HUMAN = "aio.human1@aioffice-test.example"
HUMAN2 = "aio.human2@aioffice-test.example"
CLERK = "aio.clerk@aioffice-test.example"


class TestPhase1Identity(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		configure_settings()
		make_user(HUMAN, ["Accounts User"])
		make_user(HUMAN2, ["Sales User"])
		make_user(CLERK, ["Accounts User", "Sales User"])

	def setUp(self):
		frappe.set_user("Administrator")

	# --- fixtures --------------------------------------------------------

	def test_fixtures_installed(self):
		self.assertTrue(frappe.db.exists("Role", AI_AGENT_ROLE))
		for name in ("Read Only", "Drafts Only", "Standard"):
			self.assertTrue(frappe.db.exists("Agent Policy", name), name)
		blocked = {r.blocked_doctype for r in frappe.get_single("AI Office Settings").blocked_doctypes}
		self.assertTrue({"User", "Role", "Agent Policy", "AI Office Settings", "Access Log"} <= blocked)

	def test_all_doctypes_track_changes(self):
		for dt in frappe.get_all("DocType", {"module": "AI Office", "istable": 0}, pluck="name"):
			self.assertTrue(frappe.get_meta(dt).track_changes, dt)

	# --- Independent agents ---------------------------------------------

	def test_independent_agent_creates_user_with_roles(self):
		agent = make_agent("Collections Bot", roles=["Accounts User", "Sales User"])
		self.assertEqual(agent.agent_user, f"ai.collections-bot@{TEST_DOMAIN}")
		user = frappe.get_doc("User", agent.agent_user)
		self.assertEqual(user.first_name, "Collections Bot")
		self.assertEqual(user.last_name, "(AI)")
		self.assertEqual(user.user_type, "System User")
		self.assertEqual({r.role for r in user.roles}, {AI_AGENT_ROLE, "Accounts User", "Sales User"})

	def test_independent_agent_role_sync(self):
		agent = make_agent("Sync Bot", roles=["Accounts User"])
		agent.set("roles", [{"role": "Sales User"}])
		agent.save()
		roles = set(frappe.get_roles(agent.agent_user))
		self.assertIn("Sales User", roles)
		self.assertNotIn("Accounts User", roles)
		self.assertIn(AI_AGENT_ROLE, roles)

	def test_independent_agent_cannot_get_system_manager(self):
		with self.assertRaises(frappe.ValidationError):
			make_agent("Greedy Bot", roles=["System Manager"])
		self.assertFalse(frappe.db.exists("User", f"ai.greedy-bot@{TEST_DOMAIN}"))

	def test_independent_user_cannot_log_in(self):
		agent = make_agent("Login Bot", roles=["Sales User"])
		# No password was ever set.
		with self.assertRaises(frappe.AuthenticationError):
			check_password(agent.agent_user, "anything")
		# Login hooks refuse it even if a password were set.
		with self.assertRaises(frappe.AuthenticationError):
			block_agent_login(SimpleNamespace(user=agent.agent_user))
		# Any request resolving to the agent user is refused.
		frappe.set_user(agent.agent_user)
		try:
			with self.assertRaises(frappe.AuthenticationError):
				block_agent_requests()
		finally:
			frappe.set_user("Administrator")
		# Humans are not affected.
		block_agent_login(SimpleNamespace(user=HUMAN))

	def test_login_hooks_registered(self):
		self.assertIn("ai_office.auth.block_agent_login", frappe.get_hooks("on_login"))
		self.assertIn("ai_office.auth.block_agent_login", frappe.get_hooks("on_session_creation"))
		self.assertIn("ai_office.auth.block_agent_requests", frappe.get_hooks("before_request"))

	# --- Twins -----------------------------------------------------------

	def test_twin_points_at_real_user(self):
		agent = make_agent("Human One Twin", "Twin", twin_of=HUMAN, roles=["System Manager"])
		self.assertEqual(agent.agent_user, HUMAN)
		self.assertEqual(agent.roles, [])  # nothing is copied

	def test_one_active_twin_per_user(self):
		make_agent("Twin A", "Twin", twin_of=HUMAN2)
		with self.assertRaises(frappe.ValidationError):
			make_agent("Twin B", "Twin", twin_of=HUMAN2)
		# A disabled twin doesn't count.
		frappe.get_doc("AI Agent", "Twin A").db_set("status", "Disabled")
		make_agent("Twin C", "Twin", twin_of=HUMAN2)

	def test_twin_of_disabled_user_refused(self):
		disabled = make_user("aio.disabled@aioffice-test.example", ["Sales User"], enabled=0)
		with self.assertRaises(frappe.ValidationError):
			make_agent("Ghost Twin", "Twin", twin_of=disabled)

	# --- Who may manage agents -------------------------------------------

	def test_only_system_manager_can_create_agents(self):
		with as_user(CLERK):
			with self.assertRaises(frappe.PermissionError):
				make_agent("Sneaky Bot", roles=["Sales User"])
			# Even bypassing doctype permissions, the controller refuses.
			doc = frappe.new_doc("AI Agent")
			doc.update({"agent_name": "Sneaky Bot 2", "agent_type": "Twin", "twin_of": CLERK, "policy": "Standard"})
			with self.assertRaises(frappe.PermissionError):
				doc.insert(ignore_permissions=True)

	def test_user_may_pause_own_twin_but_not_edit(self):
		from ai_office.ai_office.doctype.ai_agent.ai_agent import set_my_twin_status

		twin = make_agent("Clerk Twin", "Twin", twin_of=CLERK)
		with as_user(CLERK):
			self.assertEqual(set_my_twin_status(twin.name, "Paused"), "Paused")
			doc = frappe.get_doc("AI Agent", twin.name)  # can read own twin
			doc.instructions = "do anything"
			with self.assertRaises(frappe.PermissionError):
				doc.save()
		with as_user(HUMAN):
			with self.assertRaises(frappe.PermissionError):
				set_my_twin_status(twin.name, "Active")
			self.assertFalse(frappe.has_permission("AI Agent", "read", twin.name))

	def test_as_user_restores_on_error(self):
		with self.assertRaises(ZeroDivisionError):
			with as_user(HUMAN):
				self.assertEqual(frappe.session.user, HUMAN)
				1 / 0
		self.assertEqual(frappe.session.user, "Administrator")
