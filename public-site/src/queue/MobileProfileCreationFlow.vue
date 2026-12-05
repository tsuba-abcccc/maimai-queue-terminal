<script setup>
import { ArrowLeft, Check, RefreshCw, Smartphone, TriangleAlert, X } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import MobileProfileSettings from './MobileProfileSettings.vue'
import { notificationSettings } from './notificationKinds.js'

const props = defineProps({
  token: { type: String, required: true }
})

const QUEUE_API_URL = import.meta.env.VITE_QUEUE_STATUS_API_URL ||
  (typeof window !== 'undefined' ? `${window.location.origin}/api/queue-status` : '/api/queue-status')
const PLAYER_PROFILE_CREATION_API_BASE = import.meta.env.VITE_PLAYER_PROFILE_CREATION_API_BASE ||
  QUEUE_API_URL.replace(/queue-status\/?(?:\?.*)?$/, 'player-profile-creation/sessions')

const DEFAULT_SETTINGS = {
  qq_visibility: 'PUBLIC_WEBSITE',
  ...notificationSettings(null)
}

const step = ref('LOADING')
const session = ref(null)
const errorDetail = ref('')
const resultDetail = ref('')
const submitting = ref(false)
const draft = reactive(createDraft())

const sessionEndpoint = computed(() => (
  `${PLAYER_PROFILE_CREATION_API_BASE}/${encodeURIComponent(props.token)}`
))

const formValid = computed(() => (
  codePointLength(draft.nickname.trim()) >= 1 &&
  codePointLength(draft.nickname.trim()) <= 18 &&
  /^\d{5,12}$/.test(draft.qq_number.trim()) &&
  ['MALE', 'FEMALE', 'UNDISCLOSED'].includes(draft.gender) &&
  ['SOLO', 'OPEN_TO_JOIN', 'ASK_EVERY_TIME'].includes(draft.default_preference) &&
  draft.password.length >= 8 &&
  draft.password.length <= 128 &&
  draft.password === draft.password_confirmation
))

function createDraft() {
  return {
    nickname: '',
    gender: 'UNDISCLOSED',
    default_preference: 'ASK_EVERY_TIME',
    qq_number: '',
    password: '',
    password_confirmation: '',
    ...DEFAULT_SETTINGS
  }
}

function codePointLength(value) {
  return [...String(value || '')].length
}

function updateSetting({ key, value }) {
  if (Object.prototype.hasOwnProperty.call(draft, key)) draft[key] = value
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    cache: 'no-store',
    credentials: 'include',
    headers: { Accept: 'application/json', ...(options.headers || {}) },
    ...options
  })
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) {
    const error = new Error(payload.error || '请求暂时无法完成。')
    error.code = payload.code
    error.status = response.status
    throw error
  }
  return payload
}

async function initialize() {
  step.value = 'LOADING'
  errorDetail.value = ''
  try {
    session.value = await requestJson(sessionEndpoint.value)
    if (session.value.status !== 'OPEN') {
      step.value = 'ERROR'
      errorDetail.value = '这次玩家资料创建已经完成，请直接使用 QQ 和密码登录。'
      return
    }
    step.value = 'FORM'
  } catch (error) {
    step.value = error?.status >= 500 ? 'ERROR' : 'REJECTED'
    errorDetail.value = error?.message || '无法打开玩家资料创建页面。'
  }
}

async function submit() {
  if (submitting.value || !formValid.value) return
  if (draft.password !== draft.password_confirmation) {
    errorDetail.value = '两次输入的密码不一致。'
    return
  }
  submitting.value = true
  step.value = 'SUBMITTING'
  errorDetail.value = ''
  try {
    const payload = {
      nickname: draft.nickname.trim(),
      gender: draft.gender,
      default_preference: draft.default_preference,
      qq_number: draft.qq_number.trim(),
      password: draft.password,
      password_confirmation: draft.password_confirmation,
      ...notificationSettings(draft)
    }
    const result = await requestJson(`${sessionEndpoint.value}/complete`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    })
    resultDetail.value = result.account?.profile?.nickname
      ? `“${result.account.profile.nickname}”的玩家账户已经创建。`
      : '玩家账户已经创建。'
    step.value = 'SUCCESS'
  } catch (error) {
    if (['QQ_ALREADY_USED', 'NICKNAME_ALREADY_USED', 'PASSWORD_MISMATCH', 'PASSWORD_TOO_SHORT', 'PASSWORD_TOO_LONG'].includes(error?.code)) {
      step.value = 'FORM'
      errorDetail.value = error.message
    } else {
      step.value = error?.status >= 500 ? 'SUBMIT_ERROR' : 'REJECTED'
      resultDetail.value = error?.message || '玩家资料创建未能完成。'
      // The page shows errorDetail for a rejection; without this the reason stayed empty.
      errorDetail.value = resultDetail.value
    }
  } finally {
    submitting.value = false
  }
}

function leaveFlow() {
  const url = new URL(window.location.href)
  url.searchParams.delete('player_profile_creation')
  window.location.assign(`${url.pathname}${url.search}${url.hash}`)
}

function genderLabel(value) {
  if (value === 'MALE') return '男'
  if (value === 'FEMALE') return '女'
  return '不愿透露'
}

function preferenceLabel(value) {
  if (value === 'SOLO') return '单人游玩'
  if (value === 'OPEN_TO_JOIN') return '允许他人加入'
  return '每次询问'
}

onMounted(initialize)
onBeforeUnmount(() => {})
</script>

<template>
  <!-- 创建玩家账户 from the code of the terminal's profile library (1.2.0 redraw,
    docs/mockups/web-join-2026-12.html): the same form as 创建玩家资料 of the scan pages, with the
    password; 确认创建并绑定 fixed at the bottom. -->
  <div class="q-app q-white">
    <div class="q-shell">
      <div class="q-nav">
        <button class="q-back" type="button" @click="leaveFlow"><ArrowLeft :size="18" aria-hidden="true" />返回队列</button>
      </div>
      <div class="q-page">
        <div v-if="step === 'LOADING' || step === 'SUBMITTING'" class="creation-done" aria-live="polite">
          <h2>{{ step === 'LOADING' ? '正在准备创建页面' : '正在创建玩家账户' }}</h2>
          <p>{{ step === 'LOADING' ? '请稍候。' : '请保持页面打开，不要重复提交。' }}</p>
          <div class="q-spinner"></div>
        </div>

        <form v-else-if="step === 'FORM'" @submit.prevent="submit">
          <h1 class="q-page-title">创建玩家账户</h1>
          <p class="q-intro">玩家账户包含玩家资料和登录密码。创建后，玩家资料会保存到当前机厅的玩家资料库；之后可以使用 QQ 和密码登录账户，自行修改资料。</p>
          <label class="q-label" for="creation-nickname">玩家昵称</label>
          <input id="creation-nickname" v-model="draft.nickname" class="q-input" maxlength="18" autocomplete="nickname" placeholder="输入现场容易辨认的昵称" />
          <p class="q-label">性别</p>
          <div class="q-seg" role="radiogroup" aria-label="性别">
            <button v-for="value in ['MALE', 'FEMALE', 'UNDISCLOSED']" :key="value" type="button" role="radio"
              :class="{ 'is-on': draft.gender === value }" :aria-checked="draft.gender === value" @click="draft.gender = value">{{ genderLabel(value) }}</button>
          </div>
          <label class="q-label" for="creation-qq">QQ 号</label>
          <input id="creation-qq" v-model="draft.qq_number" class="q-input" inputmode="numeric" maxlength="12" autocomplete="username" placeholder="5 至 12 位数字"
            @input="draft.qq_number = draft.qq_number.replace(/\D/g, '').slice(0, 12)" />
          <p class="q-hint">QQ 用于登录玩家账户、现场联系和排队通知。</p>
          <p class="q-label">默认游玩偏好</p>
          <div class="q-seg" role="radiogroup" aria-label="默认游玩偏好">
            <button v-for="value in ['SOLO', 'OPEN_TO_JOIN', 'ASK_EVERY_TIME']" :key="value" type="button" role="radio"
              :class="{ 'is-on': draft.default_preference === value }" :aria-checked="draft.default_preference === value"
              @click="draft.default_preference = value">{{ preferenceLabel(value) }}</button>
          </div>
          <label class="q-label" for="creation-password">账户密码</label>
          <input id="creation-password" v-model="draft.password" class="q-input" type="password" minlength="8" maxlength="128" autocomplete="new-password" placeholder="至少 8 个字符" />
          <p class="q-hint">请设置本人能够记住的密码；忘记密码时，需要联系管理员重置。</p>
          <label class="q-label" for="creation-password-again">再次输入密码</label>
          <input id="creation-password-again" v-model="draft.password_confirmation" class="q-input" type="password" minlength="8" maxlength="128" autocomplete="new-password" placeholder="再次输入账户密码" />
          <p class="q-hint">创建玩家账户后，QQ 号会显示在网页端的登记详情中，现场终端默认不能编辑这份玩家资料；之后可以登录账户更改这两项设置。</p>
          <MobileProfileSettings :settings="draft" :show-visibility="false" @change="updateSetting" />
          <p v-if="errorDetail" class="q-hint is-red" role="alert">{{ errorDetail }}</p>
          <div class="q-fixed"><div>
            <button class="q-primary" :class="{ 'is-off': !formValid }" type="submit" :disabled="submitting">确认创建并绑定</button>
          </div></div>
        </form>

        <template v-else-if="step === 'SUCCESS'">
          <div class="creation-done" aria-live="polite">
            <h2>玩家账户已创建</h2>
            <p>{{ resultDetail }}</p>
            <p>当前浏览器已经登录这个玩家账户，可以返回队列继续操作。</p>
          </div>
          <div class="q-fixed"><div><button class="q-primary" type="button" @click="leaveFlow">返回队列</button></div></div>
        </template>

        <template v-else>
          <div class="q-status t-warn">
            <b class="q-status-title">{{ step === 'SUBMIT_ERROR' ? '暂时无法确认创建结果' : '无法继续创建玩家账户' }}</b>
            <span>{{ step === 'SUBMIT_ERROR' ? resultDetail : errorDetail }}</span>
          </div>
          <div class="q-button-stack">
            <button class="q-primary" type="button" @click="initialize">重新打开</button>
            <button class="q-secondary" type="button" @click="leaveFlow">返回队列</button>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.creation-done { margin: 12px 0 14px; text-align: center; }
.creation-done h2 { margin: 0 0 6px; font-size: 22px; font-weight: 600; }
.creation-done p { margin: 0 0 8px; font-size: 14px; color: var(--q-muted); }
</style>
