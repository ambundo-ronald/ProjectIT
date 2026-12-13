# Copyright (c) 2026, Norwa Group and contributors
# License: GNU General Public License v3. See license.txt
#
# Project Tracker: one row per project, the columns of the project tracker sheet that the site
# can fill on its own (sales order value, billed, not invoiced, progress, technicians, hours on
# site, rating). The same rows as the Project Summary dashboard's table, so it can be filtered,
# exported to Excel and sent on a schedule with Auto Email Report.

import frappe
from frappe import _

from projectit.project_summary import ProjectSummary


def execute(filters: dict | None = None):
	filters = frappe._dict(filters or {})
	summary = ProjectSummary(
		{
			"status": filters.get("status") or "Open",
			"company": filters.get("company"),
			"project_type": filters.get("project_type"),
			"customer": filters.get("customer"),
		}
	)
	rows = summary.project_table()
	currency = summary.currency
	for row in rows:
		row["currency"] = currency
	return get_columns(), rows


def get_columns() -> list[dict]:
	return [
		{"fieldname": "project", "label": _("Project"), "fieldtype": "Link", "options": "Project", "width": 140},
		{"fieldname": "project_name", "label": _("Project Name"), "fieldtype": "Data", "width": 200},
		{"fieldname": "customer", "label": _("Customer"), "fieldtype": "Link", "options": "Customer", "width": 160},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 90},
		{"fieldname": "project_type", "label": _("Project Type"), "fieldtype": "Link", "options": "Project Type", "width": 120},
		{"fieldname": "sales_order", "label": _("Sales Order"), "fieldtype": "Link", "options": "Sales Order", "width": 140},
		{"fieldname": "percent_complete", "label": _("% Complete"), "fieldtype": "Percent", "width": 100},
		{"fieldname": "expected_start_date", "label": _("Expected Start"), "fieldtype": "Date", "width": 110},
		{"fieldname": "expected_end_date", "label": _("Expected End"), "fieldtype": "Date", "width": 110},
		{"fieldname": "days_past_end", "label": _("Days Past End"), "fieldtype": "Int", "width": 110},
		{"fieldname": "open_tasks", "label": _("Open Tasks"), "fieldtype": "Int", "width": 100},
		{"fieldname": "overdue_tasks", "label": _("Overdue Tasks"), "fieldtype": "Int", "width": 110},
		{"fieldname": "ordered", "label": _("Sales Order Value"), "fieldtype": "Currency", "options": "currency", "width": 140},
		{"fieldname": "billed", "label": _("Billed"), "fieldtype": "Currency", "options": "currency", "width": 130},
		{"fieldname": "not_invoiced", "label": _("Not Invoiced"), "fieldtype": "Currency", "options": "currency", "width": 130},
		{"fieldname": "margin_percent", "label": _("Gross Margin %"), "fieldtype": "Percent", "width": 120},
		{"fieldname": "hours_logged", "label": _("Timesheet Hours"), "fieldtype": "Float", "width": 120},
		{"fieldname": "lead_technician", "label": _("Lead Technician"), "fieldtype": "Data", "width": 150},
		{"fieldname": "technicians", "label": _("Technicians"), "fieldtype": "Data", "width": 200},
		{"fieldname": "site_visits", "label": _("Site Visits"), "fieldtype": "Int", "width": 100},
		{"fieldname": "site_hours", "label": _("Hours on Site"), "fieldtype": "Float", "width": 110},
		{"fieldname": "last_visit", "label": _("Last Visit"), "fieldtype": "Date", "width": 110},
		{"fieldname": "rating", "label": _("Customer Rating"), "fieldtype": "Float", "precision": 1, "width": 120},
		{"fieldname": "currency", "label": _("Currency"), "fieldtype": "Link", "options": "Currency", "hidden": 1},
	]
