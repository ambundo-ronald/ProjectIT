<!-- Adapted from ERPNext's Project Overview island (PeopleCard.vue, GPL-3.0), across projects. -->
<script setup>
import { computed, ref } from "vue";
import { Avatar, ItemListRow } from "frappe-ui";
import { ChartCard, ChartContainer } from "frappe-ui/charts";

import EmptyState from "./EmptyState.vue";
import InfoTip from "./InfoTip.vue";
import { avatarTheme } from "../colors.js";
import { person, useActions } from "../host.js";

const MAX_ROWS = 6;

const props = defineProps({
	workload: { type: Object, default: null },
});

const __ = window.__;
const actions = useActions();

const info = __(
	"A task shared by several people counts for each of them. Group tasks are left out, as their subtasks carry the work."
);

const people = computed(() => {
	let rows = props.workload?.rows || [];
	if (rows.length > MAX_ROWS) {
		const unassigned = rows.find((row) => !row.user);
		rows = unassigned ? [...rows.slice(0, MAX_ROWS - 1), unassigned] : rows.slice(0, MAX_ROWS);
	}
	return rows.map((row) => ({ row, ...(row.user ? person(row.user) : {}) }));
});
const active = ref(null);
</script>

<template>
	<ChartCard class="min-h-[220px]">
		<ChartContainer
			:title="__('Open Tasks by Assignee')"
			:error="workload ? null : __('Could not load tasks')"
			:empty="Boolean(workload) && !people.length"
		>
			<template #title-suffix><InfoTip :text="info" /></template>
			<template #error>
				<span class="text-sm-medium text-ink-red-7">{{ __("Could not load tasks") }}</span>
			</template>
			<template #empty>
				<EmptyState icon="lucide-users" :title="__('No open tasks')" />
			</template>

			<div class="-mx-2.5 flex flex-col">
				<ItemListRow
					v-for="(item, index) in people"
					:key="item.user || 'unassigned'"
					as="button"
					type="button"
					size="md"
					class="text-start focus-visible:outline-none"
					:active="active === index"
					@mouseenter="active = index"
					@mouseleave="active = null"
					@focus="active = index"
					@blur="active = null"
					@click="actions.open_list('Task', { name: ['in', item.row.tasks] })"
				>
					<template #prefix>
						<Avatar
							v-if="item.user"
							size="lg"
							:label="item.fullname"
							:image="item.image"
							:theme="avatarTheme(item.fullname)"
						/>
						<span
							v-else
							class="flex size-7 items-center justify-center rounded-full border border-dashed border-outline-gray-4 text-base text-ink-gray-5"
							:title="__('Unassigned')"
							aria-hidden="true"
						>
							?
						</span>
					</template>
					<span class="block truncate" :class="item.user ? 'text-ink-gray-8' : 'text-ink-gray-5'">
						{{ item.user ? item.fullname : __("Unassigned") }}
					</span>
					<span class="block text-sm text-ink-gray-5">
						{{ __("{0} open on {1} projects", [item.row.open, item.row.projects]) }}
						<template v-if="item.row.overdue">
							· <span class="text-ink-red-7">{{ __("{0} overdue", [item.row.overdue]) }}</span>
						</template>
					</span>
				</ItemListRow>
			</div>
		</ChartContainer>
	</ChartCard>
</template>
