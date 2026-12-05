<script setup>
// One machine on the home page, drawn as on the terminal's home page (1.2.0 redraw,
// docs/mockups/web-frame-2026-12.html): the remark in grey before the name, the count line,
// 新登记预计等待 on the right, then the playing position and the waiting positions as cards of
// registration tiles, wrapping at phone width. The wording comes from the page (`text`), so the
// rules stay where they are.
import { ChevronRight } from '@lucide/vue'

const props = defineProps({
  machine: { type: Object, required: true },
  // Functions of the page: playingStatus, playingOvertime, positionLabel, positionRight,
  // registrationLabel, tileKind, isSelf, isNew, previewState, countLine, newWaitText,
  // stoppedReason, closingGrace, closingSoon, stale.
  text: { type: Object, required: true }
})

const emit = defineEmits(['machine', 'position', 'registration', 'preview'])

function remarkParts(name) {
  const index = name.lastIndexOf('·')
  return index > 0 ? { remark: name.slice(0, index), name: name.slice(index + 1) } : { remark: '', name }
}
</script>

<template>
  <section class="q-machine" :aria-label="machine.name">
    <div class="q-m-head">
      <div>
        <button class="q-m-title" type="button" :aria-label="`查看 ${machine.name} 详情`" @click="emit('machine', machine)">
          <template v-if="remarkParts(machine.name).remark">
            <span class="q-remark">{{ remarkParts(machine.name).remark }}</span>·
          </template>
          <b>{{ remarkParts(machine.name).name }}</b>
          <ChevronRight :size="18" aria-hidden="true" />
          <span v-if="!machine.operational" class="q-m-tag">已停止使用</span>
        </button>
        <div class="q-m-count">{{ text.countLine(machine) }}</div>
      </div>
      <div v-if="machine.operational && text.newWaitText(machine)" class="q-m-wait">
        <span>新登记预计等待</span>
        <b :class="{ 'is-soon': text.newWaitText(machine) === '很快可以游玩' }">{{ text.newWaitText(machine) }}</b>
      </div>
    </div>

    <div v-if="!machine.synced" class="q-m-msg t-gray">
      <b>尚未同步这台机台</b>
      <span>现场终端尚未上传这台机台的状态。</span>
    </div>

    <div v-else class="q-positions">
      <div
        class="q-pos is-playing"
        :class="{ 'is-over': text.playingOvertime(machine) }"
        :role="machine.playing.length ? 'button' : undefined"
        :tabindex="machine.playing.length ? 0 : undefined"
        @click="machine.playing.length && emit('position', machine, null)"
        @keydown.enter.self.prevent="machine.playing.length && emit('position', machine, null)"
      >
        <div class="q-pos-head">
          <span>游玩位置 {{ machine.id }}</span>
          <span v-if="machine.playing.length" class="q-pos-right">
            <span :class="{ 'q-over': text.playingOvertime(machine) }">{{ text.playingStatus(machine) }}</span>
            <ChevronRight :size="13" aria-hidden="true" />
          </span>
        </div>
        <div v-if="!machine.operational" class="q-m-msg t-warn">
          <b>机台已停止使用</b>
          <span>登记仍可退出排队或转至其他机台。</span>
        </div>
        <div v-else-if="text.closingGrace()" class="q-m-msg t-warn">
          <b>今日营业时间已结束</b>
          <span>不再接收新登记。现有队列处理完毕后将关闭，最迟保留 20 分钟。</span>
        </div>
        <div v-else-if="text.closingSoon()" class="q-m-msg t-warn">
          <b>将在 30 分钟内闭店</b>
          <span>请留意后续队列安排。</span>
        </div>
        <div v-if="!machine.playing.length" class="q-pos-empty">暂无登记</div>
        <div v-else class="q-tiles">
          <button
            v-for="(registration, index) in machine.playing"
            :key="registration.registrationId || `playing-${machine.id}-${index}`"
            class="q-tile"
            :class="[`k-${text.tileKind(registration, machine)}`, { 'is-self': text.isSelf(registration), 'is-new': text.isNew(registration) }]"
            type="button"
            @click.stop="emit('registration', { machine, registration, playing: true })"
          >
            <span class="q-tile-text">
              <b>{{ registration.displayId }}</b>
              <span>{{ text.registrationLabel(registration, machine) }}</span>
            </span>
            <ChevronRight class="q-chev" :size="14" aria-hidden="true" />
          </button>
        </div>
      </div>

      <div
        v-for="(position, index) in machine.waitingPositions"
        :key="position.positionId || `${machine.id}-${index}`"
        class="q-pos"
        :role="position.registrations.length ? 'button' : undefined"
        :tabindex="position.registrations.length ? 0 : undefined"
        @click="position.registrations.length && emit('position', machine, position)"
        @keydown.enter.self.prevent="position.registrations.length && emit('position', machine, position)"
      >
        <div class="q-pos-head">
          <span>{{ text.positionLabel(machine, position, index) }}</span>
          <span class="q-pos-right">
            {{ text.positionRight(machine, position) }}
            <ChevronRight v-if="position.registrations.length" :size="13" aria-hidden="true" />
          </span>
        </div>
        <div class="q-tiles">
          <button
            v-for="(registration, registrationIndex) in position.registrations"
            :key="registration.registrationId || `${machine.id}-${index}-${registrationIndex}`"
            class="q-tile"
            :class="[`k-${text.tileKind(registration, machine)}`, { 'is-self': text.isSelf(registration), 'is-new': text.isNew(registration) }]"
            type="button"
            @click.stop="emit('registration', { machine, registration, position, index })"
          >
            <span class="q-tile-text">
              <b>{{ registration.displayId }}</b>
              <span>{{ text.registrationLabel(registration, machine) }}</span>
            </span>
            <ChevronRight class="q-chev" :size="14" aria-hidden="true" />
          </button>
          <button
            v-for="preview in position.pairedPreviews || []"
            :key="`paired-${preview.registrationId}`"
            class="q-tile k-preview"
            type="button"
            @click.stop="emit('preview', machine, preview)"
          >
            <span class="q-tile-text">
              <b>{{ preview.displayId }}</b>
              <span>{{ text.previewState(preview) }}</span>
            </span>
            <ChevronRight class="q-chev" :size="14" aria-hidden="true" />
          </button>
          <div v-if="position.commonPlayPreview" class="q-tile k-preview">
            <span class="q-tile-text">
              <b>{{ position.commonPlayPreview.displayId }}</b>
              <span>共同游玩预览</span>
            </span>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>
