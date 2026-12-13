<!-- Field work from Techy: site visits, technicians on site, work orders and ratings. -->
<script setup>
import { computed } from "vue";
import { Avatar } from "frappe-ui";
import { ChartCard, ChartContainer } from "frappe-ui/charts";

import EmptyState from "./EmptyState.vue";
import InfoTip from "./InfoTip.vue";
import { avatarTheme } from "../colors.js";
import { useFormat } from "../format.js";
import { useActions } from "../host.js";

const props = defineProps({
	techy: { type: Object, default: null },
	projects: { type: Array, default: () => [] },
});

const __ = window.__;
const moment = window.moment;
const format = useFormat();
const actions = useActions();

const info = __(
	"From the Techy app: GPS check-ins and check-outs on site, and work orders on these projects. Visits flagged far were checked in away from the project's site location."
);

const visits = computed(() => props.techy?.visits);
const orders = computed(() => props.techy?.work_orders);
const timers = computed(() => props.techy?.timers);
const nothing = computed(() => !visits.value?.total && !orders.value?.total);
const project_filter = () => (props.projects.length ? { project: ["in", props.projects] } : {});

const tiles = computed(() => {
	const list = [];
	if (visits.value) {
		list.push(
			{
				label: __("Site visits this week"),
				value: format.number(visits.value.this_week),
				onClick: () =>
					actions.open_list("Techy Site Visit", {
						...project_filter(),
						check_in_at: [">=", moment().startOf("isoWeek").format("YYYY-MM-DD")],
					}),
			},
			{
				label: __("Hours on site this month"),
				value: format.hours(visits.value.hours_this_month),
				note: __("{0} technicians", [visits.value.technicians_this_month]),
			}
		);
	}
	if (orders.value) {
		list.push(
			{
				label: __("Open work orders"),
				value: format.number(orders.value.open),
				note: timers.value?.running ? __("{0} timers running", [timers.value.running]) : "",
				onClick: orders.value.open
					? () => actions.open_list("Task", { name: ["in", orders.value.open_names] })
					: null,
			},
			{
				label: __("Customer rating"),
				value: orders.value.rating == null ? "—" : `${format.number(orders.value.rating, 1)} / 5`,
				note: orders.value.rated ? __("from {0} jobs", [orders.value.rated]) : __("No ratings yet"),
			}
		);
	}
	return list;
});
</script>

<template>
	<ChartCard class="min-h-[220px]">
		<ChartContainer :title="__('Field Work')" :empty="Boolean(techy) && nothing">
			<template #title-suffix><InfoTip :text="info" /></template>
			<template #empty>
				<EmptyState
					icon="lucide-map-pin"
					:title="__('No field work recorded yet')"
					:description="
						__(
							'Site visits, hours on site and job ratings show here once technicians check in with the Techy app on these projects.'
						)
					"
				/>
			</template>

			<div class="flex flex-col gap-4">
				<div class="grid grid-cols-2 gap-3 md:grid-cols-4">
					<component
						:is="tile.onClick ? 'button' : 'div'"
						v-for="tile in tiles"
						:key="tile.label"
						:type="tile.onClick ? 'button' : undefined"
						class="rounded-md bg-surface-gray-1 p-3 text-start"
						:class="tile.onClick && 'transition hover:bg-surface-gray-2'"
						@click="tile.onClick?.()"
					>
						<div class="text-sm text-ink-gray-5">{{ tile.label }}</div>
						<div class="mt-1 text-xl font-semibold tabular-nums text-ink-gray-9">{{ tile.value }}</div>
						<div v-if="tile.note" class="mt-0.5 text-xs text-ink-gray-5">{{ tile.note }}</div>
					</component>
				</div>

				<div v-if="visits?.on_site_count" class="flex flex-col gap-2">
					<div class="text-sm font-medium text-ink-gray-7">
						{{ __("On site now ({0})", [visits.on_site_count]) }}
					</div>
					<div class="flex flex-wrap gap-3">
						<button
							v-for="visit in visits.on_site"
							:key="visit.user + visit.project"
							type="button"
							class="flex items-center gap-2 rounded-md px-2 py-1 hover:bg-surface-gray-2"
							@click="actions.open_project(visit.project)"
						>
							<Avatar size="sm" :label="visit.full_name || visit.user" :theme="avatarTheme(visit.full_name || visit.user)" />
							<span class="text-sm text-ink-gray-8">{{ visit.full_name || visit.user }}</span>
							<span class="text-xs text-ink-gray-5">
								{{ visit.project }} · {{ __("since {0}", [moment(visit.check_in_at).format("HH:mm")]) }}
							</span>
						</button>
					</div>
				</div>
			</div>
		</ChartContainer>
	</ChartCard>
</template>
