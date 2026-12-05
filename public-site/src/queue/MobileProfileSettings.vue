<script setup>
import { Check } from '@lucide/vue'
import { NOTIFICATION_KINDS, NOTIFICATIONS_LINE, NOTIFICATIONS_OFF_LINE, NOTIFICATIONS_SWITCH_TITLE } from './notificationKinds.js'

defineProps({
  settings: { type: Object, required: true },
  showVisibility: { type: Boolean, default: true },
  // The small heading 排队通知; a page of that title leaves it out (玩家账户 › 排队通知).
  showHeading: { type: Boolean, default: true }
})

const emit = defineEmits(['change'])

function update(key, value) {
  emit('change', { key, value })
}
</script>

<template>
  <!-- QQ 显示范围 and 排队通知 of a player profile (1.2.0 redraw): a segmented choice and a list of
    switches, as on the terminal's profile form. -->
  <template v-if="showVisibility">
    <p class="q-label">QQ 显示范围</p>
    <div class="q-seg" role="radiogroup" aria-label="QQ 显示范围">
      <button type="button" role="radio" :class="{ 'is-on': settings.qq_visibility === 'TERMINAL_ONLY' }"
        :aria-checked="settings.qq_visibility === 'TERMINAL_ONLY'" @click="update('qq_visibility', 'TERMINAL_ONLY')">仅终端显示</button>
      <button type="button" role="radio" :class="{ 'is-on': settings.qq_visibility === 'PUBLIC_WEBSITE' }"
        :aria-checked="settings.qq_visibility === 'PUBLIC_WEBSITE'" @click="update('qq_visibility', 'PUBLIC_WEBSITE')">允许网页端显示</button>
    </div>
  </template>
  <p v-if="showHeading" class="q-label">排队通知</p>
  <div class="q-list profile-settings-switches">
    <button type="button" class="q-li" role="switch" :aria-checked="settings.notification_enabled ? 'true' : 'false'"
      @click="update('notification_enabled', !settings.notification_enabled)">
      <span class="q-li-main"><b>{{ NOTIFICATIONS_SWITCH_TITLE }}</b><span>{{ NOTIFICATIONS_OFF_LINE }}</span></span>
      <span class="q-switch" :class="{ 'is-on': settings.notification_enabled }" aria-hidden="true"></span>
    </button>
    <!-- The four kinds as tick boxes under the switch (web-account-2026-12.html). -->
    <button v-for="kind in NOTIFICATION_KINDS" :key="kind.field" type="button" class="q-li profile-settings-kind" role="checkbox"
      :aria-checked="settings[kind.field] ? 'true' : 'false'" :disabled="!settings.notification_enabled"
      @click="update(kind.field, !settings[kind.field])">
      <span class="q-box" :class="{ 'is-on': settings[kind.field] }" aria-hidden="true"><Check v-if="settings[kind.field]" :size="15" :stroke-width="3" /></span>
      <span class="q-li-main"><b>{{ kind.title }}</b><span>{{ kind.line }}</span></span>
    </button>
  </div>
  <p class="q-hint">{{ NOTIFICATIONS_LINE }}</p>
</template>

<style scoped>
.profile-settings-switches .q-li:disabled { cursor: default; }
.profile-settings-switches .q-li:disabled .q-li-main b { color: var(--q-tert); }
.profile-settings-kind { align-items: flex-start; }
.profile-settings-kind .q-li-main > b { font-weight: 500; }
.profile-settings-kind:disabled .q-box { opacity: .5; }
</style>
