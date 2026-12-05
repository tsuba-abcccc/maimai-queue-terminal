// Builds the project's own site (maimaiq.abcccc.top) into dist/. No dependencies: node build.mjs
import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync, cpSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { drawings as baseDrawings } from './drawings.mjs'
import { drawings as drawings12 } from './drawings-1.2.mjs'
const drawings = { ...baseDrawings, ...drawings12 }
import { covers } from './covers.mjs'
import * as coming from './drawings-next.mjs'

const ROOT = fileURLToPath(new URL('.', import.meta.url))
// --next: the content of the version that is not out yet (content/next, drawings-next.mjs), into dist-next.
const NEXT = process.argv.includes('--next')
const DIST = resolve(ROOT, NEXT ? 'dist-next' : 'dist')
const RENAMED = []
const renamed = (s) => RENAMED.reduce((t, [a, n]) => t.replaceAll(a, n), s)
if (NEXT) {
  for (const set of [drawings, covers]) for (const name of Object.keys(set)) set[name] = renamed(set[name])
  Object.assign(drawings, coming.drawings)
  Object.assign(covers, coming.covers)
}
const next = (path) => join(ROOT, 'content/next', path)
const source = (path) => readFileSync(NEXT && existsSync(next(path)) ? next(path) : join(ROOT, 'content', path), 'utf8')
const listed = (dir) => [...new Set([...readdirSync(join(ROOT, 'content', dir)), ...(NEXT && existsSync(next(dir)) ? readdirSync(next(dir)) : [])])].filter((f) => f.endsWith('.md')).sort()
const site = JSON.parse(readFileSync(join(ROOT, 'content/site.json'), 'utf8'))
const releases = [...(NEXT && existsSync(next('releases.json')) ? JSON.parse(readFileSync(next('releases.json'), 'utf8')) : []), ...JSON.parse(readFileSync(join(ROOT, 'content/releases.json'), 'utf8'))]
// Changes with the style sheet and the pictures, so that a page never goes with an older copy in a cache.
const V = createHash('sha256').update(readFileSync(join(ROOT, 'assets/style.css'))).update(JSON.stringify([drawings, covers])).digest('hex').slice(0, 8)
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

// --- articles -------------------------------------------------------------
function readPost(file) {
  const raw = source(`posts/${file}`)
  const m = raw.match(/^---\n([\s\S]*?)\n---\n([\s\S]*)$/)
  if (!m) throw new Error(`${file}: no front matter`)
  const meta = {}
  for (const line of m[1].split('\n')) {
    const i = line.indexOf(':')
    meta[line.slice(0, i).trim()] = line.slice(i + 1).trim()
  }
  for (const key of ['title', 'version', 'date', 'summary', 'cover']) if (!meta[key]) throw new Error(`${file}: ${key} missing`)
  return { ...meta, slug: file.replace(/\.md$/, ''), blocks: parse(m[2], file) }
}
// Blocks: a paragraph, a ## heading, or :::kind … ::: (the kinds are in html()).
function parse(body, file) {
  const blocks = []
  const lines = body.trim().split('\n')
  for (let i = 0; i < lines.length; i++) {
    const open = lines[i].match(/^:::(figure|rule|timeline|queue|steps|rows|states|tiles|icons|tip)\s*(.*)$/)
    if (open) {
      const inner = []
      for (i++; i < lines.length && lines[i] !== ':::'; i++) inner.push(lines[i])
      if (i >= lines.length) throw new Error(`${file}: ::: not closed`)
      blocks.push({ kind: open[1], cls: open[2].trim(), lines: inner.filter(Boolean) })
    } else if (lines[i].startsWith('## ')) {
      blocks.push({ kind: 'h2', text: lines[i].slice(3).trim() })
    } else if (lines[i].trim()) {
      blocks.push({ kind: 'p', text: lines[i].trim() })
    }
  }
  return blocks
}
const image = (name, up) => {
  if (!drawings[name]) throw new Error(`no drawing ${name}`)
  return `${up}assets/drawings/${name}.svg?v=${V}`
}
function figure(block, up) {
  const cls = block.cls === 'card' ? 'card-like' : block.cls
  const cells = block.lines.map((line) => {
    const m = line.match(/^!\[(.+?)\]\((.+?)\)(?:\{(.+?)\})?$/)
    if (!m) throw new Error(`figure line: ${line}`)
    const [, caption, name, options = ''] = m
    const width = options.match(/w=(\d+)/)
    const ring = options.match(/ring=([\d.,]+)/)
    const r = ring ? ring[1].split(',') : null
    return `<figure${width ? ` style="flex:0 1 ${width[1]}px"` : ''}><div class="shot"><img src="${image(name, up)}" alt="${esc(caption)}" loading="lazy">${
      r ? `<i class="ring" style="left:${r[0]}%;top:${r[1]}%;width:${r[2]}%;height:${r[3]}%"></i>` : ''}</div><figcaption>${esc(caption)}</figcaption></figure>`
  })
  return `<div class="fig ${cls}">${cells.join('')}</div>`
}
const positions = (spec) => spec.split(';').map((p, i) =>
  `<div class="pos"><i>第 ${i + 1} 轮</i><div>${p.split('+').map((r) => `<span class="tile">${esc(r.trim())}</span>`).join('')}</div></div>`).join('')
// [text](guide:slug) is a link to a chapter; the slug must exist.
const inline = (text, up) => esc(text).replace(/\[([^\]]+)\]\(guide:([a-z-]+)\)/g, (_, t, slug) => {
  if (!chapters.some((c) => c.slug === slug)) throw new Error(`no chapter ${slug}`)
  return `<a href="${up}guide/${slug}/">${t}</a>`
})
function html(post, up) {
  return post.blocks.map((b) => {
    const cells = (l) => l.split('|').map((x) => x.trim())
    if (b.kind === 'p') return `<p>${inline(b.text, up)}</p>`
    if (b.kind === 'h2') return `<h2>${esc(b.text)}</h2>`
    if (b.kind === 'tip') return `<div class="tip">${b.lines.map((l) => `<p>${inline(l, up)}</p>`).join('')}</div>`
    if (b.kind === 'steps') return `<ol class="card steps">${b.lines.map((l) => { const [t, d] = cells(l); return `<li><b>${esc(t)}</b><span>${inline(d, up)}</span></li>` }).join('')}</ol>`
    if (b.kind === 'rows') return `<dl class="card defs">${b.lines.map((l) => { const [t, d] = cells(l); return `<div><dt>${esc(t)}</dt><dd>${inline(d, up)}</dd></div>` }).join('')}</dl>`
    if (b.kind === 'states') return `<dl class="card defs">${b.lines.map((l) => { const [kind, t, d] = cells(l); return `<div><dt><span class="swatch ${esc(kind)}">${esc(t)}</span></dt><dd>${inline(d, up)}</dd></div>` }).join('')}</dl>`
    if (b.kind === 'tiles') return `<dl class="card defs tilelist">${b.lines.map((l) => { const [name, state, tone, d] = cells(l); return `<div><dt><span class="rt solo ${esc(tone)}"><b>${esc(name)}</b><small>${esc(state)}</small></span></dt><dd>${inline(d, up)}</dd></div>` }).join('')}</dl>`
    if (b.kind === 'icons') return `<dl class="card defs iconlist">${b.lines.map((l) => { const [name, t, d] = cells(l); return `<div><dt><span class="op${name === 'leave' ? ' redop' : ''}"><span>${icon({ pref: 'change-preference', transfer: 'transfer', postpone: 'postpone', leave: 'leave-queue' }[name], 24)}</span></span><b>${esc(t)}</b></dt><dd>${inline(d, up)}</dd></div>` }).join('')}</dl>`
    if (b.kind === 'figure') return figure(b, up)
    if (b.kind === 'rule') return `<div class="rule">${b.lines.map((l) => `<p>${esc(l)}</p>`).join('')}</div>`
    if (b.kind === 'timeline') return `<div class="tl">${b.lines.map((l) => {
      const [t, title, note, tone] = l.split('|').map((x) => x.trim())
      return `<div class="${esc(tone)}"><div class="t">${esc(t)}</div><div class="d"></div><div>${esc(title)}<small>${esc(note)}</small></div></div>`
    }).join('')}</div>`
    return `<div class="queue">${b.lines.map((l) => {
      const [title, spec] = l.split('|').map((x) => x.trim())
      return `<section><h4>${esc(title)}</h4><div class="line">${positions(spec)}</div></section>`
    }).join('')}</div>`
  }).join('\n')
}
// The same article without pictures, for posting elsewhere.
function plain(post) {
  const out = [`【新功能：${post.title}】`]
  for (const b of post.blocks) {
    if (b.kind === 'p') out.push(b.text)
    if (b.kind === 'rule' || b.kind === 'tip') out.push(b.lines.join('\n'))
    if (b.kind === 'h2') out.push(b.text)
    if (b.kind === 'rows' || b.kind === 'steps') out.push(b.lines.map((l) => l.split('|').map((x) => x.trim()).join('：')).join('\n'))
    if (b.kind === 'timeline') out.push(b.lines.map((l) => { const [t, a, n] = l.split('|').map((x) => x.trim()); return `${t} ${a} → ${n}` }).join('\n'))
    if (b.kind === 'queue') out.push(b.lines.map((l) => {
      const [t, spec] = l.split('|').map((x) => x.trim())
      return `${t}：\n${spec.split(';').map((p) => { const n = p.split('+').map((x) => x.trim()); return n.length > 1 ? `${n.join(' 与 ')} 共同游玩` : n[0] }).join(' → ')}`
    }).join('\n\n'))
  }
  return out.join('\n\n') + '\n'
}

// --- pages ----------------------------------------------------------------
const NAV = [['', '首页'], ['guide/', '指南'], ['news/', '新功能'], ['design/', '设计'], ['versions/', '版本'], ['venues/', '给机厅']]
function page({ path, title, description, body, active, image: og }) {
  const up = '../'.repeat(path.split('/').filter(Boolean).length)
  const full = title ? `${title} · ${site.name}` : site.name
  const out = `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#f5f5f7">
<title>${esc(full)}</title><meta name="description" content="${esc(description)}">
<meta property="og:title" content="${esc(full)}"><meta property="og:description" content="${esc(description)}"><meta property="og:url" content="${site.origin}/${path}"><meta property="og:type" content="website">${og ? `<meta property="og:image" content="${site.origin}/assets/og.png">` : ''}
<link rel="canonical" href="${site.origin}/${path}"><link rel="icon" type="image/svg+xml" href="${up}assets/favicon.svg"><link rel="stylesheet" href="${up}assets/style.css?v=${V}"></head>
<body><header class="top"><div class="wrap"><a class="brand" href="${up || './'}"><img src="${up}assets/logo.svg" alt="">${site.name}</a><nav class="seg" aria-label="页面">${
    NAV.map(([p, label]) => `<a href="${up}${p || (up ? '' : './')}"${p === active ? ' class="on" aria-current="page"' : ''}>${label}</a>`).join('')}</nav></div></header>
<main><div class="wrap">${body(up)}</div></main>
<footer class="foot"><div class="wrap"><a class="btn second back" href="${site.home}">返回 ${new URL(site.home).host}</a><p>${esc(site.statement)}</p><div class="links"><a href="${site.repository}">GitHub</a><a href="${up}guide/">使用指南</a><a href="${site.repository}/blob/main/LICENSE">GPL-3.0</a><a href="https://beian.miit.gov.cn/" rel="nofollow">${site.icp}</a></div></div></footer></body></html>
`
  const file = join(DIST, path, 'index.html')
  mkdirSync(dirname(file), { recursive: true })
  writeFileSync(file, out)
}
function cover(post, up) {
  if (!covers[post.cover]) throw new Error(`${post.slug}: no cover ${post.cover}`)
  return `<img class="cov" src="${up}assets/covers/${post.cover}.svg?v=${V}" alt="" width="331" height="190">`
}
const card = (post, up) => `<a class="card post" href="${up}news/${post.slug}/">${cover(post, up)}<div class="txt"><b>${esc(post.title)}</b><span>${esc(post.summary)}</span><span class="meta">${post.version} 版本起·${day(post.date)}</span></div></a>`
const day = (d) => { const [y, m, dd] = d.split('-').map(Number); return `${y} 年 ${m} 月 ${dd} 日` }
const row = (title, text, href) => href
  ? `<a class="row" href="${href}"><b>${title}</b><span>${text}</span><i class="go" aria-hidden="true">›</i></a>`
  : `<div class="row"><b>${title}</b><span>${text}</span></div>`
const step = (n, title, text) => `<div class="row num-row"><i class="num">${n}</i><b>${title}</b><span>${text}</span></div>`

const order = ['1.1.1-notifications', '1.1.1-recommended-order', '1.1.1-synced-settings', '1.1.0-mobile-app', '1.1.0-scan-to-join', '1.1.0-scan-check-in', '1.1.0-player-account', '1.0.2-versions', '1.0.1-registration-menu', '1.0.1-registration-log', '1.0.1-terminal-update', '1.0.0-paired-machines', '1.0.0-solo-pass', '1.0.0-postpone', '1.0.0-wait-estimate', '1.0.0-fixed-pair', '1.0.0-profile-library', '1.0.0-redesign', '0.13.3-scan-create', '0.13.2-avatar', '0.13.0-management', '0.12.0-web-account', '0.11.0-player-number', '0.10.2-local', '0.10.0-groups']
const PARTS = [['入门', ['start', 'home']], ['加入排队', ['join-terminal', 'join-phone', 'online']], ['游玩', ['playing', 'postpone', 'together', 'two-machines']], ['管理登记', ['manage', 'fix']], ['资料和手机', ['profile', 'phone']], ['其他', ['venue', 'faq']]]
const files = listed('posts')
const rank = (p) => { const i = order.indexOf(p.slug); return i < 0 ? -1 : i } // a new article goes first until it is placed
const posts = files.map(readPost).sort((a, b) => rank(a) - rank(b) || b.date.localeCompare(a.date))
const pinned = posts.filter((p) => p.pinned).sort((x, y) => x.pinned - y.pinned)
const latest = releases[0]
const chapters = listed('guide').map((file) => {
  const [, head, body] = (NEXT ? renamed(source(`guide/${file}`)) : source(`guide/${file}`)).match(/^---\n([\s\S]*?)\n---\n([\s\S]*)$/)
  const meta = Object.fromEntries(head.split('\n').map((l) => [l.slice(0, l.indexOf(':')), l.slice(l.indexOf(':') + 1).trim()]))
  if (!PARTS.some(([, slugs]) => slugs.includes(file.slice(3, -3)))) throw new Error(`${file}: not in any part of the guide`)
  return { ...meta, slug: file.slice(3, -3), blocks: parse(body, file) }
})
const series = (post) => (post.version.startsWith('0.') ? '1.0.0 之前' : post.version.split('.').slice(0, 2).join('.'))

rmSync(DIST, { recursive: true, force: true })
mkdirSync(DIST, { recursive: true })
cpSync(join(ROOT, 'assets'), join(DIST, 'assets'), { recursive: true })
mkdirSync(join(DIST, 'assets/drawings'), { recursive: true })
mkdirSync(join(DIST, 'assets/covers'), { recursive: true })
for (const [name, drawing] of Object.entries(covers)) writeFileSync(join(DIST, `assets/covers/${name}.svg`), drawing)
for (const [name, drawing] of Object.entries(drawings)) writeFileSync(join(DIST, `assets/drawings/${name}.svg`), drawing)
// The logo and the operation icons are the product's own files, so that they cannot differ.
const product = (path) => readFileSync(resolve(ROOT, '..', path), 'utf8')
writeFileSync(join(DIST, 'assets/logo.svg'), product('docs/branding/maimai-q-logo.svg'))
writeFileSync(join(DIST, 'assets/favicon.svg'), product('public-site/public/favicon.svg'))
for (const kind of ['terminal', 'player', 'management', 'local']) writeFileSync(join(DIST, `assets/icon-${kind}.svg`), product(`docs/branding/maimai-q-icon-${kind}.svg`))
const ICONS = new Function(`return ${product('public-site/src/queue/OperationIcon.vue').match(/const ICONS = (\{[\s\S]*?\n\})/)[1]}`)()
const icon = (name, size = 26) => {
  const i = ICONS[name]
  if (!i) throw new Error(`no icon ${name}`)
  const rect = ([x, y, w, h, r], extra = '') => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}"${extra}/>`
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${
    (i.faintRects || []).map((r) => rect(r, ' opacity=".45"')).join('')}${(i.rects || []).map((r) => rect(r)).join('')}${
    (i.circles || []).map(([x, y, r]) => `<circle cx="${x}" cy="${y}" r="${r}"/>`).join('')}${(i.paths || []).map((d) => `<path d="${d}"/>`).join('')}</svg>`
}

const point = (title, text) => `<div class="card point"><h2>${title}</h2><p>${text}</p></div>`
const show = (title, text, pictures, flip, href = '') => `<section class="show${flip ? ' flip' : ''}"><div class="say"><h2>${title}</h2>${text.map((t) => `<p>${t}</p>`).join('')}${href ? `<a class="more" href="${href}">了解详情 ›</a>` : ''}</div><div class="pics">${pictures}</div></section>`
const pic = (name, alt, up, cls = '') => `<img class="pic ${cls}" src="${image(name, up)}" alt="${alt}" loading="lazy">`
const local = latest.downloads.find(([n]) => n === '本地版')[1]

page({
  path: '', active: '', title: '', image: 't-home',
  description: '机厅电子排卡板。只需要一台 Android 10 以上系统的平板，并可以在手机上查看队列与预计等待时间。',
  body: (up) => `<section class="head"><h1>机厅电子排卡板</h1><p class="lead">沿用实物排卡板的挪卡方式，并可以在手机上查看队列与预计等待时间。</p><div class="btns"><a class="btn" href="${up}guide/">使用指南</a><a class="btn second" href="${up}venues/">部署到机厅</a></div><p class="mini"><span>maimai Q 的 Q 取自 Queue。</span><span>虽以 maimai 命名，也适用于其他音游机台。</span></p></section>
<div class="stage"><div class="screen"><img src="${image('t-home', up)}" alt="现场终端的排队首页"></div><img class="hand" src="${image('app-queue', up)}" alt="移动端的排队状态"></div>
<div class="points">${
    point('只需要一台平板', '安装在 Android 10 以上系统的平板上即可在本地使用，不需要服务器和网络。从家里带一台平板到机厅就可以开始排卡。')}${
    point('模拟实物挪卡', '正常轮换的结果与手动挪卡一致，需要调整时也可以直接拖动。换成电子排卡板不会让排队变得更复杂。')}${
    point('适配各种音游机台', '舞萌 DX、中二节奏、Ongeki、舞立方、太鼓达人等机台都可以使用。一台终端最多管理 10 台机台。')}</div>
${show('单刷也可以让队列更快一些', ['单人游玩的玩家排在中间时，前方允许他人加入的玩家可能只好独自游玩一轮。经本人同意后，后方的玩家可以越过这份登记，与前方的玩家共同游玩。', '真实的等待顺序不变，任何登记的游玩轮次都不会推迟。'], `<div class="queue">${[['没有允许越过', 'A ; B（单人） ; C'], ['B 允许后方的登记越过', 'A + C ; B（单人）']].map(([t, spec]) => `<section><h4>${t}</h4><div class="line">${positions(spec)}</div></section>`).join('')}</div>`, false, `${up}news/1.0.0-solo-pass/`)}
${show('自动在两台机台之间安排登记', ['自然排队时可以两台机台都等，灵活却可能让刚玩完一台的人很快又玩上另一台。排卡的先后清楚公平，换机台却要回到队尾重新等。', '玩家勾选后，系统按照开始等待的先后，把登记安排到更早能游玩的机台，转至之前会先显示预览。这项功能默认关闭，由机厅决定是否开启。'], pic('t-preview', '另一机台的预览', up, 'd'), true, `${up}news/1.0.0-paired-machines/`)}
${show('结束本轮并自动轮换', ['点击「结束本轮」后，本轮玩家会回到队尾，下一组玩家进入游玩位置。操作后的短时间内可以撤销。', '本轮玩家不再继续游玩时，也可以在这里移除登记。'], pic('t-round', '结束本轮的弹窗', up, 'd'))}
${show('符合直觉的拖动调整', ['每份登记和每个等待位置都支持长按拖动，拖到另一台机台上就可以转至那台机台。', '如果调整会延后其他玩家，终端会列出受影响的玩家并要求确认，以避免恶意操作。'], pic('t-drag', '拖动一份登记', up) + pic('t-drag-confirm', '确认调整等待顺序', up, 'd'), true)}
${show('按游玩偏好安排拼机', ['选择单人游玩会始终单刷，允许他人加入会按照相邻关系自动拼机，与朋友共同游玩会始终与指定的人拼机。', '默认偏好可以保存在玩家资料中，之后加入排队时直接使用。'], pic('t-preference', '选择本次游玩偏好', up))}
${show('三种方式延后登记', ['玩家可以按情况选择暂缓一次、轮空一次或暂时离开，每种方式的适用情况与结果都在选择之前写明。', '玩家轮到时不在现场，其他玩家可以记录未到场并选择处理方式。'], pic('t-postpone', '延后登记的三种方式', up), true)}
${show('在手机上查看和登记', ['网页端和移动端与现场终端同步，可以查看每台机台的队列与预计等待时间，也可以提前创建线上登记。', '线上登记和普通登记一样排队，到店扫码签到后才会安排上机。移动端还会在通知栏显示位置与预计游玩时间。'], `<div class="phones">${pic('app-queue', '移动端的排队状态', up, 'p')}${pic('app-pending', '移动端的待签到登记', up, 'p')}</div>`)}
${show('完整的操作日志', ['队列与每份登记的变化都会记录下来，可以查看一份登记的日志，也可以查看整个机厅的操作日志，为排队争议提供解释。'], pic('t-log', '一份登记的日志', up, 'd'), true)}
<div class="label">其他功能</div><div class="card rows">${[
    ['批量创建登记', '开始使用时已有玩家在等待，可以按人数一次创建再由玩家分别认领。'],
    ['玩家资料库', '保存常来玩家的昵称和默认游玩偏好供下次使用。'],
    ['停止使用', '标记维护或断网的机台和原因，网页端和移动端都能看到，避免跑空。'],
    ['营业时间', '到达闭店时间后不再接收新登记，并保留时间处理现有的队列。'],
    ['本机保存', '队列保存在终端本机，断网时仍可使用。']
  ].map(([t, d]) => row(t, d)).join('')}</div>
<div class="label">最近的新功能</div><div class="posts">${posts.slice(0, 3).map((p) => card(p, up)).join('')}</div>
<div class="label">最新版本</div><div class="card rows">${row(latest.version, `${esc(latest.title)}·${day(latest.date)}`, `${up}versions/`)}</div>
<section class="card call"><h2>下载本地版</h2><p>本地版不需要联网。使用网页端和移动端需要另外部署服务器。</p><div class="btns"><a class="btn" href="${site.repository}/releases/download/${latest.tag}/${local}">下载安装包</a><a class="btn second" href="${up}venues/">了解部署</a></div></section><p class="note">图中的画面为绘制的示意图，机厅、玩家、QQ 号和二维码均为示例。</p>`
})

page({
  path: 'news/', active: 'news/', title: '新功能', description: '各版本新功能的介绍。', image: posts[0].cover,
  body: (up) => `<h1 class="h-page">新功能</h1><p class="lead">各版本的新功能，按版本从新到旧排列。</p>${pinned.length ? `<div class="label">重点功能</div><div class="posts pin">${pinned.map((p) => card(p, up)).join('')}</div>` : ''}${
    [...new Set(posts.map(series))].map((v) => `<div class="label">${v}</div><div class="posts">${posts.filter((p) => series(p) === v && !p.pinned).map((p) => card(p, up)).join('')}</div>`).join('')}`
})
posts.forEach((post, i) => {
  page({
    path: `news/${post.slug}/`, active: 'news/', title: post.title, description: post.summary, image: post.cover,
    body: (up) => `<article class="article"><p class="kind">新功能</p><h1>${esc(post.title)}</h1><p class="when">${post.version} 版本起·${day(post.date)}</p><div class="body">${html(post, up)}</div>${
      post.blocks.some((b) => b.kind === 'figure') ? '<p class="note">图中的画面为绘制的示意图，机厅、玩家、QQ 号和二维码均为示例。</p>' : ''}<div class="next">${
      posts[i - 1] ? `<a href="../${posts[i - 1].slug}/">‹ ${esc(posts[i - 1].title)}</a>` : '<span></span>'}${posts[i + 1] ? `<a href="../${posts[i + 1].slug}/">${esc(posts[i + 1].title)} ›</a>` : ''}</div></article>`
  })
  writeFileSync(join(DIST, 'news', post.slug, 'text.txt'), plain(post))
})

// --- guide ----------------------------------------------------------------
const contents = (up, current) => PARTS.map(([name, slugs]) => `<p class="part">${name}</p>${slugs.map((s) => { const c = chapters.find((x) => x.slug === s); return `<a href="${up}guide/${s}/"${s === current ? ' class="on" aria-current="page"' : ''}>${esc(c.title)}</a>` }).join('')}`).join('')
page({
  path: 'guide/', active: 'guide/', title: '使用指南', description: '给玩家的使用指南：加入排队、签到、延后、拼机和在手机上管理登记。',
  body: (up) => `<h1 class="h-page">使用指南</h1><p class="lead">写给在机厅排队的玩家。第一次使用时先看「第一次排队」，其余章节在需要时查阅。</p>${PARTS.map(([name, slugs]) => `<div class="label">${name}</div><div class="card rows">${slugs.map((s) => { const c = chapters.find((x) => x.slug === s); return row(esc(c.title), esc(c.summary), `${up}guide/${s}/`) }).join('')}</div>`).join('')}<p class="note">适用于 ${latest.version} 版本。想在机厅部署时，见<a href="${up}venues/">给机厅</a>。</p>`
})
const ordered = PARTS.flatMap(([, slugs]) => slugs).map((s) => chapters.find((c) => c.slug === s))
ordered.forEach((c, i) => {
  const before = ordered[i - 1], after = ordered[i + 1]
  page({
    path: `guide/${c.slug}/`, active: 'guide/', title: c.title, description: c.summary,
    body: (up) => `<div class="guide"><nav class="chapters card" aria-label="章节">${contents(up, c.slug)}</nav><details class="chapters-m card"><summary>全部章节</summary>${contents(up, c.slug)}</details><article class="article"><p class="kind">使用指南</p><h1>${esc(c.title)}</h1><p class="when">${esc(c.summary)}</p><div class="body">${html(c, up)}</div>${
      c.blocks.some((b) => b.kind === 'figure') ? '<p class="note">图中的画面为绘制的示意图，机厅、玩家、QQ 号和二维码均为示例。</p>' : ''}<div class="next">${
      before ? `<a href="../${before.slug}/">‹ ${esc(before.title)}</a>` : '<span></span>'}${after ? `<a href="../${after.slug}/">${esc(after.title)} ›</a>` : ''}</div></article></div>`
  })
})

// --- design ---------------------------------------------------------------
const tile = (name, status, cls = '') => `<span class="rt ${cls}"><b>${name}</b><small>${status}</small></span>`
const place = (label, tiles, { right = '', cls = '' } = {}) => `<div class="pl ${cls}"><div class="plh"><i>${label}</i>${right ? `<em>${right}</em>` : ''}</div><div class="plt">${tiles.join('')}</div></div>`
const idea = (picture, title, text) => `<section class="card idea"><div class="draw">${picture}</div><div class="say"><h2>${title}</h2>${text.map((t) => `<p>${t}</p>`).join('')}</div></section>`
const round = (name, label, cls = '') => `<div class="op ${cls}"><span>${icon(name)}</span><b>${label}</b></div>`
const board = (cards) => `<div class="board">${cards.map((g) => `<div class="grp">${g.map((c) => `<span>${c}</span>`).join('')}</div>`).join('')}</div>`
const TERMS = [
  ['登记', '卡片', '一名玩家的一次排队记录。'],
  ['游玩位置', '机台上的一组', '正在对应机台游玩的玩家。'],
  ['等待位置', '排着的一组', '按照顺序和游玩偏好组成的一轮候场玩家。'],
  ['等待顺序', '卡片的先后', '等待中的登记的先后，不包括游玩位置。'],
  ['进入游玩位置', '上机', '轮到这一组游玩。'],
  ['结束本轮', '下机', '本轮玩家回到队尾，下一组进入游玩位置。'],
  ['单人游玩', '单刷', '这份登记独自占用一个位置。'],
  ['允许他人加入', '可以拼机', '与相邻的同样允许他人加入的登记组成一轮。'],
  ['共同游玩', '拼机', '两份登记在同一轮一起游玩。'],
  ['固定组合', '固定拼机', '两份登记始终在同一轮，不参与自动组合。'],
  ['转至其他机台', '换机台', '移至目标机台的队尾重新排队。'],
  ['允许后方的登记越过', '', '单人游玩的登记让后方的登记与前方的登记共同游玩，真实的等待顺序不变。'],
  ['暂缓一次', '', '跳过一次游玩机会，等待顺序不变。'],
  ['轮空一次', '', '下一次轮到时移至队尾。'],
  ['暂时离开', '', '离开期间每次轮到都移至队尾，返回后取消。'],
  ['未到场', '', '轮到时不在现场，由在场的其他玩家记录。'],
  ['线上登记', '远程排队', '到店之前创建的登记，到店后需要签到。'],
  ['临时登记', '', '不保存玩家资料的登记，只用于这一次排队。']
]
page({
  path: 'design/', active: 'design/', title: '设计', description: 'maimai Q 怎样用位置、登记和颜色表示现场的排队，以及应用中的术语。',
  body: (up) => `<h1 class="h-page">设计</h1><p class="lead">怎样用位置、登记和颜色表示现场的排队。</p>
<div class="label">从排卡板到屏幕</div>
<div class="card compare"><div><h3>实物排卡板</h3>${board([['小雨'], ['Rin', 'Kai'], ['南枝']])}</div><div><h3>maimai Q</h3><div class="line2">${
    place('游玩位置 A', [tile('小雨', '单人游玩')], { right: '已游玩 6 分钟', cls: 'play' })}${
    place('位置 A1', [tile('Rin', '允许他人加入'), tile('Kai', '允许他人加入')])}${
    place('位置 A2', [tile('南枝', '单人游玩')])}</div></div></div>
${idea(tile('Rin', '允许他人加入', 'solo'), '登记就是排卡板上的卡片', ['一份登记代表一名玩家的一次排队。上面是昵称，下面的小字是游玩偏好或当前的状态。', '点击登记可以更改偏好、转至其他机台、延后或退出排队。'])}
${idea(place('位置 A1', [tile('Rin', '允许他人加入'), tile('Kai', '允许他人加入')]), '位置就是一起上机的一组', ['两份登记在同一个位置里，表示这一轮共同游玩。位置由系统按照等待顺序和游玩偏好划分，玩家不需要自己凑组。', '编号表示还要等几轮，例如 A1 是机台 A 的下一轮。队列前移后编号随之变化。'])}
${idea(place('游玩位置 A', [tile('小雨', '单人游玩')], { right: '已游玩 6 分钟', cls: 'play' }), '游玩位置就是机台', ['浅蓝色的位置放着正在游玩的玩家，并显示本轮已经游玩的时间。', '结束本轮后，这里的登记回到队尾，下一个位置的登记移进来。'])}
<div class="label">颜色和状态</div>
<div class="states">${[
    [tile('Rin', '允许他人加入', 'solo'), '正在排队', '小字写明游玩偏好。'],
    [tile('Mika', '线上登记·待签到', 'solo teal'), '待签到', '线上登记在完成签到之前显示为青色。'],
    [tile('Kai', '将暂缓一次', 'solo orange'), '延后', '小字写明延后的方式，轮到时生效。'],
    [tile('阿澈', '未到场 1 次', 'solo red'), '未到场', '小字写明次数，正常完成一轮后清除。'],
    [tile('南枝', '允许他人加入', 'solo green'), '刚加入', '刚刚创建的登记显示为绿色，便于在首页找到。'],
    [tile('Yuki', '共同游玩预览', 'solo grey'), '预览', '灰色是系统推算的结果，表示预计会在这一轮共同游玩的玩家。']
  ].map(([t, h, d]) => `<div class="card state">${t}<h3>${h}</h3><p>${d}</p></div>`).join('')}</div>
<div class="label">操作和图标</div>
<div class="card ops"><div class="oprow">${round('change-preference', '更改游玩偏好')}${round('transfer', '转至其他机台')}${round('postpone', '延后游玩')}${round('leave-queue', '退出排队', 'redop')}${round('log', '查看日志')}${round('check-in', '扫码签到', 'tealop')}${round('form-pair', '组成固定组合')}${round('dissolve-pair', '解除固定组合')}</div></div>
${idea(`<img class="pic d" src="${image('t-menu', up)}" alt="登记菜单">`, '登记菜单', ['更改游玩偏好、转至其他机台、延后和退出排队都在登记菜单最上方的圆形按钮中。', '玩家不在现场时，由其他玩家在下方的灰色区域记录未到场。'])}
<div class="label">两台机台之间的安排</div>
<div class="card rows">${[
    ['自然排队', '玩家可以等其中一台，也可以两台都等，哪边空出来就去哪边。两台同时结束一轮时，可能有人刚玩完一台又很快玩上另一台。'],
    ['排卡', '每台机台的先后都固定下来，公平变得清楚可查。想换到另一台，需要回到那一台的队尾重新等。'],
    ['自动安排', '愿意两台都玩的玩家勾选后，系统按照开始等待的先后把登记安排到更早能游玩的一台，刚游玩完的登记排在一直在等的登记之后。'],
    ['由机厅决定', '这项功能默认关闭。玩家认为它有失公平时，机厅可以统一关闭。']
  ].map(([t, d]) => row(t, d)).join('')}</div>
<div class="label">公平与可靠</div>
<div class="card rows">${[
    ['现场终端为准', '网页端和移动端提交的操作都由现场终端按照最新的队列核对后执行。'],
    ['调整需要确认', '会让其他玩家延后的调整都会写明影响到谁，并要求确认已得到同意。'],
    ['不推迟他人的轮次', '后方的登记只有在每份登记的轮次都不会变晚时才会越过。'],
    ['按先后自动安排', '自动转至另一机台的登记不会排到更早开始等待的登记前面。'],
    ['便于提前返回', '已经登记的玩家看到的预计时间偏早，可以提前回到现场等候。'],
    ['转至之前先预览', '系统把登记自动转至另一机台之前会先显示预览，预览不会改变真实的队列。']
  ].map(([t, d]) => row(t, d)).join('')}</div>
<div class="label">术语对照</div>
<div class="card scroll"><table class="table terms"><tr><th>应用中的说法</th><th>常见的说法</th><th>含义</th></tr>${TERMS.map(([a, b, c]) => `<tr><td><b>${a}</b></td><td>${b || '—'}</td><td>${c}</td></tr>`).join('')}</table></div>
<div class="label">标志</div>
<div class="card brandcard"><img src="${up}assets/logo.svg" alt="maimai Q 的标志"><div><p>圆环表示机台和它的八个按键，右下方的开口是队伍进来的方向。环里的圆点是正在游玩的一组，外面的圆点是等待的人，合起来是字母 Q。</p><div class="icons">${
    [['terminal', '现场终端'], ['player', '移动端'], ['management', '管理端'], ['local', '本地版']].map(([k, n]) => `<figure><img src="${up}assets/icon-${k}.svg" alt=""><figcaption>${n}</figcaption></figure>`).join('')}</div></div></div>
<p class="note">图中的画面为绘制的示意图，机厅、玩家、QQ 号和二维码均为示例。</p>`
})

page({
  path: 'versions/', active: 'versions/', title: '版本', description: '各版本的改动和下载。',
  body: (up) => `<h1 class="h-page">版本</h1><p class="lead">写给玩家的改动和写给机厅的升级说明。</p>${releases.map((r) => {
    const about = posts.filter((p) => p.version === r.version)
    return `<section class="card ver"><h2>${r.version}　${esc(r.title)}</h2><p class="date">${day(r.date)}${r.note ? `·${esc(r.note)}` : ''}</p><div class="two">${[['玩家', r.players], ['机厅', r.venues]].filter(([, l]) => l.length).map(([h, l]) => `<div><h3>${h}</h3><ul>${l.map((x) => `<li>${esc(x)}</li>`).join('')}</ul></div>`).join('')}</div>${
      about.length ? `<h3>介绍</h3><ul class="dl">${about.map((p) => `<li><a href="${up}news/${p.slug}/">${esc(p.title)}</a></li>`).join('')}</ul>` : ''}${
      r.downloads ? `<h3>下载</h3><ul class="dl">${r.downloads.map(([n, f]) => `<li><span>${esc(n)}</span><a href="${site.repository}/releases/download/${r.tag}/${f}">${f}</a></li>`).join('')}</ul>` : ''}${
      r.tag && !r.downloads ? `<h3>下载</h3><ul class="dl"><li><a href="${site.repository}/releases/tag/${r.tag}">GitHub 上的 ${r.version}</a></li></ul>` : ''}</section>`
  }).join('')}<p class="note">更早的版本见 <a href="${site.repository}/blob/main/docs/update.md">更新日志</a>。</p>`
})

page({
  path: 'venues/', active: 'venues/', title: '给机厅', description: '在机厅部署 maimai Q 需要准备什么、怎样部署、数据保存在哪里。',
  body: () => `<h1 class="h-page">给机厅</h1><p class="lead">每个机厅部署自己的一份，队列和玩家资料保存在机厅自己的终端和服务器上。</p>
<div class="label">需要准备</div><div class="card rows">${[
    ['现场终端', 'Android 10 或更高的横屏平板，固定摆放并持续供电。'],
    ['服务器', '使用网页端、移动端或管理端时需要；只在现场排队时，安装本地版即可，不需要服务器。'],
    ['域名', '网页端和移动端通过 HTTPS 访问机厅的服务器。'],
    ['现场人员', '正式使用前按本机厅规则完成测试，并安排能够处理误操作和机台故障的人员。']
  ].map(([a, b]) => row(a, b)).join('')}</div>
<div class="label">由哪些部分组成</div><div class="card rows">${[
    ['现场终端', '机厅里横屏的安卓平板，是队列的最终操作端；断网时照常排队。'],
    ['网页端', '查看队列、线上登记、扫码加入排队和签到，管理本人的登记。'],
    ['移动端', '玩家用的安卓应用，另有排队通知和提醒。'],
    ['管理端', '管理员用的安卓应用，处理登记、营业时间和机台设置。'],
    ['机厅实例服务端', '每个机厅部署一份，在各端之间同步。'],
    ['QQ Bot', '暂时停用，重构后随新版本恢复。']
  ].map(([t, d]) => row(t, d)).join('')}</div>
<div class="label">怎样部署</div><div class="card rows">${
    step(1, '下载发布包', `从 <a href="${site.repository}/releases">GitHub Releases</a> 下载发布包和现场终端的安装包。`)}${
    step(2, '部署服务端和网页端', `首次部署按<a href="${site.repository}/blob/main/cloud-server/README.md">服务端部署说明</a>，之后用发布包里的脚本升级；任何一步失败都自动退回。`)}${
    step(3, '安装现场终端', '安装后在“应用设置”中填写服务器地址和令牌，添加机台和营业时间。')}${
    row('发布与部署', '部署脚本、备份、退回和机厅配置。', `${site.repository}/blob/main/docs/deploy.md`)}</div>
<div class="label">数据和隐私</div><div class="card scroll"><table class="table"><tr><th>数据</th><th>终端本机</th><th>服务端私有数据</th><th>公开网页端</th></tr>${[
    ['昵称、机台、队列位置', '是', '是', '是'], ['游玩偏好、暂缓一次、暂时离开、未到场', '是', '是', '是'], ['公开队列事件', '是', '是', '是'], ['当前登记的 QQ 号', '是', '是', '由玩家决定，仅当前登记详情'], ['性别、默认游玩偏好', '是', '是', '否']
  ].map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join('')}</tr>`).join('')}</table></div>
<div class="label">源代码</div><div class="card rows">${row('GitHub', '按 GPL-3.0 发布。', site.repository)}</div>`
})

const urls = ['', 'guide/', ...ordered.map((c) => `guide/${c.slug}/`), 'design/', 'news/', ...posts.map((p) => `news/${p.slug}/`), 'versions/', 'venues/']
writeFileSync(join(DIST, 'sitemap.xml'), `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">${urls.map((u) => `<url><loc>${site.origin}/${u}</loc></url>`).join('')}</urlset>\n`)
writeFileSync(join(DIST, 'robots.txt'), `User-agent: *\nAllow: /\nSitemap: ${site.origin}/sitemap.xml\n`)
console.log(`built ${urls.length} pages, ${posts.length} articles`)
