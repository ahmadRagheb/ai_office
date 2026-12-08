"""Phase 5: office_state() visibility and placement."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from ai_office import api
from ai_office.runtime import approvals, runner, scheduler
from ai_office.runtime.identity import as_user
from ai_office.tests.utils import configure_settings, make_agent, make_user

ALICE = "aio5.alice@aioffice-test.example"  # has a twin, manages an indie
BOB = "aio5.bob@aioffice-test.example"  # has a twin
BOSS = "aio5.boss@aioffice-test.example"  # System Manager
NOBODY = "aio5.nobody@aioffice-test.example"


class TestPhase5Office(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		configure_settings(enabled=1, sleep_from="22:00:00", sleep_to="06:00:00", office_timezone=None)
		for u, roles in ((ALICE, ["Sales User"]), (BOB, ["Sales User"]), (BOSS, ["System Manager"]), (NOBODY, ["Sales User"])):
			make_user(u, roles)
		cls.alice_twin = make_agent("Alice Twin P5", "Twin", twin_of=ALICE, desk_number=1)
		cls.bob_twin = make_agent("Bob Twin P5", "Twin", twin_of=BOB, desk_number=2)
		cls.indie = make_agent("Indie P5", roles=["Sales User"], manager=ALICE, desk_number=3, role_kind="Trainer")

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("aio5_test")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="aio5_test")

	def state_as(self, user, sleeping=False):
		with as_user(user), patch.object(scheduler, "is_sleep_time", return_value=sleeping):
			return api.office_state()

	@staticmethod
	def names(state):
		return {a["name"] for a in state["agents"]}

	# --- spec test ------------------------------------------------------------

	def test_office_state_returns_only_visible_agents(self):
		mine = {self.alice_twin.name, self.indie.name}
		self.assertTrue(mine <= self.names(self.state_as(ALICE)))
		self.assertNotIn(self.bob_twin.name, self.names(self.state_as(ALICE)))
		self.assertEqual(self.names(self.state_as(BOB)) & mine, set())
		self.assertIn(self.bob_twin.name, self.names(self.state_as(BOB)))
		self.assertEqual(self.names(self.state_as(NOBODY)) & (mine | {self.bob_twin.name}), set())
		self.assertTrue((mine | {self.bob_twin.name}) <= self.names(self.state_as(BOSS)))

	# --- placement ----------------------------------------------------------

	def place_of(self, state, agent):
		return next((a["place"], a["state"]) for a in state["agents"] if a["name"] == agent.name)

	def test_places(self):
		state = self.state_as(ALICE)
		self.assertEqual(self.place_of(state, self.alice_twin), ("break_room", "idle"))
		self.assertEqual(self.place_of(state, self.indie), ("library", "idle"))  # Trainer idles in the library

		task = runner.create_task(self.alice_twin.name, "plan", place="Meeting", enqueue=False)
		frappe.db.set_value("Agent Task", task, "status", "Running")
		self.assertEqual(self.place_of(self.state_as(ALICE), self.alice_twin), ("meeting", "working"))
		# Working beats sleeping (e.g. a chat at night)…
		self.assertEqual(self.place_of(self.state_as(ALICE, sleeping=True), self.alice_twin), ("meeting", "working"))
		# …idle agents sleep at night.
		self.assertEqual(self.place_of(self.state_as(ALICE, sleeping=True), self.indie), ("bed", "sleeping"))

		frappe.get_doc("AI Agent", self.indie.name).db_set("status", "Paused")
		self.assertEqual(self.place_of(self.state_as(ALICE), self.indie), ("desk", "paused"))

	def test_disabled_agents_are_not_shown(self):
		frappe.get_doc("AI Agent", self.indie.name).db_set("status", "Disabled")
		self.assertNotIn(self.indie.name, self.names(self.state_as(ALICE)))

	# --- approvals / privacy ---------------------------------------------------

	def test_only_my_approvals(self):
		req = approvals.create_request(self.indie, "submit", "Submit X", {"action": "submit"})  # approver = ALICE
		self.assertIn(req.name, [r.name for r in self.state_as(ALICE)["approvals"]])
		self.assertNotIn(req.name, [r.name for r in self.state_as(BOSS)["approvals"]])

	def test_twin_chat_title_hidden_from_others(self):
		task = runner.create_task(
			self.alice_twin.name, "my medical leave", source="Chat", requested_by=ALICE, enqueue=False
		)
		frappe.db.set_value("Agent Task", task, "status", "Running")

		def current(state):
			return next(a["current_task"] for a in state["agents"] if a["name"] == self.alice_twin.name)

		self.assertEqual(current(self.state_as(ALICE))["title"], "my medical leave")
		self.assertEqual(current(self.state_as(BOSS))["title"], "Chatting")
		self.assertNotIn(task, [f.name for f in self.state_as(BOSS)["feed"]])
		self.assertIn(task, [f.name for f in self.state_as(ALICE)["feed"]])

	def test_realtime_events_carry_no_content(self):
		task_name = runner.create_task(self.alice_twin.name, "secret prompt", source="Chat", requested_by=ALICE, enqueue=False)
		task = frappe.get_doc("Agent Task", task_name)
		with patch.object(frappe, "publish_realtime") as pub:
			runner._publish(self.alice_twin, task, "task_ended", summary="secret summary", title="secret prompt")
		payload = pub.call_args.args[1]
		self.assertNotIn("secret", str(payload))
