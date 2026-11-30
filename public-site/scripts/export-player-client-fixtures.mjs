// Writes what the website's own modules answer for a fixed set of inputs, so that the player app
// (移动端, the Kotlin module player-client) can be held to the same answers, word for word:
//
//   node public-site/scripts/export-player-client-fixtures.mjs          writes the fixtures
//   node public-site/scripts/export-player-client-fixtures.mjs --check  fails when they are stale
//
// The fixtures are android/player-client/src/test/resources/web-parity-fixtures.json, which the Kotlin
// test WebParityTest reads, and queue-page-fixtures.json beside it (the queue page: snapshots
// of scripts/queue-page-scenarios.mjs as queueSnapshot.js reads them), which
// QueuePageParityTest reads. Whoever changes one of the modules listed in SOURCES changes the
// Kotlin port in the same piece of work and runs this script again; WebParityTest fails until
// both are done (it compares the hashes of the modules with the ones recorded here).
//
// Needs no installed packages: the one import of 'vue' is answered with a small stand-in.

import { registerHooks } from 'node:module'
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

// Clock times are written as the device's wall-clock time; the Kotlin test uses the same zone.
process.env.TZ = 'Asia/Shanghai'

const here = dirname(fileURLToPath(import.meta.url))
const queueDirectory = resolve(here, '../src/queue')
const fixturesPath = resolve(here, '../../android/player-client/src/test/resources/web-parity-fixtures.json')
const queuePageFixturesPath = resolve(here, '../../android/player-client/src/test/resources/queue-page-fixtures.json')
const SOURCES = [
  'waitEstimateCopy.js',
  'pairedQueueCopy.js',
  'soloPassCopy.js',
  'queueActionAvailability.js',
  'queueCommandChain.js',
  'commandDelivery.js',
  'queueSnapshot.js',
  'machineConfiguration.js'
]

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier === 'vue') {
      return { url: 'data:text/javascript,export const ref=(value)=>({value})', shortCircuit: true }
    }
    return nextResolve(specifier, context)
  }
})

// The command chain waits with window.setTimeout and listens for the network; here every wait
// ends at once.
globalThis.window = {
  setTimeout: (callback) => { setImmediate(callback); return 0 },
  clearTimeout: () => {},
  addEventListener: () => {},
  removeEventListener: () => {}
}
globalThis.document = { visibilityState: 'visible', addEventListener: () => {}, removeEventListener: () => {} }

const load = (name) => import(pathToFileURL(resolve(queueDirectory, name)).href)
const wait = await load('waitEstimateCopy.js')
const paired = await load('pairedQueueCopy.js')
const solo = await load('soloPassCopy.js')
const actions = await load('queueActionAvailability.js')
const chain = await load('queueCommandChain.js')
const delivery = await load('commandDelivery.js')

// ---------------------------------------------------------------------------------------------
// Inputs

const baseRegistration = {
  registration_id: 'a'.repeat(24),
  display_id: '北川',
  machine_id: 'A',
  machine_stable_id: '0'.repeat(32),
  machine_name: '左侧·机台 A',
  machine_operational: true,
  position: 'WAITING',
  position_index: 3,
  estimated_wait_minutes: 12,
  estimated_wait_uncertain: false,
  estimated_wait_upper_minutes: null,
  estimated_wait_is_own: false,
  wait_minutes_if_online_missing: null,
  next_group: false,
  allows_passing: false,
  passing_over: [],
  preference: 'OPEN_TO_JOIN',
  fixed_pair: false,
  fixed_pair_id: null,
  deferred_once: false,
  skips_one_turn: false,
  temporarily_away: false,
  temporary_away_skipped_turns: 0,
  defer_one_round_used: false,
  online_registration_not_played: false,
  online_registration_pending_check_in: false,
  online_registration_checked_in: false,
  also_queues_at_paired_machine: false,
  skips_paired_machine_this_round: false,
  paired_arrangement_announced: false,
  paired_arrangement_not_before: null,
  paired_machine_id: 'B',
  machine_capacity: 2
}
const variant = (fields) => ({ ...baseRegistration, ...fields })
const pair = { fixed_pair: true, fixed_pair_id: 'f'.repeat(24) }
const registrations = {
  waitingOpen: baseRegistration,
  waitingSolo: variant({ preference: 'SOLO' }),
  soloPassing: variant({ preference: 'SOLO', allows_passing: true }),
  playing: variant({ position: 'PLAYING', position_index: null }),
  fixedPair: variant(pair),
  fixedPairPassing: variant({ ...pair, allows_passing: true }),
  fixedPairPlaying: variant({ ...pair, position: 'PLAYING', position_index: null }),
  fixedPairDeferred: variant({ ...pair, deferred_once: true, defer_one_round_used: true }),
  fixedPairSkipping: variant({ ...pair, skips_one_turn: true, temporary_away_skipped_turns: 2 }),
  fixedPairAway: variant({ ...pair, temporarily_away: true, temporary_away_skipped_turns: 2 }),
  fixedPairSingleCapacity: variant({ ...pair, machine_capacity: 1 }),
  deferred: variant({ deferred_once: true, defer_one_round_used: true }),
  deferUsed: variant({ defer_one_round_used: true }),
  skipping: variant({ skips_one_turn: true }),
  skippedOnce: variant({ temporary_away_skipped_turns: 1 }),
  skippedTwice: variant({ temporary_away_skipped_turns: 2 }),
  skippedThrice: variant({ temporary_away_skipped_turns: 3 }),
  away: variant({ temporarily_away: true }),
  awayThrice: variant({ temporarily_away: true, temporary_away_skipped_turns: 3 }),
  pendingCheckIn: variant({ online_registration_pending_check_in: true }),
  onlineNotPlayed: variant({ online_registration_not_played: true, online_registration_checked_in: true }),
  machineStopped: variant({ machine_operational: false }),
  singleCapacity: variant({ machine_capacity: 1, preference: 'SOLO', paired_machine_id: null }),
  pairedTicked: variant({ also_queues_at_paired_machine: true }),
  longName: variant({ display_id: '青空列车与十八个字的昵称测试用例' })
}

const baseMachine = {
  id: 'B',
  stable_id: '1'.repeat(32),
  group_id: 'default',
  name: '右侧·机台 B',
  operational: true,
  registration_count: 2,
  estimated_wait_minutes: 12,
  capacity: 2,
  available: true,
  unavailable_reason: null,
  paired_machine_id: 'A'
}
const machines = {
  B: baseMachine,
  BStopped: { ...baseMachine, operational: false, available: false, unavailable_reason: '机台已停止使用' },
  BFull: { ...baseMachine, registration_count: 20, available: false, unavailable_reason: '登记已满' },
  BSingle: { ...baseMachine, capacity: 1 },
  BEmpty: { ...baseMachine, registration_count: 0, estimated_wait_minutes: 0 },
  C: { ...baseMachine, id: 'C', stable_id: '2'.repeat(32), name: '机台 C', registration_count: 7, estimated_wait_minutes: 75, paired_machine_id: null },
  CUnknownWait: { ...baseMachine, id: 'C', stable_id: '2'.repeat(32), name: '机台 C', estimated_wait_minutes: null, paired_machine_id: null },
  CStopped: { ...baseMachine, id: 'C', stable_id: '2'.repeat(32), name: '机台 C', operational: false, available: false, unavailable_reason: '机台已停止使用', paired_machine_id: null }
}

const pageRegistration = (fields) => ({
  registrationId: 'b'.repeat(24),
  displayId: '小雨',
  machineId: 'A',
  waiting: true,
  positionLabel: '位置 A1',
  preference: 'OPEN_TO_JOIN',
  fixedPair: false,
  pendingCheckIn: false,
  deferredOnce: false,
  skipsOneTurn: false,
  temporarilyAway: false,
  ...fields
})
const pages = {
  empty: [],
  onlySelf: [pageRegistration({ registrationId: 'a'.repeat(24), displayId: '北川', positionLabel: '位置 A3' })],
  mixed: [
    pageRegistration({}),
    pageRegistration({ registrationId: 'c'.repeat(24), displayId: '柚子', preference: 'SOLO', positionLabel: '' }),
    pageRegistration({ registrationId: 'd'.repeat(24), displayId: '星野', waiting: false, positionLabel: '游玩位置 A' }),
    pageRegistration({ registrationId: 'e'.repeat(24), displayId: '阿杰', pendingCheckIn: true }),
    pageRegistration({ registrationId: '1'.repeat(24), displayId: '青空列车', deferredOnce: true }),
    pageRegistration({ registrationId: '2'.repeat(24), displayId: 'Mio', skipsOneTurn: true }),
    pageRegistration({ registrationId: '3'.repeat(24), displayId: 'Rin', temporarilyAway: true }),
    pageRegistration({ registrationId: '4'.repeat(24), displayId: '固定甲', fixedPair: true }),
    pageRegistration({ registrationId: '5'.repeat(24), displayId: '别台', machineId: 'B' }),
    pageRegistration({ registrationId: 'a'.repeat(24), displayId: '北川', positionLabel: '位置 A3' }),
    pageRegistration({ registrationId: null, displayId: '无编号' })
  ]
}

const FULL_OPERATIONS = [
  'SET_ALLOWS_PASSING', 'SKIP_ONE_TURN', 'CANCEL_SKIP_ONE_TURN', 'CREATE_FIXED_PAIR', 'RENAME_REGISTRATION'
]
const operationSets = { none: null, empty: [], full: FULL_OPERATIONS }
const MODES = [
  'defer', 'temporary_leave', 'cancel_defer', 'skip_one_turn', 'cancel_skip_one_turn',
  'cancel_temporary_leave', 'transfer', 'preference', 'friend_pair', 'rename', 'leave', 'postpone'
]
const PREFERENCES = [null, 'SOLO', 'OPEN_TO_JOIN']
const TICKS = [null, true, false]

// A fixed moment: 2026-11-28 18:42:00 in Asia/Shanghai.
const NOW = Date.UTC(2026, 10, 28, 10, 42, 0)
const MINUTE = 60000

const cases = []
const add = (fn, args, result) => { cases.push({ fn, args, result: result === undefined ? null : result }) }
const registration = (key) => (key === null ? null : registrations[key])
const machineList = (keys) => keys.map((key) => machines[key])

// ---------------------------------------------------------------------------------------------
// waitEstimateCopy.js

for (const minutes of [0, 1, 5, 45, 59, 60, 61, 75, 90, 119, 120, 121, 200]) {
  for (const earliest of [false, true]) {
    add('wait.formatWaitAmount', { minutes, earliest }, wait.formatWaitAmount(minutes, earliest))
  }
}
for (const subject of ['这份登记', '这个位置']) {
  for (const minutes of [null, 0, 5, 60, 75, 130]) {
    add('wait.onlineMissingWaitNote', { subject, minutes }, wait.onlineMissingWaitNote(subject, minutes))
    add('wait.noArrangementWaitNote', { subject, minutes }, wait.noArrangementWaitNote(subject, minutes))
  }
}
for (const minutes of [null, -1, 0, 12, 60, 121]) {
  add('wait.newRegistrationWaitText', { minutes }, wait.newRegistrationWaitText(minutes))
  for (const pairedMinutes of [null, 0, 5, 12, 30]) {
    add('wait.newRegistrationWaitTextWithPaired', { minutes, paired: pairedMinutes },
      wait.newRegistrationWaitTextWithPaired(minutes, pairedMinutes))
  }
}
for (const registrationCount of [0, 1, 6]) {
  for (const waitingPositionCount of [null, 0, 3]) {
    add('wait.machineQueueSummary', { registrationCount, waitingPositionCount, emptyText: '当前没有登记。' },
      wait.machineQueueSummary({ registrationCount, waitingPositionCount, emptyText: '当前没有登记。' }))
  }
}
for (const minutes of [null, -1, 0, 30, 31]) {
  for (const closesAt of [null, NOW + 30 * MINUTE]) {
    add('wait.waitExtendsPastClosing', { minutes, closesAt, now: NOW }, wait.waitExtendsPastClosing(minutes, closesAt, NOW))
  }
}
for (const minutes of [null, 45, 130]) {
  for (const closingTime of [null, '23:00']) {
    for (const alternatives of [[], ['机台 B'], ['机台 B', '机台 C']]) {
      add('wait.closingWarningText', { machineName: '机台 A', minutes, closingTime, alternatives },
        wait.closingWarningText({ machineName: '机台 A', minutes, closingTime, alternativeMachineNames: alternatives }))
    }
  }
}

// ---------------------------------------------------------------------------------------------
// pairedQueueCopy.js

const NAME = '右侧·机台 B'
add('paired.tickBoxLabel', { name: NAME }, paired.pairedQueueTickBoxLabel(NAME))
for (const seconds of [5, 1]) add('paired.detailsCountdown', { seconds }, paired.pairedQueueDetailsCountdown(seconds))
add('paired.detailsBlocks', { name: NAME }, paired.pairedQueueDetailsBlocks({ pairedMachineName: NAME }))
for (const millis of [NOW, NOW + 5 * MINUTE, Date.UTC(2026, 10, 28, 16, 5, 0), Date.UTC(2026, 10, 28, 1, 0, 0)]) {
  add('paired.clockTime', { millis }, paired.pairedQueueClockTime(millis))
  add('paired.previewStartLabel', { start: millis }, paired.pairedQueuePreviewStartLabel(millis))
}
add('paired.previewStartLabel', { start: null }, paired.pairedQueuePreviewStartLabel(null))
for (const notBefore of [null, NOW - MINUTE, NOW, NOW + 7 * MINUTE]) {
  for (const previewPosition of [null, 'B1']) {
    add('paired.announcementSentence', { name: NAME, notBefore, now: NOW, previewPosition },
      paired.pairedQueueAnnouncementSentence({ pairedMachineName: NAME, notBeforeMillis: notBefore, nowMillis: NOW, previewPosition }))
    for (const skipsThisRound of [false, true]) {
      for (const announced of [false, true]) {
        add('paired.statusParts', { name: NAME, skipsThisRound, announced, notBefore, now: NOW, previewPosition },
          paired.pairedQueueStatusParts({ pairedMachineName: NAME, skipsThisRound, announced, notBeforeMillis: notBefore, nowMillis: NOW, previewPosition }))
      }
    }
    if (previewPosition) {
      for (const paused of [false, true]) {
        add('paired.previewMoveSentence', { previewPosition, notBefore, now: NOW, paused },
          paired.pairedQueuePreviewMoveSentence({ previewPosition, notBeforeMillis: notBefore, nowMillis: NOW, paused }))
      }
    }
  }
}
for (const target of ['B1', NAME]) add('paired.entryNotice', { target }, paired.pairedQueueEntryNotice(target))
for (const destinationIsPaired of [true, false]) {
  const args = { displayId: '北川', source: '左侧·机台 A', paired: NAME, destinationIsPaired, destination: destinationIsPaired ? NAME : '机台 C' }
  add('paired.transferNotice', args, paired.pairedQueueTransferNotice({
    displayId: args.displayId,
    sourceMachineName: args.source,
    pairedMachineName: args.paired,
    destinationIsPairedMachine: destinationIsPaired,
    destinationMachineName: args.destination
  }))
}
add('paired.previewIntro', { home: '左侧·机台 A', preview: NAME },
  paired.pairedQueuePreviewIntro({ homeMachineName: '左侧·机台 A', previewMachineName: NAME }))
add('paired.previewPartnerLine', { displayId: '小雨' }, paired.pairedQueuePreviewPartnerLine('小雨'))
for (const [start, notBefore, now] of [
  [NOW, NOW + 12 * MINUTE, NOW], [NOW, NOW + 12 * MINUTE, NOW + 3 * MINUTE], [NOW, NOW + 12 * MINUTE, NOW + 20 * MINUTE],
  [NOW, NOW, NOW], [NOW, NOW + 12 * MINUTE, NOW - MINUTE]
]) {
  add('paired.previewProgress', { start, notBefore, now }, paired.pairedQueuePreviewProgress(start, notBefore, now))
}
add('paired.previewFootnote', { name: NAME }, paired.pairedQueuePreviewFootnote(NAME))
const shownWaits = [null, { minutes: null, uncertain: false }, { minutes: 0, uncertain: false }, { minutes: 0, uncertain: true },
  { minutes: 12, uncertain: false }, { minutes: 30, uncertain: true }, { minutes: 75, uncertain: false }]
for (const home of shownWaits) {
  for (const destination of shownWaits) {
    add('paired.previewWaits', { home, destination }, paired.pairedQueuePreviewWaits(home, destination))
  }
}
for (const minutes of [-1, 0, 5, 75, 130]) {
  add('paired.uncertainEstimateText', { minutes }, paired.pairedQueueUncertainEstimateText(minutes))
}

// ---------------------------------------------------------------------------------------------
// soloPassCopy.js

for (const fixedPair of [false, true]) add('solo.detailsBlocks', { fixedPair }, solo.passingDetailsBlocks({ fixedPair }))
for (const [name, count] of [[null, 1], ['', 2], ['小王', 0], ['小王', 1], ['小王', 3]]) {
  add('solo.tileText', { name, count }, solo.soloPassTileText(name, count))
}
for (const [ops, operation] of [[null, 'SET_ALLOWS_PASSING'], [[], 'SET_ALLOWS_PASSING'], [FULL_OPERATIONS, 'SET_ALLOWS_PASSING'], [FULL_OPERATIONS, 'UNKNOWN']]) {
  add('solo.terminalSupportsQueueOperation', { ops, operation }, solo.terminalSupportsQueueOperation({ queue_operations: ops }, operation))
}
const passing = (registrationId, displayId, allowsPassing = false, passingOver = []) => ({ registrationId, displayId, allowsPassing, passingOver })
const passingMachineSets = {
  none: [],
  enabledOnly: [{ playing: [], waitingPositions: [{ registrations: [passing('p1', '小王', true)] }] }],
  scheduled: [{
    playing: [passing('p0', '星野')],
    waitingPositions: [
      { registrations: [passing('p2', '小林'), passing('p3', '小张', false, ['p1'])] },
      { registrations: [passing('p1', '小王', true)] }
    ]
  }],
  playingNow: [{
    playing: [passing('p2', '小林'), passing('p3', '小张', false, ['p1'])],
    waitingPositions: [{ registrations: [passing('p1', '小王', true)] }]
  }],
  ownOrder: [{
    playing: [],
    waitingPositions: [
      { registrations: [passing('p2', '小林')] },
      { registrations: [passing('p3', '小张', false, ['p1'])] },
      { registrations: [passing('p1', '小王', true)] }
    ],
    ownWaitingPositions: [
      { registrations: [passing('p2', '小林'), passing('p3', '小张', false, ['p1'])] },
      { registrations: [passing('p1', '小王', true)] }
    ]
  }],
  fixedPairPassed: [{
    playing: [],
    waitingPositions: [
      { registrations: [passing('p2', '小林'), passing('p3', '小张', false, ['p4', 'p5'])] },
      { registrations: [passing('p4', '固定甲', true), passing('p5', '固定乙', true)] }
    ]
  }, {
    playing: [passing('q1', '别台', true)],
    waitingPositions: []
  }]
}
for (const [key, set] of Object.entries(passingMachineSets)) {
  const states = solo.soloPassStatesByRegistrationId(set)
  add('solo.statesByRegistrationId', { machines: set }, { order: Object.keys(states), states })
  for (const state of [...Object.values(states), null]) {
    for (const tellsHowToCancel of [true, false]) {
      for (const fixedPair of [false, true]) {
        add('solo.statusParts', { state, tellsHowToCancel, fixedPair }, solo.soloPassStatusParts(state, { tellsHowToCancel, fixedPair }))
      }
    }
  }
  void key
}

// ---------------------------------------------------------------------------------------------
// queueActionAvailability.js

for (const turns of [0, 1, 2, 3, 4]) {
  for (const subject of [null, '“北川”', '这组登记']) {
    add('actions.skipOneTurnLimitNotice', { turns, subject },
      subject === null ? actions.skipOneTurnLimitNotice(turns) : actions.skipOneTurnLimitNotice(turns, subject))
    add('actions.temporaryLeaveRetainedTurnsNotice', { turns, subject },
      subject === null ? actions.temporaryLeaveRetainedTurnsNotice(turns) : actions.temporaryLeaveRetainedTurnsNotice(turns, subject))
  }
}
for (const restarted of [false, true]) {
  for (const tellsHowToCheckIn of [false, true]) {
    for (const rule of [null, { minutes: 45, skippedTurns: 1, scan: true }, { minutes: 45, skippedTurns: 1 }]) {
      for (const skippedTurns of rule ? [0, 1] : [0]) {
        for (const signedIn of [true, false]) {
          add('actions.onlineCheckInLimitText', { restarted, tellsHowToCheckIn, rule, skippedTurns, signedIn },
            actions.onlineCheckInLimitText({ restarted, tellsHowToCheckIn, signedIn, rule: actions.normalizeOnlineCheckIn(rule), skippedTurns }))
        }
      }
    }
  }
}
for (const source of [null, { minutes: 45, skipped_turns: 1, scan: true }, { minutes: 45, skipped_turns: 1 }, { minutes: 0, skipped_turns: 1 }, { minutes: 45 }]) {
  const rule = actions.normalizeOnlineCheckIn(source)
  add('actions.onlineCheckInTexts', { rule: source }, [
    actions.onlineCheckInNoticeTitle(rule), actions.onlineCheckInExpiryText(rule), actions.onlineCheckInExistingText(rule),
    actions.onlineCheckInHow(rule), actions.onlineCheckInHow(rule, false), actions.onlineCheckInForOtherText(rule),
    actions.onlineCheckInStateText(0), actions.onlineCheckInStateText(1)
  ])
}
for (const [operation, mode] of Object.entries(actions.QUEUE_ACTION_MODE_BY_OPERATION)) {
  add('actions.modeOfOperation', { operation }, mode)
}
const connectionStates = [[true, true], [false, true], [true, false]]
for (const reg of [null, 'waitingOpen', 'playing', 'deferUsed', 'onlineNotPlayed', 'machineStopped', 'pendingCheckIn']) {
  for (const mode of MODES) {
    for (const [terminalOnline, remoteActions] of connectionStates) {
      for (const ops of ['none', 'full']) {
        add('actions.unavailableReason', { terminalOnline, remoteActions, reg, mode, ops }, actions.queueActionUnavailableReason({
          terminalOnline, remoteActions, registration: registration(reg), mode, queueOperations: operationSets[ops]
        }))
      }
    }
  }
}
for (const reg of [null, 'waitingOpen', 'fixedPair']) {
  add('actions.postponeChooserHeading', { reg }, actions.postponeChooserHeading(registration(reg)))
}
const ruleSets = [null, {}, { allow_defer_one_round: false, allow_temporary_leave: true }, { allow_defer_one_round: true, allow_temporary_leave: false }]
for (const rules of ruleSets) {
  for (const reg of ['waitingOpen', 'playing', 'deferUsed']) {
    for (const [terminalOnline, remoteActions] of [[true, true], [false, true]]) {
      for (const ops of reg === 'waitingOpen' ? ['none', 'full'] : ['full']) {
        const reason = (mode) => actions.queueActionUnavailableReason({
          terminalOnline, remoteActions, registration: registration(reg), mode, queueOperations: operationSets[ops]
        })
        add('actions.postponeChoiceCards', { rules, terminalOnline, remoteActions, reg, ops }, actions.postponeChoiceCards(rules, reason))
      }
    }
  }
}
const ALL_REGISTRATIONS = [null, ...Object.keys(registrations)]
const PAIR_REGISTRATIONS = [null, 'waitingOpen', 'fixedPair', 'fixedPairPassing', 'fixedPairPlaying', 'fixedPairDeferred', 'fixedPairSkipping', 'fixedPairAway', 'fixedPairSingleCapacity']
for (const reg of [null, 'waitingOpen', 'fixedPair', 'skippedOnce', 'skippedTwice', 'skippedThrice', 'fixedPairSkipping', 'away', 'awayThrice', 'fixedPairAway', 'longName']) {
  for (const mode of ['defer', 'skip_one_turn', 'temporary_leave', 'leave']) {
    add('actions.postponeConfirmation', { reg, mode }, actions.postponeConfirmation(registration(reg), mode))
  }
}
for (const reg of ALL_REGISTRATIONS) {
  add('actions.preferenceChooserText', { reg }, actions.preferenceChooserText(registration(reg)))
  add('actions.initialPreferenceChoice', { reg }, actions.initialPreferenceChoice(registration(reg)))
  add('actions.initialPassingChoices', { reg }, actions.initialPassingChoices(registration(reg)))
  add('actions.leaveConfirmation', { reg }, actions.leaveConfirmation(registration(reg)))
}
for (const reg of PAIR_REGISTRATIONS) {
  for (const preference of PREFERENCES) {
    add('actions.preferenceChangeReleasesFixedPair', { reg, preference },
      actions.preferenceChangeReleasesFixedPair(registration(reg), preference || ''))
    for (const partnerName of [null, '小雨']) {
      add('actions.releaseFixedPairConfirmation', { reg, preference, partnerName },
        actions.releaseFixedPairConfirmation(registration(reg), preference || '', partnerName))
    }
    for (const pairPassing of TICKS) {
      add('actions.fixedPairPassingChanged', { reg, preference, pairPassing },
        actions.fixedPairPassingChanged({ registration: registration(reg), preference: preference || '', pairPassing }))
    }
  }
}
for (const reg of [null, 'waitingOpen', 'playing', 'fixedPair', 'deferred', 'skipping', 'away', 'pendingCheckIn', 'singleCapacity']) {
  for (const ops of ['none', 'empty', 'full']) {
    add('actions.friendPairOffered', { reg, ops }, actions.friendPairOffered(registration(reg), operationSets[ops]))
    add('actions.registrationRenameOffered', { reg, ops }, actions.registrationRenameOffered(registration(reg), operationSets[ops]))
  }
  for (const page of Object.keys(pages)) {
    add('actions.friendPairCandidateRows', { reg, page }, actions.friendPairCandidateRows(registration(reg), pages[page]))
    add('actions.friendPairEntry', { reg, page }, actions.friendPairEntry(registration(reg), pages[page]))
  }
}
for (const reg of [null, 'waitingOpen', 'fixedPair']) {
  for (const machine of [null, ...Object.keys(machines)]) {
    add('actions.transferTargetUnavailableReason', { reg, machine },
      actions.transferTargetUnavailableReason(registration(reg), machine === null ? null : machines[machine]))
  }
}
for (const reg of [null, 'waitingOpen', 'fixedPair', 'away', 'fixedPairAway', 'skipping', 'fixedPairSkipping', 'deferred', 'fixedPairDeferred', 'longName']) {
  for (const machine of [null, 'B', 'BSingle', 'C']) {
    for (const pairedNotice of ['', '“北川”已允许系统在 左侧·机台 A 和 右侧·机台 B 之间安排登记。']) {
      add('actions.transferConfirmation', { reg, machine, pairedNotice },
        actions.transferConfirmation(registration(reg), machine === null ? null : machines[machine], pairedNotice))
    }
  }
}
const machineSets = [[], ['B'], ['BStopped'], ['BFull'], ['BSingle'], ['B', 'C'], ['BStopped', 'CStopped'], ['BFull', 'C'], ['BEmpty', 'CUnknownWait'], ['BSingle', 'CStopped']]
for (const set of machineSets) {
  add('actions.transferEntryLabel', { machines: set }, actions.transferEntryLabel(machineList(set)))
  for (const reg of [null, 'waitingOpen', 'fixedPair']) {
    add('actions.transferEntryUnavailableReason', { reg, machines: set },
      actions.transferEntryUnavailableReason(registration(reg), machineList(set)))
    for (const counts of [{}, { B: 1, C: 4 }]) {
      add('actions.transferChooserRows', { reg, machines: set, counts },
        actions.transferChooserRows(registration(reg), machineList(set), counts))
    }
  }
}
for (const partnerName of [null, '', '小雨']) add('actions.fixedPairStateText', { partnerName }, actions.fixedPairStateText(partnerName))
for (const reg of ['waitingOpen', 'waitingSolo', 'soloPassing', 'fixedPair', 'fixedPairPassing', 'fixedPairSingleCapacity', 'singleCapacity', 'pairedTicked']) {
  for (const preference of PREFERENCES) {
    for (const pairedTick of TICKS) {
      for (const passingTick of TICKS) {
        for (const pairPassing of TICKS) {
          add('actions.preferenceChangeCommands', { reg, preference, pairedTick, passing: passingTick, pairPassing },
            actions.preferenceChangeCommands({
              registration: registration(reg), preference: preference || '', pairedTick, passing: passingTick, pairPassing
            }))
        }
      }
    }
  }
}
add('actions.preferenceChangeCommands', { reg: null, preference: 'SOLO', pairedTick: null, passing: null, pairPassing: null },
  actions.preferenceChangeCommands({ registration: null, preference: 'SOLO' }))
for (const value of [null, '', 'Rin', '青空列车与十八个字的昵称测试用例超出的部分', '😀'.repeat(20), '  两端空格  ']) {
  add('actions.limitRegistrationName', { value }, actions.limitRegistrationName(value))
}
for (const name of [null, '', '  ', '小雨', ' 小雨 ', 'mio', 'MIO', '北川', '不存在']) {
  for (const reg of [null, 'waitingOpen']) {
    for (const page of ['empty', 'mixed']) {
      add('actions.registrationNameTaken', { name, reg, page }, actions.registrationNameTaken(name, registration(reg), pages[page]))
    }
  }
}
for (const asks of [true, false]) {
  for (const ops of ['none', 'empty', 'full']) {
    add('actions.rememberPreferenceOffered', { asks, ops }, actions.rememberPreferenceOffered(asks, operationSets[ops]))
  }
}

// ---------------------------------------------------------------------------------------------
// Constants, by the name the Kotlin test looks them up with.

const constants = {
  'wait.LONG_WAIT_MINUTES': wait.LONG_WAIT_MINUTES,
  'wait.LONG_WAIT_TEXT': wait.LONG_WAIT_TEXT,
  'wait.NEW_REGISTRATION_WAIT_LABEL': wait.NEW_REGISTRATION_WAIT_LABEL,
  'wait.NEW_REGISTRATION_WAIT_NOTE': wait.NEW_REGISTRATION_WAIT_NOTE,
  'wait.CLOSING_WARNING_TITLE': wait.CLOSING_WARNING_TITLE,
  'wait.CLOSING_WARNING_CONFIRM': wait.CLOSING_WARNING_CONFIRM,
  'paired.TICK_BOX_NOTE': paired.PAIRED_QUEUE_TICK_BOX_NOTE,
  'paired.LATER_NOTE': paired.PAIRED_QUEUE_LATER_NOTE,
  'paired.FIXED_PAIR_REASON': paired.PAIRED_QUEUE_FIXED_PAIR_REASON,
  'paired.DETAILS_BUTTON_LABEL': paired.PAIRED_QUEUE_DETAILS_BUTTON_LABEL,
  'paired.DETAILS_TITLE': paired.PAIRED_QUEUE_DETAILS_TITLE,
  'paired.DETAILS_CLOSE': paired.PAIRED_QUEUE_DETAILS_CLOSE,
  'paired.CANCEL_SENTENCE': paired.PAIRED_QUEUE_CANCEL_SENTENCE,
  'paired.LEAD_MINUTES': paired.PAIRED_QUEUE_LEAD_MINUTES,
  'paired.PAUSED_REASON': paired.PAIRED_QUEUE_PAUSED_REASON,
  'paired.PREVIEW_PAUSED_TILE_STATE': paired.PAIRED_QUEUE_PREVIEW_PAUSED_TILE_STATE,
  'paired.PREVIEW_HOME_LABEL': paired.PAIRED_QUEUE_PREVIEW_HOME_LABEL,
  'paired.PREVIEW_DESTINATION_LABEL': paired.PAIRED_QUEUE_PREVIEW_DESTINATION_LABEL,
  'paired.PREVIEW_MOVE_SECTION': paired.PAIRED_QUEUE_PREVIEW_MOVE_SECTION,
  'paired.PREVIEW_OPEN_REGISTRATION': paired.PAIRED_QUEUE_PREVIEW_OPEN_REGISTRATION,
  'paired.PILL': paired.PAIRED_QUEUE_PILL,
  'paired.UNCERTAIN_ESTIMATE_NOTE': paired.PAIRED_QUEUE_UNCERTAIN_ESTIMATE_NOTE,
  'solo.SOLO_TICK_BOX_LABEL': solo.SOLO_PASS_TICK_BOX_LABEL,
  'solo.SOLO_TICK_BOX_NOTE': solo.SOLO_PASS_TICK_BOX_NOTE,
  'solo.FIXED_PAIR_TICK_BOX_LABEL': solo.FIXED_PAIR_PASS_TICK_BOX_LABEL,
  'solo.FIXED_PAIR_TICK_BOX_NOTE': solo.FIXED_PAIR_PASS_TICK_BOX_NOTE,
  'solo.DETAILS_TITLE': solo.PASSING_DETAILS_TITLE,
  'actions.STOPPED_MACHINE_ACTION_NOTICE': actions.STOPPED_MACHINE_ACTION_NOTICE,
  'actions.SKIP_ONE_TURN_EXPLANATION': actions.SKIP_ONE_TURN_EXPLANATION,
  'actions.TRANSFER_CHOOSER_TITLE': actions.TRANSFER_CHOOSER_TITLE,
  'actions.TRANSFER_WAIT_LABEL': actions.TRANSFER_WAIT_LABEL,
  'actions.TRANSFER_FIXED_PAIR_NOTE': actions.TRANSFER_FIXED_PAIR_NOTE,
  'actions.PREFERENCE_RECOMMENDED_BADGE': actions.PREFERENCE_RECOMMENDED_BADGE,
  'actions.PREFERENCE_OPTIONS': actions.PREFERENCE_OPTIONS,
  'actions.POSTPONEMENT_CANCEL_OPERATIONS': actions.POSTPONEMENT_CANCEL_OPERATIONS,
  'actions.FRIEND_PAIR_SECTION_LABEL': actions.FRIEND_PAIR_SECTION_LABEL,
  'actions.FRIEND_PAIR_ENTRY_TITLE': actions.FRIEND_PAIR_ENTRY_TITLE,
  'actions.FRIEND_PAIR_TEXT': actions.FRIEND_PAIR_TEXT,
  'actions.RENAME_ENTRY_LABEL': actions.REGISTRATION_RENAME_ENTRY_LABEL,
  'actions.RENAME_MAX_LENGTH': actions.REGISTRATION_RENAME_MAX_LENGTH,
  'actions.RENAME_TEXT': actions.REGISTRATION_RENAME_TEXT,
  'actions.REMEMBER_PREFERENCE_LABEL': actions.REMEMBER_PREFERENCE_LABEL,
  'actions.ONLINE_REGISTRATION_CHECKED_IN_FACT': actions.ONLINE_REGISTRATION_CHECKED_IN_FACT,
  'chain.QUEUE_COMMAND_SUBMITTED_NOTICE': chain.QUEUE_COMMAND_SUBMITTED_NOTICE,
  'delivery.CONFIRMING_OPERATION_NOTICE': delivery.CONFIRMING_OPERATION_NOTICE,
  'delivery.CONFIRMING_RESULT_TITLE': delivery.CONFIRMING_RESULT_TITLE,
  'delivery.UNKNOWN_OPERATION_TITLE': delivery.UNKNOWN_OPERATION_TITLE,
  'delivery.UNKNOWN_OPERATION_CHECK': delivery.UNKNOWN_OPERATION_CHECK,
  'delivery.UNKNOWN_OPERATION_DETAIL': delivery.UNKNOWN_OPERATION_DETAIL,
  'delivery.RETRY_DELAYS_MS': delivery.RETRY_DELAYS_MS,
  'delivery.retryDelay': [0, 1, 2, 3, 6, 7, 20].map((failures) => delivery.retryDelay(failures))
}

// ---------------------------------------------------------------------------------------------
// queueCommandChain.js: whole runs against a scripted server.

const queueContext = {
  queue_id: '44444444-5555-4666-8777-888888888888',
  revision: 41,
  machine_configuration_revision: 3,
  received_at: NOW,
  terminal_online: true,
  remote_actions: true,
  fixed_pair_passing_supported: true,
  queue_rules: { allow_defer_one_round: true, allow_temporary_leave: true, allow_online_registration: true },
  machines: [machines.B]
}
const accountQueue = (regs, queueFields = {}) => ({ ok: true, queue: { ...queueContext, ...queueFields }, registrations: regs.map((key) => registrations[key]) })
// The answer of the account's queue with these registrations; written out only when asked for.
const queueOf = (regs, queueFields = {}) => ({ kind: 'queue', status: 200, queue_of: regs, queue_fields: queueFields })
const ok = (kind, body) => ({ kind, status: 200, body })
const submitted = (id) => ({ kind: 'submit', status: 202, body: { command_id: id, status: 'PENDING' } })
const pending = (times = 1) => ({ kind: 'command', status: 200, body: { status: 'PENDING' }, times })
const applied = (detail) => ok('command', detail === undefined ? { status: 'APPLIED' } : { status: 'APPLIED', result_detail: detail })
const rejected = (detail) => ok('command', detail === undefined ? { status: 'REJECTED' } : { status: 'REJECTED', result_detail: detail })
const lost = (kind, times = 1) => ({ kind, lost: true, times })
const refused = (kind, status, body) => ({ kind, status, body })
const DEFER = [{ operation: 'DEFER_ONE_ROUND', extra: {} }]
const THREE = [
  { operation: 'CHANGE_PLAY_PREFERENCE', extra: { preference: 'SOLO' } },
  { operation: 'SET_ALLOWS_PASSING', extra: { allows_passing: true } },
  { operation: 'SET_PAIRED_MACHINE_QUEUEING', extra: { also_queues_at_paired_machine: true } }
]
const PAIR_PASSING = [
  { operation: 'SET_ALLOWS_PASSING', extra: { allows_passing: false }, fixedPair: true },
  { operation: 'SET_PAIRED_MACHINE_QUEUEING', extra: { also_queues_at_paired_machine: false } }
]
const RETRIES = delivery.RETRY_DELAYS_MS.length + 1
const scenarios = [
  { name: 'single applied with the terminal sentence', reg: 'waitingOpen', commands: DEFER,
    script: [submitted('c1'), pending(2), applied('“北川”将暂缓一次。')] },
  { name: 'single applied without a sentence, command id from the request', reg: 'waitingOpen', commands: DEFER,
    script: [{ kind: 'submit', status: 202, body: { status: 'PENDING' } }, applied()] },
  { name: 'single rejected, sentence without a full stop', reg: 'waitingOpen', commands: DEFER,
    script: [submitted('c1'), rejected('这份登记已暂缓过一次，游玩一轮之后才能再次暂缓')] },
  { name: 'single rejected without a sentence', reg: 'waitingOpen', commands: DEFER,
    script: [submitted('c1'), rejected()] },
  { name: 'single still pending after every reading', reg: 'waitingOpen', commands: DEFER,
    script: [submitted('c1'), pending(31)] },
  { name: 'submission refused with a sentence', reg: 'waitingOpen', commands: DEFER,
    script: [refused('submit', 409, { ok: false, code: 'REGISTRATION_CHANGED', error: '登记状态已经变化，请刷新后重试。' })] },
  { name: 'submission refused without a sentence', reg: 'waitingOpen', commands: DEFER,
    script: [refused('submit', 400, {})] },
  { name: 'submission needs a login', reg: 'waitingOpen', commands: DEFER,
    script: [refused('submit', 401, { ok: false, code: 'ACCOUNT_LOGIN_REQUIRED', error: '请先登录玩家账户。' })] },
  { name: 'submission never answered', reg: 'waitingOpen', commands: DEFER,
    script: [lost('submit', RETRIES)] },
  { name: 'submission answered at the third attempt', reg: 'waitingOpen', commands: DEFER,
    script: [lost('submit', 2), submitted('c1'), applied('已暂缓。')] },
  { name: 'server errors count as no answer', reg: 'waitingOpen', commands: DEFER,
    script: [refused('submit', 503, { error: '服务暂时不可用。' }), submitted('c1'), refused('command', 502, {}), applied('已暂缓。')] },
  { name: 'reading never answered', reg: 'waitingOpen', commands: DEFER,
    script: [submitted('c1'), pending(1), lost('command', RETRIES)] },
  { name: 'reading refused every time', reg: 'waitingOpen', commands: DEFER,
    script: [submitted('c1'), { kind: 'command', status: 404, body: { error: '没有找到这条命令。' }, times: 31 }] },
  { name: 'reading needs a login', reg: 'waitingOpen', commands: DEFER,
    script: [submitted('c1'), refused('command', 401, { code: 'ACCOUNT_LOGIN_REQUIRED', error: '请先登录玩家账户。' })] },
  { name: 'three changes applied', reg: 'waitingOpen', commands: THREE, pairedMachineName: '右侧·机台 B',
    script: [submitted('c1'), applied('游玩偏好已改为单人游玩。'), queueOf(['waitingSolo']),
      submitted('c2'), applied('已允许后方的登记越过'), queueOf(['soloPassing']),
      submitted('c3'), applied('已允许系统在两台机台之间安排登记。')] },
  { name: 'second change rejected', reg: 'waitingOpen', commands: THREE, pairedMachineName: '右侧·机台 B',
    script: [submitted('c1'), applied('游玩偏好已改为单人游玩。'), queueOf(['waitingSolo']),
      submitted('c2'), rejected('现场队列已经变化')] },
  { name: 'first change rejected', reg: 'waitingOpen', commands: THREE,
    script: [submitted('c1'), rejected('现场队列已经变化。')] },
  { name: 'second change still pending', reg: 'waitingOpen', commands: THREE, pairedMachineName: '右侧·机台 B',
    script: [submitted('c1'), applied('游玩偏好已改为单人游玩。'), queueOf(['waitingSolo']),
      submitted('c2'), pending(31)] },
  { name: 'last change still pending', reg: 'waitingOpen', commands: THREE,
    script: [submitted('c1'), applied('一。'), queueOf(['waitingSolo']),
      submitted('c2'), applied('二。'), queueOf(['soloPassing']), submitted('c3'), pending(31)] },
  { name: 'second change never answered', reg: 'waitingOpen', commands: THREE, pairedMachineName: '右侧·机台 B',
    script: [submitted('c1'), applied('游玩偏好已改为单人游玩。'), queueOf(['waitingSolo']),
      lost('submit', RETRIES)] },
  { name: 'first change never answered', reg: 'waitingOpen', commands: THREE,
    script: [lost('submit', RETRIES)] },
  { name: 'registration gone before the second change', reg: 'waitingOpen', commands: THREE,
    script: [submitted('c1'), applied('一。'), queueOf([])] },
  { name: 'queue not synced before the second change', reg: 'waitingOpen', commands: THREE,
    script: [submitted('c1'), applied('一。'), ok('queue', { ok: true, queue: null, registrations: [] })] },
  { name: 'terminal offline before the second change', reg: 'waitingOpen', commands: THREE,
    script: [submitted('c1'), applied('一。'), queueOf(['waitingSolo'], { terminal_online: false })] },
  { name: 'queue reading never answered before the second change', reg: 'waitingOpen', commands: THREE,
    script: [submitted('c1'), applied('一。'), lost('queue', RETRIES)] },
  { name: 'queue reading refused before the second change', reg: 'waitingOpen', commands: THREE,
    script: [submitted('c1'), applied('一。'), refused('queue', 409, {})] },
  { name: 'queue reading needs a login before the second change', reg: 'waitingOpen', commands: THREE,
    script: [submitted('c1'), applied('一。'), refused('queue', 401, { code: 'ACCOUNT_LOGIN_REQUIRED', error: '请先登录玩家账户。' })] },
  { name: 'fixed pair tick box and the two machines', reg: 'fixedPairPassing', commands: PAIR_PASSING,
    script: [submitted('c1'), rejected('固定组合已经解除。')] },
  { name: 'fixed pair tick box applied, two machines unnamed', reg: 'fixedPairPassing', commands: PAIR_PASSING,
    script: [submitted('c1'), applied('一。'), queueOf(['fixedPair']), submitted('c2'), pending(31)] },
  { name: 'transfer with its extra fields', reg: 'pairedTicked',
    commands: [{ operation: 'TRANSFER_MACHINE', extra: { target_machine_id: 'B', expected_target_machine_stable_id: '1'.repeat(32) } }],
    script: [submitted('c1'), applied('“北川”已转至 右侧·机台 B。')] },
  { name: 'unknown operation title', reg: 'fixedPairAway',
    commands: [{ operation: 'CANCEL_TEMPORARY_LEAVE', extra: {} }],
    script: [submitted('c1'), applied('暂时离开已取消。')] }
]

const ACCOUNT_API = 'https://venue.example/api/player-account'
const COMMAND_API = 'https://venue.example/api/queue-online/commands'
const chainResults = []
for (const scenario of scenarios) {
  const steps = scenario.script.flatMap((step) => Array.from({ length: step.times || 1 }, () => step))
  const requests = []
  globalThis.fetch = async (url, options = {}) => {
    const method = options.method || 'GET'
    const kind = method === 'POST' && url === `${ACCOUNT_API}/queue-commands`
      ? 'submit'
      : url === `${ACCOUNT_API}/queue` ? 'queue' : 'command'
    const step = steps.shift()
    if (!step || step.kind !== kind) throw new Error(`${scenario.name}: unexpected ${kind} request`)
    if (kind === 'submit') {
      const body = JSON.parse(options.body)
      delete body.request_id
      requests.push({ kind, body })
    } else if (kind === 'command') {
      requests.push({ kind, id: decodeURIComponent(url.slice(COMMAND_API.length + 1)) })
    } else {
      requests.push({ kind })
    }
    if (step.lost) throw new TypeError('no answer')
    const body = step.queue_of ? accountQueue(step.queue_of, step.queue_fields) : step.body
    return { ok: step.status >= 200 && step.status < 300, status: step.status, json: async () => body }
  }
  // The command id is the request's own where the server names none.
  const outcome = await chain.runQueueCommands({
    source: 'fixture',
    registration: registrations[scenario.reg],
    state: accountQueue([scenario.reg]),
    commands: scenario.commands,
    pairedMachineName: scenario.pairedMachineName ?? null,
    queueOperations: FULL_OPERATIONS,
    accountApiUrl: ACCOUNT_API,
    commandApiBase: COMMAND_API
  })
  if (steps.length) throw new Error(`${scenario.name}: ${steps.length} scripted answers were not asked for`)
  const { serial, ...published } = outcome
  void serial
  for (const request of requests) {
    if (request.kind === 'command' && !/^c\d+$/.test(request.id)) request.id = '<request_id>'
  }
  chainResults.push({ ...scenario, outcome: published, requests })
}

// ---------------------------------------------------------------------------------------------
// The queue page: the snapshots of scripts/queue-page-scenarios.mjs as queueSnapshot.js reads
// them, and the words the page writes beside them. Written to a file of its own
// (queue-page-fixtures.json), read by QueuePageParityTest.

const snapshotModule = await load('queueSnapshot.js')
const configurationModule = await load('machineConfiguration.js')
const pageScenarios = await import(pathToFileURL(resolve(here, 'queue-page-scenarios.mjs')).href)
if (pageScenarios.NOW !== NOW) throw new Error('queue-page-scenarios.mjs uses another NOW')
// paired_waiting_positions as sent stays inside the reading of a snapshot; nothing shows it.
const withoutSource = (key, value) => (key === 'pairedWaitingSource' ? undefined : value)
const plain = (value) => JSON.parse(JSON.stringify(value === undefined ? null : value, withoutSource))

function readSnapshot(name, age = 10000) {
  const data = structuredClone(pageScenarios.snapshots[name])
  data.received_at = NOW - age
  const fields = snapshotModule.normalizeSnapshotFields(data)
  const { layout, machines } = snapshotModule.normalizeSnapshotMachines(data)
  return { fields, layout, machines }
}

// The fields as the page uses them: registration_open and terminal.online count only when false,
// capabilities only for online_registration and queue_operations.
const fieldsOut = (fields) => ({
  queueId: fields.queueId,
  machineConfigurationRevision: fields.machineConfigurationRevision,
  registrationOpen: fields.registrationOpen !== false,
  onlineCheckIn: fields.onlineCheckIn,
  businessHours: fields.businessHours,
  terminalReportsOffline: fields.terminal?.online === false,
  venue: fields.venue,
  onlineRegistration: fields.capabilities?.online_registration === true,
  queueOperations: Array.isArray(fields.capabilities?.queue_operations) ? fields.capabilities.queue_operations : null,
  testData: fields.testData,
  capturedAt: fields.capturedAt
})

function registrationTexts(machines, namesById, locations, machine) {
  return (registration) => ({
    id: registration.registrationId,
    label: snapshotModule.queueRegistrationLabel(registration, machine, machines, namesById),
    labelWithoutMachine: snapshotModule.queueRegistrationLabel(registration, null, machines, namesById),
    tone: snapshotModule.registrationTone(registration),
    absence: snapshotModule.absenceLabel(registration),
    absenceShort: snapshotModule.absenceLabel(registration, false),
    preference: snapshotModule.preferenceLabel(registration),
    pill: snapshotModule.preferencePillLabel(registration),
    type: snapshotModule.registrationTypeLabel(registration),
    noShow: snapshotModule.noShowResultLabel(registration),
    created: snapshotModule.queueRegistrationTimeText(registration.createdAt, '尚无记录', NOW),
    played: snapshotModule.queueRegistrationTimeText(registration.lastPlayedAt, '尚未游玩', NOW),
    announced: snapshotModule.registrationIsAnnounced(registration, machine),
    passing: snapshotModule.queueRegistrationPassingText(registration, machine, namesById),
    previewPosition: snapshotModule.queuePairedPreviewPosition(machines, registration.registrationId),
    partnerName: snapshotModule.queueFixedPartnerName(locations, registration),
    restarted: snapshotModule.hasRestartedOnlineCheckInWindow(registration),
    tileState: snapshotModule.pairedPreviewTileState(registration),
    paused: snapshotModule.previewIsPaused(registration)
  })
}

const locationOut = (location) => ({
  id: location.registration.registrationId,
  machine: location.machine.id,
  kind: location.kind,
  label: location.label,
  estimate: location.estimate ?? null,
  estimateUncertain: location.estimateUncertain,
  estimateUpper: location.estimateUpper ?? null,
  together: location.registrations.map((registration) => registration.registrationId),
  preview: location.commonPlayPreview ?? null,
  partnerText: snapshotModule.registrationPartnerText({
    kind: 'registration',
    registration: location.registration,
    locationRegistrations: location.registrations,
    commonPlayPreview: location.commonPlayPreview ?? null,
    isPlaying: location.kind === 'PLAYING'
  }),
  selfPartnerText: snapshotModule.queueSelfPartnerText(location)
})

const readSnapshots = {}
const snapshotResults = {}
for (const name of Object.keys(pageScenarios.snapshots)) {
  const read = readSnapshot(name)
  readSnapshots[name] = read
  const { fields, layout, machines } = read
  const locations = snapshotModule.queueRegistrationLocations(machines)
  const namesById = snapshotModule.queueRegistrationNamesById(machines)
  snapshotResults[name] = plain({
    fields: fieldsOut(fields),
    layout,
    machines,
    machineTexts: machines.map((machine) => {
      const texts = registrationTexts(machines, namesById, locations, machine)
      return {
        id: machine.id,
        summary: snapshotModule.machineSummary(machine),
        groupName: snapshotModule.queueMachineGroupName(layout.groups, machine),
        gameType: snapshotModule.machineGameTypeLabel(machine.configuration),
        server: snapshotModule.machineServerLabel(machine.configuration),
        roundTime: snapshotModule.machineRoundTimeLabel(machine.configuration),
        stopReason: snapshotModule.stopReasonLabel(machine.stopReason, machine.stopReasonDetail),
        playing: machine.playing.map(texts),
        positions: machine.waitingPositions.map((position, index) => ({
          label: snapshotModule.positionLabel(machine, position, index),
          upperNote: snapshotModule.uncertainEstimateNote('这个位置', position.estimatedWaitUpperMinutes),
          registrations: position.registrations.map(texts),
          waits: position.registrations.map((registration) => snapshotModule.registrationWaitEstimate(
            registration, position.estimatedWaitMinutes, position.estimatedWaitUncertain, position.estimatedWaitUpperMinutes
          )),
          previews: (position.pairedPreviews || []).map(texts)
        }))
      }
    }),
    locations: locations.map(locationOut),
    pageRegistrations: snapshotModule.queuePageRegistrationsOf(locations),
    namesById: Object.fromEntries(namesById),
    passStates: solo.soloPassStatesByRegistrationId(machines),
    totalRegistrationCount: snapshotModule.queueTotalRegistrationCount(machines),
    machineCountSummary: snapshotModule.queueMachineCountSummary(machines),
    venueHeading: snapshotModule.queueVenueHeading(fields.venue),
    waitingPositionCounts: snapshotModule.queueWaitingPositionCounts(machines),
    logs: pageScenarios.logEvents.map((event) => {
      const normalized = snapshotModule.normalizeLogEvent(event)
      return {
        event: normalized,
        machineLabel: snapshotModule.queueLogMachineLabel(machines, normalized),
        typeLabel: snapshotModule.eventTypeLabel(normalized.type),
        sourceLabel: snapshotModule.operationSourceLabel(normalized.operationSource),
        outcomeTitle: snapshotModule.eventOutcomeTitle(normalized)
      }
    })
  })
}

// The page's state for a snapshot received [age] ago, as QueueStatusPanel.vue works it out.
function pageState(read, { age = 10000, loading = false, loadError = false } = {}) {
  const ageMillis = snapshotModule.queueSnapshotAgeMillis(NOW - age, NOW)
  const stale = snapshotModule.queueSnapshotStale(true, ageMillis)
  const online = snapshotModule.queueTerminalOnline(true, stale, read.fields.terminal)
  return {
    hasSnapshot: true,
    loading,
    loadError,
    snapshotStale: stale,
    terminalOnline: online,
    capabilities: read.fields.capabilities,
    businessHours: read.fields.businessHours,
    closingGrace: snapshotModule.queueClosingGrace(read.fields.businessHours, online),
    outsideBusinessHours: snapshotModule.queueOutsideBusinessHours(read.fields.businessHours),
    registrationOpen: read.fields.registrationOpen,
    onlineCheckIn: read.fields.onlineCheckIn,
    machines: read.machines
  }
}

const normalizedEvents = pageScenarios.logEvents.map(snapshotModule.normalizeLogEvent)
const viewResults = pageScenarios.views.map((view) => {
  const read = readSnapshots[view.snapshot]
  const state = pageState(read, view)
  const locations = snapshotModule.queueRegistrationLocations(read.machines)
  const estimateState = { snapshotStale: state.snapshotStale, terminalOnline: state.terminalOnline }
  let self = null
  let places = null
  if (view.own !== null) {
    const resolution = snapshotModule.queueAccountSelfResolution(locations, view.own)
    const lastEvent = view.lastEvent === undefined ? null : normalizedEvents[view.lastEvent]
    const selfState = {
      location: resolution.location,
      identity: null,
      markedSelf: null,
      terminalOnline: state.terminalOnline,
      snapshotStale: state.snapshotStale,
      ambiguous: resolution.ambiguous,
      accountSessionActive: true,
      queueId: read.fields.queueId,
      lastEvent,
      partnerText: snapshotModule.queueSelfPartnerText(resolution.location),
      onlineCheckIn: state.onlineCheckIn
    }
    self = {
      location: resolution.location?.label ?? null,
      ambiguous: resolution.ambiguous,
      partner: selfState.partnerText,
      title: snapshotModule.queueSelfStatusTitle(selfState),
      detail: snapshotModule.queueSelfStatusDetail(selfState),
      tone: snapshotModule.queueSelfTone(selfState)
    }
    places = snapshotModule.queuePagePlacesOf(read.machines, locations, view.own)
  }
  return plain({
    ...view,
    state: {
      snapshotStale: state.snapshotStale,
      terminalOnline: state.terminalOnline,
      terminalStatusLabel: snapshotModule.queueTerminalStatusLabel(true, state.snapshotStale, read.fields.terminal),
      closingGrace: state.closingGrace,
      closingSoon: snapshotModule.queueClosingSoon(read.fields.businessHours, state.terminalOnline),
      outsideBusinessHours: state.outsideBusinessHours
    },
    availability: snapshotModule.queueAvailability(state),
    onlineRegistrationAvailable: snapshotModule.queueOnlineRegistrationAvailable(state),
    onlineRegistrationSummary: snapshotModule.queueOnlineRegistrationSummary(state),
    playing: read.machines.map((machine) => ({
      label: snapshotModule.queuePlayingLabel(machine, state.terminalOnline, NOW),
      overtime: snapshotModule.queuePlayingOvertime(machine, state.terminalOnline, NOW)
    })),
    estimates: read.machines.map((machine) => machine.waitingPositions.map((position) => ({
      text: snapshotModule.queuePositionEstimateText(
        position.estimatedWaitMinutes, position.registrations, machine, position.estimatedWaitUncertain, estimateState
      ),
      uncertain: snapshotModule.queuePositionEstimateUncertain(
        position.estimatedWaitMinutes, position.registrations, machine, position.estimatedWaitUncertain, estimateState
      )
    }))),
    self,
    places
  })
})

// 我的排队 without a registration on the page: every combination of the page's state, for an
// account and for a browser's mark.
const QUEUE_ID = pageScenarios.snapshots.busy.queue_id
const identities = { none: null, same: { queueId: QUEUE_ID, displayId: '北川' }, other: { queueId: 'q-old', displayId: '北川' } }
const selfCases = []
for (const [terminalOnline, snapshotStale] of [[true, false], [false, false], [false, true]]) {
  for (const accountSessionActive of [true, false]) {
    for (const ambiguous of [false, true]) {
      for (const identityKey of Object.keys(identities)) {
        for (const eventIndex of [null, ...normalizedEvents.keys()]) {
          // The events count only where nothing before them decides.
          if (eventIndex !== null && !(terminalOnline && !ambiguous && !accountSessionActive)) continue
          // Without an account, only a browser's mark can be ambiguous.
          if (!accountSessionActive && ambiguous && identityKey === 'none') continue
          const identity = identities[identityKey]
          const selfState = {
            location: null,
            identity,
            markedSelf: accountSessionActive ? null : identity,
            terminalOnline,
            snapshotStale,
            ambiguous,
            accountSessionActive,
            queueId: QUEUE_ID,
            lastEvent: eventIndex === null ? null : normalizedEvents[eventIndex],
            partnerText: null
          }
          selfCases.push({
            terminalOnline, snapshotStale, accountSessionActive, ambiguous, identity: identityKey, event: eventIndex,
            title: snapshotModule.queueSelfStatusTitle(selfState),
            detail: snapshotModule.queueSelfStatusDetail(selfState),
            highlight: snapshotModule.queueSelfStatusHighlight(selfState),
            tone: snapshotModule.queueSelfTone(selfState)
          })
        }
      }
    }
  }
}
// 我的排队 for every registration of two snapshots, fresh, offline and out of date.
const selfLocationCases = []
for (const name of ['busy', 'closingSoon']) {
  const locations = snapshotModule.queueRegistrationLocations(readSnapshots[name].machines)
  locations.forEach((location, index) => {
    for (const [terminalOnline, snapshotStale] of [[true, false], [false, false], [false, true]]) {
      const selfState = {
        location,
        identity: null,
        markedSelf: null,
        terminalOnline,
        snapshotStale,
        ambiguous: false,
        accountSessionActive: true,
        queueId: QUEUE_ID,
        lastEvent: null,
        partnerText: snapshotModule.queueSelfPartnerText(location),
        onlineCheckIn: readSnapshots[name].fields.onlineCheckIn
      }
      selfLocationCases.push({
        snapshot: name, location: index, terminalOnline, snapshotStale,
        title: snapshotModule.queueSelfStatusTitle(selfState),
        detail: snapshotModule.queueSelfStatusDetail(selfState),
        highlight: snapshotModule.queueSelfStatusHighlight(selfState),
        tone: snapshotModule.queueSelfTone(selfState)
      })
    }
  })
}

// Single readings at their edges.
const pageCases = []
const pageCase = (fn, args, compute) => {
  let result
  try {
    result = compute()
  } catch (error) {
    result = { error: error.message }
  }
  pageCases.push(plain({ fn, args, result }))
}
const machineSource = (fields = {}) => ({ id: 'A', name: '左侧·机台 A', ...fields })
for (const source of [
  null,
  [],
  { remark: '  窗边  ' },
  { name: '窗边 · 机台 A' },
  { name: '机台 A' },
  { name: '  ' },
  { configuration: { game_type: 'chunithm', server: 'japan', capacity: '1', solo_round_minutes: '20', shared_round_minutes: 121 } },
  { configuration: { game_type: 'DANCE_CUBE', server: 'CHINA', capacity: 1 } },
  { configuration: { game_type: 'OTHER', custom_game_type: ' 自制 ', server: 'OTHER' } },
  { configuration: { game_type: 'UNKNOWN', server: 'RINNET', game_version: ' PRiSM ', show_game_version: true } },
  { configuration: { gameType: 'ONGEKI', serverRegion: 'other', customServer: ' 私服 ', gameVersion: 'x', gameVersionVisible: false } },
  { machine_configuration: { capacity: 1, soloRoundMinutes: 0, sharedRoundMinutes: 12.5 } },
  { configuration: 'text', capacity: 1, remark: '' },
  { configuration: { game_version: '  ', game_version_visible: true } }
]) {
  pageCase('config.normalize', { source }, () => configurationModule.normalizeMachineConfiguration(
    source, { id: 'A', name: '左侧·机台 A' }
  ))
}
for (const text of ['左侧 · 机台 A', '左侧\t·　机台', '左侧\n·\n机台', '·', ' ·· ', '无点', '左侧 · 机台']) {
  pageCase('config.compactMiddleDots', { text }, () => configurationModule.compactMiddleDots(text))
}
for (const sources of [
  { A: machineSource(), B: { name: '右侧' } },
  [machineSource(), { machine_id: 'b' }],
  { a: { name: '小写' } },
  { A: null },
  { A: machineSource(), C: {} },
  { A: machineSource(), B: { id: 'A' } },
  {},
  [],
  Object.fromEntries('ABCDEFGHIJK'.split('').map((id) => [id, {}])),
  [{ id: 1 }]
]) {
  pageCase('snapshot.definitions', { sources }, () => snapshotModule.machineDefinitionsFromSources(sources)
    .map(({ definition, source }) => ({ ...definition, source: source ?? null })))
}
const groupA = 'a'.repeat(32)
const groupB = 'b'.repeat(32)
for (const data of [
  { machines: { A: {}, B: {} } },
  { machines: { A: { group_id: groupB }, B: { group_id: groupA.toUpperCase() } }, machine_groups: [{ id: groupA, name: ' 一号厅 ' }, { id: groupB, name: '二号厅名字特别特别特别长' }], default_machine_group_id: groupB },
  { machines: { A: {}, B: { groupId: groupA } }, machineGroups: [{ id: groupA, name: '甲' }, { id: groupA, name: '重复' }, { id: 'xyz', name: '无效' }, { id: groupB, name: '' }], defaultMachineGroupId: 'missing' },
  { machines: { A: { stable_id: '1'.repeat(32) }, B: { stable_id: '1'.repeat(32) }, C: { stableId: '0'.repeat(31) + '1' }, D: { stable_id: 'not-an-id' } } },
  { machines: { A: { stable_id: '0'.repeat(31) + '2' }, B: {} } },
  { machines: { A: {} }, machine_groups: [{ id: groupA, name: '未使用' }, { id: groupB, name: '使用' }], default_machine_group_id: groupA }
]) {
  pageCase('snapshot.layout', { data }, () => snapshotModule.normalizeMachineLayout(
    data, snapshotModule.machineDefinitionsFromSources(data.machines)
  ))
}
for (const source of [
  null,
  [],
  { enabled: false, outside: true },
  { enabled: true, outsideBusinessHours: true, closingSoon: true, closingGrace: true, closesAt: 5, registrationClosesAt: 6 },
  { enabled: true, outside: false, closing_soon: true, closes_at: NOW }
]) {
  pageCase('snapshot.businessHours', { source }, () => snapshotModule.normalizeBusinessHours(source))
}
for (const data of [
  { received_at: NOW },
  { receivedAt: NOW - 1000, queueId: 'q-2', machineConfigurationRevision: '4', registrationOpen: false, businessHours: { enabled: true }, terminal: { online: false }, venue: [], capabilities: { online_registration: 'yes', queue_operations: ['SKIP_ONE_TURN'] }, testData: true },
  { captured_at: NOW - 2000, machine_configuration_revision: 0, registration_open: null, terminal: true, venue: { name: '  示例  ', code: 7 }, test_data: 'true' },
  { capturedAt: 1795000000, machine_configuration_revision: -3, venue: 'text', capabilities: null }
]) {
  pageCase('snapshot.fields', { data }, () => fieldsOut(snapshotModule.normalizeSnapshotFields(data)))
}
for (const value of [null, '', 0, -5, 3.7, '12', ' 8 ', 'abc', true, false, 1e3, '1e2', [], {}]) {
  pageCase('snapshot.toNonNegativeInteger', { value }, () => snapshotModule.toNonNegativeInteger(value))
}
for (const value of [null, '', 0, 'A'.repeat(32), ` ${'a'.repeat(32)} `, 'g'.repeat(32), 'a'.repeat(31), 12]) {
  pageCase('snapshot.normalizeInternalId', { value }, () => snapshotModule.normalizeInternalId(value))
}
for (const value of [null, 12345678, '12345678', ' 1234 ', ' 123456789012 ', '1234567890123', '１２３４５６']) {
  pageCase('snapshot.normalizeQqNumber', { value }, () => snapshotModule.normalizeQqNumber(value))
}
for (const [source, index] of [
  [{}, 0],
  [{ displayId: '驼峰', registrationId: 'r'.repeat(24), preference: 'open_to_join', fixedPair: true, fixedPairId: 'p'.repeat(24), noShowCount: '2', temporaryAwaySkippedTurns: -1, registrationType: 'player_profile', qqNumber: ' 23456789 ', createdAt: 1795000000, passingOver: ['x'.repeat(24), 5, '', null] }, 3],
  [{ display_id: '', preference: '', registration_type: '', own_estimated_wait_minutes: 7, own_estimated_wait_upper_minutes: 9 }, 1],
  [{ display_id: 0, own_estimated_wait_uncertain: true, own_estimated_wait_upper_minutes: '11', estimated_wait_here_uncertain: true }, 2],
  [{ display_id: 12, own_estimated_wait_uncertain: false, ownEstimatedWaitUncertain: true, paired_arrangement_not_before: '1795000000000', deferred_once: 'true' }, 0],
  ['旧式登记', 4],
  [7, 5]
]) {
  pageCase('snapshot.normalizeRegistration', { source, index }, () => snapshotModule.normalizeRegistration(source, index))
}
for (const [source, index] of [
  [[{ display_id: '甲' }, '乙'], 0],
  [{ registrations: [{ display_id: '甲', fixed_pair: true }, { display_id: '乙', fixedPair: true }], capacity: '1' }, 1],
  [{ registrations: [{ display_id: '甲' }], fixedPair: true, estimatedWaitMinutes: '5', estimatedWaitUncertain: true, estimatedWaitUpperMinutes: 8, configuration: { capacity: 1 }, positionId: 'x' }, 2],
  [{ registrations: 'none', estimated_wait_uncertain: true, common_play_preview: { display_id: '  ' } }, 3],
  [{ registrations: [], estimated_wait_minutes: 0, estimated_wait_uncertain: true, commonPlayPreview: { displayId: 9, registrationId: 'y' } }, 4],
  [null, 5]
]) {
  pageCase('snapshot.normalizePosition', { source, index }, () => snapshotModule.normalizePosition(source, index))
}
for (const source of [
  null,
  { cursor: '7', eventId: 'e', occurredAt: 5, machineId: 'B', machineStableId: 'C'.repeat(32), machineName: '  ', type: '', title: '', detail: null, operationSource: 'qq_bot', registration_ids: ['a', 1, null] },
  { machine_name: '甲 · 乙', title: '机台 A · 游玩位置', detail: '甲 ·  乙', type: 'no_show_removed', registration_ids: 'a' }
]) {
  pageCase('snapshot.normalizeLogEvent', { source }, () => snapshotModule.normalizeLogEvent(source))
}
for (const [reason, detail] of [
  [null, null], ['NOT_POWERED_ON', null], ['network_disconnected', ''], ['MAINTENANCE', '细节'],
  ['OTHER', null], ['OTHER', '  等待配件  '], ['OTHER', '字'.repeat(50)], ['UNHEARD_OF', '细节']
]) {
  pageCase('snapshot.stopReasonLabel', { reason, detail }, () => snapshotModule.stopReasonLabel(reason, detail))
}
for (const value of [
  null, NOW, NOW + 60000, NOW - 59999, NOW - 60000, NOW - 30 * 60000, NOW - 30 * 60000 - 1,
  NOW - 5 * 3600000, NOW - 24 * 3600000 + 1, NOW - 24 * 3600000, NOW - 40 * 24 * 3600000, Math.floor((NOW - 7 * 60000) / 1000)
]) {
  pageCase('snapshot.registrationTimeText', { value }, () => snapshotModule.queueRegistrationTimeText(value, '尚无记录', NOW))
}
for (const [minutes, uncertain] of [[0, false], [0, true], [45, false], [45, true], [75, false], [121, false], [121, true], [null, false]]) {
  for (const state of [{ snapshotStale: false, terminalOnline: true }, { snapshotStale: true, terminalOnline: false }, { snapshotStale: false, terminalOnline: false }]) {
    pageCase('snapshot.positionEstimateText', { minutes, uncertain, state }, () => [
      snapshotModule.queuePositionEstimateText(minutes, [], null, uncertain, state),
      snapshotModule.queuePositionEstimateUncertain(minutes, [], null, uncertain, state)
    ])
  }
}
for (const [loading, loadError, age] of [[true, false, 10000], [false, true, 10000], [false, true, 200000]]) {
  for (const name of ['busy', 'offline']) {
    pageCase('snapshot.availability', { snapshot: name, loading, loadError, age }, () => (
      snapshotModule.queueAvailability(pageState(readSnapshots[name], { age, loading, loadError }))
    ))
  }
}
pageCase('snapshot.availability', { snapshot: null, loading: true }, () => snapshotModule.queueAvailability({ hasSnapshot: false, loading: true }))
pageCase('snapshot.availability', { snapshot: null, loading: false }, () => snapshotModule.queueAvailability({ hasSnapshot: false, loading: false }))
for (const venue of [null, { name: '', code: '' }, { name: '示例机厅', code: '' }, { name: '', code: 'K7Q2M9TD' }]) {
  pageCase('snapshot.venueHeading', { venue }, () => snapshotModule.queueVenueHeading(venue))
}

const queuePage = {
  now: NOW,
  snapshots: pageScenarios.snapshots,
  log_events: pageScenarios.logEvents,
  normalized: snapshotResults,
  views: viewResults,
  self_cases: selfCases,
  self_location_cases: selfLocationCases,
  cases: pageCases
}

// ---------------------------------------------------------------------------------------------
// Output: one case per line, so that a change shows as a small difference.

const sources = Object.fromEntries(SOURCES.map((name) => [
  name,
  createHash('sha256').update(readFileSync(resolve(queueDirectory, name))).digest('hex')
]))
const lines = (items) => `[\n${items.map((item) => JSON.stringify(item)).join(',\n')}\n]`
const output = `{
"comment": "Written by public-site/scripts/export-player-client-fixtures.mjs; do not edit by hand.",
"time_zone": "Asia/Shanghai",
"sources": ${JSON.stringify(sources, null, 1)},
"registrations": ${JSON.stringify(registrations)},
"machines": ${JSON.stringify(machines)},
"pages": ${JSON.stringify(pages)},
"operation_sets": ${JSON.stringify(operationSets)},
"queue_context": ${JSON.stringify(queueContext)},
"constants": ${JSON.stringify(constants, null, 1)},
"cases": ${lines(cases)},
"chain": ${lines(chainResults)}
}
`

const queuePageOutput = `{
"comment": "Written by public-site/scripts/export-player-client-fixtures.mjs from scripts/queue-page-scenarios.mjs; do not edit by hand.",
"time_zone": "Asia/Shanghai",
"now": ${queuePage.now},
"snapshots": ${JSON.stringify(queuePage.snapshots)},
"log_events": ${JSON.stringify(queuePage.log_events)},
"normalized": {
${Object.entries(queuePage.normalized).map(([name, value]) => `${JSON.stringify(name)}: ${JSON.stringify(value)}`).join(',\n')}
},
"views": ${lines(queuePage.views)},
"self_cases": ${lines(queuePage.self_cases)},
"self_location_cases": ${lines(queuePage.self_location_cases)},
"cases": ${lines(queuePage.cases)}
}
`

const outputs = [[fixturesPath, output], [queuePageFixturesPath, queuePageOutput]]
const summary = `${cases.length} 条取值、${chainResults.length} 个命令提交场景；队列页面 ${queuePage.views.length} 个场景、` +
  `${queuePage.self_cases.length + queuePage.self_location_cases.length} 条“我的排队”、${queuePage.cases.length} 条单项取值`
if (process.argv.includes('--check')) {
  for (const [path, content] of outputs) {
    const current = existsSync(path) ? readFileSync(path, 'utf8') : ''
    if (current !== content) {
      console.error(`player-client 的对照数据已过期（${path}）：请运行 node public-site/scripts/export-player-client-fixtures.mjs，并同步修改 player-client 中对应的 Kotlin 代码。`)
      process.exit(1)
    }
  }
  console.log(`对照数据是最新的：${summary}。`)
} else {
  for (const [path, content] of outputs) {
    mkdirSync(dirname(path), { recursive: true })
    writeFileSync(path, content)
  }
  console.log(`已写入 ${summary}。`)
}
