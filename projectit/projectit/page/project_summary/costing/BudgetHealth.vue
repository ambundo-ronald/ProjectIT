<!--
  Budget health across projects, using the health ERPNext's Costing tab gives each project
  (CostingSummary.health, v16, GPL-3.0): over budget, at risk, on budget, or no estimate. The
  projects over or at risk are listed, worst first, each opening its own project.
-->
<script setup>
import { computed } from "vue";
import { Badge } from "frappe-ui";
import { ChartCard, ChartContainer } from "frappe-ui/charts";

import InfoTip from "../components/InfoTip.vue";
import { useActions } from "../host.js";
import { HEALTH } from "./costing.js";
import { useFormat } from "./format.js";

const props = defineProps({
	view: { type: Object, required: true },
});

const __ = window.__;
const format = useFormat();
const actions = useActions();

const LIMIT = 6;
const info = __(
	"Cost and forecast against each project's Estimated Cost. Forecast: cost to date ÷ % complete. At risk: forecast more than 5% past the estimate."
);
const ORDER = ["over", "risk", "ok", "none"];

const counts = computed(() =>
	ORDER.map((key) => ({ key, ...HEALTH[key], count: props.view.health?.[key] || 0 }))
);
const flagged = computed(() =>
	props.view.projects
		.filter((row) => row.health === "over" || row.health === "risk")
		.sort((a, b) => (b.forecast - b.estimate) / b.estimate - (a.forecast - a.estimate) / a.estimate)
		.slice(0, LIMIT)
);
const caption = (row) =>
	__("{0} of {1} · forecast {2}", [
		format.short(row.cost, row.currency),
		format.short(row.estimate, row.currency),
		format.short(row.forecast, row.currency),
	]);

function open_link(event, project) {
	if (event.metaKey || event.ctrlKey || event.shiftKey) return;
	event.preventDefault();
	actions.open_project(project);
}
</script>

<template>
	<ChartCard class="h-96">
		<ChartContainer :title="__('Budget health')">
			<template #title-suffix><InfoTip :text="info" /></template>
			<div class="flex h-full flex-col gap-4 overflow-y-auto">
				<div class="grid grid-cols-4 gap-2">
					<div v-for="item in counts" :key="item.key" class="rounded bg-surface-gray-1 px-3 py-2">
						<div class="text-xl font-semibold tabular-nums text-ink-gray-8">{{ item.count }}</div>
						<div class="truncate text-xs text-ink-gray-5">{{ item.label }}</div>
					</div>
				</div>
				<div v-if="flagged.length" class="flex flex-col divide-y divide-outline-gray-1">
					<a
						v-for="row in flagged"
						:key="row.project"
						:href="actions.project_link(row.project)"
						class="flex items-center justify-between gap-3 py-2 hover:bg-surface-gray-1"
						@click="open_link($event, row.project)"
					>
						<div class="min-w-0">
							<div class="truncate text-sm text-ink-gray-8">{{ row.project_name }}</div>
							<div class="truncate text-xs text-ink-gray-5">{{ caption(row) }}</div>
						</div>
						<Badge size="sm" :label="HEALTH[row.health].label" :theme="HEALTH[row.health].theme" />
					</a>
				</div>
				<p v-else class="text-sm text-ink-gray-5">
					{{
						counts.slice(0, 3).some((item) => item.count)
							? __("Every project with an estimate is on budget.")
							: __("Add an Estimated Cost to a project to track it against its budget here.")
					}}
				</p>
			</div>
		</ChartContainer>
	</ChartCard>
</template>
