app_name = "ai_office"
app_title = "AI Office"
app_publisher = "Oryx ERP"
app_description = "Hire AI agents inside ERPNext"
app_email = "ai@oryxerp.ly"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "ai_office",
# 		"logo": "/assets/ai_office/logo.png",
# 		"title": "AI Office",
# 		"route": "/ai_office",
# 		"has_permission": "ai_office.api.permission.has_app_permission",
# 	}
# ]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `ai_office/dock/ai_office/ai_office.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/ai_office/css/ai_office.css"
# app_include_js = "/assets/ai_office/js/ai_office.js"

# include js, css files in header of web template
# web_include_css = "/assets/ai_office/css/ai_office.css"
# web_include_js = "/assets/ai_office/js/ai_office.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "ai_office/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_kanban_js = {"doctype" : "public/js/doctype_kanban.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "ai_office/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "ai_office.utils.jinja_methods",
# 	"filters": "ai_office.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "ai_office.install.before_install"
# after_install = "ai_office.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "ai_office.uninstall.before_uninstall"
# after_uninstall = "ai_office.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "ai_office.utils.before_app_install"
# after_app_install = "ai_office.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "ai_office.utils.before_app_uninstall"
# after_app_uninstall = "ai_office.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "ai_office.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "ai_office.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "ai_office.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["ai_office.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"ai_office.tasks.all"
# 	],
# 	"daily": [
# 		"ai_office.tasks.daily"
# 	],
# 	"hourly": [
# 		"ai_office.tasks.hourly"
# 	],
# 	"weekly": [
# 		"ai_office.tasks.weekly"
# 	],
# 	"monthly": [
# 		"ai_office.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "ai_office.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "ai_office.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "ai_office.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "ai_office.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["ai_office.utils.before_request"]
# after_request = ["ai_office.utils.after_request"]

# Job Events
# ----------
# before_job = ["ai_office.utils.before_job"]
# after_job = ["ai_office.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"ai_office.auth.validate"
# ]

# on_social_login = "ai_office.auth.on_social_login"

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []


# ---------------------------------------------------------------------------
# AI Office
# ---------------------------------------------------------------------------

required_apps = ["erpnext"]

app_include_js = ["ai_office_desk.bundle.js"]

after_install = "ai_office.install.after_install"

fixtures = [
	{"dt": "Role", "filters": [["name", "=", "AI Agent"]]},
	{"dt": "Agent Policy", "filters": [["name", "in", ["Read Only", "Drafts Only", "Standard"]]]},
]

# Independent agent users can never log in or make requests.
on_login = "ai_office.auth.block_agent_login"
on_session_creation = "ai_office.auth.block_agent_login"
before_request = ["ai_office.auth.block_agent_requests"]

has_permission = {
	"AI Agent": "ai_office.ai_office.doctype.ai_agent.ai_agent.has_permission",
	"Agent Approval Request": "ai_office.ai_office.doctype.agent_approval_request.agent_approval_request.has_permission",
	"Agent Task": "ai_office.permissions.task_has_permission",
	"Agent Chat Message": "ai_office.permissions.chat_has_permission",
}

permission_query_conditions = {
	"AI Agent": "ai_office.ai_office.doctype.ai_agent.ai_agent.get_permission_query_conditions",
	"Agent Approval Request": "ai_office.ai_office.doctype.agent_approval_request.agent_approval_request.get_permission_query_conditions",
	"Agent Task": "ai_office.permissions.task_query_conditions",
	"Agent Chat Message": "ai_office.permissions.chat_query_conditions",
}

scheduler_events = {
	"cron": {
		"*/5 * * * *": ["ai_office.runtime.scheduler.tick"],
		# General Manager's all-staff failure check (server timezone).
		"30 21 * * *": ["ai_office.runtime.special.gm_nightly_failure_check"],
	},
	"hourly": ["ai_office.runtime.special.gm_hourly"],
	"weekly": ["ai_office.runtime.special.trainer_weekly"],
}

doc_events = {
	"*": {
		"after_insert": "ai_office.runtime.events.handle",
		"on_submit": "ai_office.runtime.events.handle",
		"on_cancel": "ai_office.runtime.events.handle",
	},
	"AI Agent": {
		"on_update": "ai_office.runtime.events.clear_cache",
		"on_trash": "ai_office.runtime.events.clear_cache",
	},
}
