<script setup>
import { Check, ChevronRight } from '@lucide/vue'
import { computed, ref } from 'vue'
import OperationIcon from './OperationIcon.vue'
import SoloPassTickBox from './SoloPassTickBox.vue'
import { FRIEND_PAIR_TEXT } from './queueActionAvailability.js'

// 与朋友共同游玩 with a registration that already waits at the same machine, in the steps and
// words of the terminal's flow (FriendPairFlowDialog): 选择朋友的登记, then the confirmation with
// the pair's passing tick box and the tick box that both players agree. The terminal shows how
// the order changes before it asks to confirm; the website cannot work that out, so the
// confirmation says the general rule, and the result is what the terminal answers. No consent
// of the friend is collected online: the confirmation stays grey until the box is ticked, as on
// the terminal.
// A page of its own under 我的排队 (1.2.0 redraw, web-operations-2026-12.html): the list, then the
// confirmation with 确认组成固定组合 fixed at the bottom. ← 返回 above goes from the confirmation
// back to the list (goBack), and from the list back to 更改游玩偏好 (`back`).
const props = defineProps({
  // The rows of 选择朋友的登记 (friendPairCandidateRows).
  rows: { type: Array, required: true },
  disabled: { type: Boolean, default: false },
  // Whether the pair's passing tick box is offered: the terminal lets a fixed pair allow passing.
  passingOffered: { type: Boolean, default: false },
  // For the tick box's first explanation (SoloPassTickBox.vue).
  passingExplanationShown: { type: Boolean, default: false },
  passingExplanationKey: { type: String, default: '' }
})
// `confirm` carries { partnerRegistrationId, allowsPassing }; allowsPassing is null where the
// tick box was not offered.
const emit = defineEmits(['back', 'confirm'])

const selectedId = ref('')
const consent = ref(false)
const pairPassing = ref(false)
const reason = ref('')

// The chosen row as the page shows it now; it may have changed or gone since it was chosen.
const selectedRow = computed(() => props.rows.find((row) => row.id === selectedId.value) || null)
const selectionChanged = computed(() => !selectedRow.value || Boolean(selectedRow.value.reason))

function choose(row) {
  if (row.reason || props.disabled) return
  selectedId.value = row.id
  consent.value = false
  pairPassing.value = false
  reason.value = ''
}

function backToList() {
  selectedId.value = ''
  reason.value = ''
}

// ← 返回 of the page: the confirmation goes back to the list; true when it did.
function goBack() {
  if (!selectedId.value) return false
  backToList()
  return true
}

defineExpose({ goBack })

function confirm() {
  if (props.disabled || selectionChanged.value) return
  if (!consent.value) {
    reason.value = FRIEND_PAIR_TEXT.consentMissing
    return
  }
  reason.value = ''
  emit('confirm', {
    partnerRegistrationId: selectedRow.value.id,
    allowsPassing: props.passingOffered ? pairPassing.value : null
  })
}
</script>

<template>
  <div class="friend-pair-flow">
    <template v-if="!selectedId">
      <h1 class="q-page-title">{{ FRIEND_PAIR_TEXT.selectTitle }}</h1>
      <p class="q-intro">{{ FRIEND_PAIR_TEXT.selectIntro }}</p>
      <div class="q-list">
        <button v-for="row in rows" :key="row.id" type="button" class="q-li" :class="{ 'is-off': row.reason }"
          :aria-disabled="row.reason ? 'true' : 'false'" :disabled="disabled" @click="choose(row)">
          <span class="q-li-main"><b>{{ row.name }}</b><span>{{ row.description }}</span></span>
          <ChevronRight v-if="!row.reason" class="q-chev" :size="16" aria-hidden="true" />
        </button>
      </div>
    </template>
    <template v-else>
      <!-- No icon on this title, as on the terminal. -->
      <h1 class="q-page-title">{{ FRIEND_PAIR_TEXT.confirmTitle }}</h1>
      <div v-if="selectedRow" class="q-list">
        <div class="q-li" :class="selectedRow.reason ? 'is-off' : 'is-on'">
          <span class="q-li-main"><b>{{ selectedRow.name }}</b><span>{{ selectedRow.description }}</span></span>
        </div>
      </div>
      <p v-if="selectionChanged" class="q-hint is-red" role="alert">{{ FRIEND_PAIR_TEXT.changed }}</p>
      <template v-else>
        <p class="friend-pair-para">{{ FRIEND_PAIR_TEXT.rule }}</p>
        <p class="friend-pair-para is-small">{{ FRIEND_PAIR_TEXT.note }}</p>
        <SoloPassTickBox v-if="passingOffered" v-model="pairPassing" fixed-pair :disabled="disabled"
          :explanation-shown="passingExplanationShown" :explanation-key="passingExplanationKey" />
        <div class="q-consent">
          <button type="button" class="q-tick" role="checkbox" :aria-checked="consent ? 'true' : 'false'" :disabled="disabled"
            @click="consent = !consent; reason = ''">
            <span class="q-box" :class="{ 'is-on': consent }"><Check v-if="consent" :size="15" :stroke-width="3" aria-hidden="true" /></span>
            <span class="q-tick-text"><b>{{ FRIEND_PAIR_TEXT.consent }}</b></span>
          </button>
        </div>
      </template>
      <p v-if="reason" class="q-hint is-red" role="alert">{{ reason }}</p>
      <div v-if="!selectionChanged" class="q-fixed"><div>
        <button type="button" class="q-primary" :class="{ 'is-off': !consent }"
          :aria-disabled="consent ? 'false' : 'true'" :disabled="disabled" @click="confirm">
          <OperationIcon name="form-pair" :size="18" />{{ FRIEND_PAIR_TEXT.confirm }}
        </button>
      </div></div>
    </template>
  </div>
</template>

<style scoped>
.friend-pair-para { margin: 12px 0 0; font-size: 14px; line-height: 1.6; color: var(--q-text, #1d1d1f); }
.friend-pair-para.is-small { margin-top: 6px; font-size: 13px; color: var(--q-muted, #6e6e73); }
.friend-pair-flow :deep(.solo-pass-tick-box.is-fixed-pair) { margin-top: 12px; }
</style>
