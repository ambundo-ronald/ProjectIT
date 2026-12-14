<!--
  Adapted from ERPNext's Project Costing island (components/CostTrend.vue, v16, GPL-3.0). Across
  many projects one estimate line or forecast means little, so cost is drawn against what was
  billed instead.
-->
<script setup>
import { computed, ref } from "vue";
import { Button, Dialog, TabButtons, Tooltip } from "frappe-ui";
import { BarChart, ChartCard, LineChart } from "frappe-ui/charts";

import MonthlyTable from "./MonthlyTable.vue";
import { useFormat } from "./format.js";

const props = defineProps({
	view: { type: Object, required: true },
});

const __ = window.__;
const format = useFormat();

const mode = ref("cumulative");
const modes = [
	{ value: "cumulative", label: __("Cumulative") },
	{ value: "monthly", label: __("By month") },
];
const show_table = ref(false);

const monthly = computed(() =>
	props.view.months.map((row) => {
		const total = props.view.sources.reduce((sum, source) => sum + (row[source.key] || 0), 0);
		return { ...row, label: format.month(row.month), total, billed: row.billed || 0 };
	})
);

const cumulative = computed(() => {
	let cost = 0;
	let billed = 0;
	return monthly.value.map((row) => ({
		month: row.month,
		label: row.label,
		cost: (cost += row.total),
		billed: (billed += row.billed),
	}));
});

const series = {
	cost: { label: __("Cost") },
	total: { label: __("Cost") },
	billed: { label: __("Billed") },
};

const chart = computed(() =>
	mode.value === "cumulative"
		? { is: LineChart, data: cumulative.value, y: ["cost", "billed"] }
		: { is: BarChart, data: monthly.value, y: ["total", "billed"] }
);
</script>

<template>
	<ChartCard class="h-96">
		<component
			:is="chart.is"
			:key="mode"
			:title="__('Cost and billing over time')"
			:data="chart.data"
			x="label"
			:y="chart.y"
			:series-config="series"
			:y-axis="{ format: format.short, min: 0 }"
		>
			<template #actions>
				<div class="flex items-center gap-2">
					<TabButtons v-model="mode" :options="modes" size="sm" />
					<Tooltip :text="__('View by month')">
						<Button
							size="sm"
							variant="ghost"
							icon="lucide-table"
							:aria-label="__('View by month')"
							@click="show_table = true"
						/>
					</Tooltip>
				</div>
			</template>
		</component>

		<Dialog v-model:open="show_table" :title="__('Cost by month')" size="4xl">
			<MonthlyTable :view="view" :months="monthly" />
		</Dialog>
	</ChartCard>
</template>
