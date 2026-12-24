<template>
  <Modal :model-value="modelValue" title="Customer sign-off" :subtitle="cannot ? 'Say why the customer could not sign.' : 'Hand the phone to the customer to sign for the work.'" size="md" @update:model-value="emit('update:modelValue', $event)">
    <form id="signoff-form" class="space-y-4" @submit.prevent="save">
      <template v-if="!cannot">
        <div>
          <label class="label" for="signoff-name">Customer's name</label>
          <input id="signoff-name" v-model="name" required maxlength="140" autocomplete="off" class="input" placeholder="Who is signing" />
        </div>
        <div class="palette-light relative overflow-hidden rounded-xl border-2 border-dashed border-gray-300 bg-panel">
          <canvas
            ref="canvas"
            class="block h-48 w-full touch-none"
            aria-label="Signature area. The customer draws their signature with a finger, pen or mouse."
            role="img"
            @pointerdown="down"
            @pointermove="move"
            @pointerup="up"
            @pointerleave="up"
            @pointercancel="up"
          />
          <span class="pointer-events-none absolute inset-x-6 bottom-10 border-b border-gray-300" />
          <span v-if="empty" class="pointer-events-none absolute inset-0 flex items-center justify-center text-sm text-gray-400">Customer signs here</span>
        </div>
        <p class="text-xs text-gray-500">By signing, the customer confirms the work was done. The signature goes on the service report.</p>
      </template>
      <div v-else>
        <label class="label" for="signoff-reason">Why couldn't they sign?</label>
        <textarea id="signoff-reason" v-model="reason" rows="3" maxlength="500" required class="input" placeholder="e.g. Nobody was on site; the guard let us in" />
      </div>
      <button type="button" class="text-sm font-medium text-brand-700 hover:underline" @click="toggle">{{ cannot ? 'The customer can sign after all' : "The customer can't sign" }}</button>
      <p v-if="error" role="alert" class="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{{ error }}</p>
    </form>
    <template #footer>
      <button v-if="!cannot" type="button" class="btn btn-ghost mr-auto" :disabled="empty" @click="clear"><FeatherIcon name="rotate-ccw" class="h-4 w-4" />Clear</button>
      <button type="button" class="btn btn-secondary" @click="emit('update:modelValue', false)">Cancel</button>
      <button form="signoff-form" class="btn btn-primary" :disabled="busy || (cannot ? !reason.trim() : empty || !name.trim())"><FeatherIcon name="check" class="h-4 w-4" />Save</button>
    </template>
  </Modal>
</template>
<script setup>
import { ref, watch, nextTick } from 'vue'
import { FeatherIcon } from 'frappe-ui'
import Modal from './Modal.vue'
import { api } from '@/data/ops'

const props = defineProps({ modelValue: Boolean, workOrder: String })
const emit = defineEmits(['update:modelValue', 'saved'])
const canvas = ref(null)
const empty = ref(true)
const cannot = ref(false)
const name = ref('')
const reason = ref('')
const busy = ref(false)
const error = ref('')
let ctx = null
let drawing = false

async function setUp() {
  await nextTick()
  const el = canvas.value
  if (!el) return
  const ratio = window.devicePixelRatio || 1
  el.width = el.clientWidth * ratio
  el.height = el.clientHeight * ratio
  ctx = el.getContext('2d')
  ctx.scale(ratio, ratio)
  ctx.lineWidth = 2.2
  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'
  ctx.strokeStyle = '#111827'
  empty.value = true
}
watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    cannot.value = false
    name.value = ''
    reason.value = ''
    error.value = ''
    setUp()
  },
)
function toggle() {
  cannot.value = !cannot.value
  if (!cannot.value) setUp()
}

const point = (e) => {
  const r = canvas.value.getBoundingClientRect()
  return [e.clientX - r.left, e.clientY - r.top]
}
function down(e) {
  drawing = true
  canvas.value.setPointerCapture?.(e.pointerId)
  ctx.beginPath()
  ctx.moveTo(...point(e))
}
function move(e) {
  if (!drawing) return
  ctx.lineTo(...point(e))
  ctx.stroke()
  empty.value = false
}
const up = () => (drawing = false)
function clear() {
  ctx.clearRect(0, 0, canvas.value.width, canvas.value.height)
  empty.value = true
}
function png() {
  // White background so the signature reads well in Desk and on the printed report.
  const out = document.createElement('canvas')
  out.width = canvas.value.width
  out.height = canvas.value.height
  const o = out.getContext('2d')
  o.fillStyle = '#fff'
  o.fillRect(0, 0, out.width, out.height)
  o.drawImage(canvas.value, 0, 0)
  return out.toDataURL('image/png').split(',')[1]
}
async function save() {
  busy.value = true
  error.value = ''
  try {
    const args = cannot.value ? { reason: reason.value.trim() } : { signed_by: name.value.trim(), signature: png() }
    const result = await api('projectit.work_orders.sign_off', { name: props.workOrder, ...args })
    emit('saved', result)
    emit('update:modelValue', false)
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
</script>
