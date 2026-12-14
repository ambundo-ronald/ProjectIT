// Adapted from ERPNext's Project Costing island (islands/src/project_costing/costing.js, v16,
// GPL-3.0): the same cost sources, each opening its documents for every project on the page.
const __ = window.__;

/**
 * Each cost source, the list its entries open in, and the access flag that opens it. `filters`
 * returns the list filters for the projects in `view`.
 */
export const SOURCES = [
	{
		key: "labour",
		label: __("Labour"),
		via: __("timesheets"),
		access: "timesheets",
		doctype: "Timesheet",
		filters: (view) => ({ "Timesheet Detail.project": ["in", view.project_names], docstatus: 1 }),
	},
	{
		key: "purchases",
		label: __("Purchases"),
		via: __("purchase invoices"),
		access: "purchases",
		doctype: "Purchase Invoice",
		filters: (view) => ({
			"Purchase Invoice Item.project": ["in", view.project_names],
			docstatus: 1,
		}),
	},
	{
		key: "materials",
		label: __("Materials"),
		via: __("stock consumption"),
		access: "materials",
		// the stock ledger rows the total is read from
		doctype: "Stock Ledger Entry",
		filters: (view) => ({
			project: ["in", view.project_names],
			is_cancelled: 0,
			voucher_type: ["in", view.consumption_voucher_types],
		}),
	},
	{
		key: "expenses",
		label: __("Expenses"),
		via: __("expense claims"),
		access: "expenses",
		doctype: "Expense Claim",
		filters: (view) => ({ project: ["in", view.project_names], docstatus: 1 }),
	},
];

// Health as ERPNext's Costing tab names it, with the badge colour for each.
export const HEALTH = {
	over: { label: __("Over budget"), theme: "red" },
	risk: { label: __("At risk"), theme: "orange" },
	ok: { label: __("On budget"), theme: "green" },
	none: { label: __("No estimate"), theme: "gray" },
	empty: { label: __("Nothing booked"), theme: "gray" },
};

/** The Costing tab's payload, with what the cards derive from it worked out once. */
export function toView(payload) {
	const summary = payload.summary || {};
	return {
		...summary,
		currency: payload.currency,
		access: payload.access,
		consumption_voucher_types: payload.consumption_voucher_types,
		project_names: payload.project_names || [],
		has_estimate: Boolean(summary.estimate),
		has_contract: summary.contract != null,
		hrms: "expenses" in (summary.sources || {}),
		rate: summary.hours ? (summary.sources?.labour || 0) / summary.hours : 0,
		sources: SOURCES.filter((source) => source.key in (summary.sources || {})).map((source) => ({
			...source,
			amount: summary.sources[source.key],
		})),
		months: payload.monthly || [],
		projects: payload.project_costs || [],
	};
}
