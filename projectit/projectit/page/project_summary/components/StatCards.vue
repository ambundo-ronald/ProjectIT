<!-- Adapted from ERPNext's Project Overview island (StatCards.vue, GPL-3.0), for many projects. -->
<script setup>
import { computed } from "vue";
import { NumberCard } from "frappe-ui/charts";

import { useFormat } from "../format.js";
import { useActions } from "../host.js";

const props = defineProps({
	data: { type: Object, default: null },
	loading: { type: Boolean, default: false },
});

const __ = window.__;
const format = useFormat();
const actions = useActions();

const LABELS = [__("Projects"), __("Open Tasks"), __("Overdue"), __("Hours Logged")];

const cards = computed(() => {
	const stats = props.data?.stats;
	if (!stats) {
		return LABELS.map((label) =>
			props.loading
				? { label, loading: true }
				: { label, value: "—", caption: __("Could not load"), caption_error: true }
		);
	}
	const list = [projects_card(stats), open_tasks_card(stats), overdue_card(stats)];
	if (stats.hours) list.push(hours_card(stats));
	const money = props.data.profitability;
	if (money?.ordered) list.push(not_invoiced_card(money));
	if (props.data.unbilled?.amount) list.push(unbilled_card(props.data.unbilled));
	return list;
});

function projects_card({ projects: { count, open, past_end, past_end_names, completed_this_month } }) {
	const notes = [];
	if (past_end) notes.push(__("{0} past their end date", [past_end]));
	notes.push(__("{0} completed this month", [completed_this_month]));
	return {
		label: __("Projects"),
		value: format.number(count),
		caption: (open !== count ? __("{0} open", [open]) + " · " : "") + notes.join(" · "),
		color: past_end ? "var(--ink-amber-7)" : undefined,
		onClick: () =>
			actions.open_list(
				"Project",
				past_end ? { name: ["in", past_end_names] } : props.data.filters.status ? { status: props.data.filters.status } : {}
			),
	};
}

function open_tasks_card({ open_tasks: { count, due_soon, due_soon_days } }) {
	let caption = __("None open");
	if (count) {
		caption = due_soon
			? __("{0} due in the next {1} days", [due_soon, due_soon_days])
			: __("None due in the next {0} days", [due_soon_days]);
	}
	return { label: __("Open Tasks"), value: format.number(count), caption, onClick: () => actions.open_task_list() };
}

function overdue_card({ overdue: { count, oldest_days_late, tasks, projects } }) {
	return {
		label: __("Overdue"),
		value: format.number(count),
		color: count ? "var(--ink-red-7)" : undefined,
		caption: count
			? __("On {0} projects · oldest {1}", [projects, format.days_late(oldest_days_late)])
			: __("Nothing overdue"),
		onClick: count ? () => actions.open_list("Task", { name: ["in", tasks] }) : null,
	};
}

function hours_card({ hours: { logged, expected } }) {
	let caption = __("No Expected Time to compare");
	if (expected && logged > expected) {
		caption = __("{0} over {1} expected", [format.hours(logged - expected), format.hours(expected)]);
	} else if (expected) {
		caption = __("{0}% of {1} expected", [Math.round((logged / expected) * 100), format.hours(expected)]);
	}
	return {
		label: __("Hours Logged"),
		value: format.hours(logged),
		caption,
		onClick: () => actions.open_list("Timesheet", { docstatus: 1 }),
	};
}

function not_invoiced_card({ not_invoiced, not_invoiced_count, ordered, currency }) {
	return {
		label: __("Not Invoiced"),
		value: format.money(not_invoiced, currency),
		caption: not_invoiced
			? __("On {0} projects · of {1} ordered", [not_invoiced_count, format.money(ordered, currency)])
			: __("Every sales order fully billed"),
		onClick: () => actions.open_report(props.data.filters),
	};
}

function unbilled_card({ amount, hours, currency }) {
	return {
		label: __("Unbilled Time"),
		value: format.money(amount, currency),
		caption:
			hours == null
				? __("Billable time not invoiced")
				: __("{0} of billable time not invoiced", [format.hours(hours)]),
		onClick: () =>
			actions.open_list("Timesheet", {
				"Timesheet Detail.is_billable": 1,
				"Timesheet Detail.sales_invoice": ["is", "not set"],
				docstatus: 1,
			}),
	};
}

const COLUMNS = { 3: "lg:grid-cols-3", 5: "lg:grid-cols-5", 6: "lg:grid-cols-3 xl:grid-cols-6" };
</script>

<template>
	<div class="grid grid-cols-2 gap-4" :class="COLUMNS[cards.length] || 'lg:grid-cols-4'">
		<component
			:is="card.onClick ? 'button' : 'div'"
			v-for="card in cards"
			:key="card.label"
			:type="card.onClick ? 'button' : undefined"
			class="block rounded-lg text-start"
			:class="
				card.onClick &&
				'transition hover:bg-surface-gray-1 focus-visible:ring-2 focus-visible:ring-outline-gray-3'
			"
			@click="card.onClick?.()"
		>
			<NumberCard
				class="h-full"
				:title="card.label"
				:value="card.value"
				:color="card.color"
				:loading="card.loading"
			>
				<template v-if="card.caption" #caption>
					<span :class="card.caption_error ? 'text-ink-red-7' : 'text-ink-gray-5'">{{
						card.caption
					}}</span>
				</template>
			</NumberCard>
		</component>
	</div>
</template>
