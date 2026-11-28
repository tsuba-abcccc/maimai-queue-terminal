<script setup>
// One round button of a registration's operations, as on the terminal (menu-circles-mockup.html,
// 2026-11-28): the operation's icon in a circle and its name under it. Removing is red; an
// operation that cannot be used is grey and still answers a tap, so the host can say why.
// Used inside OperationCircleRow, four to a row.
import { computed } from 'vue'
import OperationIcon from './OperationIcon.vue'

const props = defineProps({
  icon: { type: String, required: true },
  label: { type: String, required: true },
  danger: { type: Boolean, default: false },
  unavailable: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false }
})
const emit = defineEmits(['click'])

// A name breaks only after its first word, so 转至 右侧·机台 B becomes 转至 over 右侧·机台 B on a
// phone rather than leaving the B alone on the second line.
const labelParts = computed(() => {
  const [first, ...rest] = props.label.split(' ')
  return rest.length ? [first, rest.join(' ')] : [first]
})
</script>

<template>
  <button type="button" class="operation-circle" :class="{ 'is-danger': danger, 'is-unavailable': unavailable }"
    :aria-disabled="unavailable ? 'true' : 'false'" :disabled="disabled" @click="emit('click')">
    <span class="operation-circle-icon"><OperationIcon :name="icon" :size="20" /></span>
    <span class="operation-circle-label"><template v-for="(part, index) in labelParts" :key="index">{{ index ? ' ' : '' }}<span class="operation-circle-part">{{ part }}</span></template></span>
  </button>
</template>

<style scoped>
.operation-circle { display: flex; flex: 0 0 calc((100% - 18px) / 4); min-width: 0; min-height: 44px; padding: 2px 0; flex-direction: column; align-items: center; gap: 6px; border: 0; color: var(--queue-blue, #007aff); background: none; cursor: pointer; font: inherit; }
.operation-circle-icon { display: grid; width: 44px; height: 44px; place-items: center; border-radius: 50%; background: var(--queue-soft-blue, #eaf3ff); }
.operation-circle-label { max-width: 100%; font-size: 10px; font-weight: 620; line-height: 1.4; text-align: center; }
.operation-circle-part { white-space: nowrap; }
.operation-circle.is-danger { color: var(--queue-red, #c9342c); }
.operation-circle.is-danger .operation-circle-icon { background: var(--queue-soft-red, #ffefee); }
.operation-circle.is-unavailable, .operation-circle:disabled { color: var(--queue-tertiary, #8e8e93); }
.operation-circle.is-unavailable .operation-circle-icon, .operation-circle:disabled .operation-circle-icon { background: var(--queue-disabled, #e8e8ed); }
.operation-circle:disabled { cursor: default; }
</style>
