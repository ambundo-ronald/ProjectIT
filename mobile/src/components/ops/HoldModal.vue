<template>
  <Modal :model-value="modelValue" title="Put on hold" :subtitle="subtitle" @update:model-value="emit('update:modelValue', $event)">
    <form id="hold-form" class="space-y-4" @submit.prevent="confirm">
      <div>
        <label class="label" for="hold-reason">Why is it on hold?</label>
        <textarea id="hold-reason" v-model="reason" rows="3" maxlength="1000" required class="input" placeholder="e.g. Waiting for a spare part from the supplier" />
        <div class="mt-2 flex flex-wrap gap-2">
          <button v-for="r in QUICK" :key="r" type="button" class="rounded-full border border-gray-200 px-3 py-1 text-sm hover:border-brand-300 hover:bg-brand-50" @click="reason = r">{{ r }}</button>
        </div>
      </div>
      <div v-if="canNotify">
        <span class="label">Tell someone <span class="font-normal text-gray-500">(optional)</span></span>
        <PeoplePicker v-model="notify" placeholder="Search people to message" />
        <p class="mt-1 text-xs text-gray-500">They get the reason as a direct message in chat.</p>
      </div>
      <p v-if="timer" class="flex items-start gap-2 rounded-lg bg-gray-50 px-3 py-2 text-sm text-gray-600">
        <FeatherIcon name="pause-circle" class="mt-0.5 h-4 w-4 shrink-0" />The timer pauses now and carries on when the job is resumed.
      </p>
    </form>
    <template #footer>
      <button type="button" class="btn btn-secondary" @click="emit('update:modelValue', false)">Cancel</button>
      <button form="hold-form" class="btn btn-primary" :disabled="busy || !reason.trim()"><FeatherIcon name="pause" class="h-4 w-4" />Put on hold</button>
    </template>
  </Modal>
</template>
<script setup>
import { ref, watch } from 'vue'
import { FeatherIcon } from 'frappe-ui'
import Modal from './Modal.vue'
import PeoplePicker from './PeoplePicker.vue'

const props = defineProps({
  modelValue: Boolean,
  subtitle: String,
  // Contractors cannot message our staff in chat.
  canNotify: { type: Boolean, default: true },
  // A clock is running on the job.
  timer: Boolean,
  busy: Boolean,
})
const emit = defineEmits(['update:modelValue', 'confirm'])
const QUICK = ['Waiting for parts', 'Waiting for the customer', 'No access to the site', 'Needs another technician']
const reason = ref('')
const notify = ref([])

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    reason.value = ''
    notify.value = []
  },
)
function confirm() {
  if (!reason.value.trim()) return
  emit('confirm', { reason: reason.value.trim(), notify: [...notify.value] })
}
</script>
