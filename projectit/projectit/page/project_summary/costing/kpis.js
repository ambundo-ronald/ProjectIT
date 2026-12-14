// Adapted from ERPNext's Project Costing island (islands/src/project_costing/kpis.js, v16, GPL-3.0):
// the same headline numbers, added up over every project on the page.
const __ = window.__;

/** The four headline numbers of the portfolio's Costing tab, each with its caption and tooltip. */
export function kpisFor(view, format) {
	return [cost(view, format), billed(view, format), margin(view, format), budget(view, format)];
}

function cost(view, format) {
	return {
		label: __("Cost to date"),
		value: format.short(view.cost),
		sub: view.has_estimate
			? __("{0} of estimates, on projects with one", [format.percent(view.used_percent)])
			: __("No project has an estimate"),
		hint: view.hrms
			? __("Timesheets + purchases + materials + expense claims")
			: __("Timesheets + purchases + materials"),
	};
}

function billed(view, format) {
	return {
		label: __("Billed"),
		value: format.short(view.billed),
		sub: view.has_contract ? __("{0} of sales orders", [format.percent(view.billed_percent)]) : null,
		hint: __("Sales invoices, net of returns"),
	};
}

function margin(view, format) {
	return {
		label: __("Gross margin"),
		value: format.short(view.margin),
		sub: view.billed
			? __("{0} of billed", [format.percent(view.margin_percent, 1)])
			: __("Nothing billed yet"),
		hint: view.uncosted_billed
			? __("Billed − cost · {0} is billed on projects with no cost booked", [
					format.short(view.uncosted_billed),
			  ])
			: __("Billed − cost"),
	};
}

function budget(view, format) {
	const health = view.health || {};
	const estimated = (health.over || 0) + (health.risk || 0) + (health.ok || 0);
	return {
		label: __("Over budget"),
		value: format.number(health.over || 0),
		sub: estimated
			? __("{0} more at risk, of {1} with an estimate", [health.risk || 0, estimated])
			: __("No project has an estimate"),
		hint: __("Over: cost to date past the estimate · At risk: forecast more than 5% past it"),
	};
}
