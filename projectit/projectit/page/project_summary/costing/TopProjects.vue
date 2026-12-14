<!--
  The projects that cost the most, in the style of ERPNext's Top cost drivers card
  (islands/src/project_costing/components/CostDrivers.vue, v16, GPL-3.0).
-->
<script setup>
import { computed } from "vue";
import { BarChart, ChartCard } from "frappe-ui/charts";

import { useFormat } from "./format.js";

const props = defineProps({
	view: { type: Object, required: true },
});

const __ = window.__;
const format = useFormat();

const LIMIT = 10;

const rows = computed(() =>
	props.view.projects
		.filter((row) => row.cost > 0)
		.slice(0, LIMIT)
		.map((row) => ({ name: row.project_name, cost: row.cost, billed: row.billed }))
);
</script>

<template>
	<ChartCard class="h-96">
		<BarChart
			:title="__('Top projects by cost')"
			:data="rows"
			x="name"
			:y="['cost', 'billed']"
			horizontal
			:series-config="{ cost: { label: __('Cost') }, billed: { label: __('Billed') } }"
			:y-axis="{ format: format.short, min: 0 }"
		/>
	</ChartCard>
</template>
