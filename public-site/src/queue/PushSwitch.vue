<script setup>
// 这台设备 › 在这台设备上推送, under the four kinds of 排队通知 (1.2.0, web-account-2026-12.html).
// It takes effect at once, apart from 保存设置: on asks the system's permission (only now, when
// the player turns it on), subscribes this browser and saves the subscription with the server;
// off removes both. Where it cannot be used the switch is grey and says why: an iPhone has to add
// the website to the home screen first, and a permission refused in the system can only be given
// there. The group is left out while the server has no push (PUSH_NOT_CONFIGURED), so that no
// switch is shown that cannot work. API: docs/cloud-queue-sync.md, 网页推送.
import { computed, onMounted, ref } from 'vue'
import { openPage } from './pageRoute.js'
import { inAppBrowser, isIos, isStandalone, readyServiceWorker } from './pwa.js'

const props = defineProps({
  // The player account API (…/api/player-account).
  apiUrl: { type: String, required: true }
})

const PUSH_LINES = {
  AVAILABLE: '开启后，上面选择的排队通知也会推送到这台设备。',
  IOS_NOT_INSTALLED: 'iPhone 需要先将网页端添加到主屏幕，并从主屏幕打开后才能开启推送。',
  DENIED: '这台设备已关闭网页端的通知权限，请在系统设置中允许后再开启。',
  UNSUPPORTED: '当前浏览器不支持推送通知。'
}

const configured = ref(false)
const environment = ref('AVAILABLE')
const subscribed = ref(false)
const busy = ref(false)
const error = ref('')
let publicKey = ''

const usable = computed(() => environment.value === 'AVAILABLE')

function pushEnvironment() {
  const supported = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
  if (!supported) return isIos() && !isStandalone() && !inAppBrowser() ? 'IOS_NOT_INSTALLED' : 'UNSUPPORTED'
  return Notification.permission === 'denied' ? 'DENIED' : 'AVAILABLE'
}

function csrfHeaders() {
  const cookie = document.cookie.split(';').map((part) => part.trim())
    .find((part) => part.startsWith('maimai_q_session_csrf='))
  if (!cookie) return {}
  try {
    return { 'X-CSRF-Token': decodeURIComponent(cookie.slice('maimai_q_session_csrf='.length)) }
  } catch {
    return {}
  }
}

async function request(path, options = {}) {
  const response = await fetch(`${props.apiUrl}/push${path}`, {
    credentials: 'include',
    cache: 'no-store',
    ...options,
    headers: { Accept: 'application/json', ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...csrfHeaders(), ...(options.headers || {}) }
  })
  const data = response.status === 204 ? {} : await response.json().catch(() => ({}))
  if (!response.ok) {
    const failure = new Error(data.error || '')
    failure.code = data.code || null
    throw failure
  }
  return data
}

function keyBytes(base64url) {
  const padded = base64url.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(base64url.length / 4) * 4, '=')
  return Uint8Array.from(atob(padded), (character) => character.charCodeAt(0))
}

function sameKey(subscription) {
  const key = subscription?.options?.applicationServerKey
  if (!key) return true
  const current = new Uint8Array(key)
  const wanted = keyBytes(publicKey)
  return current.length === wanted.length && current.every((byte, index) => byte === wanted[index])
}

async function currentSubscription() {
  const registration = await readyServiceWorker()
  return registration ? registration.pushManager.getSubscription() : null
}

onMounted(async () => {
  try {
    publicKey = (await request('/public-key')).public_key || ''
    configured.value = Boolean(publicKey)
  } catch {
    configured.value = false
    return
  }
  environment.value = pushEnvironment()
  if (!usable.value) return
  try {
    const subscription = await currentSubscription()
    if (!subscription) return
    const status = await request(`/subscriptions/status?endpoint=${encodeURIComponent(subscription.endpoint)}`)
    subscribed.value = status.subscribed === true && sameKey(subscription)
  } catch {
    subscribed.value = false
  }
})

async function turnOn() {
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') {
    environment.value = pushEnvironment()
    if (environment.value === 'AVAILABLE') error.value = '没有取得通知权限，推送没有开启。'
    return
  }
  const registration = await readyServiceWorker()
  if (!registration) throw new Error('')
  let subscription = await registration.pushManager.getSubscription()
  // A subscription made with an earlier key of the server cannot be used any more.
  if (subscription && !sameKey(subscription)) {
    await subscription.unsubscribe().catch(() => {})
    subscription = null
  }
  if (!subscription) {
    subscription = await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: keyBytes(publicKey)
    })
  }
  await request('/subscriptions', { method: 'POST', body: JSON.stringify(subscription.toJSON()) })
  subscribed.value = true
}

async function turnOff() {
  const subscription = await currentSubscription()
  if (subscription) {
    await request('/subscriptions', { method: 'DELETE', body: JSON.stringify({ endpoint: subscription.endpoint }) })
    await subscription.unsubscribe().catch(() => {})
  }
  subscribed.value = false
}

async function toggle() {
  if (busy.value || !usable.value) return
  busy.value = true
  error.value = ''
  try {
    if (subscribed.value) await turnOff()
    else await turnOn()
  } catch (failure) {
    error.value = failure?.message || (subscribed.value ? '暂时无法关闭推送，请稍后重试。' : '暂时无法开启推送，请稍后重试。')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <template v-if="configured">
    <p class="q-label">这台设备</p>
    <div class="q-list">
      <div class="q-li push-row" :class="{ 'is-off': !usable }">
        <span class="q-li-main">
          <b>在这台设备上推送</b>
          <span>{{ PUSH_LINES[environment] }}</span>
          <button v-if="environment === 'IOS_NOT_INSTALLED'" class="q-link push-link" type="button" @click="openPage('install')">添加到主屏幕</button>
        </span>
        <button class="push-switch" type="button" role="switch" :aria-checked="subscribed ? 'true' : 'false'"
          aria-label="在这台设备上推送" :disabled="!usable || busy" @click="toggle">
          <span class="q-switch" :class="{ 'is-on': subscribed && usable, 'is-off': !usable || busy }" aria-hidden="true"></span>
        </button>
      </div>
    </div>
    <p v-if="error" class="q-hint is-red" role="alert">{{ error }}</p>
  </template>
</template>

<style scoped>
.push-row { align-items: flex-start; }
.push-row.is-off { background: var(--q-card); }
.push-row.is-off .q-li-main b { color: var(--q-tert); }
.push-row.is-off .q-li-main > span { color: var(--q-muted); }
.push-link { display: inline-block; margin-top: 4px; font-size: 14px; }
.push-switch { flex: none; display: flex; align-items: center; min-height: 44px; margin: -7px 0; }
</style>
