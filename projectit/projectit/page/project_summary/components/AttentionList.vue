<!-- Adapted from ERPNext's Project Overview island (AttentionList.vue, GPL-3.0), with a Project column. -->
<script setup>
import { computed } from "vue";
import { Badge, Button } from "frappe-ui";
import { List, ListCell, ListHeader, ListHeaderCell, ListRow } from "frappe-ui/list";

import AssigneeStack from "./AssigneeStack.vue";
import { useActions } from "../host.js";

const props = defineProps({
	list: { type: Object, default: null },
});

const __ = window.__;
const moment = window.moment;
const actions = useActions();

// frappe-ui badges have no orange
const REASONS = {
	Overdue: { label: __("Overdue"), theme: "red" },
	Blocked: { label: __("Blocked"), theme: "amber" },
	Unassigned: { label: __("Unassigned"), theme: "gray" },
	"Due Soon": { label: __("Due Soon"), theme: "blue" },
};
const badge = (reason) => REASONS[reason] || { label: __(reason), theme: "gray" };

const subtitle = computed(
	() =>
		props.list &&
		__("{0} tasks overdue, blocked, unassigned, or due in the next {1} days", [
			props.list.total,
			props.list.due_soon_days,
		])
);

const due_text = (due_date) => {
	if (!due_date) return "";
	const due = moment(due_date);
	return due.format(due.year() === moment().year() ? "D MMM" : "D MMM YYYY");
};
const delay_text = (days) => {
	if (!days) return "";
	return days === 1 ? __("1 day") : __("{0} days", [days]);
};

// leave modifier clicks to the browser, so they open a new tab
function open_link(event, task) {
	if (event.metaKey || event.ctrlKey || event.shiftKey) return;
	event.preventDefault();
	actions.open_task(task);
}
</script>

<template>
	<section v-if="list?.total !== 0" class="flex flex-col gap-3">
		<div class="flex items-end justify-between gap-2">
			<div class="min-w-0">
				<div class="text-base font-semibold text-ink-gray-8">{{ __("Needs Attention") }}</div>
				<div v-if="list" class="mt-0.5 text-sm text-ink-gray-5">{{ subtitle }}</div>
			</div>
			<Button
				v-if="list"
				size="sm"
				variant="ghost"
				icon-right="lucide-arrow-up-right"
				:label="__('Task List')"
				@click="actions.open_list('Task', { name: ['in', list.names] })"
			/>
		</div>

		<p v-if="!list" class="text-sm text-ink-red-7">{{ __("Could not load tasks") }}</p>
		<div v-else class="-mx-1 overflow-x-auto px-1">
			<div class="min-w-[760px]">
				<List
					class="list-row-px-3"
					:columns="['minmax(10rem,1fr)', 'minmax(8rem,14rem)', '104px', '112px', '80px', '80px']"
					:row-height="44"
				>
					<ListHeader>
						<ListHeaderCell>{{ __("Task") }}</ListHeaderCell>
						<ListHeaderCell>{{ __("Project") }}</ListHeaderCell>
						<ListHeaderCell>{{ __("Reason") }}</ListHeaderCell>
						<ListHeaderCell>{{ __("Assigned To") }}</ListHeaderCell>
						<ListHeaderCell class="justify-end">{{ __("Due Date") }}</ListHeaderCell>
						<ListHeaderCell class="justify-end">{{ __("Delayed By") }}</ListHeaderCell>
					</ListHeader>
					<ListRow
						v-for="row in list.tasks"
						:key="row.task"
						:href="actions.task_link(row.task)"
						@click="open_link($event, row.task)"
					>
						<ListCell>
							<span class="truncate text-sm text-ink-gray-8">{{ row.subject }}</span>
						</ListCell>
						<ListCell>
							<span class="truncate text-sm text-ink-gray-6" :title="row.project">{{
								row.project_name
							}}</span>
						</ListCell>
						<ListCell>
							<Badge size="sm" :label="badge(row.reason).label" :theme="badge(row.reason).theme" />
						</ListCell>
						<ListCell>
							<AssigneeStack :users="row.assigned_to" />
						</ListCell>
						<ListCell class="justify-end">
							<span class="text-sm tabular-nums text-ink-gray-8">{{ due_text(row.due_date) }}</span>
						</ListCell>
						<ListCell class="justify-end">
							<span class="text-sm tabular-nums text-ink-gray-8">{{ delay_text(row.days_late) }}</span>
						</ListCell>
					</ListRow>
				</List>
			</div>
		</div>
	</section>
</template>
