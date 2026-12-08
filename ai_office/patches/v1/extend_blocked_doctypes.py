from ai_office.install import seed_blocked_doctypes


def execute():
	"""Add newly-listed default blocked doctypes (code/query/exfiltration-capable) to existing installs."""
	seed_blocked_doctypes()
