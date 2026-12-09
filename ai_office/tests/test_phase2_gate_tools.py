"""Phase 2: gate and tools (no AI)."""

import frappe
from frappe.tests import IntegrationTestCase

from ai_office.runtime import approvals, tools
from ai_office.runtime.gate import GateRefused
from ai_office.runtime.identity import as_user
from ai_office.runtime.tools import ToolContext
from ai_office.tests.utils import configure_settings, make_agent, make_user

TEST_DT = "AIO Test Voucher"
CLERK_ROLE = "AIO Test Clerk"  # full rights incl. submit
READER_ROLE = "AIO Test Reader"  # read only

CLERK = "aio2.clerk@aioffice-test.example"
READER = "aio2.reader@aioffice-test.example"
BOSS = "aio2.boss@aioffice-test.example"  # System Manager


def _ensure_test_doctype():
	for role in (CLERK_ROLE, READER_ROLE):
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert()
	if frappe.db.exists("DocType", TEST_DT):
		return
	full = dict(read=1, write=1, create=1, submit=1, cancel=1, amend=1, delete=1, email=1, print=1, report=1)
	frappe.get_doc(
		{
			"doctype": "DocType",
			"name": TEST_DT,
			"module": "AI Office",
			"custom": 1,
			"is_submittable": 1,
			"autoname": "hash",
			"fields": [
				{"fieldname": "title", "fieldtype": "Data", "label": "Title"},
				{"fieldname": "amount", "fieldtype": "Currency", "label": "Amount"},
				{"fieldname": "secret", "fieldtype": "Password", "label": "Secret"},
				{"fieldname": "amended_from", "fieldtype": "Link", "options": TEST_DT, "label": "Amended From", "read_only": 1},
			],
			"permissions": [
				{"role": CLERK_ROLE, **full},
				# DocPerm defaults write/create/delete to 1, so say 0 explicitly.
				{"role": READER_ROLE, "read": 1, **{k: 0 for k in full if k != "read"}},
				{"role": "System Manager", **full},
			],
		}
	).insert()
	frappe.db.commit()


def _drop_test_doctype():
	frappe.db.rollback()
	frappe.set_user("Administrator")
	if frappe.db.exists("DocType", TEST_DT):
		frappe.delete_doc("DocType", TEST_DT, force=True)
	for role in (CLERK_ROLE, READER_ROLE):
		if frappe.db.exists("Role", role):
			frappe.delete_doc("Role", role, force=True)
	frappe.db.commit()


class TestPhase2GateTools(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		frappe.set_user("Administrator")
		_ensure_test_doctype()  # DDL: must happen before any test data
		super().setUpClass()
		# Registered after the base class rollback → runs first; it rolls back itself before dropping.
		cls.addClassCleanup(_drop_test_doctype)
		configure_settings()
		make_user(CLERK, [CLERK_ROLE])
		make_user(READER, [READER_ROLE])
		make_user(BOSS, ["System Manager", CLERK_ROLE])

		cls.clerk_twin = make_agent("Clerk Twin P2", "Twin", twin_of=CLERK, policy="Standard")
		cls.reader_twin = make_agent("Reader Twin P2", "Twin", twin_of=READER, policy="Standard")
		cls.boss_twin = make_agent("Boss Twin P2", "Twin", twin_of=BOSS, policy="Standard")
		# Independent agent that may submit, managed by a human who may NOT submit.
		cls.indie = make_agent("Indie P2", roles=[CLERK_ROLE], manager=READER, policy="Standard")

	def setUp(self):
		frappe.set_user("Administrator")

	def ctx(self, agent):
		return ToolContext(agent=frappe.get_doc("AI Agent", agent.name))

	def make_draft(self, agent, **values):
		res = tools.create_draft(self.ctx(agent), TEST_DT, {"title": "t", **values})
		return res["name"]

	# --- spec tests -------------------------------------------------------

	def test_twin_without_read_permission_gets_permission_error(self):
		ctx = self.ctx(self.clerk_twin)  # CLERK has no Sales Invoice role
		with self.assertRaises(frappe.PermissionError):
			tools.search_docs(ctx, "Sales Invoice")
		result, allowed = tools.execute(ctx, "search_docs", {"doctype": "Sales Invoice"})
		self.assertFalse(allowed)
		self.assertTrue(result.get("refused"))

	def test_create_draft_allowed_and_submit_needs_approval(self):
		ctx = self.ctx(self.clerk_twin)
		res = tools.create_draft(ctx, TEST_DT, {"title": "draft one", "amount": 10})
		self.assertEqual(res["status"], "created")
		doc = frappe.get_doc(TEST_DT, res["name"])
		self.assertEqual(doc.docstatus, 0)
		self.assertEqual(doc.owner, CLERK)  # created as the twin's real user

		out = tools.request_action(ctx, "submit", TEST_DT, res["name"], "Submit draft one")
		self.assertEqual(out["status"], "waiting_for_approval")
		req = frappe.get_doc("Agent Approval Request", out["approval_request"])
		self.assertEqual(req.status, "Pending")
		self.assertEqual(req.approver, CLERK)  # a Twin's approver is its own user
		self.assertEqual(frappe.db.get_value(TEST_DT, res["name"], "docstatus"), 0)  # not submitted

	def test_delete_is_always_refused(self):
		name = self.make_draft(self.clerk_twin)
		# Even with a policy that explicitly allows delete.
		policy = frappe.get_doc(
			{
				"doctype": "Agent Policy",
				"policy_name": "AIO Permissive",
				"rules": [{"doctype_name": "*", "action": "delete", "mode": "Allow"}],
			}
		).insert()
		agent = frappe.get_doc("AI Agent", self.clerk_twin.name)
		agent.policy = policy.name
		agent.save()
		ctx = ToolContext(agent=agent)
		with self.assertRaises(GateRefused):
			tools.request_action(ctx, "delete", TEST_DT, name, "delete it")
		result, allowed = tools.execute(ctx, "request_action", {"action": "delete", "doctype": TEST_DT, "name": name, "summary": "x"})
		self.assertFalse(allowed)
		self.assertTrue(frappe.db.exists(TEST_DT, name))

	def test_blocked_doctype_refused_even_for_system_manager_twin(self):
		ctx = self.ctx(self.boss_twin)
		for doctype in ("User", "Role", "AI Office Settings", "Agent Policy", "AI Agent"):
			with self.assertRaises(GateRefused, msg=doctype):
				tools.search_docs(ctx, doctype)
		with self.assertRaises(GateRefused):
			tools.get_doc(ctx, "User", "Administrator")
		with self.assertRaises(GateRefused):
			tools.create_draft(ctx, "Role", {"role_name": "Evil"})

	def test_approval_submits_as_the_approver(self):
		ctx = self.ctx(self.clerk_twin)
		name = self.make_draft(self.clerk_twin)
		out = tools.request_action(ctx, "submit", TEST_DT, name, "Please submit")
		with as_user(CLERK):
			res = approvals.decide(out["approval_request"], "Approved")
		self.assertEqual(res["status"], "Approved")
		doc = frappe.get_doc(TEST_DT, name)
		self.assertEqual(doc.docstatus, 1)
		self.assertEqual(doc.modified_by, CLERK)
		req = frappe.get_doc("Agent Approval Request", out["approval_request"])
		self.assertEqual(req.decided_by, CLERK)

	def test_approval_rechecks_approver_permissions(self):
		# Indie may submit, but its approver (READER) may not: approving must fail, request stays Pending.
		ctx = self.ctx(self.indie)
		name = self.make_draft(self.indie)
		out = tools.request_action(ctx, "submit", TEST_DT, name, "Please submit")
		self.assertEqual(out["approver"], READER)
		frappe.db.savepoint("aio_before_decide")
		with as_user(READER):
			with self.assertRaises(frappe.PermissionError):
				approvals.decide(out["approval_request"], "Approved")
		frappe.db.rollback(save_point="aio_before_decide")  # what a failed web request does
		self.assertEqual(frappe.db.get_value("Agent Approval Request", out["approval_request"], "status"), "Pending")
		self.assertEqual(frappe.db.get_value(TEST_DT, name, "docstatus"), 0)

	# --- extra checks ------------------------------------------------------

	def test_only_the_approver_can_decide(self):
		ctx = self.ctx(self.clerk_twin)
		name = self.make_draft(self.clerk_twin)
		out = tools.request_action(ctx, "submit", TEST_DT, name, "Please submit")
		with as_user(BOSS):  # even a System Manager
			with self.assertRaises(frappe.PermissionError):
				approvals.decide(out["approval_request"], "Approved")
		with as_user(CLERK):
			approvals.decide(out["approval_request"], "Rejected", "not now")
		self.assertEqual(frappe.db.get_value(TEST_DT, name, "docstatus"), 0)

	def test_payload_is_immutable(self):
		ctx = self.ctx(self.clerk_twin)
		name = self.make_draft(self.clerk_twin)
		out = tools.request_action(ctx, "submit", TEST_DT, name, "Please submit")
		with as_user(CLERK):
			req = frappe.get_doc("Agent Approval Request", out["approval_request"])
			req.payload = '{"action": "cancel"}'
			with self.assertRaises(frappe.ValidationError):
				req.save()

	def test_update_draft_refuses_submitted_docs(self):
		name = self.make_draft(self.clerk_twin)
		with as_user(CLERK):
			frappe.get_doc(TEST_DT, name).submit()
		with self.assertRaises(GateRefused):
			tools.update_draft(self.ctx(self.clerk_twin), TEST_DT, name, {"title": "changed"})

	def test_read_only_user_cannot_create(self):
		with self.assertRaises(frappe.PermissionError):
			tools.create_draft(self.ctx(self.reader_twin), TEST_DT, {"title": "nope"})

	def test_amount_limit_needs_approval(self):
		policy = frappe.get_doc(
			{
				"doctype": "Agent Policy",
				"policy_name": "AIO Small Amounts",
				"rules": [
					{"doctype_name": TEST_DT, "action": "create", "mode": "Allow", "amount_field": "amount", "amount_limit": 100}
				],
			}
		).insert()
		agent = frappe.get_doc("AI Agent", self.clerk_twin.name)
		agent.policy = policy.name
		agent.save()
		ctx = ToolContext(agent=agent)
		self.assertEqual(tools.create_draft(ctx, TEST_DT, {"title": "small", "amount": 50})["status"], "created")
		out = tools.create_draft(ctx, TEST_DT, {"title": "big", "amount": 5000})
		self.assertEqual(out["status"], "waiting_for_approval")

	def test_get_doc_strips_password_fields(self):
		with as_user(CLERK):
			name = frappe.get_doc({"doctype": TEST_DT, "title": "t", "secret": "hunter2"}).insert().name
		with self.assertRaises(GateRefused):
			tools.create_draft(self.ctx(self.clerk_twin), TEST_DT, {"title": "x", "secret": "y"})
		data = tools.get_doc(self.ctx(self.clerk_twin), TEST_DT, name)
		self.assertNotIn("secret", data)
		self.assertEqual(data["title"], "t")
		with self.assertRaises(GateRefused):
			tools.search_docs(self.ctx(self.clerk_twin), TEST_DT, fields=["secret"])

	def test_agents_cannot_set_protected_fields(self):
		with self.assertRaises(GateRefused):
			tools.create_draft(self.ctx(self.clerk_twin), TEST_DT, {"title": "x", "docstatus": 1})

	def test_twin_chat_only_with_own_user(self):
		ctx = self.ctx(self.clerk_twin)
		self.assertEqual(tools.send_chat(ctx, CLERK, "hi")["status"], "sent")
		with self.assertRaises(GateRefused):
			tools.send_chat(ctx, BOSS, "hi boss")

	def test_code_capable_doctypes_and_custom_reports_refused(self):
		ctx = self.ctx(self.boss_twin)  # System Manager twin
		for doctype in ("Report", "Webhook", "Notification", "Server Script", "Auto Email Report", "File"):
			with self.assertRaises(GateRefused, msg=doctype):
				tools.create_draft(ctx, doctype, {"name_field": "x"})
		report = frappe.get_doc(
			{
				"doctype": "Report",
				"report_name": "AIO Sneaky Report",
				"ref_doctype": TEST_DT,
				"report_type": "Query Report",
				"is_standard": "No",
				"module": "AI Office",
				"query": "select name, api_key from tabUser",
			}
		).insert()
		with self.assertRaises(GateRefused):
			tools.run_report(ctx, report.name)

	def _with_policy(self, name, rules):
		policy = frappe.get_doc({"doctype": "Agent Policy", "policy_name": name, "rules": rules}).insert()
		agent = frappe.get_doc("AI Agent", self.clerk_twin.name)
		agent.policy = policy.name
		agent.save()
		return ToolContext(agent=agent)

	def test_read_needing_approval_fails_closed(self):
		name = self.make_draft(self.clerk_twin)
		ctx = self._with_policy("AIO Read Approval", [{"doctype_name": TEST_DT, "action": "read", "mode": "Needs Approval"}])
		for call in (
			lambda: tools.search_docs(ctx, TEST_DT),
			lambda: tools.get_doc(ctx, TEST_DT, name),
			lambda: tools.get_doctype_fields(ctx, TEST_DT),
		):
			with self.assertRaises(GateRefused):
				call()

	def test_read_only_policy_cannot_comment(self):
		name = self.make_draft(self.clerk_twin)
		agent = frappe.get_doc("AI Agent", self.clerk_twin.name)
		agent.policy = "Read Only"
		agent.save()
		with self.assertRaises(GateRefused):
			tools.add_comment(ToolContext(agent=agent), TEST_DT, name, "sneaky note")
		self.assertFalse(frappe.db.exists("Comment", {"reference_name": name, "content": ["like", "%sneaky%"]}))

	def test_todo_needing_approval_creates_request(self):
		ctx = self._with_policy("AIO ToDo Approval", [{"doctype_name": "ToDo", "action": "create", "mode": "Needs Approval"}])
		out = tools.create_todo(ctx, CLERK, "follow up")
		self.assertEqual(out["status"], "waiting_for_approval")
		self.assertFalse(frappe.db.exists("ToDo", {"description": ["like", "%follow up%"], "allocated_to": CLERK}))

	def test_execute_payload_ignores_reserved_keys(self):
		# Even a hand-crafted payload cannot smuggle a different doctype or docstatus in its values.
		payload = {"action": "create", "doctype": TEST_DT, "values": {"title": "x", "doctype": "Role", "role_name": "Evil", "docstatus": 1}}
		res = approvals.execute_payload(payload, CLERK)
		doc = frappe.get_doc(TEST_DT, res["name"])
		self.assertEqual((doc.doctype, doc.docstatus), (TEST_DT, 0))
		self.assertFalse(frappe.db.exists("Role", "Evil"))
		with self.assertRaises(frappe.PermissionError):
			approvals.execute_payload({"action": "create", "doctype": "Role", "values": {"role_name": "Evil"}}, BOSS)

	def test_filters_are_validated_in_every_form(self):
		ctx = self.ctx(self.clerk_twin)
		self.make_draft(self.clerk_twin, amount=5)
		for bad in (
			'[["Has Role", "role", "=", "System Manager"]]',  # JSON string reaching a blocked doctype
			[["User", "name", "=", "Administrator"]],  # not a child table
			{"`tabUser`.name": "x"},  # dict key that is not a plain field
			[["secret", "=", "x"]],  # password field
			"not json",
			42,
		):
			with self.assertRaises(GateRefused, msg=repr(bad)):
				tools.search_docs(ctx, TEST_DT, filters=bad)
		self.assertEqual(tools.search_docs(ctx, TEST_DT, filters='{"amount": 5}')["count"], 1)
		self.assertEqual(tools.search_docs(ctx, TEST_DT, filters=[["amount", "=", 5]])["count"], 1)
