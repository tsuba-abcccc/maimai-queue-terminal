// The covers of the articles: one picture per article, 331 × 190, each showing only the one thing the
// article is about, at a size that can be read on the card. Drawn with the same parts as the screens.
import { C, T, R, L, I, qr, round, AV, width } from './drawings.mjs'

const W = 331, H = 190
const cover = (body) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" font-family="-apple-system,BlinkMacSystemFont,'PingFang SC','Segoe UI','Noto Sans SC',sans-serif">${R(0, 0, W, H, 0, C.pos)}${body}</svg>`
const card = (x, y, w, h, o = {}) => R(x + .5, y + .5, w - 1, h - 1, o.r || 14, o.fill || C.card, o.line || C.line)
const mid = (x, cy, s, size, o = {}) => T(x, cy, s, size, { ...o, a: 'middle' })
const reg = (x, y, w, name, state, o = {}) => R(x + .5, y + .5, w - 1, 55, 12, o.fill || C.card, o.line || C.line) + T(x + 12, y + 21, name, 14, { w: 500, c: o.c }) + T(x + 12, y + 40, state, 11, { c: o.sc || C.sec })
const place = (x, y, w, title, tiles, o = {}) => R(x + .5, y + .5, w - 1, 95, 16, o.play ? C.soft : C.card, o.play ? C.play : C.line) + T(x + 12, y + 18, title, 11, { w: 600, c: o.play ? C.blue : C.sec }) + tiles.map((t, i) => { const tw = (w - 16 - 8 * (tiles.length - 1)) / tiles.length; return reg(x + 8 + i * (tw + 8), y + 32, tw, t[0], t[1], { fill: o.play ? '#fff' : C.pos, line: 'none', ...t[2] }) }).join('')
const arrow = (cx, cy, c = C.ter) => `<path d="M${cx - 9} ${cy}h17M${cx + 2} ${cy - 6}l6 6-6 6" fill="none" stroke="${c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>`
const disc = (cx, cy, r, name, fill) => `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${fill}"/>` + mid(cx, cy, name, r * .8, { w: 600, c: '#fff' })
const button = (x, y, w, s) => R(x, y, w, 40, 12, C.blue) + mid(x + w / 2, y + 20, s, 14, { w: 600, c: '#fff' })
const pill = (x, cy, s, c, bg) => R(x, cy - 10, width(s, 11) + 16, 20, 10, bg) + T(x + 8, cy, s, 11, { w: 600, c })
const ops = (x, y, gap) => ['pref', 'transfer', 'postpone'].map((n, i) => round(x + i * gap, y, 20, n, '', { size: 19 })).join('') + round(x + 3 * gap, y, 20, 'leave', '', { red: true, size: 19 })
const code = (x, y, size) => card(x, y, size, size, { r: 12 }) + qr(x + 12, y + 12, size - 24)
const OPEN = '允许他人加入'

const bell = (cx, cy) => `<path d="M${cx - 9} ${cy + 6}h18c-2-2-3-4-3-9a6 6 0 0 0-12 0c0 5-1 7-3 9zM${cx - 2.5} ${cy + 10}a2.6 2.6 0 0 0 5 0" fill="none" stroke="${C.blue}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>`
export const covers = {
  notifications: card(36, 30, 259, 62) + R(48, 43, 36, 36, 12, C.soft) + bell(66, 61) + T(98, 51, '即将轮到这份登记', 14, { w: 600 }) + T(98, 72, '约 6 分钟后游玩', 11.5, { c: C.sec }) + card(36, 100, 259, 62) + R(48, 113, 36, 36, 12, C.soft) + bell(66, 131) + T(98, 121, '现在轮到本人游玩', 14, { w: 600 }) + T(98, 142, '请前往 左侧·机台 A', 11.5, { c: C.sec }),
  'recommended-order': ['Mika', 'Rin', 'Kai'].map((n, i) => card(54, 26 + i * 47, 223, 42) + disc(80, 47 + i * 47, 13, n[0], AV[i]) + T(104, 47 + i * 47, n, 14, { w: 600 }) + mid(254, 47 + i * 47, String(i + 1), 13, { w: 600, c: i ? C.ter : C.blue })).join(''),
  'synced-settings': card(28, 46, 112, 98) + R(62, 64, 44, 32, 5, 'none', C.blue, 2) + mid(84, 121, '现场终端', 13, { w: 600 }) + `<path d="M152 88h27M172 82l7 6-7 6M179 106h-27M159 100l-7 6 7 6" fill="none" stroke="${C.blue}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>` + card(191, 46, 112, 98) + R(227, 62, 40, 15, 4, 'none', C.blue, 2) + R(227, 81, 40, 15, 4, 'none', C.blue, 2) + mid(247, 121, '服务端', 13, { w: 600 }),
  'mobile-app': card(82, 22, 168, 190, { r: 24 }) + T(98, 51, '我的排队', 10.5, { w: 600, c: C.sec }) + T(98, 72, 'Mika', 16, { w: 600 }) + T(98, 97, '约 24 分钟后游玩', 14, { w: 600, c: C.blue }) + T(98, 118, `位置 A2 · ${OPEN}`, 11, { c: C.sec }) + L(82, 134, 250, 134) + ops(109, 162, 38),
  // 1.1.4: the profile first, then the machine already selected (the one joined last).
  'join-two-pages': card(18, 61, 136, 68) + disc(46, 95, 17, 'M', AV[0]) + T(72, 88, 'Mika', 15, { w: 600 }) + T(72, 108, OPEN, 10.5, { c: C.sec }) +
    arrow(172, 95, C.blue) +
    R(189, 38, 118, 114, 14, '#F5F9FF', C.blue, 2) + T(201, 62, '右侧·机台 B', 13, { w: 600 }) + `<circle cx="290" cy="61" r="9" fill="${C.blue}"/>` + I('check', 290, 61, 11, '#fff', 2.6) +
    T(201, 88, '新登记预计等待', 10, { c: C.ter }) + T(201, 108, '约 23 分钟', 15, { w: 600 }) + T(201, 132, '上次加入的机台', 10, { c: C.blue }),
  'scan-to-join': code(36, 43, 104) + arrow(172, 95, C.blue) + reg(204, 67, 100, 'Mika', OPEN, { fill: '#EAF8EF', line: '#8CCBA3' }),
  'scan-check-in': reg(22, 67, 122, 'Mika', '线上登记·待签到', { fill: C.tealbg, line: '#A9D9CF', sc: C.teal }) + `<circle cx="166" cy="95" r="17" fill="${C.teal}"/>` + I('check', 166, 95, 18, '#fff', 2.6) + reg(188, 67, 122, 'Mika', OPEN),
  'player-account': card(62, 30, 207, 130) + disc(105, 78, 24, 'M', '#5A677D') + T(142, 68, 'Mika', 17, { w: 600 }) + T(142, 90, '玩家编号 123456', 11.5, { c: C.sec }) + L(62, 118, 269, 118) + T(80, 139, '玩家账户', 12.5) + pill(205, 139, '已登录', C.blue, C.soft),
  versions: card(36, 28, 260, 134) + [['现场终端', '1.1.0'], ['移动端', '1.1.0'], ['网页端', '1.1.0']].map(([n, v], i) => { const cy = 50 + i * 45; return (i ? L(50, cy - 22, 282, cy - 22) : '') + T(52, cy, n, 13.5, { w: 600 }) + T(134, cy, v, 12, { c: C.sec }) + pill(190, cy, '已是最新版本', '#248A4B', '#EAF8EF') }).join(''),
  'registration-menu': card(18, 38, 295, 114, { r: 18 }) + [['pref', '更改偏好'], ['transfer', '转至'], ['postpone', '延后']].map(([n, s], i) => round(57 + i * 72, 85, 25, n, s, { size: 24, font: 12 })).join('') + round(273, 85, 25, 'leave', '退出', { size: 24, font: 12, red: true }),
  'registration-log': card(30, 24, 271, 142) + [['将暂缓一次', '21:44'], ['游玩偏好已更改', '21:44'], ['登记已创建', '21:43']].map(([s, t], i) => { const cy = 48 + i * 47; return (i < 2 ? L(54, cy + 8, 54, cy + 40, C.line) : '') + `<circle cx="54" cy="${cy}" r="5" fill="${i ? C.line : C.blue}"/>` + T(74, cy, s, 14, { w: i ? 400 : 600 }) + T(284, cy, t, 12, { c: C.ter, a: 'end' }) }).join(''),
  'terminal-update': card(48, 30, 235, 130) + T(66, 56, '应用详情', 16, { w: 600 }) + T(66, 84, '发现新版本 1.1.0。', 13, { c: C.sec }) + button(66, 106, 199, '下载更新'),
  'paired-machines': place(22, 47, 122, '位置 A7', [['Rin', OPEN]]) + arrow(166, 95, C.blue) + place(188, 47, 122, '位置 B2', [['Rin', '预览', { fill: C.grey, c: C.ter, sc: C.ter }]]),
  'solo-pass': place(16, 47, 200, '第 1 轮', [['A', OPEN], ['C', OPEN]], { play: true }) + place(226, 47, 90, '第 2 轮', [['B', '单人游玩']]),
  postpone: ['暂缓一次', '轮空一次', '暂时离开'].map((s, i) => card(22 + i * 98, 41, 92, 108) + round(68 + i * 98, 80, 22, 'postpone', '', { size: 21 }) + mid(68 + i * 98, 124, s, 14, { w: 600 })).join(''),
  'wait-estimate': card(48, 32, 235, 126) + T(68, 60, '位置 A2', 13, { w: 600, c: C.sec }) + T(68, 91, '约 24 分钟后游玩', 20, { w: 600, c: C.blue }) + R(68, 124, 195, 6, 3, C.hair) + R(68, 124, 124, 6, 3, C.blue),
  'fixed-pair': R(36.5, 47.5, 258, 95, 16, C.card, C.line) + T(48, 65, '位置 B1', 11, { w: 600, c: C.sec }) + reg(44, 79, 96, 'Rin', '固定组合', { fill: C.pos, line: 'none' }) + reg(191, 79, 96, 'Mika', '固定组合', { fill: C.pos, line: 'none' }) + `<circle cx="165.500" cy="107" r="18" fill="${C.soft}"/>` + I('pair', 165.5, 107, 18),
  'profile-library': [['Mika', OPEN], ['Rin', '单人游玩'], ['Kai', '每次询问'], ['Noa', OPEN]].map(([n, s], i) => { const x = 22 + (i % 2) * 148, y = 30 + Math.floor(i / 2) * 68; return card(x, y, 139, 60) + disc(x + 30, y + 30, 18, n[0], AV[i]) + T(x + 57, y + 21, n, 14, { w: 600 }) + T(x + 57, y + 41, s, 10.5, { c: C.sec }) }).join(''),
  redesign: card(18, 24, 295, 142) + T(34, 48, '左侧·', 14, { c: C.sec }) + T(70, 48, '机台 A', 14, { w: 600 }) + R(233, 34, 66, 28, 9, C.blue) + mid(266, 48, '结束本轮', 11.5, { w: 600, c: '#fff' }) + [[30, 88, '游玩位置 A', ['小雨'], true], [124, 118, '位置 A1', ['Rin', 'Kai']], [248, 54, '位置 A2', ['Mika']]].map(([x, w, t, n, play]) => R(x + .5, 74.5, w - 1, 79, 12, play ? C.soft : C.pos, play ? C.play : C.line) + T(x + 9, 89, t, 10, { w: 600, c: play ? C.blue : C.sec }) + n.map((s, i) => { const tw = (w - 12 - 6 * (n.length - 1)) / n.length, tx = x + 6 + i * (tw + 6); return R(tx, 102, tw, 44, 9, '#fff') + T(tx + 8, 124, s, 12.5, { w: 500 }) }).join('')).join(''),
  'scan-create': code(36, 43, 104) + arrow(172, 95, C.blue) + card(204, 52, 100, 86) + disc(254, 84, 18, 'M', AV[0]) + mid(254, 120, '玩家账户', 13, { w: 600 }),
  avatar: [['M', AV[0]], ['雨', AV[2]], ['K', AV[1]]].map(([n, f], i) => disc(78 + i * 88, 88, 34, n, f)).join('') + `<circle cx="104" cy="114" r="13" fill="${C.blue}" stroke="#fff" stroke-width="3"/>` + I('plus', 104, 114, 14, '#fff', 2.4) + ['Mika', '小雨', 'Kai'].map((n, i) => mid(78 + i * 88, 146, n, 13, { w: 500 })).join(''),
  management: card(72, 22, 188, 190, { r: 24 }) + T(90, 49, 'maimai Q 管理端', 15, { w: 600 }) + R(84, 68, 164, 50, 12, C.soft) + T(96, 84, '游玩位置 A', 10.5, { w: 600, c: C.blue }) + T(96, 103, '小雨', 14, { w: 500 }) + R(84, 126, 164, 50, 12, C.pos) + T(96, 142, '位置 A1', 10.5, { w: 600, c: C.sec }) + T(96, 161, 'Rin', 14, { w: 500 }),
  'web-account': card(48, 26, 235, 138, { fill: '#F0F5FE', line: '#A8C8F5' }) + T(66, 49, '我的排队', 11, { w: 600, c: C.sec }) + T(66, 72, 'Mika', 17, { w: 600 }) + pill(212, 72, '已登录', C.blue, '#E3EDFC') + L(48, 92, 283, 92, '#CFE0F8') + ops(90, 128, 50),
  'player-number': card(62, 40, 207, 110) + disc(104, 95, 24, 'M', AV[0]) + T(142, 76, 'Mika', 15, { w: 600 }) + T(142, 98, '玩家编号', 11, { c: C.sec }) + T(142, 121, '123456', 19, { w: 600, c: C.blue }),
  local: R(60, 30, 211, 130, 14, C.text) + R(67, 37, 197, 116, 8, C.page) + T(80, 56, '排队登记', 13, { w: 600 }) + R(207, 46, 46, 20, 7, C.blue) + mid(230, 56, '加入', 10.5, { w: 600, c: '#fff' }) + R(80, 76, 84, 64, 10, C.soft) + T(89, 90, '游玩位置 A', 10, { w: 600, c: C.blue }) + R(86, 102, 72, 32, 8, '#fff') + T(94, 118, '小雨', 12, { w: 500 }) + R(170, 76, 84, 64, 10, C.card) + T(179, 90, '位置 A1', 10, { w: 600, c: C.sec }) + R(176, 102, 72, 32, 8, C.pos) + T(184, 118, 'Rin', 12, { w: 500 }),
  // 1.2.0: the website's 我的排队 card, and the buttons that name what they change.
  'website-redraw': '<g transform="translate(0 8)">' + R(24.5, 26.5, 282, 70, 14, C.soft, '#B9D7FF') + T(40, 45, '我的排队', 10.5, { w: 500, c: C.blue }) + T(40, 68, 'Mika', 16, { w: 600 }) + T(286, 50, '约 9 分钟后游玩', 14, { w: 600, c: C.blue, a: 'end' }) + T(286, 70, '右侧·机台 B·位置 B1', 11, { c: C.sec, a: 'end' }) +
    round(64, 128, 20, 'pref', '', { size: 19 }) + round(136, 128, 20, 'transfer', '', { size: 19 }) + round(208, 128, 20, 'postpone', '', { size: 19 }) + round(280, 128, 20, 'leave', '', { red: true, size: 19 }) + '</g>',
  // 1.2.0: the website on the home screen, and a push of the queue.
  'home-screen-push': R(34, 50, 70, 70, 16, C.blue) + `<circle cx="66" cy="83" r="21" fill="none" stroke="#fff" stroke-opacity=".9" stroke-width="7" stroke-dasharray="6 3"/><circle cx="66" cy="83" r="7" fill="#FFD34D"/><circle cx="88" cy="105" r="5" fill="#fff"/>` + mid(69, 138, 'maimai Q', 12, { w: 600 }) +
    card(124, 58, 186, 68) + T(138, 77, 'maimai Q', 10.5, { w: 600, c: C.sec }) + T(138, 98, '现在轮到本人游玩', 14, { w: 600 }) + T(138, 116, '右侧·机台 B·游玩位置 B', 11, { c: C.sec }),
  // 1.2.0: the player app offers a newer version.
  'app-update': card(48, 30, 235, 130) + T(66, 58, '发现新版本 1.2.1', 16, { w: 600 }) + T(66, 84, '登记不受影响。', 12.5, { c: C.sec }) + button(66, 104, 199, '下载更新'),
  groups: R(22, 56, 287, 78, 18, '#E8E8ED') + R(27, 61, 136, 68, 14, C.card) + mid(95, 84, '1F', 18, { w: 600 }) + mid(95, 110, '机台 A、B', 12, { c: C.sec }) + mid(236, 84, '2F', 18, { w: 600, c: C.sec }) + mid(236, 110, '机台 C、D', 12, { c: C.sec })
}
for (const name of Object.keys(covers)) covers[name] = cover(covers[name])
