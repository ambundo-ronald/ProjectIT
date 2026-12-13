# Copyright (c) 2026, Norwa Group and contributors
# License: GNU General Public License v3. See license.txt
#
# The Project Summary dashboard: the Project form's Overview tab, for every project at once.
#
# The sections and the rules behind them (what is overdue, what needs attention, how Planned vs
# Completed is drawn) follow ERPNext's own Overview tab, in
# erpnext/projects/doctype/project/project_overview*.py (GPL-3.0, Frappe Technologies), so a task
# counts the same way on the dashboard as on its project. Everything is read live from what the
# site already holds: Projects, Tasks, Timesheets, Sales Orders and Invoices through the Project,
# and Techy's Site Visits, Time Logs and work orders. Nothing here writes.

import json
from datetime import date
from functools import cached_property
from math import ceil

import frappe
from frappe import _
from frappe.model import get_permitted_fields
from frappe.utils import add_days, date_diff, flt, get_first_day, getdate, now_datetime, nowdate

CLOSED_STATUSES = ("Completed", "Cancelled")
DUE_SOON_DAYS = 7
ATTENTION_REASONS = ("Overdue", "Blocked", "Unassigned", "Due Soon")
TASK_PRIORITIES = ("Urgent", "High", "Medium", "Low")
TASK_STATUSES = ("Open", "Working", "Pending Review", "Overdue", "Completed", "Cancelled")
PROJECT_STATUSES = ("Open", "Completed", "Cancelled")
ATTENTION_LIMIT = 15
# a list opened by task names stops here, so the URL stays a sensible length
LINK_LIMIT = 300
STEP_DAYS = 7
MAX_POINTS = 60

PROJECT_FIELDS = (
	"name",
	"project_name",
	"status",
	"project_type",
	"customer",
	"company",
	"sales_order",
	"expected_start_date",
	"expected_end_date",
	"actual_end_date",
	"percent_complete",
	"actual_time",
	"total_sales_amount",
	"total_billed_amount",
	"gross_margin",
	"per_gross_margin",
)
MONEY_FIELDS = ("total_sales_amount", "total_billed_amount", "gross_margin", "per_gross_margin")
TASK_FIELDS = [
	"name",
	"subject",
	"project",
	"status",
	"priority",
	"exp_end_date",
	"exp_start_date",
	"expected_time",
	"is_group",
	"_assign",
	"completed_on",
	"review_date",
	"modified",
]


@frappe.whitelist(methods=["GET"])
def get_project_summary(
	status: str | None = "Open",
	company: str | None = None,
	project_type: str | None = None,
	customer: str | None = None,
) -> dict:
	"""Return the data behind the Project Summary dashboard, for the projects the user can read."""
	if not frappe.has_permission("Project", "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	return ProjectSummary(
		{"status": status, "company": company, "project_type": project_type, "customer": customer}
	).build()


def project_filters(filters: dict) -> dict:
	"""Only the filters the dashboard and the Project Tracker report offer, each when set."""
	out = {}
	status = filters.get("status")
	if status and status != "All":
		out["status"] = status
	for field in ("company", "project_type", "customer"):
		if filters.get(field):
			out[field] = filters[field]
	return out


class ProjectSummary:
	"""Builds each section of the dashboard from one read of the projects and one of their tasks.

	A section that fails comes back as None and is flagged in `errors`, so the page still draws the
	others, as the Overview tab does.
	"""

	SECTIONS = (
		"summary",
		"stats",
		"planned_vs_completed",
		"tasks_by_status",
		"needs_attention",
		"workload",
		"unbilled",
		"profitability",
		"techy",
		"project_table",
		"options",
	)

	def __init__(self, filters: dict):
		self.filters = filters
		self.today = getdate()
		self.due_soon_until = add_days(self.today, DUE_SOON_DAYS)

	def build(self) -> dict:
		payload = {
			"as_of": str(now_datetime()),
			"filters": {key: value for key, value in self.filters.items() if value},
			"errors": {},
		}
		for section in self.SECTIONS:
			try:
				payload[section] = getattr(self, section)()
			except Exception:
				payload[section] = None
				payload["errors"][section] = 1
				frappe.log_error(title="Project Summary: " + section)
		return payload

	# ------------------------------------------------------------------------------------
	# What is read
	# ------------------------------------------------------------------------------------

	@cached_property
	def hidden_fields(self) -> set[str]:
		"""Fields the user's permission levels hide, blanked as the Project form blanks them."""
		if frappe.session.user == "Administrator":
			return set()
		permitted = set(get_permitted_fields("Project", permission_type="read"))
		return {field for field in PROJECT_FIELDS if field not in permitted}

	@cached_property
	def projects(self) -> list[frappe._dict]:
		# get_list, so the user's own permissions decide which projects count
		names = frappe.get_list(
			"Project", filters=project_filters(self.filters), pluck="name", limit_page_length=0
		)
		if not names:
			return []
		projects = frappe.get_all(
			"Project",
			filters={"name": ["in", names]},
			fields=list(PROJECT_FIELDS),
			order_by="expected_end_date asc, name asc",
		)
		for project in projects:
			for field in self.hidden_fields:
				project[field] = None
		return projects

	@cached_property
	def project_names(self) -> list[str]:
		return [project.name for project in self.projects]

	@cached_property
	def tasks(self) -> list[frappe._dict]:
		"""Every task of those projects the user can read, with its Expected End as a date."""
		if not self.projects:
			return []
		tasks = frappe.get_list(
			"Task",
			filters={
				"project": ["in", self.project_names],
				"is_template": 0,
				"status": ["!=", "Template"],
			},
			fields=TASK_FIELDS,
			limit_page_length=0,
		)
		for task in tasks:
			task.due_date = getdate(task.exp_end_date) if task.exp_end_date else None
			task.assigned_to = json.loads(task._assign or "[]")
			task.is_closed = task.status in CLOSED_STATUSES
		return tasks

	@cached_property
	def open_tasks(self) -> list[frappe._dict]:
		return [task for task in self.tasks if not task.is_closed]

	@cached_property
	def project_titles(self) -> dict[str, str]:
		return {project.name: project.project_name or project.name for project in self.projects}

	@cached_property
	def currency(self) -> str | None:
		companies = {project.company for project in self.projects if project.company}
		company = self.filters.get("company") or (companies.pop() if len(companies) == 1 else None)
		company = company or frappe.defaults.get_user_default("Company")
		if company:
			return frappe.get_cached_value("Company", company, "default_currency")
		return frappe.defaults.get_global_default("currency")

	# ------------------------------------------------------------------------------------
	# Sections
	# ------------------------------------------------------------------------------------

	def summary(self) -> dict:
		return {
			"project_count": len(self.projects),
			"task_count": len(self.tasks),
			"has_projects": bool(self.projects),
			"has_tasks": bool(self.tasks),
			"projects": self.project_names[:LINK_LIMIT],
		}

	def stats(self) -> dict:
		overdue = [task for task in self.open_tasks if self.is_overdue(task)]
		late_projects = [
			project
			for project in self.projects
			if project.status == "Open"
			and project.expected_end_date
			and getdate(project.expected_end_date) < self.today
		]
		hours = None
		if "actual_time" not in self.hidden_fields:
			hours = {
				"logged": sum(flt(project.actual_time) for project in self.projects),
				"expected": sum(
					flt(task.expected_time)
					for task in self.tasks
					if task.status != "Cancelled" and not task.is_group
				),
			}
		return {
			"projects": {
				"count": len(self.projects),
				"open": sum(1 for project in self.projects if project.status == "Open"),
				"past_end": len(late_projects),
				"past_end_names": [project.name for project in late_projects][:LINK_LIMIT],
				"completed_this_month": self.completed_this_month(),
			},
			"open_tasks": {
				"count": len(self.open_tasks),
				"due_soon": sum(1 for task in self.open_tasks if self.is_due_soon(task)),
				"due_soon_days": DUE_SOON_DAYS,
			},
			"overdue": {
				"count": len(overdue),
				"oldest_days_late": max((self.days_late(task) for task in overdue), default=0),
				"tasks": [task.name for task in overdue][:LINK_LIMIT],
				"projects": len({task.project for task in overdue}),
			},
			"hours": hours,
		}

	def completed_this_month(self) -> int:
		"""Projects completed since the first of the month, whatever the status filter says."""
		filters = project_filters({**self.filters, "status": "Completed"})
		filters["actual_end_date"] = [">=", get_first_day(nowdate())]
		return len(frappe.get_list("Project", filters=filters, pluck="name", limit_page_length=0))

	def planned_vs_completed(self) -> dict:
		return PortfolioProgress(self.tasks, self.today).build()

	def tasks_by_status(self) -> dict:
		tasks = {}
		for task in self.tasks:
			status = task.status if task.is_closed else self.open_status(task)
			tasks.setdefault(status, []).append(task.name)
		custom = sorted(status for status in tasks if status not in TASK_STATUSES)
		return {
			"statuses": [
				{"status": status, "count": len(tasks[status]), "tasks": tasks[status][:LINK_LIMIT]}
				for status in (*TASK_STATUSES, *custom)
				if status in tasks
			],
			"total": len(self.tasks),
		}

	def needs_attention(self) -> dict:
		"""Open tasks that need a look, each under its most pressing reason, as on the Overview tab."""
		reasons = {task.name: self.attention_reason(task) for task in self.open_tasks}
		flagged = sorted(
			((reasons[task.name], task) for task in self.open_tasks if reasons[task.name]),
			key=lambda item: (
				ATTENTION_REASONS.index(item[0]),
				self.priority_rank(item[1]),
				item[1].due_date or date.max,
				item[1].name,
			),
		)
		return {
			"total": len(flagged),
			"tasks": [
				{
					"task": task.name,
					"subject": task.subject,
					"project": task.project,
					"project_name": self.project_titles.get(task.project, task.project),
					"reason": reason,
					"assigned_to": task.assigned_to,
					"due_date": task.due_date,
					"days_late": self.days_late(task) if self.is_overdue(task) else 0,
				}
				for reason, task in flagged[:ATTENTION_LIMIT]
			],
			"names": [task.name for _, task in flagged][:LINK_LIMIT],
			"due_soon_days": DUE_SOON_DAYS,
		}

	def workload(self) -> dict:
		"""Open tasks per assignee across the projects, busiest first and Unassigned last."""
		rows = {}
		for task in self.open_tasks:
			if task.is_group:
				continue
			for user in task.assigned_to or [None]:
				row = rows.setdefault(
					user, {"user": user, "open": 0, "overdue": 0, "projects": set(), "tasks": []}
				)
				row["open"] += 1
				row["overdue"] += self.is_overdue(task)
				row["projects"].add(task.project)
				row["tasks"].append(task.name)
		for row in rows.values():
			row["projects"] = len(row["projects"])
			row["tasks"] = row["tasks"][:LINK_LIMIT]
		return {
			"rows": sorted(
				rows.values(), key=lambda row: (row["user"] is None, -row["open"], -row["overdue"])
			)
		}

	def unbilled(self) -> dict | None:
		"""Billable time on submitted Timesheets for these projects that is on no Sales Invoice yet."""
		if not self.projects or not frappe.has_permission("Timesheet", "read"):
			return None
		permitted = get_permitted_fields("Timesheet Detail", parenttype="Timesheet", permission_type="read")
		if "base_billing_amount" not in permitted:
			return None
		timesheets = frappe.get_list(
			"Timesheet",
			filters=[["Timesheet Detail", "project", "in", self.project_names], ["docstatus", "=", 1]],
			pluck="name",
			distinct=True,
			limit_page_length=0,
		)
		logs = []
		if timesheets:
			logs = frappe.get_all(
				"Timesheet Detail",
				filters={
					"parenttype": "Timesheet",
					"parent": ["in", timesheets],
					"project": ["in", self.project_names],
					"is_billable": 1,
					"sales_invoice": ["is", "not set"],
				},
				fields=["base_billing_amount", "billing_hours"],
			)
		return {
			"currency": frappe.defaults.get_global_default("currency"),
			"amount": sum(flt(log.base_billing_amount) for log in logs),
			"hours": sum(flt(log.billing_hours) for log in logs) if "billing_hours" in permitted else None,
		}

	def profitability(self) -> dict | None:
		"""Totals of what each Project already stores for its Costing tab, so the two agree."""
		if self.hidden_fields.intersection(MONEY_FIELDS):
			return None
		billed = sum(flt(project.total_billed_amount) for project in self.projects)
		margin = sum(flt(project.gross_margin) for project in self.projects)
		ordered = sum(flt(project.total_sales_amount) for project in self.projects)
		return {
			"currency": self.currency,
			"billed": billed,
			"cost": billed - margin,
			"margin": margin,
			"margin_percent": flt(margin / billed * 100, 1) if billed else None,
			"ordered": ordered,
			"not_invoiced": sum(max(not_invoiced(project), 0) for project in self.projects),
			"not_invoiced_count": sum(1 for project in self.projects if not_invoiced(project) > 0),
		}

	@cached_property
	def field_work(self) -> "TechyActivity":
		return TechyActivity(self.project_names, self.today)

	def techy(self) -> dict | None:
		return self.field_work.build()

	def project_table(self) -> list[dict]:
		return project_rows(self.projects, self.tasks, self.today, self.field_work)

	def options(self) -> dict:
		"""What the filters can offer: the companies and project types in use."""
		return {
			"statuses": ["All", *PROJECT_STATUSES],
			"companies": frappe.get_list("Company", pluck="name", order_by="name asc", limit_page_length=0),
			"project_types": frappe.get_list(
				"Project Type", pluck="name", order_by="name asc", limit_page_length=0
			),
		}

	# ------------------------------------------------------------------------------------
	# Task rules, as on the Overview tab
	# ------------------------------------------------------------------------------------

	def attention_reason(self, task: frappe._dict) -> str | None:
		if self.is_overdue(task):
			return "Overdue"
		if task.name in self.blocked_tasks:
			return "Blocked"
		if not task.assigned_to and not task.is_group:
			return "Unassigned"
		if self.is_due_soon(task):
			return "Due Soon"
		return None

	def open_status(self, task: frappe._dict) -> str:
		if self.is_overdue(task):
			return "Overdue"
		return "Open" if task.status == "Overdue" else task.status

	def priority_rank(self, task: frappe._dict) -> int:
		if task.priority in TASK_PRIORITIES:
			return TASK_PRIORITIES.index(task.priority)
		return len(TASK_PRIORITIES)

	def is_overdue(self, task: frappe._dict) -> bool:
		return is_overdue(task, self.today)

	def is_due_soon(self, task: frappe._dict) -> bool:
		return bool(task.due_date) and self.today <= task.due_date <= self.due_soon_until

	def days_late(self, task: frappe._dict) -> int:
		return date_diff(self.today, task.due_date)

	@cached_property
	def blocked_tasks(self) -> set[str]:
		"""Open tasks that depend on a task neither completed nor cancelled, leaving out a group
		task's own subtasks, which ERPNext adds to its Depends On by itself."""
		if not self.open_tasks:
			return set()
		dependencies = frappe.get_all(
			"Task Depends On",
			filters={"parenttype": "Task", "parent": ["in", [task.name for task in self.open_tasks]]},
			fields=["parent", "task"],
		)
		if not dependencies:
			return set()
		unfinished = {
			task.name: task.parent_task
			for task in frappe.get_all(
				"Task",
				filters={
					"name": ["in", list({row.task for row in dependencies})],
					"status": ["not in", CLOSED_STATUSES],
				},
				fields=["name", "parent_task"],
			)
		}
		return {
			row.parent for row in dependencies if row.task in unfinished and unfinished[row.task] != row.parent
		}


def is_overdue(task: frappe._dict, today: date) -> bool:
	"""Past its Expected End Date, unless it is Pending Review with its Review Date still ahead."""
	if task.status in CLOSED_STATUSES or not task.due_date or task.due_date >= today:
		return False
	awaiting_review = task.status == "Pending Review" and task.review_date
	return not (awaiting_review and getdate(task.review_date) > today)


def not_invoiced(project: frappe._dict) -> float:
	"""What the project's Sales Order is worth beyond what has been billed so far."""
	return flt(project.total_sales_amount) - flt(project.total_billed_amount)


# ----------------------------------------------------------------------------------------
# Planned vs Completed, for many projects at once
# ----------------------------------------------------------------------------------------


class PortfolioProgress:
	"""Cumulative % of tasks closed over time, across the projects shown.

	The Overview tab's chart weighs tasks by each project's % Complete method. Projects here may use
	different methods, so every task counts once: Planned on its Expected End Date, Completed on its
	Completed On date, or its last change when that is missing.
	"""

	def __init__(self, tasks: list[frappe._dict], today: date):
		self.tasks = [task for task in tasks if not task.is_group]
		self.today = today

	def build(self) -> dict:
		live = [task for task in self.tasks if task.status != "Cancelled"]
		if not live:
			return {"method": "Task Completion", "points": []}
		self.tasks = live
		dates = self.axis_dates()
		return {
			"method": "Task Completion",
			"points": [self.point(on) for on in dates],
			"today_index": dates.index(self.today) if self.today in dates else None,
			"has_plan": self.has_plan,
			"undated": sum(1 for task in self.tasks if not task.due_date),
			"total": len(self.tasks),
			"completed_without_date": sum(
				1 for task in self.tasks if task.status == "Completed" and not task.completed_on
			),
			"worst_gap": None,
		}

	def point(self, on: date) -> dict:
		total = len(self.tasks)
		planned = sum(1 for task in self.tasks if self.planned_date(task) <= on)
		completed = None
		if on <= self.today:
			completed = sum(1 for task in self.tasks if task.is_closed and self.closed_date(task) <= on)
			completed = flt(completed / total * 100, 1)
		return {
			"date": str(on),
			"planned": flt(planned / total * 100, 1) if self.has_plan else None,
			"completed": completed,
		}

	def axis_dates(self) -> list[date]:
		start, end = self.axis_start, self.axis_end
		step = STEP_DAYS * max(1, ceil(date_diff(end, start) / (STEP_DAYS * MAX_POINTS)))
		anchor = self.today if start <= self.today <= end else start
		before = ceil(date_diff(anchor, start) / step)
		after = ceil(date_diff(end, anchor) / step)
		return [getdate(add_days(anchor, offset * step)) for offset in range(-before, after + 1)]

	@cached_property
	def task_dates(self) -> list[date]:
		dates = [task.due_date for task in self.tasks if task.due_date]
		dates += [getdate(task.exp_start_date) for task in self.tasks if task.exp_start_date]
		dates += [self.closed_date(task) for task in self.tasks if task.status == "Completed"]
		return dates

	@cached_property
	def axis_start(self) -> date:
		return min([*self.task_dates, self.today])

	@cached_property
	def axis_end(self) -> date:
		return max([*self.task_dates, self.today])

	@cached_property
	def has_plan(self) -> bool:
		dated = sum(1 for task in self.tasks if task.due_date)
		return dated * 2 >= len(self.tasks)

	def planned_date(self, task: frappe._dict) -> date:
		return task.due_date or self.axis_end

	def closed_date(self, task: frappe._dict) -> date:
		return getdate(task.completed_on or task.modified)


# ----------------------------------------------------------------------------------------
# Techy: site visits, time logs and work orders
# ----------------------------------------------------------------------------------------


class TechyActivity:
	"""What Techy's field records say about the projects shown. Each part is None when the user may
	not read it, so a Projects User without access to Site Visits still sees the rest."""

	def __init__(self, projects: list[str], today: date):
		self.projects = projects
		self.today = today

	def can_read(self, doctype: str) -> bool:
		return bool(frappe.db.exists("DocType", doctype)) and frappe.has_permission(doctype, "read")

	@cached_property
	def visits(self) -> list[frappe._dict] | None:
		if not self.projects or not self.can_read("Techy Site Visit"):
			return None
		return frappe.get_list(
			"Techy Site Visit",
			filters={"project": ["in", self.projects]},
			fields=[
				"name",
				"user",
				"full_name",
				"project",
				"work_order",
				"status",
				"check_in_at",
				"check_out_at",
				"hours",
				"far",
			],
			order_by="check_in_at desc",
			limit_page_length=0,
		)

	@cached_property
	def work_orders(self) -> list[frappe._dict] | None:
		if not self.projects or not frappe.get_meta("Task").has_field("custom_work_order"):
			return None
		return frappe.get_list(
			"Task",
			filters={"project": ["in", self.projects], "custom_work_order": 1},
			fields=["name", "project", "status", "custom_rating", "custom_completed_at"],
			limit_page_length=0,
		)

	def running_timers(self) -> list[frappe._dict] | None:
		if not self.can_read("Techy Time Log"):
			return None
		orders = [order.name for order in self.work_orders or []]
		if not orders:
			return []
		return frappe.get_list(
			"Techy Time Log",
			filters={"work_order": ["in", orders], "ended_at": ["is", "not set"]},
			fields=["name", "user", "work_order", "started_at"],
			limit_page_length=0,
		)

	def build(self) -> dict | None:
		visits, orders = self.visits, self.work_orders
		if visits is None and orders is None:
			return None

		week_start = add_days(self.today, -self.today.weekday())
		month_start = getdate(get_first_day(self.today))
		result = {"visits": None, "work_orders": None, "timers": None}

		if visits is not None:
			this_week = [visit for visit in visits if visit_day(visit) and visit_day(visit) >= week_start]
			this_month = [visit for visit in visits if visit_day(visit) and visit_day(visit) >= month_start]
			on_site = [visit for visit in visits if visit.status == "On site"]
			result["visits"] = {
				"total": len(visits),
				"this_week": len(this_week),
				"hours_this_month": sum(flt(visit.hours) for visit in this_month),
				"technicians_this_month": len({visit.user for visit in this_month}),
				"far_this_month": sum(1 for visit in this_month if visit.far),
				"on_site": [
					{
						"user": visit.user,
						"full_name": visit.full_name,
						"project": visit.project,
						"check_in_at": visit.check_in_at,
					}
					for visit in on_site[:10]
				],
				"on_site_count": len(on_site),
			}

		if orders is not None:
			open_orders = [order for order in orders if order.status not in CLOSED_STATUSES]
			rated = [order for order in orders if order.custom_rating]
			result["work_orders"] = {
				"total": len(orders),
				"open": len(open_orders),
				"open_names": [order.name for order in open_orders][:LINK_LIMIT],
				"rated": len(rated),
				"rating": flt(sum(order.custom_rating for order in rated) / len(rated), 1) if rated else None,
			}
			timers = self.running_timers()
			result["timers"] = None if timers is None else {"running": len(timers)}

		return result

	@cached_property
	def by_project(self) -> dict[str, dict]:
		"""Per project: who worked on site, the lead (most hours), hours, last visit and rating."""
		out = {}
		for visit in self.visits or []:
			row = out.setdefault(
				visit.project, {"hours": 0.0, "people": {}, "last_visit": None, "visits": 0}
			)
			row["visits"] += 1
			row["hours"] += flt(visit.hours)
			person = row["people"].setdefault(visit.user, {"name": visit.full_name or visit.user, "hours": 0.0})
			person["hours"] += flt(visit.hours)
			day = visit_day(visit)
			if day and (not row["last_visit"] or day > row["last_visit"]):
				row["last_visit"] = day
		for order in self.work_orders or []:
			if order.custom_rating:
				row = out.setdefault(order.project, {"hours": 0.0, "people": {}, "last_visit": None, "visits": 0})
				row.setdefault("ratings", []).append(order.custom_rating)
		return out


def visit_day(visit: frappe._dict) -> date | None:
	return getdate(visit.check_in_at) if visit.check_in_at else None


# ----------------------------------------------------------------------------------------
# One row per project: the dashboard's table and the Project Tracker report
# ----------------------------------------------------------------------------------------


def project_rows(
	projects: list[frappe._dict], tasks: list[frappe._dict], today: date, techy: TechyActivity
) -> list[dict]:
	open_by_project, overdue_by_project = {}, {}
	for task in tasks:
		if task.status in CLOSED_STATUSES:
			continue
		open_by_project[task.project] = open_by_project.get(task.project, 0) + 1
		if is_overdue(task, today):
			overdue_by_project[task.project] = overdue_by_project.get(task.project, 0) + 1

	field = techy.by_project
	rows = []
	for project in projects:
		work = field.get(project.name) or {}
		people = sorted((work.get("people") or {}).values(), key=lambda person: -person["hours"])
		ratings = work.get("ratings") or []
		end = getdate(project.expected_end_date) if project.expected_end_date else None
		rows.append(
			{
				"project": project.name,
				"project_name": project.project_name,
				"customer": project.customer,
				"status": project.status,
				"project_type": project.project_type,
				"company": project.company,
				"sales_order": project.sales_order,
				"percent_complete": flt(project.percent_complete, 1),
				"expected_start_date": project.expected_start_date,
				"expected_end_date": project.expected_end_date,
				"days_past_end": date_diff(today, end) if end and end < today and project.status == "Open" else 0,
				"open_tasks": open_by_project.get(project.name, 0),
				"overdue_tasks": overdue_by_project.get(project.name, 0),
				"ordered": project.total_sales_amount,
				"billed": project.total_billed_amount,
				"not_invoiced": None if project.total_sales_amount is None else max(not_invoiced(project), 0),
				"margin_percent": project.per_gross_margin if project.total_billed_amount else None,
				"hours_logged": project.actual_time,
				"lead_technician": people[0]["name"] if people else None,
				"technicians": ", ".join(person["name"] for person in people),
				"site_hours": flt(work.get("hours"), 2) if work else 0,
				"site_visits": work.get("visits", 0),
				"last_visit": work.get("last_visit"),
				"rating": flt(sum(ratings) / len(ratings), 1) if ratings else None,
			}
		)
	return rows
