// Queue snapshots (as GET /api/queue-status answers) and the states to look at them in, for
// holding the player app to the website's queue page (export-player-client-fixtures.mjs).
// Every case of the page's normalization and wording that is known to matter appears at least
// once: add a registration or a scenario here when a new case appears on the page.

// 2026-11-28 18:42:00 in Asia/Shanghai.
export const NOW = Date.UTC(2026, 10, 28, 10, 42, 0)
const MINUTE = 60000

const id = (character) => character.repeat(24)

function registration(character, displayId, fields = {}) {
  return {
    registration_id: id(character),
    display_id: displayId,
    preference: 'OPEN_TO_JOIN',
    deferred_once: false,
    skips_one_turn: false,
    temporarily_away: false,
    temporary_away_skipped_turns: 0,
    fixed_pair: false,
    fixed_pair_id: null,
    no_show_count: 0,
    last_no_show_action_was_defer: false,
    online_registration_pending_check_in: false,
    registration_type: 'PLAYER_PROFILE',
    created_at: NOW - 12 * MINUTE,
    online_check_in_started_at: NOW - 12 * MINUTE,
    last_played_at: null,
    ...fields
  }
}

function position(index, registrations, fields = {}) {
  return {
    index,
    position_id: id(String(index % 10)),
    fixed_pair: false,
    estimated_wait_minutes: null,
    registrations,
    common_play_preview: null,
    ...fields
  }
}

function machine(letter, fields = {}) {
  return {
    id: letter,
    name: `机台 ${letter}`,
    remark: '',
    operational: true,
    stop_reason: null,
    stop_reason_detail: null,
    playing_started_at: null,
    playing: [],
    waiting_positions: [],
    registration_count: 0,
    waiting_position_count: 0,
    new_registration_estimated_wait_minutes: 0,
    ...fields
  }
}

const configuration = (fields = {}) => ({
  game_type: 'MAIMAI_DX',
  custom_game_type: null,
  server: 'CHINA',
  custom_server: null,
  game_version: null,
  game_version_visible: false,
  capacity: 2,
  solo_round_minutes: 12,
  shared_round_minutes: 15,
  ...fields
})

const GROUP_ONE = '0'.repeat(31) + '1'
const GROUP_TWO = 'a'.repeat(32)

function snapshot(fields = {}) {
  return {
    schema_version: 8,
    queue_id: '44444444-5555-4666-8777-888888888888',
    revision: 41,
    machine_configuration_revision: 3,
    registration_open: true,
    business_hours: { enabled: false },
    terminal: { online: true, app_version: '1.1.0' },
    venue: { id: 'v-1', code: 'K7Q2M9TD', name: '示例机厅', registered: true },
    capabilities: { online_registration: true, queue_operations: ['SET_ALLOWS_PASSING', 'SKIP_ONE_TURN'], transport: 'polling' },
    test_data: false,
    received_at: NOW - 10000,
    ...fields
  }
}

// A pair of machines in every state a registration can be in.
const busyA = machine('A', {
  name: '左侧·机台 A',
  remark: '左侧',
  stable_id: '1'.repeat(32),
  group_id: GROUP_ONE,
  configuration: configuration(),
  paired_machine_id: 'B',
  playing_started_at: NOW - 8 * MINUTE,
  playing: [
    registration('a', '星野', { preference: 'SOLO', last_played_at: NOW - 40 * MINUTE }),
    registration('b', '越过者', { passing_over: [id('h')] })
  ],
  waiting_positions: [
    position(1, [registration('c', '小雨'), registration('d', '柚子', { passing_over: [id('h'), id('i')] })], {
      estimated_wait_minutes: 4
    }),
    position(2, [registration('e', '青空列车', { deferred_once: true, defer_one_round_used: true })], {
      estimated_wait_minutes: 19,
      common_play_preview: { registration_id: id('c'), display_id: '小雨' }
    }),
    position(3, [
      registration('f', '固定甲', { fixed_pair: true, fixed_pair_id: id('p'), allows_passing: true }),
      registration('g', '固定乙', { fixed_pair: true, fixed_pair_id: id('p'), allows_passing: true })
    ], { fixed_pair: true, estimated_wait_minutes: 34 }),
    position(4, [registration('h', '小王', { preference: 'SOLO', allows_passing: true, registration_type: 'TEMPORARY' })], {
      estimated_wait_minutes: 49
    }),
    position(5, [registration('i', '阿杰', {
      online_registration_pending_check_in: true,
      created_at: NOW - 20 * MINUTE,
      online_check_in_started_at: NOW - 5 * MINUTE,
      qq_number: '23456789'
    })], { estimated_wait_minutes: 61 }),
    position(6, [registration('j', '暂离玩家', { temporarily_away: true, temporary_away_skipped_turns: 2 })], {
      estimated_wait_minutes: null
    }),
    position(7, [registration('k', '轮空玩家', { skips_one_turn: true, temporary_away_skipped_turns: 1 })], {
      estimated_wait_minutes: 75
    }),
    position(8, [registration('l', '未到场玩家', { no_show_count: 2, last_no_show_action_was_defer: true })], {
      estimated_wait_minutes: 90,
      estimated_wait_uncertain: true,
      estimated_wait_upper_minutes: 121
    }),
    position(9, [
      registration('m', '北川', {
        also_queues_at_paired_machine: true,
        paired_arrangement_announced: true,
        paired_arrangement_not_before: NOW + 7 * MINUTE,
        estimated_wait_here_minutes: 105,
        wait_minutes_if_online_missing: 30,
        online_registration_checked_in: true
      }),
      registration('n', '同位玩家', { own_estimated_wait_minutes: 130, own_estimated_wait_uncertain: true, own_estimated_wait_upper_minutes: 140 })
    ], { estimated_wait_minutes: 45, estimated_wait_uncertain: true, estimated_wait_upper_minutes: 105 }),
    position(10, [registration('o', '暂停预告', {
      also_queues_at_paired_machine: true,
      paired_arrangement_announced: true,
      paired_arrangement_not_before: null,
      wait_minutes_if_online_missing: 0
    })], { estimated_wait_minutes: 120 }),
    position(11, [registration('q', '本轮不安排', { also_queues_at_paired_machine: true, skips_paired_machine_this_round: true })], {
      estimated_wait_minutes: 135
    })
  ],
  registration_count: 16,
  waiting_position_count: 11,
  new_registration_estimated_wait_minutes: 150
})

const busyB = machine('B', {
  name: '右侧·机台 B',
  remark: '右侧',
  stable_id: '2'.repeat(32),
  group_id: GROUP_ONE,
  configuration: configuration({ game_version: 'PRiSM', game_version_visible: true }),
  paired_machine_id: 'A',
  playing_started_at: NOW - 25 * MINUTE,
  playing: [registration('r', 'Mio', { preference: 'SOLO' })],
  waiting_positions: [
    position(1, [registration('s', 'Rin')], { estimated_wait_minutes: 0 }),
    position(2, [registration('t', '单人乙', { preference: 'SOLO' })], { estimated_wait_minutes: 12 })
  ],
  // The waiting order of B again, with the registrations of A that may be arranged here.
  paired_waiting_positions: [
    { index: 1, position_id: id('1'), estimated_wait_minutes: 0, registrations: [{ registration_id: id('s'), paired_place_preview: false }, { registration_id: id('m'), paired_place_preview: true }] },
    { index: 2, position_id: id('2'), estimated_wait_minutes: 12, estimated_wait_uncertain: true, registrations: [{ registration_id: id('t'), paired_place_preview: false }] },
    { index: 3, position_id: id('3'), estimated_wait_minutes: 24, registrations: [{ registration_id: id('o'), paired_place_preview: true }] }
  ],
  registration_count: 3,
  waiting_position_count: 2,
  new_registration_estimated_wait_minutes: 24
})

const stoppedC = machine('C', {
  name: '里间·机台 C',
  remark: '里间',
  stable_id: '3'.repeat(32),
  group_id: GROUP_TWO,
  configuration: configuration({ game_type: 'OTHER', custom_game_type: '音游 X', server: 'HIDDEN', capacity: 1 }),
  operational: false,
  stop_reason: 'OTHER',
  stop_reason_detail: '等待配件',
  playing_started_at: NOW - 30 * MINUTE,
  playing: [registration('u', '停机游玩', { preference: 'SOLO' })],
  waiting_positions: [
    position(1, [registration('v', '停机待签', { preference: 'SOLO', online_registration_pending_check_in: true })], { estimated_wait_minutes: null })
  ],
  registration_count: 2,
  waiting_position_count: 1,
  new_registration_estimated_wait_minutes: null
})

const emptyD = machine('D', {
  stable_id: '4'.repeat(32),
  group_id: GROUP_TWO,
  configuration: configuration({ game_type: 'CHUNITHM', server: 'OTHER', custom_server: '私服' })
})

export const snapshots = {
  busy: snapshot({
    machine_groups: [{ id: GROUP_ONE, name: '前厅' }, { id: GROUP_TWO, name: '里间' }],
    default_machine_group_id: GROUP_ONE,
    online_check_in: { minutes: 45, skipped_turns: 1, scan: true },
    machines: { A: busyA, B: busyB, C: stoppedC, D: emptyD }
  }),
  // Previews that do not add up: B keeps its own order.
  brokenPreviews: snapshot({
    machines: {
      A: busyA,
      B: { ...busyB, paired_waiting_positions: [{ index: 1, registrations: [{ registration_id: id('z'), paired_place_preview: true }] }] }
    }
  }),
  closed: snapshot({
    registration_open: false,
    business_hours: { enabled: true, outside: true, closing_soon: false, closing_grace: false, closes_at: NOW - 60 * MINUTE },
    capabilities: { online_registration: false },
    machines: { A: machine('A', { name: '左侧 · 机台 A' }), B: machine('B') }
  }),
  closingGrace: snapshot({
    business_hours: { enabled: true, outside: true, closing_soon: false, closing_grace: true, closes_at: NOW - 5 * MINUTE, registration_closes_at: NOW + 15 * MINUTE },
    machines: {
      A: machine('A', {
        playing_started_at: NOW - 21 * MINUTE,
        playing: [registration('a', '收尾玩家', { preference: 'SOLO' })],
        registration_count: 1
      })
    }
  }),
  closingSoon: snapshot({
    business_hours: { enabled: true, outside: false, closing_soon: true, closing_grace: false, closes_at: NOW + 20 * MINUTE },
    venue: { id: 'v-1', code: '', name: '' },
    machines: {
      A: machine('A', {
        playing_started_at: NOW - 30000,
        playing: [registration('a', '刚上机', { preference: 'SOLO' })],
        waiting_positions: [position(1, [registration('b', '下一位', { preference: 'SOLO', no_show_count: 1 })], { estimated_wait_minutes: 12 })],
        registration_count: 2,
        waiting_position_count: 1,
        new_registration_estimated_wait_minutes: 24
      }),
      B: machine('B', { operational: false, stop_reason: 'MAINTENANCE' })
    }
  }),
  offline: snapshot({
    terminal: { online: false },
    test_data: true,
    machines: {
      A: machine('A', {
        playing_started_at: NOW - 3 * MINUTE,
        playing: [registration('a', '离线游玩')],
        waiting_positions: [position(1, [registration('b', '离线等待')], { estimated_wait_minutes: 9 })],
        registration_count: 2,
        waiting_position_count: 1
      })
    }
  }),
  // Twenty registrations at the only machine: nobody can join.
  full: snapshot({
    machines: {
      A: machine('A', {
        waiting_positions: Array.from({ length: 20 }, (_, index) => (
          position(index + 1, [registration('abcdefghijklmnopqrst'[index], `玩家${index + 1}`, { preference: 'SOLO' })], { estimated_wait_minutes: index * 12 })
        )),
        registration_count: 20,
        waiting_position_count: 20,
        new_registration_estimated_wait_minutes: 240
      })
    }
  })
}

// When and as whom each snapshot is looked at. `own` are the registration ids of the signed-in
// account (null: nobody is signed in); `age` is how long ago the snapshot was received.
export const views = [
  { name: 'busy, nobody signed in', snapshot: 'busy', own: null },
  { name: 'busy, own registration announced', snapshot: 'busy', own: [id('m')] },
  { name: 'busy, own registration playing', snapshot: 'busy', own: [id('a')] },
  { name: 'busy, own registration deferred', snapshot: 'busy', own: [id('e')] },
  { name: 'busy, own registration in a fixed pair', snapshot: 'busy', own: [id('f')] },
  { name: 'busy, own registration pending check-in', snapshot: 'busy', own: [id('i')] },
  { name: 'busy, own registration away', snapshot: 'busy', own: [id('j')] },
  { name: 'busy, own registration skipping', snapshot: 'busy', own: [id('k')] },
  { name: 'busy, own registration uncertain', snapshot: 'busy', own: [id('l')] },
  { name: 'busy, own registration at a stopped machine', snapshot: 'busy', own: [id('v')] },
  { name: 'busy, own registration playing at a stopped machine', snapshot: 'busy', own: [id('u')] },
  { name: 'busy, own registration waits first', snapshot: 'busy', own: [id('s')] },
  { name: 'busy, two own registrations', snapshot: 'busy', own: [id('c'), id('s')] },
  { name: 'busy, own registration not in the queue', snapshot: 'busy', own: [] },
  { name: 'busy, stale', snapshot: 'busy', own: [id('m')], age: 200000 },
  { name: 'previews that do not add up', snapshot: 'brokenPreviews', own: [id('o')] },
  { name: 'closed', snapshot: 'closed', own: [] },
  { name: 'closing grace', snapshot: 'closingGrace', own: [id('a')] },
  { name: 'closing soon', snapshot: 'closingSoon', own: [id('b')] },
  { name: 'terminal offline', snapshot: 'offline', own: [id('b')] },
  { name: 'terminal offline, no own registration', snapshot: 'offline', own: [] },
  { name: 'full', snapshot: 'full', own: null }
]

// Events as GET /api/queue-logs lists them, for the labels of the log.
export const logEvents = [
  { cursor: 11, event_id: 'e-11', occurred_at: NOW - 20000, machine_id: 'B', type: 'MACHINE_STATUS', title: '机台 B 已停止使用', detail: '', operation_source: 'MANAGEMENT_APP', registration_ids: [] },
  { cursor: 10, event_id: 'e-10', occurred_at: NOW - 30000, machine_id: 'A', type: 'REGISTRATION_UPDATED', title: '“北川”将暂缓一次', detail: '', operation_source: 'MOBILE_APP', registration_ids: [id('a')] },
  { cursor: 9, event_id: 'e-9', occurred_at: NOW - 60000, machine_id: 'A', machine_stable_id: '1'.repeat(32), machine_name: '左侧 · 机台 A', type: 'playing_changed', title: '机台 A · 游玩位置', detail: '“星野”已进入游玩位置。', operation_source: 'ON_SITE_TERMINAL', registration_ids: [id('a')] },
  { cursor: 8, event_id: 'e-8', occurred_at: NOW - 120000, machine_id: 'E', machine_stable_id: '9'.repeat(32), machine_name: '旧机台', type: 'REGISTRATION_REMOVED', title: '移除登记', detail: '', operation_source: 'MOBILE_DEVICE', registration_ids: [] },
  { cursor: 7, event_id: 'e-7', occurred_at: NOW - 180000, machine_id: 'F', machine_stable_id: '8'.repeat(32), type: 'QUEUE_RESET', operation_source: 'SYSTEM_AUTOMATIC' },
  { cursor: 6, event_id: 'e-6', occurred_at: NOW - 240000, machine_id: 'B', type: 'UNHEARD_OF', title: '新种类', detail: '详情', operation_source: 'UNHEARD_OF' },
  { cursor: 5, event_id: 'e-5', occurred_at: NOW - 300000, machine_id: 'G', machine_name: '另一台', type: 'OTHER', operation_source: 'WEBSITE_REMOTE' },
  { cursor: 4, event_id: 'e-4', occurred_at: NOW - 360000, machine_id: 'H', type: 'ONLINE_CHECK_IN_MISSED', operation_source: 'QQ_BOT' },
  { cursor: 3, event_id: 'e-3', occurred_at: NOW - 420000, type: 'REGISTRATION_CLOSED', title: '登记排队已关闭' },
  { cursor: 2, event_id: 'e-2', occurred_at: NOW - 480000, machine_id: 'A', type: 'NO_SHOW_DEFERRED', title: '未到场', detail: '“北川”未到场，已暂缓一次。', operation_source: 'ON_SITE_TERMINAL', registration_ids: [id('m')] },
  { cursor: 1, event_id: 'e-1', occurred_at: NOW - 540000, machine_id: 'A', type: 'TEMPORARY_AWAY_EXPIRED', detail: '“北川”的登记已自动移除。', operation_source: 'SYSTEM_AUTOMATIC', registration_ids: [id('m')] }
]
