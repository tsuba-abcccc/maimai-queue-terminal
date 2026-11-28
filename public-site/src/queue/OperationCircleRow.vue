<script setup>
// The row of OperationCircleButton, four to a row with no heading above them, as on the
// terminal; a row of fewer than four is centred, each button as wide as in a full row
// (maintainer, 2026-11-28).
</script>

<template>
  <div class="operation-circle-row"><slot /></div>
</template>

<style scoped>
.operation-circle-row { display: flex; margin-top: 14px; flex-wrap: wrap; justify-content: center; gap: 10px 6px; }
</style>
