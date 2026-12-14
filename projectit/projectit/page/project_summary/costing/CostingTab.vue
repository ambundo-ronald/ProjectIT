<!--
  The Costing tab of Project Summary: the Project form's Costing tab (ERPNext
  islands/src/project_costing, v16, GPL-3.0), laid out for every project the filters match.
-->
<script setup>
import { computed, onMounted, watch } from "vue";
import { Alert, Button, useCall } from "frappe-ui";
import { ChartCard, ChartContainer } from "frappe-ui/charts";
import { useHost } from "@framework/ui/island";

import EmptyState from "../components/EmptyState.vue";
import { useActions } from "../host.js";
import BudgetHealth from "./BudgetHealth.vue";
import CostBreakdown from "./CostBreakdown.vue";
import CostingTable from "./CostingTable.vue";
import CostTrend from "./CostTrend.vue";
import KpiCards from "./KpiCards.vue";
import TopProjects from "./TopProjects.vue";
import { toView } from "./costing.js";
import { createFormat, provideFormat } from "./format.js";
import { kpisFor } from "./kpis.js";

const COSTING = "/api/v2/method/projectit.project_costing_summary.get_project_costing_summary";

const props = defineProps({
	// the dashboard's filters: status, company, project_type
	filters: { type: Object, required: true },
});
const emit = defineEmits(["loaded"]);

const __ = window.__;
const host = useHost();
const actions = useActions();

const params = () => Object.fromEntries(Object.entries(props.filters).filter(([, value]) => value));
// a GET, as desk keeps its CSRF token where frappe-ui does not read it, and a read needs none
const call = useCall({ url: COSTING, method: "GET", immediate: false, params });
const reload = () => call.reload();
watch(() => props.filters, reload, { deep: true });
defineExpose({ reload });

const data = computed(() => call.data || null);
watch(data, (value) => value && emit("loaded", value.as_of));
const format = createFormat(host, () => data.value?.currency);
provideFormat(format);

const failed = computed(() => Boolean(call.error || data.value?.errors?.summary));
const loading = computed(() => !failed.value && (call.loading || !data.value));
const view = computed(() => (data.value?.summary ? toView(data.value) : null));
const mixed = computed(() => Boolean(view.value?.mixed_currency));
const kpis = computed(() => (view.value && !mixed.value ? kpisFor(view.value, format) : []));
const has_cost = computed(() => view.value?.sources?.some((source) => source.amount > 0));

// What the user's permissions leave out, for one quiet note at the foot, as on the Costing tab.
const hidden = computed(() => {
	const access = view.value?.access;
	if (!access) return [];
	const list = [];
	if (!access.timesheets) list.push(__("timesheets"));
	if (!access.purchases) list.push(__("purchase invoices"));
	if (!access.materials) list.push(__("stock consumption"));
	if (!access.invoices) list.push(__("sales invoices"));
	return list;
});

const PLACEHOLDERS = [__("Cost by source"), __("Cost and billing over time"), __("Budget health")];

onMounted(reload);
</script>

<template>
	<div class="flex flex-col gap-5" :aria-busy="loading">
		<template v-if="loading || failed">
			<div class="grid grid-cols-[repeat(auto-fit,minmax(min(100%,320px),1fr))] gap-4">
				<ChartCard v-for="title in PLACEHOLDERS" :key="title" class="h-[220px]">
					<ChartContainer
						:title="title"
						:loading="loading"
						:error="loading ? null : __('Could not load costing')"
					>
						<template #error>
							<span class="text-sm-medium text-ink-red-7">{{ __("Could not load costing") }}</span>
						</template>
					</ChartContainer>
				</ChartCard>
			</div>
			<div v-if="failed" class="flex items-center gap-3 text-sm text-ink-gray-6">
				<span>{{ __("Could not load the costing.") }}</span>
				<Button size="sm" :label="__('Retry')" @click="reload" />
			</div>
		</template>

		<EmptyState
			v-else-if="!data.has_projects"
			icon="lucide-folder-kanban"
			:title="__('No projects match')"
			:description="__('Change the filters above, or open the Project list to add one.')"
			:actions="[{ label: __('View Projects'), onClick: () => actions.open_list('Project') }]"
		/>

		<EmptyState
			v-else-if="!view.with_activity"
			icon="lucide-wallet"
			:title="__('Nothing booked or billed yet')"
			:description="
				__('Costs show here once timesheets, purchase invoices, stock or sales invoices name these projects.')
			"
		/>

		<template v-else>
			<Alert
				v-if="mixed"
				theme="yellow"
				:title="__('These projects are in more than one currency. Pick a company above to add up their costs.')"
			/>
			<template v-else>
				<KpiCards :items="kpis" />
				<div
					v-if="has_cost"
					class="grid grid-cols-[repeat(auto-fit,minmax(min(100%,380px),1fr))] gap-4"
				>
					<CostBreakdown :view="view" />
					<CostTrend :view="view" />
				</div>
			</template>
			<div class="grid grid-cols-[repeat(auto-fit,minmax(min(100%,380px),1fr))] gap-4">
				<BudgetHealth :view="view" />
				<TopProjects v-if="has_cost" :view="view" />
			</div>
			<CostingTable :view="view" />
			<p v-if="hidden.length" class="text-sm text-ink-gray-5">
				{{ __("Totals include everything. Your role can't open {0}.", [hidden.join(", ")]) }}
			</p>
		</template>
	</div>
</template>
