<!--
  One row per project with something booked or billed: the headline numbers of its own Costing
  tab (ERPNext's CostingSummary, v16, GPL-3.0). A row opens its project.
-->
<script setup>
import { computed, ref } from "vue";
import { Badge, TextInput } from "frappe-ui";
import { List, ListCell, ListHeader, ListHeaderCell, ListRow } from "frappe-ui/list";

import { useActions } from "../host.js";
import { HEALTH } from "./costing.js";
import { useFormat } from "./format.js";

const props = defineProps({
	view: { type: Object, required: true },
});

const __ = window.__;
const format = useFormat();
const actions = useActions();

const SHOWN = 50;
const search = ref("");
const sort = ref("cost");
const SORTS = {
	cost: (a, b) => b.cost - a.cost,
	margin: (a, b) => a.margin - b.margin,
	used: (a, b) => (b.used_percent ?? -1) - (a.used_percent ?? -1),
	billed: (a, b) => b.billed - a.billed,
};

const filtered = computed(() => {
	const words = search.value.trim().toLowerCase();
	const rows = props.view.projects;
	const matched = words
		? rows.filter((row) =>
				[row.project, row.project_name, row.customer]
					.filter(Boolean)
					.some((value) => value.toLowerCase().includes(words))
		  )
		: rows;
	return [...matched].sort(SORTS[sort.value]);
});
const shown = computed(() => filtered.value.slice(0, SHOWN));

const money = (row, value) => (value == null ? "—" : format.money(value, row.currency));
const header = (key, label) => ({ key, label, active: sort.value === key });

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
				<div class="text-base font-semibold text-ink-gray-8">{{ __("Costing by project") }}</div>
				<div class="mt-0.5 text-sm text-ink-gray-5">
					{{
						filtered.length > SHOWN
							? __("{0} of {1} projects", [SHOWN, filtered.length])
							: __("{0} projects with cost or billing", [filtered.length])
					}}
				</div>
			</div>
			<TextInput v-model="search" size="sm" type="text" :placeholder="__('Search projects')" class="w-48" />
		</div>

		<div class="-mx-1 overflow-x-auto px-1">
			<div class="min-w-[1000px]">
				<List
					class="list-row-px-3"
					:columns="[
						'minmax(12rem,1fr)',
						'64px',
						'120px',
						'120px',
						'72px',
						'120px',
						'120px',
						'72px',
						'104px',
					]"
					:row-height="48"
				>
					<ListHeader>
						<ListHeaderCell>{{ __("Project") }}</ListHeaderCell>
						<ListHeaderCell class="justify-end">{{ __("Done") }}</ListHeaderCell>
						<ListHeaderCell class="justify-end">
							<button
								class="text-end"
								:class="header('cost').active ? 'text-ink-gray-8' : ''"
								@click="sort = 'cost'"
							>
								{{ __("Cost to date") }}
							</button>
						</ListHeaderCell>
						<ListHeaderCell class="justify-end">{{ __("Estimate") }}</ListHeaderCell>
						<ListHeaderCell class="justify-end">
							<button :class="header('used').active ? 'text-ink-gray-8' : ''" @click="sort = 'used'">
								{{ __("Used") }}
							</button>
						</ListHeaderCell>
						<ListHeaderCell class="justify-end">
							<button :class="header('billed').active ? 'text-ink-gray-8' : ''" @click="sort = 'billed'">
								{{ __("Billed") }}
							</button>
						</ListHeaderCell>
						<ListHeaderCell class="justify-end">
							<button :class="header('margin').active ? 'text-ink-gray-8' : ''" @click="sort = 'margin'">
								{{ __("Gross margin") }}
							</button>
						</ListHeaderCell>
						<ListHeaderCell class="justify-end">{{ __("Margin") }}</ListHeaderCell>
						<ListHeaderCell>{{ __("Budget") }}</ListHeaderCell>
					</ListHeader>
					<ListRow
						v-for="row in shown"
						:key="row.project"
						:href="actions.project_link(row.project)"
						@click="open_link($event, row.project)"
					>
						<ListCell>
							<div class="min-w-0">
								<div class="truncate text-sm text-ink-gray-8">{{ row.project_name }}</div>
								<div class="truncate text-xs text-ink-gray-5">
									{{ row.project }}<template v-if="row.customer"> · {{ row.customer }}</template>
								</div>
							</div>
						</ListCell>
						<ListCell class="justify-end">
							<span class="text-sm tabular-nums text-ink-gray-7">{{ format.percent(row.percent_complete) }}</span>
						</ListCell>
						<ListCell class="justify-end">
							<span class="text-sm tabular-nums text-ink-gray-8">{{ money(row, row.cost) }}</span>
						</ListCell>
						<ListCell class="justify-end">
							<span class="text-sm tabular-nums text-ink-gray-7">{{ money(row, row.estimate) }}</span>
						</ListCell>
						<ListCell class="justify-end">
							<span
								class="text-sm tabular-nums"
								:class="row.used_percent > 100 ? 'text-ink-red-7' : 'text-ink-gray-7'"
								>{{ format.percent(row.used_percent) }}</span
							>
						</ListCell>
						<ListCell class="justify-end">
							<span class="text-sm tabular-nums text-ink-gray-8">{{ money(row, row.billed) }}</span>
						</ListCell>
						<ListCell class="justify-end">
							<span
								class="text-sm tabular-nums"
								:class="row.margin < 0 ? 'text-ink-red-7' : 'text-ink-gray-8'"
								>{{ money(row, row.margin) }}</span
							>
						</ListCell>
						<ListCell class="justify-end">
							<span class="text-sm tabular-nums text-ink-gray-7">{{ format.percent(row.margin_percent) }}</span>
						</ListCell>
						<ListCell>
							<Badge size="sm" :label="HEALTH[row.health]?.label" :theme="HEALTH[row.health]?.theme || 'gray'" />
						</ListCell>
					</ListRow>
				</List>
			</div>
		</div>
	</section>
</template>
