// Pages of the queue site (1.2.0 redraw, docs/plans/web-redesign-2026-12.md): the home page is
// the queue; the own registration, its operations, 加入排队, the player account, the operation log
// and 机厅与系统 are full pages reached by a hash path, so that the browser's back button and the
// "← 返回" button lead back the same way, and the links of the terminal and the server
// (?on_site=, ?mobile_registration=, ?player_profile_creation=, ?account_binding=) keep working
// beside them unchanged. Dialogs (read-only details, last confirmations) are not pages.
import { reactive } from 'vue'

function parse(hash) {
  const path = String(hash || '').replace(/^#\/?/, '').replace(/\/+$/, '')
  // A malformed escape (#/%E0) is kept as written rather than stopping the page.
  const segments = path ? path.split('/').map((part) => {
    try {
      return decodeURIComponent(part)
    } catch {
      return part
    }
  }) : []
  return { path: segments.join('/'), segments, name: segments[0] || 'home' }
}

export const pageRoute = reactive(parse(typeof window === 'undefined' ? '' : window.location.hash))

function sync() {
  const next = parse(window.location.hash)
  pageRoute.path = next.path
  pageRoute.segments = next.segments
  pageRoute.name = next.name
}

// How many pages of this site lie behind the current one in the browser's history, kept in
// history.state, so that "← 返回" goes back exactly as the browser's back button does, and a
// page opened directly (from a notification or a bookmark) goes to its parent instead.
function depth() {
  return Number(window.history.state?.maimaiQDepth) || 0
}

function hashUrl(path) {
  const clean = String(path || '').replace(/^\/+/, '')
  const url = new URL(window.location.href)
  url.hash = clean ? `#/${clean}` : ''
  return url.pathname + url.search + url.hash
}

if (typeof window !== 'undefined') {
  window.addEventListener('popstate', () => {
    sync()
  })
  window.addEventListener('hashchange', () => {
    sync()
  })
}

export function openPage(path) {
  const url = hashUrl(path)
  if (url === window.location.pathname + window.location.search + window.location.hash) return
  window.history.pushState({ ...(window.history.state || {}), maimaiQDepth: depth() + 1 }, '', url)
  sync()
  window.scrollTo(0, 0)
}

// Replaces the current page without a new history entry (after a completed step).
export function replacePage(path) {
  window.history.replaceState({ ...(window.history.state || {}), maimaiQDepth: depth() }, '', hashUrl(path))
  sync()
  window.scrollTo(0, 0)
}

export function leavePage(fallback = '') {
  if (depth() > 0) {
    window.history.back()
    return
  }
  replacePage(fallback)
}

// Back to the queue as the entry this site was opened at, without leaving a second entry of it
// behind (a pushed page replaced by the queue would need one more 返回 to leave the site).
export function returnToHome() {
  const steps = depth()
  if (steps > 0) {
    window.history.go(-steps)
    return
  }
  replacePage('')
}

export function isPage(name) {
  return pageRoute.name === name
}
