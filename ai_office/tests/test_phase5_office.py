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

	# --- office profile, design and meetings -----------------------------------

	def test_agent_profile_respects_permissions(self):
		with as_user(ALICE):
			p = api.agent_profile(self.alice_twin.name)
		self.assertEqual(p["name"], self.alice_twin.name)
		self.assertIn("tasks", p)
		self.assertFalse(p["can_assign"])
		with as_user(NOBODY), self.assertRaises(frappe.PermissionError):
			api.agent_profile(self.bob_twin.name)

	def test_layout_is_cleaned_and_only_system_manager_saves(self):
		layout = {
			"floor_color": "red; background:url(x)",
			"wall_color": "#112233",
			"lighting": "disco",
			"rooms": [
				{"id": "a", "kind": "meeting", "label": "Board", "x": 999, "z": 0, "w": 1, "d": 8, "walls": 1, "door": "up"},
				{"id": "b", "kind": "spaceship", "x": 0, "z": 0, "w": 5, "d": 5},
				{"id": "c", "kind": "department", "department": "No Such Department", "x": 0, "z": 0, "w": 5, "d": 5},
			],
			"furniture": [{"id": "f", "type": "plant", "x": 1, "z": 2}, {"id": "g", "type": "<script>", "x": 0, "z": 0}],
		}
		with as_user(ALICE), self.assertRaises(frappe.PermissionError):
			api.save_office_layout(frappe.as_json(layout))

		with as_user(BOSS):
			clean = api.save_office_layout(frappe.as_json(layout))
		self.assertEqual(clean["floor_color"], "#d9cbb5")
		self.assertEqual(clean["wall_color"], "#112233")
		self.assertEqual(clean["lighting"], "auto")
		self.assertEqual([r["id"] for r in clean["rooms"]], ["a", "c"])
		self.assertEqual(clean["rooms"][0]["x"], 60)  # clamped
		self.assertEqual(clean["rooms"][0]["w"], 3)  # minimum size
		self.assertEqual(clean["rooms"][0]["door"], "bottom")
		self.assertIsNone(clean["rooms"][1]["department"])
		self.assertEqual([f["type"] for f in clean["furniture"]], ["plant"])
		self.assertEqual(self.state_as(ALICE)["layout"], clean)

		with as_user(BOSS):
			api.reset_office_layout()
		self.assertIsNone(self.state_as(ALICE)["layout"])

	def test_meeting_creates_meeting_tasks(self):
		with patch.object(runner.frappe, "enqueue"):
			with as_user(ALICE), self.assertRaises(frappe.PermissionError):
				api.start_meeting("Budget", [self.alice_twin.name])
			with as_user(BOSS):
				out = api.start_meeting("Budget", frappe.as_json([self.alice_twin.name, self.indie.name]))
		self.assertEqual(len(out["tasks"]), 2)
		for name in out["tasks"]:
			t = frappe.get_doc("Agent Task", name)
			self.assertEqual(t.place, "Meeting")
			self.assertIn("Budget", t.prompt)
			self.assertEqual(t.requested_by, BOSS)
