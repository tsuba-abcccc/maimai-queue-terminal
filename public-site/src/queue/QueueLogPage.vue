<script setup>
// 操作日志, a page of its own from 更多 (1.2.0 redraw, docs/mockups/web-account-2026-12.html):
// two groups of filters, each with its small heading, as capsules that scroll sideways where a
// row does not fit; the entries as before, with 与我有关 on the player's own.
import { ArrowLeft } from '@lucide/vue'
import OperationIcon from './OperationIcon.vue'

defineProps({
  logs: { type: Array, required: true },
  loading: { type: Boolean, default: false },
  loadingMore: { type: Boolean, default: false },
  error: { type: Boolean, default: false },
  hasMore: { type: Boolean, default: false },
  machineFilters: { type: Array, required: true },
  sourceFilters: { type: Array, required: true },
  machineFilter: { type: String, required: true },
  sourceFilter: { type: String, required: true },
  allLogsCount: { type: Number, default: 0 },
  // Functions of the page: fullTimeText, machineLabel, eventTypeLabel, sourceLabel, isSelf.
  text: { type: Object, required: true }
})

const emit = defineEmits(['back', 'machine-filter', 'source-filter', 'reload', 'more'])
</script>

<template>
  <div class="q-nav">
    <button class="q-back" type="button" @click="emit('back')"><ArrowLeft :size="18" aria-hidden="true" />返回</button>
  </div>
  <div class="q-page">
    <h1 class="q-page-title"><span class="q-title-icon"><OperationIcon name="log" :size="22" /></span>操作日志</h1>
    <p class="q-intro">仅显示与公开排队状态有关的变动，不包含联系方式或玩家资料。</p>
    <p class="q-group-label">范围</p>
    <div class="q-chip-row" role="group" aria-label="按范围筛选操作日志">
      <button v-for="filter in machineFilters" :key="filter.value" class="q-fchip" :class="{ 'is-on': machineFilter === filter.value }"
        type="button" :aria-pressed="machineFilter === filter.value" @click="emit('machine-filter', filter.value)">{{ filter.label }}</button>
    </div>
    <p class="q-group-label">来源</p>
    <div class="q-chip-row" role="group" aria-label="按操作来源筛选操作日志">
      <button v-for="source in sourceFilters" :key="source.value" class="q-fchip" :class="{ 'is-on': sourceFilter === source.value }"
        type="button" :aria-pressed="sourceFilter === source.value" @click="emit('source-filter', source.value)">{{ source.label }}</button>
    </div>

    <div v-if="loading" class="q-card q-center" aria-live="polite">
      <div class="q-spinner"></div>
      <p>正在读取操作日志</p>
    </div>
    <div v-else-if="error" class="q-card q-center">
      <h4>暂时无法读取操作日志</h4>
      <p>队列状态仍可正常查看。请稍后重新读取操作日志。</p>
      <button class="q-secondary" type="button" @click="emit('reload')">重新读取</button>
    </div>
    <div v-else-if="logs.length === 0" class="q-card q-center">
      <OperationIcon name="log" :size="22" />
      <h4>{{ allLogsCount ? '这个筛选范围内没有操作日志' : '还没有可显示的操作日志' }}</h4>
      <p>现场终端同步后发生的队列变动会显示在这里。</p>
    </div>
    <div v-else class="q-log">
      <div v-for="event in logs" :key="event.eventId" class="q-le">
        <p class="q-le-meta">
          <time :datetime="event.occurredAt || undefined">{{ text.fullTimeText(event.occurredAt) }}</time>·{{ text.machineLabel(event) }}<em v-if="text.isSelf(event)">与我有关</em>
        </p>
        <p class="q-le-title"><b>{{ event.title }}</b></p>
        <p class="q-le-tags"><span class="q-chip">{{ text.eventTypeLabel(event.type) }}</span><span class="q-chip">{{ text.sourceLabel(event.operationSource) }}</span></p>
        <p class="q-le-detail">{{ event.detail }}</p>
      </div>
    </div>
    <button v-if="hasMore && !error && logs.length" class="q-secondary" style="margin-top: 14px" type="button"
      :disabled="loadingMore" @click="emit('more')">{{ loadingMore ? '正在读取' : '查看更早的操作日志' }}</button>
  </div>
</template>
