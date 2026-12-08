"""Phase 4: cron tick, sleep hours, chat and approvals inbox permissions."""

from datetime import datetime
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from ai_office import api
from ai_office.runtime import runner, scheduler
from ai_office.runtime.identity import as_user
from ai_office.tests.utils import configure_settings, make_agent, make_user

OWNER = "aio4.owner@aioffice-test.example"
OTHER = "aio4.other@aioffice-test.example"
BOSS = "aio4.boss@aioffice-test.example"
MANAGER = "aio4.manager@aioffice-test.example"

# 2026-12-08 is a Tuesday.
DAY_0901 = datetime(2026, 12, 8, 9, 1)
DAY_0906 = datetime(2026, 12, 8, 9, 6)
NIGHT_2301 = datetime(2026, 12, 8, 23, 1)
EARLY_0301 = datetime(2026, 12, 9, 3, 1)


class TestPhase4(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		# Office timezone = system timezone, so the fixed datetimes above are office times.
		configure_settings(
			enabled=1, default_model="test-model", sleep_from="22:00:00", sleep_to="06:00:00", office_timezone=None
		)
		make_user(OWNER, ["Sales User"])
		make_user(OTHER, ["Sales User"])
		make_user(BOSS, ["System Manager"])
		make_user(MANAGER, ["Sales User"])
		cls.twin = make_agent("Owner Twin P4", "Twin", twin_of=OWNER)
		cls.indie = make_agent("Indie P4", roles=["Sales User"], manager=MANAGER)

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("aio4_test")  # each test starts from the class fixtures

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="aio4_test")

	def set_schedule(self, agent, cron, last_run_at=None):
		doc = frappe.get_doc("AI Agent", agent.name)
		doc.set("schedule", [{"task_title": "Morning check", "prompt": "Check overdue invoices", "cron": cron, "place": "Desk"}])
		doc.save()
		row = doc.schedule[0]
		if last_run_at:
			row.db_set("last_run_at", last_run_at)
		return row.name

	def tick_at(self, when):
		with patch.object(scheduler, "_now", return_value=when):
			return scheduler.tick(enqueue=False)

	def tasks_for(self, agent):
		return frappe.get_all("Agent Task", {"agent": agent.name, "source": "Schedule"}, pluck="name")

	# --- spec tests -------------------------------------------------------

	def test_due_cron_row_enqueues_exactly_one_task(self):
		self.set_schedule(self.twin, "0 9 * * *", last_run_at=datetime(2026, 12, 7, 9, 0))
		created = self.tick_at(DAY_0901)
		self.assertEqual(len(self.tasks_for(self.twin)), 1)
		self.assertIn(self.tasks_for(self.twin)[0], created)
		# Next ticks in the same slot add nothing.
		self.tick_at(DAY_0906)
		self.tick_at(DAY_0906)
		self.assertEqual(len(self.tasks_for(self.twin)), 1)
		task = frappe.get_doc("Agent Task", self.tasks_for(self.twin)[0])
		self.assertEqual((task.title, task.prompt, task.status), ("Morning check", "Check overdue invoices", "Queued"))

	def test_many_missed_slots_still_one_task(self):
		self.set_schedule(self.twin, "*/5 * * * *", last_run_at=datetime(2026, 12, 8, 7, 0))
		self.tick_at(DAY_0901)
		self.assertEqual(len(self.tasks_for(self.twin)), 1)

	def test_nothing_runs_in_sleep_hours(self):
		self.set_schedule(self.twin, "0 * * * *", last_run_at=datetime(2026, 12, 8, 22, 0))
		self.assertEqual(self.tick_at(NIGHT_2301), [])
		self.assertEqual(self.tasks_for(self.twin), [])
		# Wrapping past midnight.
		self.assertEqual(self.tick_at(EARLY_0301), [])
		self.assertEqual(self.tasks_for(self.twin), [])

		# A manager task queued at night is held by the runner, not run.
		task_name = runner.create_task(self.twin.name, "do it", source="Manager", enqueue=False)
		with patch.object(scheduler, "_now", return_value=NIGHT_2301), patch.object(runner, "get_client") as client:
			self.assertEqual(runner.run_agent_task(task_name), "Queued")
			client.assert_not_called()

	def test_chat_runs_during_sleep_hours(self):
		from ai_office.tests.test_phase3_runtime import FakeClient, text_reply

		task_name = runner.create_task(self.twin.name, "hi", source="Chat", requested_by=OWNER, enqueue=False)
		client = FakeClient([text_reply("Hello!")])
		with patch.object(scheduler, "_now", return_value=NIGHT_2301), patch.object(runner, "get_client", return_value=client):
			self.assertEqual(runner.run_agent_task(task_name), "Done")

	def test_held_tasks_are_released_after_sleep(self):
		task_name = runner.create_task(self.twin.name, "later", source="Manager", enqueue=False)
		frappe.db.set_value("Agent Task", task_name, "creation", datetime(2026, 12, 8, 23, 0), update_modified=False)
		self.assertNotIn(task_name, self.tick_at(EARLY_0301))
		self.assertIn(task_name, self.tick_at(datetime(2026, 12, 9, 6, 1)))

	def test_paused_agents_schedules_do_not_fire(self):
		self.set_schedule(self.indie, "0 9 * * *", last_run_at=datetime(2026, 12, 7, 9, 0))
		frappe.get_doc("AI Agent", self.indie.name).db_set("status", "Paused")
		self.tick_at(DAY_0901)
		self.assertEqual(self.tasks_for(self.indie), [])

	# --- chat ---------------------------------------------------------------

	def test_twin_owner_can_chat_and_task_is_created(self):
		with as_user(OWNER), patch.object(frappe, "enqueue"):
			out = api.send_message(self.twin.name, "What is overdue?")
			history = api.get_chat(self.twin.name)
		task = frappe.get_doc("Agent Task", out["task"])
		self.assertEqual((task.source, task.requested_by, task.prompt), ("Chat", OWNER, "What is overdue?"))
		self.assertEqual([m.direction for m in history], ["in"])

	def test_strangers_cannot_chat(self):
		with as_user(OTHER):
			with self.assertRaises(frappe.PermissionError):
				api.send_message(self.twin.name, "hello")
			with self.assertRaises(frappe.PermissionError):
				api.send_message(self.indie.name, "hello")
		with as_user(MANAGER), patch.object(frappe, "enqueue"):
			api.send_message(self.indie.name, "hello")  # the manager may

	def test_twin_chat_hidden_from_system_manager(self):
		with as_user(OWNER), patch.object(frappe, "enqueue"):
			api.send_message(self.twin.name, "private note")
		msg = frappe.get_all("Agent Chat Message", {"agent": self.twin.name, "user": OWNER}, pluck="name")[0]
		with as_user(BOSS):
			self.assertFalse(frappe.has_permission("Agent Chat Message", "read", msg))
			self.assertEqual(frappe.get_list("Agent Chat Message", {"agent": self.twin.name}), [])
			self.assertEqual(api.get_chat(self.twin.name), [])  # SM's own (empty) conversation
		with as_user(OWNER):
			self.assertTrue(frappe.has_permission("Agent Chat Message", "read", msg))

	def test_task_visibility(self):
		task_name = runner.create_task(self.indie.name, "x", source="Manager", enqueue=False)
		with as_user(MANAGER):
			self.assertTrue(frappe.has_permission("Agent Task", "read", task_name))
			self.assertFalse(frappe.has_permission("Agent Task", "write", task_name))
		with as_user(OTHER):
			self.assertFalse(frappe.has_permission("Agent Task", "read", task_name))
			self.assertNotIn(task_name, frappe.get_list("Agent Task", pluck="name"))

	def test_approval_inbox_shows_only_my_requests(self):
		from ai_office.runtime import approvals

		req = approvals.create_request(self.indie, "submit", "Submit something", {"action": "submit"})
		self.assertEqual(req.approver, MANAGER)
		with as_user(MANAGER):
			self.assertIn(req.name, frappe.get_list("Agent Approval Request", pluck="name"))
		with as_user(OTHER):
			self.assertNotIn(req.name, frappe.get_list("Agent Approval Request", pluck="name"))
			self.assertFalse(frappe.has_permission("Agent Approval Request", "read", req.name))

	def test_twin_chat_task_hidden_from_others(self):
		with as_user(OWNER), patch.object(frappe, "enqueue"):
			task_name = api.send_message(self.twin.name, "my salary question")["task"]
		agent = frappe.get_doc("AI Agent", self.twin.name)
		agent.manager = MANAGER
		agent.save()
		for user in (BOSS, MANAGER):
			with as_user(user):
				self.assertFalse(frappe.has_permission("Agent Task", "read", task_name), user)
				self.assertNotIn(task_name, frappe.get_list("Agent Task", pluck="name"), user)
		with as_user(OWNER):
			self.assertTrue(frappe.has_permission("Agent Task", "read", task_name))
		# Non-chat tasks of the twin stay visible to its manager.
		other = runner.create_task(self.twin.name, "monthly close", source="Manager", enqueue=False)
		with as_user(MANAGER):
			self.assertTrue(frappe.has_permission("Agent Task", "read", other))
