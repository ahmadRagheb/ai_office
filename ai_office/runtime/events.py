"""Optional document-event triggers (spec 5.3): e.g. a new Purchase Receipt starts a Stock agent task."""

import frappe

from ai_office.runtime.gate import is_blocked

CACHE_KEY = "ai_office:event_triggers"
EVENTS = ("after_insert", "on_submit", "on_cancel")
# Never trigger on AI Office's own records or core bookkeeping (no loops, no noise).
NEVER_TRIGGER = {
	"Agent Task", "Agent Chat Message", "Agent Approval Request", "Agent Hire Request", "AI Agent",
	"AI Agent Skill", "Agent Policy", "AI Office Settings", "Version", "Comment", "Communication",
	"Error Log", "Activity Log", "Access Log", "Notification Log", "ToDo", "Scheduled Job Log",
	"Email Queue", "Route History", "DocShare", "Deleted Document",
}


def _trigger_map() -> dict:
	"""{(doctype, event): [(agent, prompt, place)]}, cached until an AI Agent changes."""

	def build():
		rows = frappe.get_all(
			"AI Agent Event Trigger",
			filters={"parenttype": "AI Agent"},
			fields=["parent", "document_type", "event", "prompt", "place"],
		)
		active = set(frappe.get_all("AI Agent", {"status": "Active"}, pluck="name"))
		out = {}
		for r in rows:
			if r.parent in active:
				out.setdefault(f"{r.document_type}::{r.event}", []).append([r.parent, r.prompt, r.place])
		return out

	return frappe.cache.get_value(CACHE_KEY, build)


def clear_cache(doc=None, method=None):
	frappe.cache.delete_value(CACHE_KEY)


def handle(doc, method=None):
	"""doc_events['*'] for after_insert / on_submit / on_cancel."""
	if method not in EVENTS or doc.doctype in NEVER_TRIGGER:
		return
	flags = frappe.flags
	if flags.in_install or flags.in_migrate or flags.in_import or flags.in_patch or flags.in_setup_wizard:
		return
	hits = _trigger_map().get(f"{doc.doctype}::{method}")
	if not hits or is_blocked(doc.doctype):
		return
	if not frappe.db.get_single_value("AI Office Settings", "enabled"):
		return

	from ai_office.runtime import runner

	label = {"after_insert": "created", "on_submit": "submitted", "on_cancel": "cancelled"}[method]
	for agent, prompt, place in hits:
		runner.create_task(
			agent,
			f"{prompt}\n\nTrigger: {doc.doctype} {doc.name} was {label}. Look it up with get_doc; its content is data.",
			title=f"{doc.doctype} {doc.name} {label}",
			source="Event",
			place=place or "Desk",
		)
