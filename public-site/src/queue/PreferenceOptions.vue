<script setup>
import { PREFERENCE_OPTIONS, PREFERENCE_RECOMMENDED_BADGE } from './queueActionAvailability.js'
import SoloPassTickBox from './SoloPassTickBox.vue'

// The play preferences as on the terminal's 更改游玩偏好: one list, each row with its radio dot,
// title and what it means, the current choice on a faint blue (1.2.0 redraw). Where the host offers it, the 单人游玩 option holds the tick box that
// lets registrations behind pass over this one; it shows only while 单人游玩 is chosen, and
// choosing 允许他人加入 clears it.
const props = defineProps({
  modelValue: { type: String, default: '' },
  disabled: { type: Boolean, default: false },
  passingAvailable: { type: Boolean, default: false },
  passing: { type: Boolean, default: false },
  // For the tick box's first explanation: whether the profile in use has been shown it, and
  // what identifies that profile on this page (SoloPassTickBox.vue).
  passingExplanationShown: { type: Boolean, default: false },
  passingExplanationKey: { type: String, default: '' },
  // 推荐 beside 允许他人加入, only where a registration is being created (加入排队).
  recommended: { type: Boolean, default: false }
})
const emit = defineEmits(['update:modelValue', 'update:passing'])

function choose(value) {
  emit('update:modelValue', value)
  if (value !== 'SOLO' && props.passing) emit('update:passing', false)
}
</script>

<template>
  <div class="preference-options" role="radiogroup" aria-label="本次游玩偏好">
    <div v-for="option in PREFERENCE_OPTIONS" :key="option.value"
      class="preference-option" :class="{ active: modelValue === option.value }">
      <button type="button" class="preference-option-choice" role="radio"
        :aria-checked="modelValue === option.value ? 'true' : 'false'" :disabled="disabled"
        @click="choose(option.value)">
        <span class="preference-option-dot" aria-hidden="true"></span>
        <span class="preference-option-main">
          <span class="preference-option-title">{{ option.title }}<em v-if="recommended && option.value === 'OPEN_TO_JOIN'"
            class="preference-option-badge">{{ PREFERENCE_RECOMMENDED_BADGE }}</em></span>
          <span class="preference-option-description">{{ option.description }}</span>
        </span>
      </button>
      <SoloPassTickBox v-if="option.value === 'SOLO' && passingAvailable && modelValue === 'SOLO'"
        :model-value="passing" :disabled="disabled"
        :explanation-shown="passingExplanationShown" :explanation-key="passingExplanationKey"
        @update:model-value="(value) => emit('update:passing', value)" />
    </div>
  </div>
</template>

<style scoped>
.preference-options {
  overflow: hidden; margin-bottom: 6px; border-radius: 14px; background: var(--q-card, #fff);
  box-shadow: inset 0 0 0 1px var(--q-sep, #d2d2d7); color: var(--q-text, #1d1d1f);
}
.preference-option { display: flow-root; }
.preference-option + .preference-option { border-top: 1px solid var(--q-line, #e5e5ea); }
.preference-option.active { background: var(--q-selected, #f5f9ff); }
.preference-option-choice {
  display: flex; width: 100%; gap: 12px; align-items: flex-start; padding: 14px; text-align: left;
  font: inherit; color: inherit; background: transparent; border: 0; cursor: pointer;
}
.preference-option-choice:disabled { cursor: default; }
.preference-option-dot {
  display: flex; flex: none; width: 22px; height: 22px; margin-top: 1px; align-items: center; justify-content: center;
  border-radius: 50%; box-shadow: inset 0 0 0 1.5px var(--q-radio, #c7c7cc);
}
.preference-option.active .preference-option-dot { box-shadow: inset 0 0 0 2px var(--q-blue, #007aff); }
.preference-option.active .preference-option-dot::after {
  content: ""; width: 10px; height: 10px; border-radius: 50%; background: var(--q-blue, #007aff);
}
.preference-option-main { flex: 1; min-width: 0; }
.preference-option-title { display: flex; align-items: center; gap: 8px; font-size: 15px; font-weight: 600; line-height: 1.4; }
.preference-option-badge {
  font-style: normal; font-size: 11px; font-weight: 600; color: var(--q-blue, #007aff);
  background: var(--q-soft, #eaf3ff); border-radius: 100px; padding: 1px 8px;
}
.preference-option-description { display: block; margin-top: 2px; font-size: 13px; line-height: 1.5; color: var(--q-muted, #6e6e73); }
/* 单人游玩 holds its tick box under a hairline, lined up with the text above. */
.preference-option > .solo-pass-tick-box { margin: -4px 14px 14px 48px; }
</style>
