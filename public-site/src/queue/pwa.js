// The website as an app on the home screen (1.2.0, docs/plans/web-redesign-2026-12.md): whether
// the page runs from the home screen, inside QQ or WeChat, and the browser's own install prompt.
// The service worker and its update notice are registered in main.js (registerServiceWorker).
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
