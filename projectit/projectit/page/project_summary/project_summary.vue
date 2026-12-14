<!--
  Project Summary: the Project form's Overview tab (ERPNext islands/src/project_overview, GPL-3.0),
  laid out for every project at once, with the tracker sheet's columns and Techy's field work; and
  its Costing tab (islands/src/project_costing), the same way.
-->
<script setup>
import { computed, onMounted, reactive, ref, watch } from "vue";
import { Button, Select, TabButtons, useCall } from "frappe-ui";
import { ChartCard, ChartContainer } from "frappe-ui/charts";
import { useHost } from "@framework/ui/island";

import AttentionList from "./components/AttentionList.vue";
import EmptyState from "./components/EmptyState.vue";
import PeopleCard from "./components/PeopleCard.vue";
import ProfitabilityCard from "./components/ProfitabilityCard.vue";
import ProgressChart from "./components/ProgressChart.vue";
import ProjectsTable from "./components/ProjectsTable.vue";
import StatCards from "./components/StatCards.vue";
import TaskDonut from "./components/TaskDonut.vue";
import TechyCard from "./components/TechyCard.vue";
import CostingTab from "./costing/CostingTab.vue";
import { createFormat, provideFormat } from "./format.js";
import { createActions, provideActions } from "./host.js";

const SUMMARY = "/api/v2/method/projectit.project_summary.get_project_summary";

const props = defineProps({
	route: { type: Array, default: () => [] },
	query: { type: Object, default: () => ({}) },
});
const emit = defineEmits(["title", "actions"]);

const __ = window.__;
const moment = window.moment;
const host = useHost();
provideFormat(createFormat(host));
const actions = createActions(host);
provideActions(actions);

const filters = reactive({ status: "Open", company: "", project_type: "" });
const params = () =>
	Object.fromEntries(Object.entries(filters).filter(([, value]) => value));

// a GET, as desk keeps its CSRF token where frappe-ui does not read it, and a read needs none
const call = useCall({ url: SUMMARY, method: "GET", immediate: false, params });
watch(filters, () => call.reload());

// Overview, or Costing for every project; a link can open Costing with ?tab=costing
const TABS = [
	{ value: "overview", label: __("Overview") },
	{ value: "costing", label: __("Costing") },
];
const tab = ref(props.query?.tab === "costing" ? "costing" : "overview");
const costing = ref(null);
const costing_as_of = ref(null);
const reload = () => (tab.value === "costing" ? costing.value?.reload() : call.reload());

const data = computed(() => call.data || null);
const failed = computed(() => Boolean(call.error || data.value?.errors?.summary));
const loading = computed(() => !failed.value && (call.loading || !data.value));
const report_filters = computed(() => params());

// keep the choices from the last good load, so a filter with no projects can still be changed
const options = ref({ statuses: ["All", "Open", "Completed", "Cancelled"], companies: [], project_types: [] });
watch(data, (value) => value?.options && (options.value = value.options));

const status_options = computed(() =>
	options.value.statuses.map((status) => ({
		label: status === "All" ? __("All statuses") : __(status),
		value: status,
	}))
);
const company_options = computed(() => [
	{ label: __("All companies"), value: "" },
	...options.value.companies.map((company) => ({ label: company, value: company })),
]);
const type_options = computed(() => [
	{ label: __("All project types"), value: "" },
	...options.value.project_types.map((type) => ({ label: type, value: type })),
]);

const as_of = computed(() => {
	const value = tab.value === "costing" ? costing_as_of.value : data.value?.as_of;
	return value ? __("Live as of {0}", [moment(value).format("HH:mm")]) : "";
});
const has_chart = computed(() => {
	const chart = data.value?.planned_vs_completed;
	return !chart || chart.points.length > 0;
});
const show_profitability = computed(() =>
	Boolean(data.value?.profitability || data.value?.errors?.profitability)
);

const PLACEHOLDERS = [
	__("Planned vs Completed"),
	__("Needs Attention"),
	__("Tasks by Status"),
	__("Open Tasks by Assignee"),
];

onMounted(() => {
	emit("title", __("Project Summary"));
	emit("actions", [
		{ label: __("Refresh"), icon: "lucide-refresh-cw", onClick: reload },
		{
			label: __("Project Tracker"),
			icon: "lucide-table",
			onClick: () => actions.open_report(report_filters.value),
		},
	]);
	call.reload();
});
</script>

<template>
	<!-- A page island fills a fixed-height box, so the page scrolls itself, as desk's own page islands do. -->
	<div class="h-full overflow-y-auto">
		<div class="mx-auto flex w-full max-w-6xl flex-col gap-5 px-5 pb-8 pt-4" :aria-busy="loading">
			<div class="flex flex-wrap items-center gap-2">
				<TabButtons v-model="tab" :options="TABS" size="sm" />
				<Select v-model="filters.status" size="sm" class="w-40" :options="status_options" />
				<Select
					v-if="options.companies.length > 1"
					v-model="filters.company"
					size="sm"
					class="w-48"
					:options="company_options"
				/>
				<Select
					v-if="options.project_types.length"
					v-model="filters.project_type"
					size="sm"
					class="w-44"
					:options="type_options"
				/>
				<span class="ms-auto text-sm text-ink-gray-5">{{ as_of }}</span>
				<Button
					size="sm"
					variant="ghost"
					icon="lucide-refresh-cw"
					:aria-label="__('Refresh')"
					:loading="tab === 'overview' && call.loading"
					@click="reload"
				/>
			</div>

			<CostingTab
				v-if="tab === 'costing'"
				ref="costing"
				:filters="filters"
				@loaded="costing_as_of = $event"
			/>

			<template v-else-if="loading || failed">
				<StatCards :data="null" :loading="loading" />
				<div class="grid grid-cols-[repeat(auto-fit,minmax(min(100%,320px),1fr))] gap-4">
					<ChartCard v-for="title in PLACEHOLDERS" :key="title" class="h-[220px]">
						<ChartContainer
							:title="title"
							:loading="loading"
							:error="loading ? null : __('Could not load projects')"
						>
							<template #error>
								<span class="text-sm-medium text-ink-red-7">{{ __("Could not load projects") }}</span>
							</template>
						</ChartContainer>
					</ChartCard>
				</div>
				<div v-if="failed" class="flex items-center gap-3 text-sm text-ink-gray-6">
					<span>{{ __("Could not load the summary.") }}</span>
					<Button size="sm" :label="__('Retry')" @click="reload" />
				</div>
			</template>

			<EmptyState
				v-else-if="!data.summary.has_projects"
				icon="lucide-folder-kanban"
				:title="__('No projects match')"
				:description="__('Change the filters above, or open the Project list to add one.')"
				:actions="[{ label: __('View Projects'), onClick: () => actions.open_list('Project') }]"
			/>

			<template v-else>
				<StatCards :data="data" />

				<template v-if="data.summary.has_tasks">
					<div
						v-if="has_chart"
						class="grid grid-cols-[repeat(auto-fit,minmax(min(100%,320px),1fr))] gap-4"
					>
						<ProgressChart :chart="data.planned_vs_completed" />
						<TaskDonut :breakdown="data.tasks_by_status" />
					</div>
					<AttentionList :list="data.needs_attention" />
					<div class="grid grid-cols-[repeat(auto-fit,minmax(min(100%,320px),1fr))] gap-4">
						<TaskDonut v-if="!has_chart" :breakdown="data.tasks_by_status" />
						<PeopleCard :workload="data.workload" />
						<ProfitabilityCard
							v-if="show_profitability"
							:profitability="data.profitability"
							:filters="report_filters"
						/>
					</div>
				</template>
				<template v-else>
					<ProfitabilityCard
						v-if="show_profitability"
						:profitability="data.profitability"
						:filters="report_filters"
					/>
				</template>

				<TechyCard v-if="data.techy" :techy="data.techy" :projects="data.summary.projects || []" />

				<ProjectsTable
					:rows="data.project_table"
					:currency="data.profitability?.currency"
					:filters="report_filters"
				/>
			</template>
		</div>
	</div>
</template>
