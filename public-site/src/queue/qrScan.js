// 扫码 on the website (docs/mockups/web-scan-2026-12.html): what a text read from a QR code leads
// to. The terminal's codes are this website's address with one parameter, as the player app reads
// them (android/player-client/.../QrLinks.kt) and as QueueStatusPanel.vue opens them on load:
//   ?on_site=<minute>.<signature>[&machine=<id>]   the home page and the machines (1.1.0)
//   ?account_binding=<token>                        绑定玩家账户
//   ?player_profile_creation=<token>                创建玩家账户
//   ?mobile_registration=<token>                    使用移动设备登记 of older terminals
// Maintainer 2026-12-05 (“按推荐实现”): all four are opened, and only on this website's own
// address; a code of another venue is named as such and not opened, anything else is unreadable.

const TOKEN = /^[A-Za-z0-9_-]{32,128}$/
// <minute>.<16 characters of base64url> (the terminal's OnSiteCodes.code).
const ON_SITE_CODE = /^\d{1,15}\.[A-Za-z0-9_-]{16}$/
const MACHINE_ID = /^[A-Za-z0-9]{1,8}$/
// When a link carries more than one, the first wins, as in the player app.
const KINDS = ['mobile_registration', 'player_profile_creation', 'account_binding', 'on_site']

// The terminal's link in [text]: { parameter, value, machine, origin }, or null.
export function parseTerminalLink(text) {
  let url
  try {
    url = new URL(String(text || '').trim())
  } catch {
    return null
  }
  if (url.protocol !== 'https:' && url.protocol !== 'http:') return null
  const parameter = KINDS.find((kind) => url.searchParams.get(kind))
  if (!parameter) return null
  const value = url.searchParams.get(parameter)
  if (!(parameter === 'on_site' ? ON_SITE_CODE : TOKEN).test(value)) return null
  let machine = ''
  if (parameter === 'on_site' && url.searchParams.get('machine')) {
    machine = url.searchParams.get('machine')
    if (!MACHINE_ID.test(machine)) return null
  }
  return { parameter, value, machine, origin: url.origin }
}

// What the scan page does with [text], read on the page at [location]:
//   { kind: 'OPEN', url }   the address to open in this page: this page's own path with the one
//                           parameter (and the machine) of the code, nothing else of it;
//   { kind: 'OTHER_VENUE' } a code of the terminal on another website;
//   { kind: 'UNREADABLE' }  anything else.
export function readScannedText(text, location) {
  const link = parseTerminalLink(text)
  if (!link) return { kind: 'UNREADABLE' }
  if (link.origin !== location.origin) return { kind: 'OTHER_VENUE' }
  const query = new URLSearchParams({ [link.parameter]: link.value })
  if (link.machine) query.set('machine', link.machine)
  return { kind: 'OPEN', url: `${location.pathname}?${query.toString()}` }
}
