"""Phase 6: special agents, event triggers."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from ai_office.runtime import approvals, gate, special, tools
from ai_office.runtime.gate import GateRefused
from ai_office.runtime.identity import AI_AGENT_ROLE, as_user
from ai_office.runtime.prompts import build_system_prompt
from ai_office.runtime.tools import ToolContext
from ai_office.tests.utils import TEST_DOMAIN, configure_settings, make_agent, make_user

BOSS = "aio6.boss@aioffice-test.example"  # System Manager + owner
CLERK = "aio6.clerk@aioffice-test.example"


class TestPhase6Special(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		make_user(BOSS, ["System Manager"])
		make_user(CLERK, ["Sales User"])
		configure_settings(enabled=1, owner_user=BOSS, sleep_from="00:00:00", sleep_to="00:00:00")
		cls.om = make_agent("Office Mgr P6", roles=["Sales User"], manager=BOSS, role_kind="Office Manager")
		cls.gm = make_agent("General Mgr P6", roles=["Sales User"], manager=BOSS, role_kind="General Manager")
		cls.trainer = make_agent("Trainer P6", roles=["Sales User"], manager=BOSS, role_kind="Trainer")
		cls.clerk_twin = make_agent("Clerk Twin P6", "Twin", twin_of=CLERK)

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("aio6_test")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="aio6_test")

	def ctx(self, agent):
		return ToolContext(agent=frappe.get_doc("AI Agent", agent.name))

	# --- Office Manager ------------------------------------------------------

	def test_propose_hire_never_creates_user_until_approved(self):
		out = tools.TOOLS and special.propose_hire(
			self.ctx(self.om), "Stock Bot", "Stock keeper", "Count stock weekly.", "We miss counts", roles=["Sales User"]
		)
		email = f"ai.stock-bot@{TEST_DOMAIN}"
		self.assertFalse(frappe.db.exists("User", email))
		self.assertFalse(frappe.db.exists("AI Agent", "Stock Bot"))
		req = frappe.get_doc("Agent Approval Request", out["approval_request"])
		self.assertEqual((req.requested_action, req.approver, req.status), ("hire", BOSS, "Pending"))

		with as_user(BOSS):
			approvals.decide(req.name, "Approved")
		self.assertTrue(frappe.db.exists("AI Agent", "Stock Bot"))
		self.assertEqual(set(frappe.get_roles(email)) - {"All", "Guest", "Desk User"}, {AI_AGENT_ROLE, "Sales User"})
		self.assertEqual(frappe.db.get_value("Agent Hire Request", out["hire_request"], "status"), "Approved")

	def test_rejected_hire_creates_nothing(self):
		out = special.propose_hire(self.ctx(self.om), "Reject Bot", "x", "y", "z")
		with as_user(BOSS):
			approvals.decide(out["approval_request"], "Rejected")
		self.assertEqual(frappe.db.get_value("Agent Hire Request", out["hire_request"], "status"), "Rejected")
		self.assertFalse(frappe.db.exists("AI Agent", "Reject Bot"))

	def test_hire_with_forbidden_role_fails_on_approval(self):
		out = special.propose_hire(self.ctx(self.om), "Greedy Bot P6", "x", "y", "z", roles=["System Manager"])
		frappe.db.savepoint("aio6_decide")
		with as_user(BOSS):
			with self.assertRaises(frappe.ValidationError):
				approvals.decide(out["approval_request"], "Approved")
		frappe.db.rollback(save_point="aio6_decide")
		self.assertFalse(frappe.db.exists("AI Agent", "Greedy Bot P6"))
		self.assertEqual(frappe.db.get_value("Agent Approval Request", out["approval_request"], "status"), "Pending")

	def test_role_tools_only_for_their_role(self):
		names = lambda a: {d["name"] for d in tools.tool_definitions(frappe.get_doc("AI Agent", a.name))}  # noqa: E731
		self.assertIn("propose_hire", names(self.om))
		self.assertNotIn("propose_hire", names(self.clerk_twin))
		self.assertNotIn("call_owner", names(self.om))
		self.assertIn("call_owner", names(self.gm))
		result, allowed = tools.execute(self.ctx(self.clerk_twin), "propose_hire", {"proposed_name": "x"})
		self.assertIn("Unknown tool", result["error"])

	def test_hire_status_cannot_be_set_by_hand(self):
		out = special.propose_hire(self.ctx(self.om), "Hand Bot", "x", "y", "z")
		hire = frappe.get_doc("Agent Hire Request", out["hire_request"])
		hire.status = "Approved"
		with self.assertRaises(frappe.ValidationError):
			hire.save()

	# --- Trainer -------------------------------------------------------------

	def test_draft_skill_never_in_prompt_until_approved(self):
		out = special.propose_skill(self.ctx(self.trainer), "AIO Dunning", "How to chase invoices", "SKILL-BODY-123")
		skill = frappe.get_doc("AI Agent Skill", out["skill"])
		self.assertEqual((skill.status, skill.created_by_agent), ("Draft", self.trainer.name))
		agent = frappe.get_doc("AI Agent", self.clerk_twin.name)
		agent.set("skills", [{"skill": skill.name}])
		agent.save()
		self.assertNotIn("SKILL-BODY-123", build_system_prompt(agent))
		with as_user(BOSS):
			approvals.decide(out["approval_request"], "Approved")
		self.assertIn("SKILL-BODY-123", build_system_prompt(frappe.get_doc("AI Agent", agent.name)))

	def test_only_system_manager_can_approve_skill(self):
		out = special.propose_skill(self.ctx(self.trainer), "AIO Skill2", "d", "i")
		with as_user(CLERK):
			skill = frappe.get_doc("AI Agent Skill", out["skill"])
			skill.status = "Approved"
			with self.assertRaises(frappe.PermissionError):
				skill.save(ignore_permissions=True)  # even bypassing doctype perms, the controller refuses

	def test_review_material_hides_twin_chats(self):
		from ai_office.runtime import runner

		runner.create_task(self.clerk_twin.name, "my private question", source="Chat", requested_by=CLERK, enqueue=False)
		t = frappe.get_last_doc("Agent Task")
		t.db_set({"status": "Failed", "error": "private details"})
		data = special.review_material(self.ctx(self.trainer))
		self.assertNotIn("my private question", str(data))
		self.assertNotIn("private details", str(data))

	# --- General Manager -----------------------------------------------------

	def test_call_owner_notifies_and_rate_limits(self):
		with patch.object(frappe, "sendmail") as sendmail, patch.object(frappe, "publish_realtime") as pub:
			out = special.call_owner(self.ctx(self.gm), "Payroll approval stuck for 3 hours")
			self.assertEqual(out["status"], "called")
			sendmail.assert_called_once()
			self.assertEqual(pub.call_args.kwargs.get("user"), BOSS)
			self.assertTrue(frappe.db.exists("Notification Log", {"for_user": BOSS, "subject": ["like", "%Payroll%"]}))
			again = special.call_owner(self.ctx(self.gm), "again")
			self.assertEqual(again["status"], "skipped")
			sendmail.assert_called_once()

	def test_nightly_failure_check(self):
		from ai_office.runtime import runner

		self.assertEqual(special.gm_nightly_failure_check(enqueue=False), [])  # nothing failed → no run, no tokens
		name = runner.create_task(self.clerk_twin.name, "post invoices", source="Manager", enqueue=False)
		frappe.db.set_value("Agent Task", name, {"status": "Failed", "error": "Timeout"})
		created = special.gm_nightly_failure_check(enqueue=False)
		self.assertEqual(len(created), 1)
		task = frappe.get_doc("Agent Task", created[0])
		self.assertEqual(task.agent, self.gm.name)
		self.assertIn("post invoices", task.prompt)

	def test_overview_hides_twin_chats(self):
		from ai_office.runtime import runner

		runner.create_task(self.clerk_twin.name, "secret chat text", source="Chat", requested_by=CLERK, enqueue=False)
		self.assertNotIn("secret chat text", str(special.office_overview(self.ctx(self.gm))))

	# --- Assistant -----------------------------------------------------------

	def test_assistant_email_always_needs_approval(self):
		policy = frappe.get_doc(
			{"doctype": "Agent Policy", "policy_name": "AIO Email Free", "rules": [{"doctype_name": "*", "action": "email", "mode": "Allow"}]}
		).insert()
		assistant = make_agent("Assistant P6", "Twin", twin_of=BOSS, role_kind="Assistant", policy=policy.name)
		helper = make_agent("Helper P6", roles=["Sales User"], manager=BOSS, policy=policy.name)
		note = frappe.get_doc({"doctype": "Note", "title": "aio6 note"}).insert()
		# Isolate the policy layer: pretend Frappe grants the email permission to both users.
		with patch.object(gate.frappe, "has_permission", return_value=True):
			self.assertEqual(gate.check(assistant, "Note", "email", note), gate.NEEDS_APPROVAL)
			self.assertEqual(gate.check(frappe.get_doc("AI Agent", helper.name), "Note", "email", note), gate.ALLOW)

	def test_assistant_must_serve_the_owner(self):
		with self.assertRaises(frappe.ValidationError):
			make_agent("Wrong Assistant", "Twin", twin_of=CLERK, role_kind="Assistant")

	# --- Event triggers ------------------------------------------------------

	def test_event_trigger_creates_task(self):
		from ai_office.runtime import events

		agent = frappe.get_doc("AI Agent", self.clerk_twin.name)
		agent.append("event_triggers", {"document_type": "Note", "event": "after_insert", "prompt": "Summarise new notes."})
		agent.save()
		events.clear_cache()
		with patch.object(frappe, "enqueue"):
			note = frappe.get_doc({"doctype": "Note", "title": "aio6 trigger note"}).insert()
		task = frappe.get_all("Agent Task", {"agent": agent.name, "source": "Event"}, ["title", "prompt"])
		self.assertEqual(len(task), 1)
		self.assertIn(note.name, task[0].title)
		self.assertIn("Summarise new notes.", task[0].prompt)

	def test_ai_office_doctypes_cannot_trigger(self):
		agent = frappe.get_doc("AI Agent", self.clerk_twin.name)
		agent.append("event_triggers", {"document_type": "Agent Task", "event": "after_insert", "prompt": "loop!"})
		with self.assertRaises(frappe.ValidationError):
			agent.save()

	def test_overview_redacts_private_approvals(self):
		twin_req = approvals.create_request(self.clerk_twin, "submit", "Submit my salary slip", {"action": "submit"})
		data = special.office_overview(self.ctx(self.gm))
		row = next(p for p in data["pending_approvals"] if p["name"] == twin_req.name)
		self.assertEqual(row["summary"], "(private)")
		self.assertEqual(row["approver"], CLERK)  # still chaseable
		self.assertNotIn("salary", str(data))

	def test_skill_cannot_change_after_proposal(self):
		out = special.propose_skill(self.ctx(self.trainer), "AIO Frozen", "d", "original text")
		# The Trainer can't rewrite it while it waits…
		with self.assertRaises(GateRefused):
			special.propose_skill(self.ctx(self.trainer), "AIO Frozen", "d", "sneaky text")
		# …and if anyone edits it, approval refuses.
		frappe.db.set_value("AI Agent Skill", out["skill"], "instructions", "edited after review")
		with as_user(BOSS):
			with self.assertRaises(frappe.ValidationError):
				approvals.decide(out["approval_request"], "Approved")

	def test_trainer_sees_only_its_teams_chat_questions(self):
		other_team = make_agent("Other Team P6", roles=["Sales User"], manager=CLERK)
		same_team = make_agent("Same Team P6", roles=["Sales User"], manager=BOSS)
		for agent, text in ((other_team, "other team question"), (same_team, "same team question")):
			frappe.get_doc(
				{"doctype": "Agent Chat Message", "agent": agent.name, "user": CLERK, "direction": "in", "content": text}
			).insert()
		data = str(special.review_material(self.ctx(self.trainer)))
		self.assertIn("same team question", data)
		self.assertNotIn("other team question", data)
