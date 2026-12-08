"""The Claude loop (spec 5.1)."""

import json
import time

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from ai_office.runtime import tools
from ai_office.runtime.prompts import build_system_prompt

REALTIME_EVENT = "ai_office_agent_update"
MAX_TOKENS_PER_REPLY = 4096
TOOL_RESULT_CHARS = 20_000  # what the model sees
STEP_RESULT_CHARS = 2_000  # what is stored on the step row
RETRY_DELAY_SECONDS = 5


class BudgetExceeded(Exception):
	pass


class TaskCancelled(Exception):
	pass


# ---------------------------------------------------------------------------
# creating tasks
# ---------------------------------------------------------------------------


def create_task(agent, prompt, title=None, source="Manager", place="Desk", requested_by=None, enqueue=True):
	"""Bookkeeping, written by the runtime user. Returns the Agent Task name."""
	agent_name = agent if isinstance(agent, str) else agent.name
	task = frappe.get_doc(
		{
			"doctype": "Agent Task",
			"agent": agent_name,
			"title": (title or prompt or "")[:140],
			"prompt": prompt,
			"source": source,
			"place": place or "Desk",
			"status": "Queued",
			"requested_by": requested_by,
		}
	).insert()
	if enqueue:
		frappe.enqueue(
			"ai_office.runtime.runner.run_agent_task",
			queue="long",
			timeout=60 * 30,
			task_name=task.name,
			enqueue_after_commit=True,
			job_id=f"ai_office_task::{task.name}",
			deduplicate=True,
		)
	return task.name


# ---------------------------------------------------------------------------
# Claude client
# ---------------------------------------------------------------------------


def get_client():
	import anthropic

	settings = frappe.get_single("AI Office Settings")
	api_key = settings.get_password("anthropic_api_key", raise_exception=False)
	if not api_key:
		frappe.throw(_("Set the Anthropic API Key in AI Office Settings."))
	return anthropic.Anthropic(api_key=api_key, max_retries=0)


def _is_retryable(exc) -> bool:
	try:
		import anthropic
	except ImportError:
		return False
	if isinstance(exc, anthropic.APIConnectionError):
		return True
	status = getattr(exc, "status_code", None)
	return isinstance(exc, anthropic.APIStatusError) and (status == 429 or (status or 0) >= 500)


def _call_claude(client, **kwargs):
	"""One retry on 429/5xx/connection errors (spec 5.1 step 6)."""
	try:
		return client.messages.create(**kwargs)
	except Exception as e:
		if not _is_retryable(e):
			raise
		time.sleep(RETRY_DELAY_SECONDS)
		return client.messages.create(**kwargs)


def _block_to_dict(block) -> dict:
	kind = getattr(block, "type", None)
	if kind == "text":
		return {"type": "text", "text": block.text}
	if kind == "tool_use":
		return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input or {}}
	if hasattr(block, "model_dump"):
		return block.model_dump(exclude_none=True)
	return dict(block)


# ---------------------------------------------------------------------------
# bookkeeping helpers
# ---------------------------------------------------------------------------


def _commit():
	"""Make progress visible to the office view; never commit inside tests (they roll back)."""
	if not frappe.in_test:
		frappe.db.commit()


def _publish(agent, task, kind, **_ignored):
	"""Broadcast only ids and status: clients re-fetch office_state(), which applies permissions.
	Titles, summaries and tool details could reveal private (e.g. Twin chat) content to other users."""
	frappe.publish_realtime(
		REALTIME_EVENT,
		{"type": kind, "agent": agent.name, "task": task.name, "status": task.status, "place": task.place},
	)


def _month() -> str:
	return now_datetime().strftime("%Y-%m")


def _tokens_used(agent) -> int:
	if agent.tokens_month != _month():
		return 0
	return cint(agent.tokens_used_this_month)


def _add_tokens(agent, task, tokens_in, tokens_out):
	task.tokens_in = cint(task.tokens_in) + tokens_in
	task.tokens_out = cint(task.tokens_out) + tokens_out
	total = _tokens_used(agent) + tokens_in + tokens_out
	# Runtime bookkeeping on the agent record (not an agent tool); skips AI Agent validation on purpose.
	agent.db_set({"tokens_used_this_month": total, "tokens_month": _month()}, update_modified=False)
	return total


def _over_budget(agent) -> bool:
	budget = cint(agent.monthly_token_budget)
	return budget > 0 and _tokens_used(agent) >= budget


def _truncate(text: str, limit: int) -> str:
	return text if len(text) <= limit else text[:limit] + f"\n…[truncated {len(text) - limit} chars]"


def _final_text(content: list[dict]) -> str:
	return "\n".join(b["text"] for b in content if b.get("type") == "text").strip()


def _check_cancelled(task):
	if frappe.db.get_value("Agent Task", task.name, "status") == "Cancelled":
		raise TaskCancelled


# ---------------------------------------------------------------------------
# the loop
# ---------------------------------------------------------------------------


def run_agent_task(task_name: str):
	"""Background job: run one Agent Task to completion."""
	frappe.set_user("Administrator")  # runtime bookkeeping user; tools switch to the agent's user themselves
	task = frappe.get_doc("Agent Task", task_name)
	if task.status not in ("Queued",):
		return task.status
	if task.source != "Chat":
		from ai_office.runtime.scheduler import is_sleep_time

		if is_sleep_time():
			return task.status  # stays Queued; the scheduler tick releases it after sleep hours
	agent = frappe.get_doc("AI Agent", task.agent)
	settings = frappe.get_single("AI Office Settings")

	task.status = "Running"
	task.started_at = now_datetime()
	task.save()
	_commit()
	_publish(agent, task, "task_started", title=task.title)

	ctx = tools.ToolContext(agent=agent, task=task.name)
	try:
		_preflight(agent, settings)
		summary = _loop(agent, task, settings, ctx)
		task.result_summary = summary
		task.status = "Waiting Approval" if ctx.approvals_created else "Done"
	except TaskCancelled:
		# A human changed the record; steps so far were saved at the end of each round.
		task.reload()
		task.status = "Cancelled"
		task.error = _("Cancelled by a human.")
	except BudgetExceeded as e:
		task.status = "Failed"
		task.error = str(e)
	except frappe.TimestampMismatchError:
		# Someone edited the task while it ran (normally: cancelled it).
		task.reload()
		if task.status != "Cancelled":
			task.status = "Failed"
			task.error = _("The task was changed by someone else while running.")
		else:
			task.error = _("Cancelled by a human.")
	except Exception as e:
		task.status = "Failed"
		task.error = f"{type(e).__name__}: {e}"
		frappe.log_error(title=f"AI Office task {task.name} failed", reference_doctype="Agent Task", reference_name=task.name)

	task.ended_at = now_datetime()
	task.save()

	if task.source == "Chat" and task.requested_by:
		_reply_in_chat(agent, task)

	_commit()
	_publish(agent, task, "task_ended", summary=(task.result_summary or task.error or "")[:500])
	return task.status


def _preflight(agent, settings):
	if not settings.enabled:
		frappe.throw(_("AI Office is disabled in AI Office Settings."))
	if agent.status != "Active":
		frappe.throw(_("Agent {0} is {1}.").format(agent.name, agent.status))
	if not settings.default_model:
		frappe.throw(_("Set the Default Model in AI Office Settings."))
	if _over_budget(agent):
		raise BudgetExceeded(
			_("Monthly token budget of {0} is used up ({1} tokens used).").format(
				agent.monthly_token_budget, _tokens_used(agent)
			)
		)


def _loop(agent, task, settings, ctx) -> str:
	client = get_client()
	system = build_system_prompt(agent)
	tool_defs = tools.tool_definitions(agent)
	max_steps = cint(settings.max_steps_per_run) or 15
	messages = [{"role": "user", "content": task.prompt or task.title}]
	steps = 0

	while True:
		_check_cancelled(task)
		response = _call_claude(
			client,
			model=settings.default_model,
			max_tokens=MAX_TOKENS_PER_REPLY,
			system=system,
			tools=tool_defs,
			messages=messages,
		)
		usage = getattr(response, "usage", None)
		_add_tokens(agent, task, cint(getattr(usage, "input_tokens", 0)), cint(getattr(usage, "output_tokens", 0)))
		if _over_budget(agent):
			raise BudgetExceeded(
				_("Monthly token budget of {0} exceeded ({1} tokens used). Stopped.").format(
					agent.monthly_token_budget, _tokens_used(agent)
				)
			)

		content = [_block_to_dict(b) for b in response.content]
		messages.append({"role": "assistant", "content": content})
		tool_uses = [b for b in content if b.get("type") == "tool_use"]

		if response.stop_reason != "tool_use" or not tool_uses:
			return _final_text(content) or _("(no summary)")

		results = []
		for call in tool_uses:
			if steps >= max_steps:
				raise frappe.ValidationError(_("Stopped after {0} tool calls (max steps per run).").format(max_steps))
			steps += 1
			result, allowed = tools.execute(ctx, call["name"], call.get("input") or {})
			text = json.dumps(result, default=str)
			task.append(
				"steps",
				{
					"tool": call["name"],
					"arguments": json.dumps(call.get("input") or {}, default=str),
					"result": _truncate(text, STEP_RESULT_CHARS),
					"allowed_by_policy": 1 if allowed else 0,
					"at": now_datetime(),
				},
			)
			results.append(
				{
					"type": "tool_result",
					"tool_use_id": call["id"],
					"content": _truncate(text, TOOL_RESULT_CHARS),
					"is_error": bool(isinstance(result, dict) and result.get("error")),
				}
			)
			_publish(agent, task, "step", tool=call["name"], allowed=allowed, step=steps)
		_check_cancelled(task)
		task.save()
		_commit()
		messages.append({"role": "user", "content": results})


def _reply_in_chat(agent, task):
	text = task.result_summary if task.status in ("Done", "Waiting Approval") else _("Sorry, I couldn't finish: {0}").format(task.error)
	msg = frappe.get_doc(
		{
			"doctype": "Agent Chat Message",
			"agent": agent.name,
			"user": task.requested_by,
			"direction": "out",
			"channel": "desk_chat",
			"agent_task": task.name,
			"content": text,
		}
	).insert()
	frappe.publish_realtime("ai_office_chat", {"agent": agent.name, "message": msg.name, "content": text}, user=task.requested_by)
