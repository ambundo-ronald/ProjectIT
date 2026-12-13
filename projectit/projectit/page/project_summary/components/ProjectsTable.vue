<!-- One row per project: the sheet's tracker columns, read live from the ERP and Techy. -->
<script setup>
import { computed, ref } from "vue";
import { Badge, Button, TextInput } from "frappe-ui";
import { List, ListCell, ListHeader, ListHeaderCell, ListRow } from "frappe-ui/list";

import { useFormat } from "../format.js";
import { useActions } from "../host.js";

const props = defineProps({
	rows: { type: Array, default: null },
	currency: { type: String, default: null },
	filters: { type: Object, default: () => ({}) },
});

const __ = window.__;
const moment = window.moment;
const format = useFormat();
const actions = useActions();

const SHOWN = 50;
const search = ref("");
const STATUS_THEMES = { Open: "blue", Completed: "green", Cancelled: "gray" };

const filtered = computed(() => {
	const words = search.value.trim().toLowerCase();
	const rows = props.rows || [];
	const matched = words
		? rows.filter((row) =>
				[row.project, row.project_name, row.customer, row.technicians]
					.filter(Boolean)
					.some((value) => value.toLowerCase().includes(words))
		  )
		: rows;
	// what needs a look first: overdue tasks, then furthest past the end date
	return [...matched].sort(
		(a, b) => b.overdue_tasks - a.overdue_tasks || b.days_past_end - a.days_past_end
	);
});
const shown = computed(() => filtered.value.slice(0, SHOWN));

const money = (value) => (value == null ? "—" : format.money(value, props.currency));
const date_text = (value) => (value ? moment(value).format("D MMM YY") : "—");

function open_link(event, project) {
	if (event.metaKey || event.ctrlKey || event.shiftKey) return;
	event.preventDefault();
	actions.open_project(project);
}
</script>

<template>
	<section class="flex flex-col gap-3">
		<div class="flex flex-wrap items-end justify-between gap-2">
			<div>
				<div class="text-base font-semibold text-ink-gray-8">{{ __("Projects") }}</div>
				<div v-if="rows" class="mt-0.5 text-sm text-ink-gray-5">
					{{
						filtered.length > SHOWN
							? __("{0} of {1}, the ones that need a look first", [SHOWN, filtered.length])
							: __("{0} projects", [filtered.length])
					}}
				</div>
			</div>
			<div class="flex items-center gap-2">
				<TextInput v-model="search" size="sm" type="text" :placeholder="__('Search projects')" class="w-48" />
				<Button
					size="sm"
					variant="subtle"
					icon-right="lucide-arrow-up-right"
					:label="__('Project Tracker report')"
					@click="actions.open_report(filters)"
				/>
			</div>
		</div>

		<p v-if="!rows" class="text-sm text-ink-red-7">{{ __("Could not load projects") }}</p>
		<div v-else class="-mx-1 overflow-x-auto px-1">
			<div class="min-w-[1100px]">
				<List
					class="list-row-px-3"
					:columns="[
						'minmax(12rem,1fr)',
						'minmax(8rem,12rem)',
						'84px',
						'64px',
						'88px',
						'72px',
						'112px',
						'112px',
						'minmax(8rem,12rem)',
						'72px',
						'64px',
					]"
					:row-height="48"
				>
					<ListHeader>
						<ListHeaderCell>{{ __("Project") }}</ListHeaderCell>
						<ListHeaderCell>{{ __("Customer") }}</ListHeaderCell>
						<ListHeaderCell>{{ __("Status") }}</ListHeaderCell>
						<ListHeaderCell class="justify-end">{{ __("Done") }}</ListHeaderCell>
						<ListHeaderCell class="justify-end">{{ __("End Date") }}</ListHeaderCell>
						<ListHeaderCell class="justify-end">{{ __("Overdue") }}</ListHeaderCell>
						<ListHeaderCell class="justify-end">{{ __("Ordered") }}</ListHeaderCell>
						<ListHeaderCell class="justify-end">{{ __("Not Invoiced") }}</ListHeaderCell>
						<ListHeaderCell>{{ __("Technicians") }}</ListHeaderCell>
						<ListHeaderCell class="justify-end">{{ __("On Site") }}</ListHeaderCell>
						<ListHeaderCell class="justify-end">{{ __("Rating") }}</ListHeaderCell>
					</ListHeader>
					<ListRow
						v-for="row in shown"
						:key="row.project"
						:href="actions.project_link(row.project)"
						@click="open_link($event, row.project)"
					>
						<ListCell>
							<div class="min-w-0">
								<div class="truncate text-sm text-ink-gray-8">{{ row.project_name || row.project }}</div>
								<div class="truncate text-xs text-ink-gray-5">
									{{ row.project }}<template v-if="row.project_type"> · {{ row.project_type }}</template>
								</div>
							</div>
						</ListCell>
						<ListCell><span class="truncate text-sm text-ink-gray-7">{{ row.customer || "—" }}</span></ListCell>
						<ListCell>
							<Badge size="sm" :label="__(row.status)" :theme="STATUS_THEMES[row.status] || 'gray'" />
						</ListCell>
						<ListCell class="justify-end">
							<span class="text-sm tabular-nums text-ink-gray-8">{{ format.percent(row.percent_complete || 0) }}</span>
						</ListCell>
						<ListCell class="justify-end">
							<span
								class="text-sm tabular-nums"
								:class="row.days_past_end ? 'text-ink-amber-7' : 'text-ink-gray-8'"
								:title="row.days_past_end ? format.days_late(row.days_past_end) : ''"
								>{{ date_text(row.expected_end_date) }}</span
							>
						</ListCell>
						<ListCell class="justify-end">
							<span class="text-sm tabular-nums" :class="row.overdue_tasks ? 'text-ink-red-7' : 'text-ink-gray-5'">
								{{ row.overdue_tasks ? format.number(row.overdue_tasks) : "—" }}
							</span>
						</ListCell>
						<ListCell class="justify-end"><span class="text-sm tabular-nums text-ink-gray-8">{{ money(row.ordered) }}</span></ListCell>
						<ListCell class="justify-end"><span class="text-sm tabular-nums text-ink-gray-8">{{ money(row.not_invoiced) }}</span></ListCell>
						<ListCell><span class="truncate text-sm text-ink-gray-7" :title="row.technicians">{{ row.technicians || "—" }}</span></ListCell>
						<ListCell class="justify-end">
							<span class="text-sm tabular-nums text-ink-gray-8">{{ row.site_hours ? format.hours(row.site_hours) : "—" }}</span>
						</ListCell>
						<ListCell class="justify-end">
							<span class="text-sm tabular-nums text-ink-gray-8">{{ row.rating == null ? "—" : format.number(row.rating, 1) }}</span>
						</ListCell>
					</ListRow>
				</List>
			</div>
		</div>
	</section>
</template>
