app_name = "tif_customization"
app_title = "Tif Customization"
app_publisher = "mohtashim"
app_description = "app for tif customization"
app_email = "shoaibmohtashim973@gmail.com"
app_license = "mit"

# Fixtures
# ------------------
fixtures = [
	{"dt": "Custom HTML Block", "filters": [["name", "in", ["Trustee Easy Menu", "Reports Menu"]]]},
	{
		"dt": "Workspace",
		"filters": [["name", "in", ["Provident Fund", "Reports", "ILM Foundation Portal"]]],
	},
]

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "tif_customization",
# 		"logo": "/assets/tif_customization/logo.png",
# 		"title": "Tif Customization",
# 		"route": "/tif_customization",
# 		"has_permission": "tif_customization.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/tif_customization/css/tif_customization.css"
app_include_js = [
	"/assets/tif_customization/js/workspace_sidebar.js",
	"/assets/tif_customization/js/stock_report_recon_filter.js",
]

# include js, css files in header of web template
# web_include_css = "/assets/tif_customization/css/tif_customization.css"
# web_include_js = "/assets/tif_customization/js/tif_customization.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "tif_customization/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
	# School Opening Application JS is auto-loaded from the doctype folder.
	# Do not list it here — double-loading redeclares `const` and breaks the form.
	"Delivery Note": "public/js/delivery_note.js",
	"Leave Application": "public/js/leave_application.js",
	"Loan Application": "tif_customization/doctype/loan_application/loan_application.js",
	"Employee": "public/js/employee_health_provider.js",
	"Workspace": "public/js/workspace.js",
	"Customer": "public/js/customer_school_activity.js",
	"Donation": "public/js/donation_bank_deposit.js",
	"Journal Entry": "public/js/accounting_controls.js",
}

# include js in page
page_js = {
	"stock-detail" : "tif_customization/page/stock_detail/stock_detail.js",
	"courier-report" : "tif_customization/page/courier_report/courier_report.js",
	"dispatch-report" : "tif_customization/page/dispatch_report/dispatch_report.js",
	"dispatch-detail-report" : "tif_customization/page/dispatch_detail_report/dispatch_detail_report.js",
	"school-wise-book-dispatched" : "tif_customization/page/school_wise_book_dispatched/school_wise_book_dispatched.js",
	"school-wise-demand-report" : "tif_customization/page/school_wise_demand_report/school_wise_demand_report.js",
	"late-coming-report" : "tif_customization/page/late_coming_report/late_coming_report.js",
	"book-purchase-printing-dashboard" : "tif_customization/page/book_purchase_printing_dashboard/book_purchase_printing_dashboard.js",
	"procurement-expense" : "tif_customization/page/procurement_expense/procurement_expense.js",
	"funds-dashboard" : "tif_customization/page/funds_dashboard/funds_dashboard.js",
	"school-opening-registry": "tif_customization/page/school_opening_registry/school_opening_registry.js",
	"user-system-usage-report": "tif_customization/page/user_system_usage_report/user_system_usage_report.js",
	"field-visit-by-customer": "tif_customization/page/field_visit_by_customer/field_visit_by_customer.js",
}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
doctype_list_js = {
	"Leave Application": "public/js/leave_application_list.js",
	"Reporting": "public/js/reporting_list.js",
	"Upcoming Training": "public/js/upcoming_training_list.js",
	"Field Visit": "tif_customization/doctype/field_visit/field_visit_list.js",
}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "tif_customization/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

boot_session = "tif_customization.tif_customization.overrides.workspace_sidebar.boot_session"
extend_bootinfo = ["tif_customization.tif_customization.sme_report_client.extend_bootinfo"]

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
jinja = {
	"methods": [
		"tif_customization.tif_customization.doctype.leave_application.leave_application.get_leave_allocation_for_print",
		"tif_customization.tif_customization.utils.tif_payslip.get_payslip_display",
	]
}

# Installation
# ------------

# before_install = "tif_customization.install.before_install"
# after_install = "tif_customization.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "tif_customization.uninstall.before_uninstall"
# after_uninstall = "tif_customization.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "tif_customization.utils.before_app_install"
# after_app_install = "tif_customization.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "tif_customization.utils.before_app_uninstall"
# after_app_uninstall = "tif_customization.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "tif_customization.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

permission_query_conditions = {
	"Field Visit": "tif_customization.tif_customization.field_visit_permissions.get_permission_query_conditions",
	"Field Officer": "tif_customization.tif_customization.doctype.field_officer.field_officer_permissions.get_permission_query_conditions",
	"Reporting": "tif_customization.tif_customization.doctype.reporting.reporting.get_permission_query_conditions",
}

has_permission = {
	"Field Visit": "tif_customization.tif_customization.field_visit_permissions.has_permission",
	"Field Officer": "tif_customization.tif_customization.doctype.field_officer.field_officer_permissions.has_permission",
	"Reporting": "tif_customization.tif_customization.doctype.reporting.reporting.has_permission",
	"LMS Quiz": "tif_customization.tif_customization.quran_staff_quiz.quiz_has_permission",
}

# DocType Class
# ---------------
# Override standard doctype classes

override_doctype_class = {
	"Leave Encashment": "tif_customization.tif_customization.overrides.leave_encashment.CustomLeaveEncashment"
}

# Document Events
# ---------------   
# Hook on document methods and events

doc_events = {
	"File": {
		"after_insert": "tif_customization.tif_customization.overrides.file_attach_sync.sync_attach_field_from_file",
	},
	"LMS Quiz Submission": {
		"after_insert": "tif_customization.tif_customization.quran_staff_quiz.mark_staff_quiz_progress",
	},
	"Workspace": {
		"validate": "tif_customization.tif_customization.overrides.workspace.sanitize_card_break_links",
	},
	"Delivery Note": {
		"on_submit": "tif_customization.tif_customization.doctype.delivery_note.delivery_note.on_submit",
		"on_cancel": "tif_customization.tif_customization.doctype.delivery_note.delivery_note.on_cancel",
		"validate": "tif_customization.tif_customization.doctype.delivery_note.delivery_note.sum_of_cartons",
	},
    "Material Request": {
        "validate": "tif_customization.tif_customization.doctype.material_request.material_request.get_employee"
    },
    "Leave Application": {
        "before_validate": "tif_customization.tif_customization.doctype.leave_application.leave_application.set_leave_company",
        "validate": [
            "tif_customization.tif_customization.doctype.leave_application.leave_application.leave_apply_on_probabe_base",
        ],
        "before_submit": "tif_customization.tif_customization.doctype.leave_application.leave_application.prevent_non_hr_submit",
        "on_update": "tif_customization.tif_customization.doctype.leave_application.leave_application.sync_leave_approver_todo",
        "on_update_after_submit": "tif_customization.tif_customization.doctype.leave_application.leave_application.sync_leave_approver_todo",
        "on_cancel": "tif_customization.tif_customization.doctype.leave_application.leave_application.sync_leave_approver_todo",
    },
    "Employee Attendance": {
        "validate": "tif_customization.tif_customization.doctype.employee_attendance.employee_attendance.validate_sat_attendance"
    },
	"Employee Checkin": {
		"before_insert": "tif_customization.tif_customization.overrides.employee_checkin.close_stale_open_checkin",
	},
    "Purchase Receipt": {
        "on_submit": "tif_customization.tif_customization.doctype.purchase_receipt.purchase_receipt.on_submit"
    },
    "Loan Application": {
        "validate": "tif_customization.tif_customization.doctype.loan_application.loan_application.populate_previous_loan_and_leave_details",
        "on_update": "tif_customization.tif_customization.doctype.loan_application.loan_application.sync_loan_application_todo",
        "on_update_after_submit": "tif_customization.tif_customization.doctype.loan_application.loan_application.sync_loan_application_todo",
        "on_cancel": "tif_customization.tif_customization.doctype.loan_application.loan_application.sync_loan_application_todo",
        "on_submit": [
            "tif_customization.tif_customization.doctype.loan_application.loan_application.on_loan_application_submit",
            "tif_customization.tif_customization.doctype.loan_application.loan_application.sync_loan_application_todo",
        ],
    },
    "Salary Slip": {
        "on_submit": "tif_customization.tif_customization.pf.pf_contribution.sync_log_from_salary_slip",
        "on_cancel": "tif_customization.tif_customization.pf.pf_contribution.cancel_log_from_salary_slip",
    },
    "Additional Salary": {
        "on_submit": "tif_customization.tif_customization.pf.pf_contribution.sync_log_from_additional_salary",
        "on_cancel": "tif_customization.tif_customization.pf.pf_contribution.cancel_log_from_additional_salary",
    },
	"Journal Entry": {
		"validate": "tif_customization.tif_customization.overrides.accounting_controls.validate_journal_entry",
		"before_submit": "tif_customization.tif_customization.overrides.accounting_controls.before_submit_journal_entry",
	},
	"Payment Entry": {
		"before_validate": "tif_customization.tif_customization.overrides.accounting_controls.validate_payment_entry",
		"validate": "tif_customization.tif_customization.overrides.accounting_controls.validate_payment_entry",
		"before_submit": "tif_customization.tif_customization.overrides.accounting_controls.before_submit_payment_entry",
	},
}

after_migrate = [
	"tif_customization.tif_customization.pf.setup.run_pf_setup_on_migrate",
	"tif_customization.tif_customization.sme_kpi_policy.ensure_settings",
	"tif_customization.tif_customization.overrides.accounting_controls.sync_accounting_controls_setup",
]

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"tif_customization.tasks.all"
# 	],
# 	"daily": [
# 		"tif_customization.tasks.daily"
# 	],
# 	"hourly": [
# 		"tif_customization.tasks.hourly"
# 	],
# 	"weekly": [
# 		"tif_customization.tasks.weekly"
# 	],
# 	"monthly": [
# 		"tif_customization.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "tif_customization.install.before_tests"

# Overriding Methods
# ------------------------------
override_whitelisted_methods = {
	"hrms.hr.doctype.leave_application.leave_application.get_leave_details": "tif_customization.tif_customization.doctype.leave_application.leave_application.get_leave_details",
	"frappe.desk.desktop.get_workspace_sidebar_items": "tif_customization.tif_customization.overrides.workspace_sidebar.get_workspace_sidebar_items",
	"frappe.desk.doctype.workspace.workspace.save_page": "tif_customization.tif_customization.overrides.workspace_save.save_page",
	"erpnext.selling.doctype.sales_order.sales_order.make_delivery_note": "tif_customization.tif_customization.overrides.sales_order.make_delivery_note",
	# Mobile FormData sometimes prefixes doctype with CRLF ("\r\nField Visit").
	"upload_file": "tif_customization.tif_customization.overrides.upload_file.upload_file",
	"lms.lms.utils.get_lesson": "tif_customization.tif_customization.quran_staff_quiz.get_lesson",
	"lms.lms.doctype.lms_quiz.lms_quiz.quiz_summary": "tif_customization.tif_customization.quran_staff_quiz.quiz_summary",
	"lms.lms.doctype.lms_quiz.lms_quiz.check_answer": "tif_customization.tif_customization.quran_staff_quiz.check_answer",
}
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "tif_customization.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["tif_customization.utils.before_request"]
# after_request = ["tif_customization.utils.after_request"]

# Job Events
# ----------
# before_job = ["tif_customization.utils.before_job"]
# after_job = ["tif_customization.utils.after_job"]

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
# 	"tif_customization.auth.validate"
# ]

# Training Schedule Vue portal SPA routes
website_route_rules = [
	{"from_route": "/training-schedule/<path:app_path>", "to_route": "training-schedule"},
	{"from_route": "/field-visit-easy/<path:app_path>", "to_route": "field-visit-easy"},
	{"from_route": "/training-lms/<path:app_path>", "to_route": "training-lms"},
	{"from_route": "/payroll-portal/<path:app_path>", "to_route": "payroll-portal"},
	{"from_route": "/ilm-portal/<path:app_path>", "to_route": "payroll-portal"},
	{"from_route": "/ilm-portal", "to_route": "payroll-portal"},
	{"from_route": "/school_opening_print", "to_route": "school-opening-print"},
	{"from_route": "/feedback/<token>", "to_route": "feedback"},
	{"from_route": "/feedback-share/<token>", "to_route": "feedback_share"},
]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

try:
	from tif_customization.tif_customization.overrides.stock_reports import apply as _apply_stock_report_patches

	_apply_stock_report_patches()
except Exception:
	pass
