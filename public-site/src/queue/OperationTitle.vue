<script setup>
// The title of a step that an operation with an icon opens: the icon left of the words in their
// own colour, as a button carries its icon (maintainer, 2026-11-28, 乙 of dialog-title-icons.html:
// no circle). The host's own class gives the words their size and colour.
import OperationIcon from './OperationIcon.vue'

defineProps({
  icon: { type: String, required: true },
  text: { type: String, required: true }
})
</script>

<template>
  <strong><span class="operation-title"><OperationIcon :name="icon" :size="15" class="operation-title-icon" /><span>{{ text }}</span></span></strong>
</template>

<style scoped>
.operation-title { display: flex; align-items: center; gap: 6px; }
</style>
