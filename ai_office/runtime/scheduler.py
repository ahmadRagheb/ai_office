"""Cron tick (spec 5.3): every 5 minutes, enqueue due schedule rows; hold work during sleep hours."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import frappe
from croniter import croniter
from frappe.utils import get_datetime, get_system_timezone, get_time, now_datetime

from ai_office.runtime import runner

TICK_WINDOW = timedelta(minutes=5)


def _now() -> datetime:
	"""Naive system-timezone now (what Frappe stores). Patched in tests."""
	return now_datetime()


def office_now(system_now: datetime | None = None) -> datetime:
	"""Now in the office timezone (falls back to the system timezone)."""
	system_now = system_now or _now()
	settings = frappe.get_cached_doc("AI Office Settings")
	system_tz = ZoneInfo(get_system_timezone())
	office_tz = system_tz
	if settings.office_timezone:
		try:
			office_tz = ZoneInfo(settings.office_timezone)
		except Exception:
			pass
	return system_now.replace(tzinfo=system_tz).astimezone(office_tz).replace(tzinfo=None)


def is_sleep_time(system_now: datetime | None = None) -> bool:
	settings = frappe.get_cached_doc("AI Office Settings")
	start = get_time(settings.sleep_from or "22:00:00")
	end = get_time(settings.sleep_to or "06:00:00")
	if start == end:
		return False
	t: time = office_now(system_now).time()
	if start < end:
		return start <= t < end
	return t >= start or t < end  # wraps past midnight


def is_due(cron: str, last_run_at, now: datetime) -> bool:
	"""True if the cron expression fired in (last_run_at, now]. First check looks back one tick window."""
	base = get_datetime(last_run_at) if last_run_at else now - TICK_WINDOW
	if base >= now:
		return False
	return croniter(cron, base).get_next(datetime) <= now


def tick(enqueue: bool = True):
	"""Scheduler entry point."""
	settings = frappe.get_cached_doc("AI Office Settings")
	if not settings.enabled:
		return []
	now = _now()
	sleeping = is_sleep_time(now)
	created = []

	rows = frappe.get_all(
		"AI Agent Schedule",
		filters={"parenttype": "AI Agent"},
		fields=["name", "parent", "task_title", "prompt", "cron", "place", "last_run_at"],
	)
	active = set(frappe.get_all("AI Agent", {"status": "Active"}, pluck="name"))
	for row in rows:
		if row.parent not in active:
			continue
		try:
			due = is_due(row.cron, row.last_run_at, now)
		except Exception:
			frappe.log_error(title=f"AI Office: bad cron '{row.cron}' on {row.parent}")
			continue
		if not due:
			continue
		# Stamp first, so a slow or failing enqueue can never create a second task for the same slot.
		frappe.get_doc("AI Agent Schedule", row.name).db_set("last_run_at", now, update_modified=False)
		if sleeping:
			continue  # dropped, not saved up for the morning
		created.append(
			runner.create_task(
				row.parent, row.prompt, title=row.task_title, source="Schedule", place=row.place, enqueue=enqueue
			)
		)

	if not sleeping:
		created += _release_held_tasks(enqueue)
	return created


def _release_held_tasks(enqueue: bool):
	"""Non-chat tasks queued during sleep hours stay Queued; start them once the office is awake."""
	held = frappe.get_all(
		"Agent Task",
		filters={"status": "Queued", "source": ["!=", "Chat"], "creation": ["<", _now() - timedelta(minutes=2)]},
		pluck="name",
	)
	if enqueue:
		for name in held:
			frappe.enqueue(
				"ai_office.runtime.runner.run_agent_task",
				queue="long",
				timeout=60 * 30,
				task_name=name,
				job_id=f"ai_office_task::{name}",
				deduplicate=True,
			)
	return held
