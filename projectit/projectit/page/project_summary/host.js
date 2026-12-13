// Adapted from ERPNext's Project Overview island (islands/src/project_overview/host.js, GPL-3.0).
// The Overview tab asks its Project form to open a list; this page is not inside a form, so it
// opens desk routes itself.
import { inject, provide } from "vue";

const ACTIONS = Symbol("summary-actions");

export const OPEN_TASK_STATUS = ["not in", ["Completed", "Cancelled", "Template"]];
export const TRACKER_REPORT = "Project Tracker";

export function createActions(host) {
	const frappe = () => window.frappe;
	const open_list = (doctype, filters = {}) => {
		frappe().route_options = filters;
		frappe().set_route("List", doctype);
	};
	const form_link = (doctype, name) =>
		frappe()?.utils?.get_form_link?.(doctype, name) ||
		`/app/${doctype.toLowerCase().replace(/ /g, "-")}/${encodeURIComponent(name)}`;
	const open_form = (doctype, name) =>
		host.navigate
			? host.navigate(`Form/${doctype}/${encodeURIComponent(name)}`)
			: frappe().set_route("Form", doctype, name);

	return {
		open_list,
		open_task_list: (filters = {}) => open_list("Task", { status: OPEN_TASK_STATUS, ...filters }),
		open_task: (name) => open_form("Task", name),
		task_link: (name) => form_link("Task", name),
		open_project: (name) => open_form("Project", name),
		project_link: (name) => form_link("Project", name),
		open_report: (filters = {}) => {
			frappe().route_options = filters;
			frappe().set_route("query-report", TRACKER_REPORT);
		},
	};
}

export function person(user) {
	const { fullname, image } = window.frappe?.user_info?.(user) || {};
	return { user, fullname: fullname || user, image: image || undefined };
}

export const provideActions = (actions) => provide(ACTIONS, actions);
export const useActions = () => inject(ACTIONS);
