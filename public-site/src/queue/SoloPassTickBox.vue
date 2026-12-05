<script setup>
import { CircleQuestionMark } from '@lucide/vue'
import { computed, ref } from 'vue'
import PairedQueueIntroduction from './PairedQueueIntroduction.vue'
import { PAIRED_QUEUE_DETAILS_BUTTON_LABEL } from './pairedQueueCopy.js'
import {
  FIXED_PAIR_PASS_TICK_BOX_LABEL,
  FIXED_PAIR_PASS_TICK_BOX_NOTE,
  PASSING_DETAILS_TITLE,
  SOLO_PASS_TICK_BOX_LABEL,
  SOLO_PASS_TICK_BOX_NOTE,
  passingDetailsBlocks,
  passingExplanationShownHere,
  rememberPassingExplanationShown
} from './soloPassCopy.js'

// Seconds the explanation stays open when it opens by itself.
const FIRST_USE_COUNTDOWN_SECONDS = 5

// The tick box that lets registrations behind pass over this one, nested inside the 单人游玩
// option and shown only while that option is chosen, as on the terminal. It belongs to the
// play preference of one registration and is off unless the player turns it on. The host offers
// it only where the terminal has declared SET_ALLOWS_PASSING.
// With [fixedPair] it is the same choice of a fixed pair, worded for the pair and shown with the
// pair's state; the host offers that only where the terminal supports it.
// The first time a player profile turns either box on, the explanation opens by itself and can
// be closed after five seconds; the question mark opens the same explanation at any time. Both
// follow the tick box for two machines (PairedQueueTickBox.vue): the same control with the same
// label, on the right of the box's first line, as on the terminal.
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  fixedPair: { type: Boolean, default: false },
  // Whether the player profile in use has already been shown the explanation, as the server
  // reports it (passing_introduced), and what identifies that profile on this page.
  explanationShown: { type: Boolean, default: false },
  explanationKey: { type: String, default: '' }
})
const emit = defineEmits(['update:modelValue'])

const detailsOpen = ref(false)
const detailsCountdown = ref(0)
const label = computed(() => (
  props.fixedPair ? FIXED_PAIR_PASS_TICK_BOX_LABEL : SOLO_PASS_TICK_BOX_LABEL
))
const note = computed(() => (
  props.fixedPair ? FIXED_PAIR_PASS_TICK_BOX_NOTE : SOLO_PASS_TICK_BOX_NOTE
))
const detailsBlocks = computed(() => passingDetailsBlocks({ fixedPair: props.fixedPair }))

function change(event) {
  const turnedOn = event.target.checked
  emit('update:modelValue', turnedOn)
  if (
    turnedOn &&
    !props.explanationShown &&
    !passingExplanationShownHere(props.explanationKey)
  ) {
    rememberPassingExplanationShown(props.explanationKey)
    openDetails(FIRST_USE_COUNTDOWN_SECONDS)
  }
}

function openDetails(countdownSeconds) {
  detailsCountdown.value = countdownSeconds
  detailsOpen.value = true
}
</script>

<template>
  <div class="solo-pass-tick-box" :class="{ 'is-fixed-pair': fixedPair }">
    <div class="solo-pass-tick-box-row">
      <label :class="{ 'is-disabled': disabled }">
        <input type="checkbox" :checked="modelValue" :disabled="disabled" @change="change" />
        <span class="solo-pass-tick-box-text">
          <span>{{ label }}</span>
          <small>{{ note }}</small>
        </span>
      </label>
      <button type="button" class="solo-pass-tick-box-help" :aria-label="PAIRED_QUEUE_DETAILS_BUTTON_LABEL"
        :title="PAIRED_QUEUE_DETAILS_BUTTON_LABEL" @click="openDetails(0)">
        <CircleQuestionMark :size="18" aria-hidden="true" />
      </button>
    </div>
    <PairedQueueIntroduction v-if="detailsOpen" :title="PASSING_DETAILS_TITLE" :content-blocks="detailsBlocks"
      :countdown-seconds="detailsCountdown" @close="detailsOpen = false" />
  </div>
</template>

<style scoped>
.solo-pass-tick-box {
  min-width: 0; padding-top: 8px; text-align: left;
  border-top: 1px solid color-mix(in srgb, var(--q-blue, #007aff) 14%, var(--q-sep, #d2d2d7));
}
/* The pair's box stands on its own, not inside an option: framed as the option list is. */
.solo-pass-tick-box.is-fixed-pair {
  margin-bottom: 10px; padding: 12px 14px; border-top: 0; border-radius: 14px;
  background: var(--q-card, #fff); box-shadow: inset 0 0 0 1px var(--q-sep, #d2d2d7);
}
.solo-pass-tick-box-row { display: flex; align-items: flex-start; gap: 6px; }
.solo-pass-tick-box label { display: flex; min-width: 0; flex: 1; align-items: flex-start; gap: 10px; cursor: pointer; }
.solo-pass-tick-box label.is-disabled { cursor: default; opacity: .55; }
.solo-pass-tick-box input {
  appearance: none; -webkit-appearance: none; display: block; flex: none; width: 22px; height: 22px; margin: 1px 0 0;
  border-radius: 6px; box-shadow: inset 0 0 0 2px var(--q-radio, #c7c7cc); background: transparent center / 14px no-repeat;
  cursor: inherit;
}
.solo-pass-tick-box input:checked {
  box-shadow: none; background-color: var(--q-blue, #007aff);
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='white' stroke-width='3.2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M20 6 9 17l-5-5'/%3E%3C/svg%3E");
}
.solo-pass-tick-box-text { display: grid; min-width: 0; gap: 4px; }
.solo-pass-tick-box-text > span { color: var(--q-text, #1d1d1f); font-size: 13px; font-weight: 400; line-height: 1.5; }
.solo-pass-tick-box-text > small { color: var(--q-muted, #6e6e73); font-size: 12px; font-weight: 400; line-height: 1.5; }
/* On its own under a note (a profile that always plays alone, 加入排队): no hairline. */
.solo-pass-tick-box.is-plain { margin-top: 14px; padding-top: 0; border-top: 0; }
/* The question mark of the tick box for two machines, its centre on the first line of the text. */
.solo-pass-tick-box-help {
  display: grid; width: 34px; height: 34px; flex: none; place-items: center; margin: -6px -6px 0 0; padding: 0;
  border: 0; border-radius: 50%; color: var(--q-blue, #007aff); background: transparent; cursor: pointer;
}
</style>
