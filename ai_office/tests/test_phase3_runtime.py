"""Phase 3: runtime, with a mocked Claude client (never the real API)."""

from types import SimpleNamespace
from unittest.mock import patch

import anthropic
import frappe
from frappe.tests import IntegrationTestCase

from ai_office.runtime import runner
from ai_office.runtime.prompts import DATA_RULE, build_system_prompt
from ai_office.tests.utils import configure_settings, make_agent, make_user

USER = "aio3.user@aioffice-test.example"


def text_reply(text, tokens=(10, 5)):
	return SimpleNamespace(
		stop_reason="end_turn",
		content=[SimpleNamespace(type="text", text=text)],
		usage=SimpleNamespace(input_tokens=tokens[0], output_tokens=tokens[1]),
	)


def tool_reply(name, args, call_id, tokens=(10, 5)):
	return SimpleNamespace(
		stop_reason="tool_use",
		content=[
			SimpleNamespace(type="text", text="Let me look."),
			SimpleNamespace(type="tool_use", id=call_id, name=name, input=args),
		],
		usage=SimpleNamespace(input_tokens=tokens[0], output_tokens=tokens[1]),
	)


class FakeClient:
	"""Returns scripted replies; an item that is an Exception is raised instead."""

	def __init__(self, script):
		self.script = list(script)
		self.calls = []
		self.messages = SimpleNamespace(create=self._create)

	def _create(self, **kwargs):
		self.calls.append(kwargs)
		item = self.script.pop(0)
		if isinstance(item, Exception):
			raise item
		return item


def api_error(cls, status):
	e = cls.__new__(cls)
	Exception.__init__(e, f"HTTP {status}")
	e.status_code = status
	return e


class TestPhase3Runtime(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		configure_settings(
			enabled=1, default_model="test-model", max_steps_per_run=15, sleep_from="00:00:00", sleep_to="00:00:00"
		)  # no sleep hours
		make_user(USER, ["Accounts User"])
		cls.agent = make_agent("Runtime Twin P3", "Twin", twin_of=USER, instructions="Keep the books tidy.")

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.get_doc("AI Agent", self.agent.name).db_set(
			{"monthly_token_budget": 1_000_000, "tokens_used_this_month": 0, "status": "Active"}
		)

	def run_with(self, script, prompt="Check my ToDos", **task_kw):
		client = FakeClient(script)
		task_name = runner.create_task(self.agent.name, prompt, enqueue=False, **task_kw)
		with patch.object(runner, "get_client", return_value=client), patch.object(runner, "RETRY_DELAY_SECONDS", 0):
			runner.run_agent_task(task_name)
		return frappe.get_doc("Agent Task", task_name), client

	# --- spec tests -------------------------------------------------------

	def test_three_step_run_records_three_steps(self):
		task, client = self.run_with(
			[
				tool_reply("get_doctype_fields", {"doctype": "ToDo"}, "c1"),
				tool_reply("search_docs", {"doctype": "ToDo", "limit": 5}, "c2"),
				tool_reply("search_docs", {"doctype": "User"}, "c3"),  # blocked → refused, still a step
				text_reply("All done: nothing overdue."),
			]
		)
		self.assertEqual(task.status, "Done", task.error)
		self.assertEqual(len(task.steps), 3)
		self.assertEqual([s.tool for s in task.steps], ["get_doctype_fields", "search_docs", "search_docs"])
		self.assertEqual([s.allowed_by_policy for s in task.steps], [1, 1, 0])
		self.assertEqual(task.result_summary, "All done: nothing overdue.")
		self.assertEqual((task.tokens_in, task.tokens_out), (40, 20))
		self.assertEqual(frappe.db.get_value("AI Agent", self.agent.name, "tokens_used_this_month"), 60)
		# Each tool_result went back to the model, tied to its tool_use id.
		last_user_msg = client.calls[-1]["messages"][-2]  # [-1] is the final assistant reply
		self.assertEqual(last_user_msg["content"][0]["tool_use_id"], "c3")
		self.assertTrue(last_user_msg["content"][0]["is_error"])
		self.assertEqual(client.calls[0]["model"], "test-model")

	def test_exceeding_budget_fails_the_task(self):
		frappe.get_doc("AI Agent", self.agent.name).db_set("monthly_token_budget", 100)
		task, client = self.run_with(
			[
				tool_reply("search_docs", {"doctype": "ToDo"}, "c1", tokens=(90, 30)),
				text_reply("never reached"),
			]
		)
		self.assertEqual(task.status, "Failed")
		self.assertIn("budget", task.error.lower())
		self.assertEqual(len(client.calls), 1)

	def test_budget_already_used_up_never_calls_claude(self):
		frappe.get_doc("AI Agent", self.agent.name).db_set(
			{"monthly_token_budget": 100, "tokens_used_this_month": 100, "tokens_month": runner._month()}
		)
		task, client = self.run_with([text_reply("x")])
		self.assertEqual(task.status, "Failed")
		self.assertEqual(client.calls, [])

	# --- extra checks ------------------------------------------------------

	def test_retries_once_on_rate_limit(self):
		task, client = self.run_with([api_error(anthropic.RateLimitError, 429), text_reply("ok")])
		self.assertEqual(task.status, "Done", task.error)
		self.assertEqual(len(client.calls), 2)

	def test_fails_after_second_server_error(self):
		task, client = self.run_with(
			[api_error(anthropic.InternalServerError, 500), api_error(anthropic.InternalServerError, 503), text_reply("x")]
		)
		self.assertEqual(task.status, "Failed")
		self.assertEqual(len(client.calls), 2)

	def test_no_retry_on_bad_request(self):
		task, client = self.run_with([api_error(anthropic.BadRequestError, 400), text_reply("x")])
		self.assertEqual(task.status, "Failed")
		self.assertEqual(len(client.calls), 1)

	def test_step_limit(self):
		frappe.get_single("AI Office Settings").db_set("max_steps_per_run", 2)
		try:
			task, _ = self.run_with([tool_reply("search_docs", {"doctype": "ToDo"}, f"c{i}") for i in range(5)])
		finally:
			frappe.get_single("AI Office Settings").db_set("max_steps_per_run", 15)
		self.assertEqual(task.status, "Failed")
		self.assertEqual(len(task.steps), 2)

	def test_paused_agent_does_not_run(self):
		frappe.get_doc("AI Agent", self.agent.name).db_set("status", "Paused")
		task, client = self.run_with([text_reply("x")])
		self.assertEqual(task.status, "Failed")
		self.assertEqual(client.calls, [])

	def test_chat_task_replies_in_chat(self):
		task, _ = self.run_with([text_reply("Hi! You have 2 ToDos.")], source="Chat", requested_by=USER)
		reply = frappe.get_all("Agent Chat Message", {"agent_task": task.name, "direction": "out"}, pluck="content")
		self.assertEqual(reply, ["Hi! You have 2 ToDos."])

	def test_cancelled_task_stops(self):
		task_name = runner.create_task(self.agent.name, "loop", enqueue=False)

		def cancel_then_reply(**kwargs):
			frappe.db.set_value("Agent Task", task_name, "status", "Cancelled")
			return tool_reply("search_docs", {"doctype": "ToDo"}, "c1")

		client = SimpleNamespace(messages=SimpleNamespace(create=cancel_then_reply))
		with patch.object(runner, "get_client", return_value=client):
			runner.run_agent_task(task_name)
		self.assertEqual(frappe.db.get_value("Agent Task", task_name, "status"), "Cancelled")

	def test_system_prompt(self):
		skill_ok = frappe.get_doc(
			{"doctype": "AI Agent Skill", "skill_name": "AIO Approved Skill", "status": "Approved", "instructions": "APPROVED-SKILL-TEXT"}
		).insert()
		skill_draft = frappe.get_doc(
			{"doctype": "AI Agent Skill", "skill_name": "AIO Draft Skill", "status": "Draft", "instructions": "DRAFT-SKILL-TEXT"}
		).insert()
		agent = frappe.get_doc("AI Agent", self.agent.name)
		agent.set("skills", [{"skill": skill_ok.name}, {"skill": skill_draft.name}])
		agent.save()
		prompt = build_system_prompt(agent)
		self.assertIn(DATA_RULE, prompt)
		self.assertIn("APPROVED-SKILL-TEXT", prompt)
		self.assertNotIn("DRAFT-SKILL-TEXT", prompt)
		self.assertIn("Keep the books tidy.", prompt)
		self.assertIn(USER, prompt)
		self.assertIn("delete: always refused", prompt)
