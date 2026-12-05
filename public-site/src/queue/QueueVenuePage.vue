<script setup>
// 机厅与系统, a page of its own from 更多 (1.2.0 redraw, docs/mockups/web-account-2026-12.html):
// the venue first, then one row for each part of the system; a row opens to show its lines,
// its notice and what can be done (刷新页面, 下载安卓移动端).
import { ArrowLeft, ChevronDown } from '@lucide/vue'
import { ref } from 'vue'

defineProps({
  venue: { type: Object, default: null },
  terminalStatus: { type: String, required: true },
  lastReport: { type: String, default: '' },
  machineCount: { type: Number, default: 0 },
  closesAt: { type: String, default: '' },
  caption: { type: String, default: null },
  rows: { type: Array, required: true },
  loading: { type: Boolean, default: false },
  error: { type: Boolean, default: false },
  hasVersions: { type: Boolean, default: false },
  mobileDownloadUrl: { type: String, default: '' }
})

const emit = defineEmits(['back', 'reload-page', 'reload'])
const openRow = ref('')

function currentVersion(row) {
  return row.lines.find(([label]) => label === '当前版本')?.[1] || ''
}

function toggle(row) {
  openRow.value = openRow.value === row.key ? '' : row.key
}
</script>

<template>
  <div class="q-nav">
    <button class="q-back" type="button" @click="emit('back')"><ArrowLeft :size="18" aria-hidden="true" />返回</button>
  </div>
  <div class="q-page">
    <h1 class="q-page-title">机厅与系统</h1>
    <p class="q-group-label">机厅</p>
    <div class="q-rows">
      <div class="q-r"><span>机厅名称</span><b>{{ venue?.name || '尚未提供' }}</b></div>
      <div v-if="closesAt" class="q-r"><span>今日闭店</span><b>{{ closesAt }}</b></div>
      <div class="q-r"><span>机台</span><b>{{ machineCount }} 台</b></div>
      <div class="q-r"><span>现场终端</span><b>{{ terminalStatus }}{{ lastReport ? `·最后上报 ${lastReport}` : '' }}</b></div>
      <div class="q-r"><span>机厅 ID</span><b>{{ venue?.code || '尚未分配' }}</b></div>
    </div>

    <p class="q-group-label">版本</p>
    <p v-if="caption" class="q-hint" style="margin: 0 0 6px">{{ caption }}</p>
    <div v-if="loading && !hasVersions" class="q-card q-center" aria-live="polite">
      <div class="q-spinner"></div>
      <p>正在读取版本信息</p>
    </div>
    <template v-else>
      <p v-if="error" class="q-hint is-warn" role="status">
        {{ hasVersions ? '更新失败，以下为上次读取的结果。' : '暂时无法读取版本信息，请稍后重试。' }}
      </p>
      <div class="q-rows">
        <template v-for="row in rows" :key="row.key">
          <button class="q-r q-r-button" type="button" :aria-expanded="openRow === row.key" @click="toggle(row)">
            <span>{{ row.name }}</span>
            <b>{{ currentVersion(row) }}<i class="q-vtag" :class="`is-${row.tone}`">{{ row.statusLabel }}</i></b>
            <ChevronDown class="q-r-chev" :class="{ 'is-open': openRow === row.key }" :size="16" aria-hidden="true" />
          </button>
          <div v-if="openRow === row.key" class="q-r-more">
            <div v-for="[label, value] in row.lines" :key="label" class="q-r-line"><span>{{ label }}</span><b>{{ value }}</b></div>
            <p v-if="row.notice">{{ row.notice }}</p>
            <button v-if="row.refresh" class="q-secondary" type="button" @click="emit('reload-page')">刷新页面</button>
            <a v-if="row.key === 'mobile' && mobileDownloadUrl" class="q-secondary" :href="mobileDownloadUrl" download>下载安卓移动端</a>
          </div>
        </template>
      </div>
      <p class="q-hint">移动端安装包、QQ Bot 恢复等说明点开对应一行查看。</p>
      <button v-if="error" class="q-secondary" style="margin-top: 12px" type="button" :disabled="loading" @click="emit('reload')">重新获取</button>
    </template>
  </div>
</template>
