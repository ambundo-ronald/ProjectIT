# Copyright (c) 2026, Norwa Group and contributors
# License: GNU General Public License v3. See license.txt
#
# The Project Summary dashboard's Costing tab: the Project form's Costing tab, for every project
# at once.
#
# Each amount is worked out the way ERPNext's own Costing tab works it out, in
# erpnext/projects/doctype/project/costing/queries.py (v16, GPL-3.0, Frappe Technologies): the same
# documents, the same rows left out, dated the same way. The only difference is that each query
# covers every project in one pass and groups by project, so 150 projects take a handful of
# queries instead of a thousand. The headline numbers of each project (forecast, health, margins)
# come from ERPNext's own CostingSummary, so a project reads the same here as on its own tab.
# Nothing here writes.

from collections import Counter
from functools import cached_property

import frappe
from frappe import _, qb
from frappe.model import get_permitted_fields
from frappe.query_builder.functions import Coalesce, Extract, NullIf, Sum
from frappe.utils import flt, now_datetime
from pypika.enums import DatePart
from pypika.queries import QueryBuilder
from pypika.terms import Term

from erpnext.projects.doctype.project.costing.project_costing import (
	CostingSummary,
	get_costing_access,
	has_hrms,
	monthly_rows,
)
from projectit.project_summary import LINK_LIMIT, project_filters

# As in ERPNext's queries.py: the stock ledger rows that count as stock used on a project.
CONSUMPTION_VOUCHER_TYPES = ("Stock Entry", "Delivery Note", "Sales Invoice")
# As in ERPNext's queries.py (v16): receipt rows that carry landed cost capitalised into stock.
LANDED_COST_RECEIPTS = {
	"Purchase Receipt Item": "Purchase Receipt",
	"Purchase Invoice Item": "Purchase Invoice",
	"Subcontracting Receipt Item": "Subcontracting Receipt",
	"Stock Entry Detail": "Stock Entry",
}
PROJECT_FIELDS = (
	"name",
	"project_name",
	"status",
	"customer",
	"company",
	"percent_complete",
	"estimated_costing",
	"expected_end_date",
)

# {project: {"YYYY-MM": amount}}
ProjectMonths = dict[str, dict[str, float]]


@frappe.whitelist(methods=["GET"])
def get_project_costing_summary(
	status: str | None = "Open",
	company: str | None = None,
	project_type: str | None = None,
	customer: str | None = None,
) -> dict:
	"""Return the data behind the Costing tab of the Project Summary dashboard, for the projects
	the user can read."""
	if not frappe.has_permission("Project", "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	return PortfolioCosting(
		{"status": status, "company": company, "project_type": project_type, "customer": customer}
	).build()


class PortfolioCosting:
	"""Builds each section of the Costing tab from one pass of grouped queries over the projects.

	A section that fails comes back as None and is flagged in `errors`, so the page still draws the
	others, as the Costing tab does.
	"""

	SECTIONS = ("summary", "monthly", "project_costs")

	def __init__(self, filters: dict):
		self.filters = filters

	def build(self) -> dict:
		payload = {
			"as_of": str(now_datetime()),
			"currency": self.currency,
			"access": self.access,
			# the stock ledger rows Materials reads, for the list its slice opens
			"consumption_voucher_types": CONSUMPTION_VOUCHER_TYPES,
			"has_projects": bool(self.projects),
			"project_names": self.project_names[:LINK_LIMIT],
			"errors": {},
		}
		for section in self.SECTIONS:
			try:
				payload[section] = getattr(self, section)()
			except Exception:
				payload[section] = None
				payload["errors"][section] = 1
				frappe.log_error(title="Project Summary Costing: " + section)
		return payload

	# ------------------------------------------------------------------------------------
	# What is read
	# ------------------------------------------------------------------------------------

	@cached_property
	def access(self) -> dict:
		return get_costing_access()

	@cached_property
	def projects(self) -> list[frappe._dict]:
		# get_list, so the user's own permissions decide which projects count
		names = frappe.get_list(
			"Project", filters=project_filters(self.filters), pluck="name", limit_page_length=0
		)
		if not names:
			return []
		projects = frappe.get_all(
			"Project", filters={"name": ["in", names]}, fields=list(PROJECT_FIELDS), order_by="name asc"
		)
		# fields the user's permission levels hide are blanked, as the Project form blanks them
		if frappe.session.user != "Administrator":
			permitted = set(get_permitted_fields("Project", permission_type="read"))
			hidden = [field for field in PROJECT_FIELDS if field != "name" and field not in permitted]
			for project in projects:
				for field in hidden:
					project[field] = None
		return projects

	@cached_property
	def project_names(self) -> list[str]:
		return [project.name for project in self.projects]

	@cached_property
	def currencies(self) -> dict[str, str]:
		"""Each company's currency. Amounts are in the company's currency, as on the Costing tab."""
		companies = {project.company for project in self.projects if project.company}
		return {
			company: frappe.get_cached_value("Company", company, "default_currency") for company in companies
		}

	@cached_property
	def currency(self) -> str | None:
		"""The one currency every amount is in, or None when the projects' companies differ, as
		then their amounts cannot be added up."""
		currencies = set(self.currencies.values())
		if len(currencies) == 1:
			return currencies.pop()
		if not currencies:
			return frappe.defaults.get_global_default("currency")
		return None

	@cached_property
	def queries(self) -> "PortfolioCostQueries":
		return PortfolioCostQueries(self.project_names)

	@cached_property
	def monthly_amounts(self) -> dict[str, ProjectMonths]:
		"""Each cost source, then billing, by project and month. Expense Claims count only with
		HRMS, which adds them to the Project's gross margin."""
		if not self.projects:
			return {}
		amounts = {
			"labour": self.queries.labour_cost(),
			"purchases": self.queries.purchase_cost(),
			"materials": self.queries.material_cost(),
		}
		if has_hrms():
			amounts["expenses"] = self.queries.expense_claim_cost()
		amounts["billed"] = self.queries.billed_amount()
		return amounts

	@cached_property
	def monthly_hours(self) -> ProjectMonths:
		return self.queries.labour_hours() if self.projects else {}

	@cached_property
	def contracts(self) -> dict[str, float]:
		return self.queries.sales_order_amount() if self.projects else {}

	@cached_property
	def rows(self) -> list[dict]:
		"""Each project's Costing tab headline numbers, from ERPNext's own CostingSummary."""
		rows = []
		for project in self.projects:
			totals = {
				source: sum(by_project.get(project.name, {}).values())
				for source, by_project in self.monthly_amounts.items()
			}
			summary = CostingSummary(project, totals, self.contracts.get(project.name, 0)).build()
			summary.update(
				{
					"project": project.name,
					"project_name": project.project_name or project.name,
					"customer": project.customer,
					"company": project.company,
					"expected_end_date": project.expected_end_date,
					"currency": self.currencies.get(project.company) or self.currency,
					"hours": sum(self.monthly_hours.get(project.name, {}).values()),
				}
			)
			rows.append(summary)
		return rows

	# ------------------------------------------------------------------------------------
	# Sections
	# ------------------------------------------------------------------------------------

	def summary(self) -> dict | None:
		"""The portfolio's headline numbers. Amounts add up only when they share one currency."""
		rows = self.rows
		health = Counter(row["health"] for row in rows)
		counts = {
			"projects": len(rows),
			"with_activity": sum(1 for row in rows if row["health"] != "empty"),
			"internal": sum(1 for row in rows if row["internal"] and row["health"] != "empty"),
			"health": {key: health.get(key, 0) for key in ("over", "risk", "ok", "none", "empty")},
		}
		if self.currency is None:
			return {"mixed_currency": True, **counts}

		sources = {
			source: sum(row["sources"].get(source, 0) for row in rows)
			for source in self.monthly_amounts
			if source != "billed"
		}
		cost = sum(sources.values())
		billed = sum(row["billed"] for row in rows)
		contract = sum(row["contract"] or 0 for row in rows)
		margin = billed - cost
		estimated = [row for row in rows if row["estimate"]]
		estimate = sum(row["estimate"] for row in estimated)
		estimated_cost = sum(row["cost"] for row in estimated)
		return {
			"mixed_currency": False,
			**counts,
			"sources": sources,
			"cost": cost,
			"billed": billed,
			"contract": contract or None,
			"billed_percent": CostingSummary.percent_of(billed, contract),
			"margin": margin,
			"margin_percent": CostingSummary.percent_of(margin, billed),
			"hours": sum(row["hours"] for row in rows),
			# the estimate covers only the projects that have one, so it is measured against their cost
			"estimate": estimate or None,
			"estimated_cost": estimated_cost,
			"estimated_forecast": sum(row["forecast"] for row in estimated),
			"used_percent": CostingSummary.percent_of(estimated_cost, estimate),
			"uncosted_billed": sum(row["billed"] for row in rows if row["billed"] and not row["cost"]),
		}

	def monthly(self) -> list[dict] | None:
		"""One row per month, each source and billing summed over the projects."""
		if self.currency is None:
			return None
		series = {
			source: add_projects(by_project) for source, by_project in self.monthly_amounts.items()
		}
		series["hours"] = add_projects(self.monthly_hours)
		return monthly_rows(series)

	def project_costs(self) -> list[dict]:
		"""Every project with something booked or billed, highest cost first."""
		rows = [row for row in self.rows if row["health"] != "empty"]
		return sorted(rows, key=lambda row: (-row["cost"], -row["billed"], row["project"]))


class PortfolioCostQueries:
	"""ERPNext's ProjectCostQueries (v16), for many projects at once: each query is grouped by
	project and by the month of its posting date, so it returns {project: {"YYYY-MM": amount}}.

	A row that names its project counts for that project; a row that leaves it empty takes its
	document's, where ERPNext's query does the same. Totals count every document, as the Project's
	own totals and its Costing tab do.
	"""

	def __init__(self, projects: list[str]):
		self.projects = projects

	def labour_cost(self) -> ProjectMonths:
		detail = qb.DocType("Timesheet Detail")
		return sum_by_project(self.time_logs(), detail.project, detail.base_costing_amount, work_date(detail))

	def labour_hours(self) -> ProjectMonths:
		detail = qb.DocType("Timesheet Detail")
		return sum_by_project(self.time_logs(), detail.project, detail.hours, work_date(detail))

	def purchase_cost(self) -> ProjectMonths:
		"""Non-stock items bought for the projects, less the landed cost capitalised into stock.
		Stock items count once they are consumed, in `material_cost`."""
		return combine(self.non_stock_purchase_cost(), self.capitalised_landed_cost(), sign=-1)

	def material_cost(self) -> ProjectMonths:
		"""Stock consumed against the projects, plus costs capitalised on their stock entries."""
		return combine(self.stock_value_consumed(), self.stock_entry_capitalised_cost())

	def billed_amount(self) -> ProjectMonths:
		"""Net amount of submitted Sales Invoice items, returns included: items that leave the
		project empty take their invoice's, others count for the project they name."""
		invoice = qb.DocType("Sales Invoice")
		item = qb.DocType("Sales Invoice Item")
		items = qb.from_(item).join(invoice).on(invoice.name == item.parent)
		from_invoice = items.where(
			NullIf(item.project, "").isnull()
			& invoice.project.isin(self.projects)
			& (invoice.docstatus == 1)
		)
		from_item = items.where(item.project.isin(self.projects) & (item.docstatus == 1))
		return combine(
			sum_by_project(from_invoice, invoice.project, item.base_net_amount, invoice.posting_date),
			sum_by_project(from_item, item.project, item.base_net_amount, invoice.posting_date),
		)

	def expense_claim_cost(self) -> ProjectMonths:
		"""Sanctioned amount of submitted Expense Claims. Only call it when HRMS is installed."""
		claim = qb.DocType("Expense Claim")
		detail = qb.DocType("Expense Claim Detail")
		project = Coalesce(NullIf(detail.project, ""), claim.project)
		query = (
			qb.from_(detail)
			.join(claim)
			.on(claim.name == detail.parent)
			.where((claim.docstatus == 1) & project.isin(self.projects))
		)
		return sum_by_project(query, project, detail.sanctioned_amount, claim.posting_date)

	def sales_order_amount(self) -> dict[str, float]:
		"""Net amount of submitted Sales Order items per project, split by item as billing is."""
		order = qb.DocType("Sales Order")
		item = qb.DocType("Sales Order Item")
		items = qb.from_(item).join(order).on(order.name == item.parent)
		from_order = items.where(
			NullIf(item.project, "").isnull() & order.project.isin(self.projects) & (order.docstatus == 1)
		)
		from_item = items.where(item.project.isin(self.projects) & (item.docstatus == 1))
		totals = sum_by_project(from_order, order.project, item.base_net_amount)
		for project, amount in sum_by_project(from_item, item.project, item.base_net_amount).items():
			totals[project] = totals.get(project, 0.0) + amount
		return totals

	def time_logs(self) -> QueryBuilder:
		detail = qb.DocType("Timesheet Detail")
		return qb.from_(detail).where(detail.project.isin(self.projects) & (detail.docstatus == 1))

	def non_stock_purchase_cost(self) -> ProjectMonths:
		"""Purchase invoice items that never enter stock: non-stock and drop-shipped items, unless
		they were bought on a subcontracting order."""
		invoice = qb.DocType("Purchase Invoice")
		invoice_item = qb.DocType("Purchase Invoice Item")
		item = qb.DocType("Item")
		purchase_order = qb.DocType("Purchase Order")
		never_stocked = (
			item.is_stock_item.isnull()
			| (item.is_stock_item == 0)
			| (invoice_item.delivered_by_supplier == 1)
		)
		not_subcontracted = purchase_order.is_subcontracted.isnull() | (purchase_order.is_subcontracted == 0)
		query = (
			qb.from_(invoice_item)
			.join(invoice)
			.on(invoice.name == invoice_item.parent)
			.left_join(item)
			.on(item.name == invoice_item.item_code)
			.left_join(purchase_order)
			.on(purchase_order.name == invoice_item.purchase_order)
			.where(invoice_item.project.isin(self.projects) & (invoice_item.docstatus == 1))
			.where(never_stocked & not_subcontracted)
		)
		return sum_by_project(query, invoice_item.project, invoice_item.base_net_amount, invoice.posting_date)

	def capitalised_landed_cost(self) -> ProjectMonths:
		total = {}
		for row_doctype, parent_doctype in LANDED_COST_RECEIPTS.items():
			row = qb.DocType(row_doctype)
			parent = qb.DocType(parent_doctype)
			query = (
				qb.from_(row)
				.join(parent)
				.on(parent.name == row.parent)
				.where(row.project.isin(self.projects) & (row.docstatus == 1))
			)
			total = combine(
				total,
				sum_by_project(query, row.project, row.landed_cost_voucher_amount, parent.posting_date),
			)
		return total

	def stock_value_consumed(self) -> ProjectMonths:
		"""Stock ledger entries where stock left the warehouse for a project, received stock excluded."""
		ledger = qb.DocType("Stock Ledger Entry")
		stock_entry = qb.DocType("Stock Entry")
		query = (
			qb.from_(ledger)
			.left_join(stock_entry)
			.on((ledger.voucher_type == "Stock Entry") & (stock_entry.name == ledger.voucher_no))
			.where(
				ledger.project.isin(self.projects)
				& (ledger.is_cancelled == 0)
				& ledger.voucher_type.isin(CONSUMPTION_VOUCHER_TYPES)
				& (stock_entry.purpose.isnull() | (stock_entry.purpose != "Material Receipt"))
			)
		)
		return sum_by_project(query, ledger.project, ledger.stock_value_difference * -1, ledger.posting_date)

	def stock_entry_capitalised_cost(self) -> ProjectMonths:
		stock_entry = qb.DocType("Stock Entry")
		row = qb.DocType("Stock Entry Detail")
		query = (
			qb.from_(row)
			.join(stock_entry)
			.on(stock_entry.name == row.parent)
			.where(
				row.project.isin(self.projects)
				& (stock_entry.docstatus == 1)
				& (stock_entry.purpose != "Material Receipt")
			)
		)
		amount = row.additional_cost + row.landed_cost_voucher_amount
		return sum_by_project(query, row.project, amount, stock_entry.posting_date)


def work_date(detail) -> Term:
	"""The day a time log's work started, or ended when it has no start, as in ERPNext."""
	return Coalesce(detail.from_time, detail.to_time)


def sum_by_project(
	query: QueryBuilder, project: Term, amount: Term, posting_date: Term | None = None
) -> ProjectMonths | dict[str, float]:
	"""Sum `amount` over `query` for each project, as one total or, with `posting_date`, by month."""
	if posting_date is None:
		rows = (
			query.select(project.as_("project"), Sum(amount).as_("amount")).groupby(project).run(as_dict=True)
		)
		return {row.project: flt(row.amount) for row in rows if row.project}

	year = Extract(DatePart.year, posting_date)
	month = Extract(DatePart.month, posting_date)
	rows = (
		query.select(project.as_("project"), year.as_("year"), month.as_("month"), Sum(amount).as_("amount"))
		.groupby(project, year, month)
		.run(as_dict=True)
	)
	out: ProjectMonths = {}
	for row in rows:
		if not row.project or row.year is None:
			continue
		key = f"{int(row.year):04d}-{int(row.month):02d}"
		months = out.setdefault(row.project, {})
		months[key] = months.get(key, 0.0) + flt(row.amount)
	return out


def combine(first: ProjectMonths, second: ProjectMonths, sign: int = 1) -> ProjectMonths:
	"""Add `second` to `first`, or subtract it when `sign` is -1, project by project, month by month."""
	out = {project: dict(months) for project, months in first.items()}
	for project, months in second.items():
		target = out.setdefault(project, {})
		for key, amount in months.items():
			target[key] = target.get(key, 0.0) + sign * amount
	return out


def add_projects(by_project: ProjectMonths) -> dict[str, float]:
	"""One series of months, each the sum over every project."""
	months: dict[str, float] = {}
	for project_months in by_project.values():
		for key, amount in project_months.items():
			months[key] = months.get(key, 0.0) + amount
	return months
