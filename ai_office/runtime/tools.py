"""Tools exposed to Claude (spec 5.2). Every tool passes the gate, then works as the acting user."""

import json
import re
from dataclasses import dataclass, field

import frappe
from frappe import _
from frappe.utils import cint

from ai_office.runtime import approvals, gate
from ai_office.runtime.gate import ALLOW, NEEDS_APPROVAL, GateRefused
from ai_office.runtime.identity import acting_user_for, as_user, is_agent_user

MAX_ROWS = 100
_FIELDNAME = re.compile(r"^[a-z_][a-z0-9_]*$")
# Fields an agent may never set directly.
_PROTECTED_KEYS = {"doctype", "name", "docstatus", "owner", "creation", "modified", "modified_by", "amended_from", "idx"}


@dataclass
class ToolContext:
	agent: "frappe.model.document.Document"
	task: str | None = None
	approvals_created: list = field(default_factory=list)

	@property
	def user(self) -> str:
		return acting_user_for(self.agent)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _password_fields(meta) -> set[str]:
	return {df.fieldname for df in meta.fields if df.fieldtype == "Password"}


def _clean_doc_dict(doc) -> dict:
	"""as_dict minus Password fields (also in child rows), JSON-safe."""
	data = doc.as_dict(no_nulls=True)
	for f in _password_fields(doc.meta):
		data.pop(f, None)
	for df in doc.meta.get_table_fields():
		child_pw = _password_fields(frappe.get_meta(df.options))
		for row in data.get(df.fieldname) or []:
			for f in child_pw | {"parent", "parenttype", "doctype", "owner", "modified_by", "creation", "modified"}:
				row.pop(f, None)
	return json.loads(frappe.as_json(data))


def _check_values(doctype: str, values: dict) -> dict:
	if not isinstance(values, dict):
		raise GateRefused(_("values must be an object of field: value"))
	bad = sorted(k for k in values if k in _PROTECTED_KEYS or k.startswith("_"))
	if bad:
		raise GateRefused(_("These fields cannot be set by an agent: {0}").format(", ".join(bad)))
	meta = frappe.get_meta(doctype)
	for df in meta.get_table_fields():
		if df.fieldname in values and gate.is_blocked(df.options):
			raise GateRefused(_("{0} is off-limits to AI agents.").format(df.options))
	pw = _password_fields(meta) & set(values)
	if pw:
		raise GateRefused(_("Agents cannot set password fields."))
	return values


def _valid_fields(doctype: str, fields) -> list[str]:
	meta = frappe.get_meta(doctype)
	allowed = set(meta.get_valid_columns()) - _password_fields(meta)
	if not fields:
		out = ["name"]
		if meta.title_field:
			out.append(meta.title_field)
		out += [df.fieldname for df in meta.fields if df.in_list_view and df.fieldname in allowed][:8]
		return list(dict.fromkeys(out))
	out = []
	for f in fields:
		if not isinstance(f, str) or not _FIELDNAME.match(f) or f not in allowed:
			raise GateRefused(_("Unknown or forbidden field {0} on {1}").format(f, doctype))
		out.append(f)
	return out


def _check_field(doctype: str, fieldname) -> None:
	if not isinstance(fieldname, str) or not _FIELDNAME.match(fieldname):
		raise GateRefused(_("Invalid filter field {0!r}").format(fieldname))
	if fieldname in _password_fields(frappe.get_meta(doctype)):
		raise GateRefused(_("Cannot filter on password fields."))


def _check_filters(doctype: str, filters):
	"""Normalise and validate filters: plain field names only; nothing that reaches into blocked doctypes."""
	if filters in (None, "", [], {}):
		return {}
	if isinstance(filters, str):
		try:
			filters = json.loads(filters)
		except ValueError:
			raise GateRefused(_("filters must be an object or a list"))
	if isinstance(filters, dict):
		for key in filters:
			_check_field(doctype, key)
		return filters
	if not isinstance(filters, list):
		raise GateRefused(_("filters must be an object or a list"))
	for f in filters:
		if not isinstance(f, list | tuple) or len(f) not in (3, 4):
			raise GateRefused(_("Each filter must be [field, operator, value] or [doctype, field, operator, value]"))
		target, field = (doctype, f[0]) if len(f) == 3 else (f[0], f[1])
		if not isinstance(target, str) or not frappe.db.exists("DocType", target):
			raise GateRefused(_("Unknown DocType in filter: {0!r}").format(target))
		if target != doctype:
			if gate.is_blocked(target):
				raise GateRefused(_("{0} is off-limits to AI agents.").format(target))
			if target not in {df.options for df in frappe.get_meta(doctype).get_table_fields()}:
				raise GateRefused(_("{0} is not a child table of {1}").format(target, doctype))
		_check_field(target, field)
	return filters


def _load(doctype: str, name: str):
	if not frappe.db.exists(doctype, name):
		raise GateRefused(_("{0} {1} not found").format(doctype, name))
	return frappe.get_doc(doctype, name)


def _needs_approval(ctx, action, doctype, name, summary, payload):
	req = approvals.create_request(
		ctx.agent,
		action,
		summary,
		payload,
		reference_doctype=doctype,
		reference_name=name,
		task=ctx.task,
	)
	ctx.approvals_created.append(req.name)
	return {
		"status": "waiting_for_approval",
		"approval_request": req.name,
		"approver": req.approver,
		"message": _("A human must approve this. Do not try again; continue with other work."),
	}


# ---------------------------------------------------------------------------
# tools
# ---------------------------------------------------------------------------


def search_docs(ctx, doctype, filters=None, fields=None, limit=20, order_by=None):
	gate.require_allow(ctx.agent, doctype, "read")
	fields = _valid_fields(doctype, fields)
	filters = _check_filters(doctype, filters)
	limit = max(1, min(cint(limit) or 20, MAX_ROWS))
	if order_by and not re.match(r"^[a-z_][a-z0-9_]*( (asc|desc))?$", order_by, re.I):
		raise GateRefused(_("order_by must look like 'fieldname desc'"))
	with as_user(ctx.user):
		rows = frappe.get_list(doctype, filters=filters, fields=fields, limit=limit, order_by=order_by or "creation desc")
	return {"doctype": doctype, "count": len(rows), "rows": json.loads(frappe.as_json(rows))}


def get_doc(ctx, doctype, name, fields=None):
	doc = _load(doctype, name)
	gate.require_allow(ctx.agent, doctype, "read", doc)
	with as_user(ctx.user):
		doc = frappe.get_doc(doctype, name)
		doc.check_permission("read")
		doc.apply_fieldlevel_read_permissions()
		data = _clean_doc_dict(doc)
	if fields:
		keep = set(_valid_fields(doctype, fields)) | {"name", "docstatus"}
		data = {k: v for k, v in data.items() if k in keep}
	return data


def get_doctype_fields(ctx, doctype):
	gate.require_allow(ctx.agent, doctype, "read")
	meta = frappe.get_meta(doctype)
	skip = {"Section Break", "Column Break", "Tab Break", "HTML", "Button", "Password", "Fold", "Heading"}
	return {
		"doctype": doctype,
		"is_submittable": bool(meta.is_submittable),
		"fields": [
			{
				"fieldname": df.fieldname,
				"label": df.label,
				"fieldtype": df.fieldtype,
				"options": df.options if df.fieldtype in ("Link", "Select", "Table", "Table MultiSelect") else None,
				"reqd": bool(df.reqd),
				"read_only": bool(df.read_only),
			}
			for df in meta.fields
			if df.fieldtype not in skip
		],
	}


def run_report(ctx, report_name, filters=None):
	from frappe.desk.query_report import run

	report = _load("Report", report_name)
	if report.report_type not in ("Query Report", "Script Report"):
		raise GateRefused(_("Only Query and Script reports can be run."))
	# Custom reports carry their own SQL/code, so ref_doctype says nothing about what they read.
	if report.is_standard != "Yes":
		raise GateRefused(_("Agents may only run standard (app-shipped) reports."))
	gate.require_allow(ctx.agent, report.ref_doctype, "read")
	with as_user(ctx.user):
		if not report.is_permitted():
			raise GateRefused(_("{0} may not run report {1}").format(ctx.user, report_name))
		result = run(report_name, filters=filters or {}, ignore_prepared_report=True)
	rows = result.get("result") or []
	columns = [
		(c.get("fieldname") or c.get("label")) if isinstance(c, dict) else str(c) for c in result.get("columns") or []
	]
	return {
		"report": report_name,
		"columns": columns,
		"row_count": len(rows),
		"rows": json.loads(frappe.as_json(rows[:MAX_ROWS])),
		"truncated": len(rows) > MAX_ROWS,
	}


def create_draft(ctx, doctype, values):
	values = _check_values(doctype, values)
	mode = gate.check(ctx.agent, doctype, "create", values)
	if mode == NEEDS_APPROVAL:
		return _needs_approval(
			ctx, "create", doctype, None, _("{0} wants to create a {1}").format(ctx.agent.name, doctype),
			{"action": "create", "doctype": doctype, "values": values},
		)
	with as_user(ctx.user):
		doc = frappe.get_doc({"doctype": doctype, **values})
		doc.docstatus = 0
		doc.insert()
	return {"status": "created", "doctype": doctype, "name": doc.name, "docstatus": 0}


def update_draft(ctx, doctype, name, values):
	values = _check_values(doctype, values)
	doc = _load(doctype, name)
	if doc.docstatus != 0:
		raise GateRefused(_("{0} {1} is not a draft; only drafts can be edited.").format(doctype, name))
	modified = str(doc.modified)
	doc.update(values)
	mode = gate.check(ctx.agent, doctype, "write", doc)
	if mode == NEEDS_APPROVAL:
		return _needs_approval(
			ctx, "write", doctype, name, _("{0} wants to edit {1} {2}").format(ctx.agent.name, doctype, name),
			{"action": "write", "doctype": doctype, "name": name, "values": values, "modified": modified},
		)
	with as_user(ctx.user):
		doc = frappe.get_doc(doctype, name)
		doc.update(values)
		doc.save()
	return {"status": "updated", "doctype": doctype, "name": doc.name}


REQUESTABLE = ("submit", "cancel", "amend", "email", "print", "delete")
_REQUIRED_DOCSTATUS = {"submit": 0, "cancel": 1, "amend": 2}


def request_action(ctx, action, doctype, name, summary, email=None):
	if action not in REQUESTABLE:
		raise GateRefused(_("action must be one of {0}").format(", ".join(REQUESTABLE)))
	doc = _load(doctype, name)
	mode = gate.check(ctx.agent, doctype, action, doc)  # delete is always refused here

	if action in _REQUIRED_DOCSTATUS and doc.docstatus != _REQUIRED_DOCSTATUS[action]:
		raise GateRefused(_("{0} {1} has docstatus {2}; cannot {3}.").format(doctype, name, doc.docstatus, action))
	if action == "email":
		email = email or {}
		if not email.get("recipients") or not email.get("subject"):
			raise GateRefused(_("email needs recipients and subject"))

	payload = {"action": action, "doctype": doctype, "name": name, "modified": str(doc.modified)}
	if action == "email":
		payload["email"] = {k: email.get(k) for k in ("recipients", "cc", "subject", "message", "print_format")}

	if mode == NEEDS_APPROVAL:
		return _needs_approval(ctx, action, doctype, name, summary, payload)
	result = approvals.execute_payload(payload, ctx.user)
	return {"status": "done", **(result or {})}


def add_comment(ctx, doctype, name, text):
	from frappe.desk.form.utils import add_comment as _add_comment

	doc = _load(doctype, name)
	# Commenting changes the document's timeline: needs read access AND an allowed write under the policy.
	gate.require_allow(ctx.agent, doctype, "read", doc)
	gate.require_allow(ctx.agent, doctype, "write", doc)
	with as_user(ctx.user):
		comment = _add_comment(doctype, name, text, ctx.user, frappe.utils.get_fullname(ctx.user))
	return {"status": "commented", "comment": comment.get("name") if isinstance(comment, dict) else comment.name}


def create_todo(ctx, user, description, reference_doctype=None, reference_name=None, date=None):
	if not frappe.db.get_value("User", {"name": user, "enabled": 1, "user_type": "System User"}):
		raise GateRefused(_("{0} is not an active system user.").format(user))
	if is_agent_user(user):
		raise GateRefused(_("ToDos can only be assigned to humans."))
	if reference_doctype:
		gate.require_allow(ctx.agent, reference_doctype, "read", _load(reference_doctype, reference_name))
	values = {
		"allocated_to": user,
		"description": description,
		"reference_type": reference_doctype,
		"reference_name": reference_name,
		"date": date,
		"assigned_by": ctx.user,
	}
	mode = gate.check(ctx.agent, "ToDo", "create", values)
	if mode != ALLOW:
		return _needs_approval(
			ctx, "create", "ToDo", None, _("{0} wants to assign a ToDo to {1}").format(ctx.agent.name, user),
			{"action": "create", "doctype": "ToDo", "values": values},
		)
	with as_user(ctx.user):
		todo = frappe.get_doc({"doctype": "ToDo", **values}).insert()
	return {"status": "created", "todo": todo.name}


def send_chat(ctx, user, text):
	agent = ctx.agent
	if not agent.desk_chat:
		raise GateRefused(_("Desk chat is not enabled for this agent."))
	if agent.agent_type == "Twin" and user != agent.twin_of:
		raise GateRefused(_("A Twin may only chat with its own user."))
	if not frappe.db.get_value("User", {"name": user, "enabled": 1, "user_type": "System User"}) or is_agent_user(user):
		raise GateRefused(_("{0} is not an active human user.").format(user))
	# Bookkeeping, written by the runtime user.
	msg = frappe.get_doc(
		{
			"doctype": "Agent Chat Message",
			"agent": agent.name,
			"user": user,
			"direction": "out",
			"channel": "desk_chat",
			"agent_task": ctx.task,
			"content": text,
		}
	).insert()
	frappe.publish_realtime(
		"ai_office_chat", {"agent": agent.name, "message": msg.name, "content": text}, user=user
	)
	return {"status": "sent", "message": msg.name}


# ---------------------------------------------------------------------------
# registry + Claude tool definitions
# ---------------------------------------------------------------------------

_OBJ = {"type": "object"}
_STR = {"type": "string"}

TOOLS = {
	"search_docs": {
		"fn": search_docs,
		"description": "List documents of a DocType you may read. Returns at most 100 rows.",
		"input_schema": {
			"type": "object",
			"properties": {
				"doctype": _STR,
				"filters": {"description": "Frappe filters: {field: value} or [[field, op, value], ...]"},
				"fields": {"type": "array", "items": _STR},
				"limit": {"type": "integer", "maximum": 100},
				"order_by": {"type": "string", "description": "e.g. 'posting_date desc'"},
			},
			"required": ["doctype"],
		},
	},
	"get_doc": {
		"fn": get_doc,
		"description": "Read one document, including child tables.",
		"input_schema": {
			"type": "object",
			"properties": {"doctype": _STR, "name": _STR, "fields": {"type": "array", "items": _STR}},
			"required": ["doctype", "name"],
		},
	},
	"get_doctype_fields": {
		"fn": get_doctype_fields,
		"description": "Field names, labels, types and required fields of a DocType.",
		"input_schema": {"type": "object", "properties": {"doctype": _STR}, "required": ["doctype"]},
	},
	"run_report": {
		"fn": run_report,
		"description": "Run a Query or Script report you are allowed to run.",
		"input_schema": {
			"type": "object",
			"properties": {"report_name": _STR, "filters": _OBJ},
			"required": ["report_name"],
		},
	},
	"create_draft": {
		"fn": create_draft,
		"description": "Create a new draft document (never submitted).",
		"input_schema": {
			"type": "object",
			"properties": {"doctype": _STR, "values": _OBJ},
			"required": ["doctype", "values"],
		},
	},
	"update_draft": {
		"fn": update_draft,
		"description": "Change fields on a draft document (docstatus 0 only).",
		"input_schema": {
			"type": "object",
			"properties": {"doctype": _STR, "name": _STR, "values": _OBJ},
			"required": ["doctype", "name", "values"],
		},
	},
	"request_action": {
		"fn": request_action,
		"description": (
			"Submit, cancel, amend, email or print a document. Depending on policy this runs now or "
			"creates an approval request for a human; you will be told which."
		),
		"input_schema": {
			"type": "object",
			"properties": {
				"action": {"type": "string", "enum": ["submit", "cancel", "amend", "email", "print"]},
				"doctype": _STR,
				"name": _STR,
				"summary": {"type": "string", "description": "One plain sentence for the human approver."},
				"email": {
					"type": "object",
					"properties": {
						"recipients": _STR,
						"cc": _STR,
						"subject": _STR,
						"message": _STR,
						"print_format": _STR,
					},
				},
			},
			"required": ["action", "doctype", "name", "summary"],
		},
	},
	"add_comment": {
		"fn": add_comment,
		"description": "Add a comment to a document's timeline.",
		"input_schema": {
			"type": "object",
			"properties": {"doctype": _STR, "name": _STR, "text": _STR},
			"required": ["doctype", "name", "text"],
		},
	},
	"create_todo": {
		"fn": create_todo,
		"description": "Assign a ToDo to a human user.",
		"input_schema": {
			"type": "object",
			"properties": {
				"user": _STR,
				"description": _STR,
				"reference_doctype": _STR,
				"reference_name": _STR,
				"date": {"type": "string", "description": "YYYY-MM-DD"},
			},
			"required": ["user", "description"],
		},
	},
	"send_chat": {
		"fn": send_chat,
		"description": "Send a chat message to a human user.",
		"input_schema": {
			"type": "object",
			"properties": {"user": _STR, "text": _STR},
			"required": ["user", "text"],
		},
	},
}

# Tools only some role kinds get (registered in phase 6).
ROLE_TOOLS: dict[str, dict] = {}


def tool_definitions(agent) -> list[dict]:
	defs = [{"name": n, "description": t["description"], "input_schema": t["input_schema"]} for n, t in TOOLS.items()]
	for name, t in ROLE_TOOLS.items():
		if agent.role_kind in t["role_kinds"]:
			defs.append({"name": name, "description": t["description"], "input_schema": t["input_schema"]})
	return defs


def _resolve(agent, name):
	if name in TOOLS:
		return TOOLS[name]["fn"]
	t = ROLE_TOOLS.get(name)
	if t and agent.role_kind in t["role_kinds"]:
		return t["fn"]
	return None


def execute(ctx: ToolContext, name: str, arguments: dict) -> tuple[dict, bool]:
	"""Run one tool call. Returns (result, allowed). Refusals and errors become results the model can read."""
	fn = _resolve(ctx.agent, name)
	if not fn:
		return {"error": f"Unknown tool {name}"}, False
	savepoint = f"ai_tool_{frappe.generate_hash(length=8)}"
	frappe.db.savepoint(savepoint)
	try:
		result = fn(ctx, **(arguments or {}))
		return result, True
	except (frappe.PermissionError, GateRefused) as e:
		frappe.db.rollback(save_point=savepoint)
		frappe.clear_messages()
		return {"error": str(e) or "Not permitted", "refused": True}, False
	except TypeError as e:
		frappe.db.rollback(save_point=savepoint)
		return {"error": f"Bad arguments: {e}"}, True
	except Exception as e:
		frappe.db.rollback(save_point=savepoint)
		frappe.clear_messages()
		return {"error": f"{type(e).__name__}: {e}"}, True


# Role-specific tools (General Manager, Office Manager, Trainer) register themselves on import.
from ai_office.runtime import special  # noqa: E402, F401
