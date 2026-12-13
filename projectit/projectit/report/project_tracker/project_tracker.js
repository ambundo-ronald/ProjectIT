// Copyright (c) 2026, Norwa Group and contributors
// License: GNU General Public License v3. See license.txt

frappe.query_reports["Project Tracker"] = {
	filters: [
		{
			fieldname: "status",
			label: __("Status"),
			fieldtype: "Select",
			options: ["All", "Open", "Completed", "Cancelled"].join("\n"),
			default: "Open",
		},
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
		},
		{
			fieldname: "project_type",
			label: __("Project Type"),
			fieldtype: "Link",
			options: "Project Type",
		},
		{
			fieldname: "customer",
			label: __("Customer"),
			fieldtype: "Link",
			options: "Customer",
		},
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		if (column.fieldname === "overdue_tasks" && data.overdue_tasks > 0) {
			return `<span class="text-danger">${value}</span>`;
		}
		if (column.fieldname === "days_past_end" && data.days_past_end > 0) {
			return `<span class="text-warning">${value}</span>`;
		}
		return value;
	},
};
