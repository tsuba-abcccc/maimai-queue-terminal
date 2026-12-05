// The website as an app on the home screen (1.2.0, docs/plans/web-redesign-2026-12.md): whether
// the page runs from the home screen, inside QQ or WeChat, and the browser's own install prompt.
// The service worker (sw.js, built from src/sw-template.js) is registered from main.js; a new
// version waits until the page's notice 网页端已更新 › 重新载入 (applySiteUpdate).
import { computed, ref } from 'vue'

const hasWindow = typeof window !== 'undefined'

export function isStandalone() {
  if (!hasWindow) return false
  return window.matchMedia?.('(display-mode: standalone)').matches === true || window.navigator.standalone === true
}

// QQ and WeChat open links in their own browser, which cannot add a page to the home screen.
export function inAppBrowser() {
  if (!hasWindow) return false
  return /MicroMessenger|\bQQ\/|MQQBrowser.*\bQQ\b/i.test(window.navigator.userAgent || '')
}

export function isIos() {
  if (!hasWindow) return false
  const agent = window.navigator.userAgent || ''
  return /iPhone|iPad|iPod/.test(agent) || (/Macintosh/.test(agent) && window.navigator.maxTouchPoints > 1)
}

// The browser's install prompt (Chrome and others on Android), kept until it is used.
export const installPrompt = ref(null)
// A newer version of the website is installed and waits for the page to load again.
export const siteUpdateWaiting = ref(false)

if (hasWindow) {
  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault()
    installPrompt.value = event
  })
  window.addEventListener('appinstalled', () => {
    installPrompt.value = null
  })
}

// 添加到主屏幕 in 更多: offered where the page can be added, or where it says how; not from the
// home screen itself.
export const installOffered = computed(() => (
  !isStandalone() && (installPrompt.value !== null || isIos() || inAppBrowser())
))

export async function promptInstall() {
  const event = installPrompt.value
  if (!event) return false
  installPrompt.value = null
  event.prompt()
  const choice = await event.userChoice.catch(() => null)
  return choice?.outcome === 'accepted'
}

let registration = null

// Registers sw.js once the page has loaded; not in the development server, which has none.
export function registerServiceWorker() {
  if (!hasWindow || !('serviceWorker' in navigator) || import.meta.env.DEV) return
  const register = async () => {
    try {
      registration = await navigator.serviceWorker.register('/sw.js', { scope: '/' })
    } catch {
      return
    }
    // Only an update shows the notice: the first worker of a browser just keeps the files. A page
    // that has already loaded the new version (pages come from the network first) lets the new
    // worker take over quietly instead.
    const noticeWaiting = async () => {
      const waiting = registration.waiting
      if (!waiting || !navigator.serviceWorker.controller) return
      if (await pageIsVersionOf(waiting)) {
        waiting.postMessage({ type: 'SKIP_WAITING' })
        return
      }
      siteUpdateWaiting.value = true
    }
    noticeWaiting()
    registration.addEventListener('updatefound', () => {
      const worker = registration.installing
      worker?.addEventListener('statechange', () => {
        if (worker.state === 'installed') noticeWaiting()
      })
    })
    // A page left open for long, or opened again from the home screen, looks for a new version.
    window.setInterval(() => { registration.update().catch(() => {}) }, 30 * 60 * 1000)
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible') registration.update().catch(() => {})
    })
  }
  if (document.readyState === 'complete') register()
  else window.addEventListener('load', register, { once: true })
}

// Whether this page's own script is among the files [worker] keeps, i.e. the page is that build.
async function pageIsVersionOf(worker) {
  const script = document.querySelector('script[type="module"][src]')
  if (!script) return false
  const path = new URL(script.src, window.location.href).pathname
  const files = await new Promise((resolve) => {
    const channel = new MessageChannel()
    const timer = window.setTimeout(() => resolve(null), 2000)
    channel.port1.onmessage = (event) => {
      window.clearTimeout(timer)
      resolve(event.data)
    }
    worker.postMessage({ type: 'PRECACHE' }, [channel.port2])
  })
  return Array.isArray(files) && files.includes(path)
}

// 重新载入: the waiting version takes over, then the page loads again.
export function applySiteUpdate() {
  const waiting = registration?.waiting
  if (!waiting || !navigator.serviceWorker?.controller) {
    window.location.reload()
    return
  }
  navigator.serviceWorker.addEventListener('controllerchange', () => window.location.reload(), { once: true })
  waiting.postMessage({ type: 'SKIP_WAITING' })
}

// The registration once it is ready, for push (webPush.js); null without a service worker.
export async function readyServiceWorker(timeoutMs = 8000) {
  if (!hasWindow || !('serviceWorker' in navigator)) return null
  return Promise.race([
    navigator.serviceWorker.ready,
    new Promise((resolve) => { window.setTimeout(() => resolve(null), timeoutMs) })
  ])
}
