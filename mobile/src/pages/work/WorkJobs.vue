<template>
  <div class="space-y-4">
    <div class="segmented w-full" role="tablist" aria-label="Jobs">
      <button v-for="v in views" :key="v.key" type="button" role="tab" class="flex-1" :aria-selected="view === v.key" :aria-pressed="view === v.key" @click="setView(v.key)">{{ v.label }}</button>
    </div>

    <p v-if="error" role="alert" class="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{{ error }}</p>
    <div v-if="loading && !rows.length" class="space-y-3" aria-busy="true">
      <div v-for="i in 3" :key="i" class="h-24 animate-pulse rounded-xl bg-gray-200/70" />
    </div>

    <template v-else>
      <ul v-if="rows.length" class="space-y-2.5">
        <li v-for="j in rows" :key="j.name">
          <router-link :to="{ name: 'WorkJob', params: { name: j.name } }" class="card block p-4 transition hover:border-gray-300">
            <div class="flex items-start gap-3">
              <span class="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-xl" :class="j.status === 'Completed' ? 'bg-green-50 text-green-700' : 'bg-brand-50 text-brand-700'"><FeatherIcon :name="j.status === 'Completed' ? 'check' : 'tool'" class="h-5 w-5" /></span>
              <span class="min-w-0 flex-1">
                <span class="block font-semibold leading-snug text-gray-900">{{ j.subject }}</span>
                <span class="mt-0.5 block truncate text-sm text-gray-500">{{ [j.equipment?.equipment_name || j.asset_name, j.custom_location, j.project].filter(Boolean).join(' · ') || j.name }}</span>
                <span class="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                  <StatusPill :status="isOverdue(j) ? 'Overdue' : displayStatus(j)" />
                  <PriorityFlag :priority="j.priority" />
                  <span v-if="j.exp_end_date" class="inline-flex items-center gap-1" :class="isOverdue(j) ? 'font-semibold text-red-600' : 'text-gray-500'"><FeatherIcon name="calendar" class="h-3 w-3" />Due {{ formatDate(j.exp_end_date) }}</span>
                  <AvatarStack v-if="j.assignees?.length" :people="j.assignees" :max="3" />
                </span>
              </span>
              <FeatherIcon name="chevron-right" class="mt-3 h-4 w-4 shrink-0 text-gray-400" />
            </div>
          </router-link>
        </li>
      </ul>
      <EmptyState v-else :icon="view === 'done' ? 'check-circle' : 'tool'" :title="view === 'done' ? 'Nothing done yet' : 'No jobs assigned to you'" :text="view === 'done' ? 'Jobs a manager has completed show here.' : 'Work orders assigned to you show here, with or without a project.'" />
    </template>
  </div>
</template>
<script setup>
// Techy Work: the work orders assigned to the signed-in technician, for people who do not use Techy Ops.
// Opening one uses the same work order screen as Techy Ops (projectit.work_orders), whose rules decide what they may do.
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { FeatherIcon } from 'frappe-ui'
import EmptyState from '@/components/ops/EmptyState.vue'
import StatusPill from '@/components/ops/StatusPill.vue'
import PriorityFlag from '@/components/ops/PriorityFlag.vue'
import AvatarStack from '@/components/ops/AvatarStack.vue'
import { api, formatDate, displayStatus, isOverdue } from '@/data/ops'

const route = useRoute()
const router = useRouter()
const views = [{ key: 'active', label: 'Active' }, { key: 'done', label: 'Done' }]
const view = ref(route.query.view === 'done' ? 'done' : 'active')
const rows = ref([])
const loading = ref(false)
const error = ref('')

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await api('projectit.work_orders.list_work_orders', { scope: 'mine', status: view.value === 'done' ? 'Completed' : 'Active', page_length: 100 })
    rows.value = data.work_orders
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
function setView(key) {
  view.value = key
  router.replace({ query: { ...route.query, view: key } })
  load()
}
onMounted(() => {
  load()
  window.addEventListener('techy-synced', load)
})
onBeforeUnmount(() => window.removeEventListener('techy-synced', load))
</script>
