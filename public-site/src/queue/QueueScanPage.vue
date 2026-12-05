<script setup>
// 扫码 (docs/mockups/web-scan-2026-12.html, maintainer 2026-12-05): the camera full screen, as the
// player app's scan page (ScanScreen.kt): the viewfinder, two lines on a dark backing under it,
// ← 返回 and, where the browser can light the torch, 打开手电筒. A code of the terminal on this
// website opens in this page (qrScan.js), so that the website opened from the home screen keeps
// its sign-in; anything else changes the second line for 3 seconds, and scanning goes on.
//
// The camera is open only while this page is shown and visible. Codes are read by the browser
// (BarcodeDetector, Chrome on Android) or, where it has none (Safari on iPhone), by jsQR, which is
// loaded only then.
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ArrowLeft } from '@lucide/vue'
import { readScannedText } from './qrScan.js'

const emit = defineEmits(['back'])

const TITLE = '扫描现场终端上的二维码'
const HINT = '加入排队、签到、绑定玩家账户和创建玩家账户时，现场终端会显示二维码。'
const MESSAGES = {
  UNREADABLE: '无法识别这张二维码。请扫描现场终端上显示的二维码。',
  OTHER_VENUE: '这张二维码来自另一机厅。请使用手机自带的相机扫描，在浏览器中打开另一机厅的网页端。'
}
const STATES = {
  DENIED: { title: '需要使用相机扫码', text: '请在浏览器设置中允许网页端使用相机，然后点击“重试”。', retry: true },
  UNAVAILABLE: { title: '无法打开相机', text: '请确认这台设备带有相机，且相机没有被其他应用占用，然后点击“重试”。', retry: true },
  UNSUPPORTED: { title: '当前浏览器无法使用相机', text: '请使用手机自带的相机扫描现场终端上的二维码。', retry: false },
  // jsQR could not be loaded (no network).
  OFFLINE: { title: '无法连接服务端', text: '当前没有网络连接，或服务端暂时无法访问。', retry: true }
}
// A code that is not one of the terminal's: its sentence stays while it is in view and for this
// long after.
const MESSAGE_MS = 3000
const FRAME_INTERVAL_MS = 150
// jsQR reads a picture scaled to at most this many pixels on its long side.
const JSQR_LONG_SIDE = 800

// STARTING, SCANNING, READ (a code of this website, opening), or one of STATES.
const state = ref('STARTING')
const message = ref('')
const torchAvailable = ref(false)
const torchOn = ref(false)
const video = ref(null)

let stream = null
let detect = null
let frameTimer = null
let messageTimer = null
let lastText = null
let shown = true
let starting = 0

const cameraShown = computed(() => ['STARTING', 'SCANNING', 'READ'].includes(state.value))
const failure = computed(() => STATES[state.value] || null)
const secondLine = computed(() => {
  if (state.value === 'READ') return '正在读取，请稍候。'
  return MESSAGES[message.value] || HINT
})

function stopCamera() {
  if (frameTimer) window.clearTimeout(frameTimer)
  frameTimer = null
  stream?.getTracks().forEach((track) => track.stop())
  stream = null
  torchAvailable.value = false
  torchOn.value = false
  if (video.value) video.value.srcObject = null
}

async function startCamera() {
  const attempt = ++starting
  stopCamera()
  message.value = ''
  lastText = null
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    state.value = 'UNSUPPORTED'
    return
  }
  state.value = 'STARTING'
  let opened
  try {
    opened = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } }
    })
  } catch (error) {
    if (attempt !== starting) return
    state.value = ['NotAllowedError', 'SecurityError'].includes(error?.name) ? 'DENIED' : 'UNAVAILABLE'
    return
  }
  // The page was left, hidden or started again while the browser asked.
  if (attempt !== starting || !shown) {
    opened.getTracks().forEach((track) => track.stop())
    return
  }
  stream = opened
  try {
    detect = detect || await createDetector()
  } catch {
    stopCamera()
    state.value = 'OFFLINE'
    return
  }
  if (attempt !== starting) return
  video.value.srcObject = stream
  await video.value.play().catch(() => {})
  const track = stream.getVideoTracks()[0]
  torchAvailable.value = Boolean(track?.getCapabilities?.()?.torch)
  state.value = 'SCANNING'
  scheduleFrame()
}

// A function that returns the texts of the codes in a video frame.
async function createDetector() {
  if ('BarcodeDetector' in window) {
    try {
      const formats = await window.BarcodeDetector.getSupportedFormats()
      if (formats.includes('qr_code')) {
        const detector = new window.BarcodeDetector({ formats: ['qr_code'] })
        return async (source) => (await detector.detect(source)).map((code) => code.rawValue)
      }
    } catch {
      // Read by jsQR instead.
    }
  }
  const { default: jsQR } = await import('jsqr')
  const canvas = document.createElement('canvas')
  const context = canvas.getContext('2d', { willReadFrequently: true })
  return async (source) => {
    const scale = Math.min(1, JSQR_LONG_SIDE / Math.max(source.videoWidth, source.videoHeight))
    canvas.width = Math.round(source.videoWidth * scale)
    canvas.height = Math.round(source.videoHeight * scale)
    if (!canvas.width || !canvas.height) return []
    context.drawImage(source, 0, 0, canvas.width, canvas.height)
    const picture = context.getImageData(0, 0, canvas.width, canvas.height)
    const code = jsQR(picture.data, picture.width, picture.height, { inversionAttempts: 'dontInvert' })
    return code ? [code.data] : []
  }
}

function scheduleFrame() {
  if (frameTimer || state.value !== 'SCANNING') return
  frameTimer = window.setTimeout(readFrame, FRAME_INTERVAL_MS)
}

async function readFrame() {
  frameTimer = null
  const source = video.value
  if (state.value !== 'SCANNING' || !source || source.readyState < 2 || !detect) {
    scheduleFrame()
    return
  }
  let texts = []
  try {
    texts = await detect(source)
  } catch {
    texts = []
  }
  for (const text of texts) {
    if (handleText(text)) return
  }
  scheduleFrame()
}

// Returns true when the code opens a page.
function handleText(text) {
  if (state.value !== 'SCANNING') return true
  if (text === lastText) {
    if (message.value) showMessage(message.value)
    return false
  }
  lastText = text
  const result = readScannedText(text, window.location)
  if (result.kind === 'OPEN') {
    state.value = 'READ'
    message.value = ''
    stopCamera()
    // In place of the scan page: 返回 of the page it opens leads to the queue, not back here.
    window.location.replace(result.url)
    return true
  }
  showMessage(result.kind)
  return false
}

function showMessage(kind) {
  message.value = kind
  if (messageTimer) window.clearTimeout(messageTimer)
  messageTimer = window.setTimeout(() => {
    messageTimer = null
    message.value = ''
    lastText = null
  }, MESSAGE_MS)
}

async function toggleTorch() {
  const track = stream?.getVideoTracks()[0]
  if (!track) return
  const next = !torchOn.value
  try {
    await track.applyConstraints({ advanced: [{ torch: next }] })
    torchOn.value = next
  } catch {
    torchAvailable.value = false
  }
}

// The camera closes in the background and opens again on return.
function handleVisibility() {
  shown = document.visibilityState === 'visible'
  if (!shown) {
    starting += 1
    stopCamera()
    if (state.value === 'SCANNING') state.value = 'STARTING'
  } else if (state.value === 'STARTING') {
    startCamera()
  }
}

// A page restored from the browser's back-forward cache after a code opened another one.
function handlePageShow(event) {
  if (event.persisted && state.value === 'READ') startCamera()
}

onMounted(() => {
  document.addEventListener('visibilitychange', handleVisibility)
  window.addEventListener('pageshow', handlePageShow)
  shown = document.visibilityState === 'visible'
  if (shown) startCamera()
})

onBeforeUnmount(() => {
  starting += 1
  stopCamera()
  if (messageTimer) window.clearTimeout(messageTimer)
  document.removeEventListener('visibilitychange', handleVisibility)
  window.removeEventListener('pageshow', handlePageShow)
})
</script>

<template>
  <div class="scan-page">
    <video v-show="cameraShown" ref="video" class="scan-video" playsinline muted autoplay aria-hidden="true"></video>
    <template v-if="cameraShown">
      <div class="scan-fade is-top"></div>
      <div class="scan-fade is-bottom"></div>
      <div class="scan-middle">
        <!-- The viewfinder of the player app: four white corners 36 long, 4 wide, and a blue line. -->
        <svg class="scan-frame" width="250" height="250" viewBox="0 0 250 250" fill="none" aria-hidden="true">
          <g stroke-width="7" stroke="rgba(0,0,0,.28)">
            <path d="M2 38V16Q2 2 16 2H38M212 2H234Q248 2 248 16V38M248 212V234Q248 248 234 248H212M38 248H16Q2 248 2 234V212" />
          </g>
          <g stroke-width="4" stroke="#fff">
            <path d="M2 38V16Q2 2 16 2H38M212 2H234Q248 2 248 16V38M248 212V234Q248 248 234 248H212M38 248H16Q2 248 2 234V212" />
          </g>
        </svg>
        <span class="scan-line" aria-hidden="true"></span>
        <div class="scan-box" aria-live="polite">
          <b>{{ state === 'READ' ? '已识别二维码' : TITLE }}</b>
          <span :class="{ 'is-error': state !== 'READ' && message }">{{ secondLine }}</span>
        </div>
      </div>
      <button v-if="torchAvailable && state === 'SCANNING'" class="scan-torch" type="button" @click="toggleTorch">
        {{ torchOn ? '关闭手电筒' : '打开手电筒' }}
      </button>
    </template>
    <div v-else-if="failure" class="scan-state" role="alert">
      <h1>{{ failure.title }}</h1>
      <p>{{ failure.text }}</p>
      <button v-if="failure.retry" class="q-primary" type="button" @click="startCamera">重试</button>
    </div>
    <button class="scan-back" type="button" @click="emit('back')">
      <ArrowLeft :size="20" aria-hidden="true" />返回
    </button>
  </div>
</template>

<style scoped>
.scan-page { position: fixed; inset: 0; z-index: 40; overflow: hidden; background: #1c1c1e; color: #fff; }
.scan-video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
/* The camera picture may be bright (a white wall, a lamp): dark fades behind 返回 and 打开手电筒,
   a soft shadow on every text over the picture, and the two lines on a dark backing. */
.scan-fade { position: absolute; left: 0; right: 0; pointer-events: none; }
.scan-fade.is-top { top: 0; height: calc(88px + env(safe-area-inset-top)); background: linear-gradient(rgba(0, 0, 0, .45), transparent); }
.scan-fade.is-bottom { bottom: 0; height: calc(150px + env(safe-area-inset-bottom)); background: linear-gradient(transparent, rgba(0, 0, 0, .45)); }
.scan-middle { position: absolute; left: 0; right: 0; top: clamp(76px, calc((100% - 440px) / 2), 210px); display: flex; flex-direction: column; align-items: center; }
.scan-frame { display: block; flex: none; }
.scan-line { position: absolute; top: calc(250px * .46); width: 214px; left: calc(50% - 107px); height: 2px; border-radius: 1px; background: linear-gradient(90deg, rgba(0, 122, 255, 0), #4da3ff, rgba(0, 122, 255, 0)); }
.scan-box { margin: 20px 20px 0; max-width: 360px; padding: 10px 16px; border-radius: 14px; background: rgba(0, 0, 0, .45); text-align: center; text-wrap: balance; text-shadow: 0 1px 4px rgba(0, 0, 0, .6); }
.scan-box b { display: block; font-size: 17px; font-weight: 600; line-height: 22px; }
.scan-box span { display: block; margin-top: 6px; font-size: 13px; line-height: 19px; color: rgba(255, 255, 255, .85); }
.scan-box span.is-error { color: #ff8a80; font-weight: 600; }
.scan-back { position: absolute; left: 16px; top: calc(3px + env(safe-area-inset-top)); height: 44px; display: flex; align-items: center; gap: 2px; padding: 0 8px 0 0; color: #fff; font-size: 15px; font-weight: 500; text-shadow: 0 1px 4px rgba(0, 0, 0, .6); }
.scan-torch { position: absolute; left: 50%; transform: translateX(-50%); bottom: calc(32px + env(safe-area-inset-bottom)); padding: 14px 16px; border-radius: 10px; color: #fff; font-size: 14px; font-weight: 500; text-shadow: 0 1px 4px rgba(0, 0, 0, .6); }
.scan-state { position: absolute; left: 24px; right: 24px; top: clamp(120px, 39%, 330px); max-width: 420px; margin: 0 auto; text-align: center; text-wrap: balance; }
.scan-state h1 { margin: 0; font-size: 20px; font-weight: 600; line-height: 1.3; }
.scan-state p { margin: 12px 0 0; font-size: 13px; line-height: 19px; color: rgba(255, 255, 255, .75); }
.scan-state .q-primary { width: 258px; max-width: 100%; margin: 36px auto 0; }
</style>
