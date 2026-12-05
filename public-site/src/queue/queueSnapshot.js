// The queue as the status page shows it: how a snapshot of the server (GET /api/queue-status)
// becomes machines, positions and registrations, and the words the page writes beside them.
// Nothing here reads the page's state; QueueStatusPanel.vue passes what it holds. The functions
// came out of that file unchanged (2026-11-28) so that the player app can be held to them word
// for word: scripts/export-player-client-fixtures.mjs writes down what they answer, and the
// Kotlin module player-client has to answer the same. Change both in the same piece of work.

import { formatMiddleDots, normalizeMachineConfiguration } from './machineConfiguration.js'
import {
  PAIRED_QUEUE_PREVIEW_PAUSED_TILE_STATE,
  PAIRED_QUEUE_UNCERTAIN_ESTIMATE_NOTE,
  pairedQueueClockTime,
  pairedQueueEntryNotice,
  pairedQueueUncertainEstimateText
} from './pairedQueueCopy.js'
import {
  SKIP_ONE_TURN_EXPLANATION,
  normalizeOnlineCheckIn,
  onlineCheckInLimitText,
  onlineCheckInTurnNotice,
  ONLINE_CHECK_IN_BEFORE_1_1_0,
  skipOneTurnLimitNotice
} from './queueActionAvailability.js'
import { soloPassTileText } from './soloPassCopy.js'
import { formatWaitAmount, noArrangementWaitNote } from './waitEstimateCopy.js'

// A snapshot older than this is shown as out of date.
export const SNAPSHOT_STALE_AFTER = 90000
export const SUPPORTED_MACHINE_IDS = [...'ABCDEFGHIJ']
export const DEFAULT_MACHINE_GROUP_ID = '00000000000000000000000000000001'
export const defaultMachineDefinitions = SUPPORTED_MACHINE_IDS.map((id, index) => ({
  id,
  name: index === 0
    ? '左侧·机台 A'
    : index === 1
      ? '右侧·机台 B'
      : index === 2
        ? '中间左侧·机台 C'
        : index === 3
           ? '中间右侧·机台 D'
           : `第 ${index + 1} 台·机台 ${id}`
}))

export function createEmptyMachine(definition) {
  const configuration = normalizeMachineConfiguration(null, definition)
  return {
    ...definition,
    stableId: definition.stableId || defaultMachineStableId(definition.id),
    groupId: definition.groupId || DEFAULT_MACHINE_GROUP_ID,
    remark: configuration.remark,
    configuration,
    capacity: configuration.capacity,
    synced: false,
    operational: true,
    stopReason: null,
    stopReasonDetail: null,
    playingStartedAt: null,
    playing: [],
    waitingPositions: [],
    registrationCount: 0,
    newRegistrationWaitMinutes: null,
    pairedMachineId: null,
    pairedWaitingSource: null
  }
}

export function defaultMachineStableId(machineId) {
  const index = SUPPORTED_MACHINE_IDS.indexOf(machineId)
  return Math.max(1, index + 1).toString(16).padStart(32, '0')
}

export function normalizeInternalId(value) {
  const id = String(value || '').trim().toLowerCase()
  return /^[0-9a-f]{32}$/.test(id) ? id : null
}

export function parseDate(value) {
  if (value === null || value === undefined || value === '') return null
  const normalizedValue = typeof value === 'number' && value < 1_000_000_000_000
    ? value * 1000
    : value
  const date = new Date(normalizedValue)
  return Number.isFinite(date.getTime()) ? date : null
}

export function toNonNegativeInteger(value) {
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? Math.max(0, Math.trunc(number)) : null
}

export function normalizeQqNumber(value) {
  const qqNumber = typeof value === 'string' ? value.trim() : ''
  return /^\d{5,12}$/.test(qqNumber) ? qqNumber : null
}

export function normalizeRegistration(source, index) {
  if (typeof source === 'string' || typeof source === 'number') {
    return {
      displayId: String(source),
      registrationId: null,
      preference: 'SOLO',
      deferredOnce: false,
      skipsOneTurn: false,
      temporarilyAway: false,
      temporaryAwaySkippedTurns: 0,
      fixedPair: false,
      fixedPairId: null,
      noShowCount: 0,
      lastNoShowActionWasDefer: false,
      onlineRegistrationPendingCheckIn: false,
      allowsPassing: false,
      passingOver: [],
      registrationType: 'TEMPORARY',
      qqNumber: null
    }
  }

  const displayId = source?.display_id ?? source?.displayId
  return {
    displayId: String(displayId || `登记 ${index + 1}`),
    registrationId: source?.registration_id ?? source?.registrationId ?? null,
    preference: String(source?.preference || 'SOLO').toUpperCase(),
    deferredOnce: source?.deferred_once === true || source?.deferredOnce === true,
    // 将轮空一次; older terminals leave it out.
    skipsOneTurn: source?.skips_one_turn === true || source?.skipsOneTurn === true,
    temporarilyAway: source?.temporarily_away === true || source?.temporarilyAway === true,
    temporaryAwaySkippedTurns: toNonNegativeInteger(
      source?.temporary_away_skipped_turns ?? source?.temporaryAwaySkippedTurns
    ) ?? 0,
    fixedPair: source?.fixed_pair === true || source?.fixedPair === true,
    fixedPairId: source?.fixed_pair_id ?? source?.fixedPairId ?? null,
    noShowCount: toNonNegativeInteger(source?.no_show_count ?? source?.noShowCount) ?? 0,
    lastNoShowActionWasDefer: source?.last_no_show_action_was_defer === true ||
      source?.lastNoShowActionWasDefer === true,
    onlineRegistrationPendingCheckIn:
      source?.online_registration_pending_check_in === true ||
      source?.onlineRegistrationPendingCheckIn === true,
    // 线上登记，已签到; older terminals and servers leave it out.
    onlineRegistrationCheckedIn:
      source?.online_registration_checked_in === true ||
      source?.onlineRegistrationCheckedIn === true,
    alsoQueuesAtPairedMachine:
      source?.also_queues_at_paired_machine === true ||
      source?.alsoQueuesAtPairedMachine === true,
    skipsPairedMachineThisRound:
      source?.skips_paired_machine_this_round === true ||
      source?.skipsPairedMachineThisRound === true,
    // A preview at the other machine announces that this registration may be moved there,
    // and from when on; the time is absent while the terminal holds the count.
    pairedArrangementAnnounced:
      source?.paired_arrangement_announced === true ||
      source?.pairedArrangementAnnounced === true,
    pairedArrangementNotBefore:
      toNonNegativeInteger(
        source?.paired_arrangement_not_before ?? source?.pairedArrangementNotBefore
      ),
    registrationType: String(
      source?.registration_type || source?.registrationType || 'TEMPORARY'
    ).toUpperCase(),
    qqNumber: normalizeQqNumber(source?.qq_number ?? source?.qqNumber),
    createdAt: source?.created_at ?? source?.createdAt ?? null,
    onlineCheckInStartedAt:
      source?.online_check_in_started_at ?? source?.onlineCheckInStartedAt ?? null,
    lastPlayedAt: source?.last_played_at ?? source?.lastPlayedAt ?? null,
    // The earlier minutes for when the pending online registrations ahead do not check in.
    waitMinutesIfOnlineMissing: toNonNegativeInteger(
      source?.wait_minutes_if_online_missing ?? source?.waitMinutesIfOnlineMissing
    ),
    // This registration's own wait, sent only where it differs from its position's (review
    // 2026-11-27); see registrationWaitEstimate. Older terminals leave both out.
    ownEstimatedWaitMinutes: toNonNegativeInteger(
      source?.own_estimated_wait_minutes ?? source?.ownEstimatedWaitMinutes
    ),
    ownEstimatedWaitUncertain:
      (source?.own_estimated_wait_uncertain ?? source?.ownEstimatedWaitUncertain) === true,
    // Beside an uncertain own wait: the wait if the system arranges nobody between the two
    // machines (noArrangementWaitNote).
    ownEstimatedWaitUpperMinutes:
      (source?.own_estimated_wait_uncertain ?? source?.ownEstimatedWaitUncertain) === true
        ? toNonNegativeInteger(source?.own_estimated_wait_upper_minutes ?? source?.ownEstimatedWaitUpperMinutes)
        : null,
    // The wait if it stays at its machine, for the details of its preview at the other machine
    // of a pair (2026-11-28); sent only where it differs from its own wait. Older terminals
    // leave both out.
    estimatedWaitHereMinutes: toNonNegativeInteger(
      source?.estimated_wait_here_minutes ?? source?.estimatedWaitHereMinutes
    ),
    estimatedWaitHereUncertain:
      (source?.estimated_wait_here_uncertain ?? source?.estimatedWaitHereUncertain) === true,
    // A registration that plays alone and lets others pass over it, and the registrations this
    // one passes over (2026-11-26). Older terminals leave both out.
    allowsPassing: source?.allows_passing === true || source?.allowsPassing === true,
    passingOver: normalizeRegistrationIds(source?.passing_over ?? source?.passingOver)
  }
}

export function normalizeRegistrationIds(value) {
  return Array.isArray(value)
    ? value.filter((registrationId) => typeof registrationId === 'string' && registrationId)
    : []
}

export function normalizePosition(source, index) {
  const registrationsSource = Array.isArray(source) ? source : source?.registrations
  const registrations = Array.isArray(registrationsSource)
    ? registrationsSource.map(normalizeRegistration)
    : []
  const fixedPair = source?.fixed_pair === true || source?.fixedPair === true ||
    (registrations.length === 2 && registrations.every((registration) => registration.fixedPair))
  const estimatedWaitMinutes = toNonNegativeInteger(
    source?.estimated_wait_minutes ?? source?.estimatedWaitMinutes
  )

  return {
    registrations: fixedPair
      ? registrations.map((registration) => ({ ...registration, fixedPair: true }))
      : registrations,
    fixedPair,
    estimatedWaitMinutes,
    estimatedWaitUncertain: normalizeEstimatedWaitUncertain(source, estimatedWaitMinutes),
    estimatedWaitUpperMinutes: normalizeEstimatedWaitUpperMinutes(source, estimatedWaitMinutes),
    capacity: Number(source?.configuration?.capacity ?? source?.capacity) === 1 ? 1 : 2,
    positionId: source?.position_id ?? source?.positionId ?? null,
    commonPlayPreview: normalizeCommonPlayPreview(
      source?.common_play_preview ?? source?.commonPlayPreview
    ),
    index
  }
}

// The terminal marks an estimate as possibly inaccurate when the system may move registrations
// between the two machines of a pair; the minutes are then the earliest time. Older terminals
// leave the flag out, and a position without an estimate is never marked.
export function normalizeEstimatedWaitUncertain(source, estimatedWaitMinutes) {
  return estimatedWaitMinutes !== null &&
    (source?.estimated_wait_uncertain ?? source?.estimatedWaitUncertain) === true
}

// Beside an uncertain wait only: the wait if the system arranges nobody between the two machines,
// shown on its own line (noArrangementWaitNote). Older terminals leave it out.
export function normalizeEstimatedWaitUpperMinutes(source, estimatedWaitMinutes) {
  if (!normalizeEstimatedWaitUncertain(source, estimatedWaitMinutes)) return null
  return toNonNegativeInteger(source?.estimated_wait_upper_minutes ?? source?.estimatedWaitUpperMinutes)
}

export function normalizeCommonPlayPreview(source) {
  if (!source || typeof source !== 'object') return null
  const displayId = String(source.display_id ?? source.displayId ?? '').trim()
  if (!displayId) return null
  return {
    registrationId: source.registration_id ?? source.registrationId ?? null,
    displayId
  }
}

export function normalizeMachine(definition, source) {
  if (!source || typeof source !== 'object') return createEmptyMachine(definition)
  const configuration = normalizeMachineConfiguration(source, definition)
  const playingSource = Array.isArray(source.playing)
    ? source.playing
    : source.playing?.registrations
  const playing = Array.isArray(playingSource) ? playingSource.map(normalizeRegistration) : []
  const waitingSource = source.waiting_positions ?? source.waitingPositions
  const waitingPositions = Array.isArray(waitingSource)
    ? waitingSource.map(normalizePosition)
    : []

  return {
    ...definition,
    name: formatMiddleDots(String(source.name || definition.name)),
    stableId: definition.stableId,
    groupId: definition.groupId,
    remark: configuration.remark,
    configuration,
    capacity: configuration.capacity,
    synced: true,
    operational: source.operational !== false,
    stopReason: source.stop_reason ?? source.stopReason ?? null,
    stopReasonDetail: source.stop_reason_detail ?? source.stopReasonDetail ?? null,
    playingStartedAt: source.playing_started_at ?? source.playingStartedAt ?? null,
    playing,
    waitingPositions,
    registrationCount: playing.length + waitingPositions.reduce(
      (total, position) => total + position.registrations.length,
      0
    ),
    // 新登记预计等待 beside the machine's name, as on the terminal's home page (1.2.0 redraw);
    // null where the terminal sent none (older terminals, or no estimate yet).
    newRegistrationWaitMinutes: toNonNegativeInteger(
      source.new_registration_estimated_wait_minutes ?? source.newRegistrationEstimatedWaitMinutes
    ),
    pairedMachineId: normalizePairedMachineId(
      source.paired_machine_id ?? source.pairedMachineId
    ),
    pairedWaitingSource: source.paired_waiting_positions ?? source.pairedWaitingPositions ?? null
  }
}

export function normalizePairedMachineId(value) {
  const machineId = typeof value === 'string' ? value.trim().toUpperCase() : ''
  return SUPPORTED_MACHINE_IDS.includes(machineId) ? machineId : null
}

// A registration that queues at two machines stays listed under the machine it is registered
// at. When the terminal expects the other machine to reach it first, that machine publishes its
// waiting order again in `paired_waiting_positions`, referring to registrations by id. Those of
// the other machine become grey entries (`pairedPreviews`) beside the machine's own ones.
export function applyPairedWaitingPositions(normalizedMachines) {
  const machinesById = new Map(normalizedMachines.map((machine) => [machine.id, machine]))
  const waitingRegistrationsById = (machine) => {
    const registrationsById = new Map()
    machine.waitingPositions.forEach((position) => {
      position.registrations.forEach((registration) => {
        if (registration.registrationId) {
          registrationsById.set(registration.registrationId, registration)
        }
      })
    })
    return registrationsById
  }

  return normalizedMachines.map((machine) => {
    const partner = machinesById.get(machine.pairedMachineId)
    const source = machine.pairedWaitingSource
    if (!partner || !Array.isArray(source) || !source.length) return machine

    const ownById = waitingRegistrationsById(machine)
    const partnerById = waitingRegistrationsById(partner)
    const positions = []
    let ownCount = 0
    let previewCount = 0
    for (const [index, positionSource] of source.entries()) {
      const entries = Array.isArray(positionSource?.registrations)
        ? positionSource.registrations
        : []
      const registrations = []
      const pairedPreviews = []
      for (const entry of entries) {
        const registrationId = entry?.registration_id ?? entry?.registrationId
        const isPreview = entry?.paired_place_preview === true ||
          entry?.pairedPlacePreview === true
        const registration = (isPreview ? partnerById : ownById).get(registrationId)
        // Data that does not add up is not shown half-way: the machine keeps its own order.
        if (!registration) return machine
        // A registration that gave up its place for this round holds none at this machine.
        if (isPreview && registration.skipsPairedMachineThisRound) return machine
        if (isPreview) {
          pairedPreviews.push({ ...registration, homeMachineId: partner.id })
        } else {
          registrations.push(registration)
        }
      }
      if (!registrations.length && !pairedPreviews.length) return machine
      ownCount += registrations.length
      previewCount += pairedPreviews.length
      const estimatedWaitMinutes = toNonNegativeInteger(
        positionSource?.estimated_wait_minutes ?? positionSource?.estimatedWaitMinutes
      )
      positions.push({
        registrations,
        pairedPreviews,
        fixedPair: registrations.length === 2 &&
          registrations.every((registration) => registration.fixedPair),
        estimatedWaitMinutes,
        estimatedWaitUncertain: normalizeEstimatedWaitUncertain(
          positionSource,
          estimatedWaitMinutes
        ),
        estimatedWaitUpperMinutes: normalizeEstimatedWaitUpperMinutes(
          positionSource,
          estimatedWaitMinutes
        ),
        capacity: machine.capacity,
        positionId: positionSource?.position_id ?? positionSource?.positionId ?? null,
        commonPlayPreview: normalizeCommonPlayPreview(
          positionSource?.common_play_preview ?? positionSource?.commonPlayPreview
        ),
        index
      })
    }
    if (ownCount !== ownById.size || !previewCount) return machine
    // The machine's own grouping is kept: what passes over what is told from it (soloPassCopy.js).
    return { ...machine, waitingPositions: positions, ownWaitingPositions: machine.waitingPositions }
  })
}

export function machineSource(sources, definition) {
  if (Array.isArray(sources)) {
    return sources.find((source) => (
      String(source?.id ?? source?.machine_id).toUpperCase() === definition.id
    ))
  }
  return sources?.[definition.id] ?? sources?.[definition.id.toLowerCase()]
}

export function machineDefinitionsFromSources(sources) {
  const entries = Array.isArray(sources)
    ? sources.map((source) => [source?.id ?? source?.machine_id, source])
    : Object.entries(sources)
  const normalizedEntries = entries.map(([key, source]) => ({
    id: String(source?.id ?? source?.machine_id ?? key ?? '').trim().toUpperCase(),
    source
  }))
  const configuredIds = SUPPORTED_MACHINE_IDS.slice(0, normalizedEntries.length)
  const sourceIds = normalizedEntries.map(({ id }) => id)
  if (
    !normalizedEntries.length ||
    normalizedEntries.length > SUPPORTED_MACHINE_IDS.length ||
    new Set(sourceIds).size !== sourceIds.length ||
    configuredIds.some((id) => !sourceIds.includes(id))
  ) {
    throw new Error('Invalid machine configuration')
  }
  return configuredIds.map((id) => ({
    definition: defaultMachineDefinitions.find((definition) => definition.id === id) || {
      id,
      name: `机台 ${id}`
    },
    source: normalizedEntries.find((entry) => entry.id === id).source
  }))
}

export function normalizeMachineLayout(data, definitionsWithSources) {
  const rawGroups = data?.machine_groups ?? data?.machineGroups
  const groups = []
  const seenGroupIds = new Set()
  if (Array.isArray(rawGroups)) {
    rawGroups.forEach((source, index) => {
      const id = normalizeInternalId(source?.id)
      const name = String(source?.name || '').trim()
      if (id && name && !seenGroupIds.has(id)) {
        groups.push({ id, name: name.slice(0, 12), index })
        seenGroupIds.add(id)
      }
    })
  }
  if (!groups.length) groups.push({ id: DEFAULT_MACHINE_GROUP_ID, name: '分组 1', index: 0 })

  const requestedDefaultId = normalizeInternalId(
    data?.default_machine_group_id ?? data?.defaultMachineGroupId
  )
  const fallbackGroupId = groups.some((group) => group.id === requestedDefaultId)
    ? requestedDefaultId
    : groups[0].id
  const usedStableIds = new Set()
  const definitions = definitionsWithSources.map(({ definition, source }, index) => {
    const sourceStableId = normalizeInternalId(source?.stable_id ?? source?.stableId)
    let stableId = sourceStableId && !usedStableIds.has(sourceStableId)
      ? sourceStableId
      : defaultMachineStableId(definition.id)
    if (usedStableIds.has(stableId)) stableId = `${index + 1}`.padStart(32, 'f').slice(-32)
    usedStableIds.add(stableId)
    const sourceGroupId = normalizeInternalId(source?.group_id ?? source?.groupId)
    const groupId = groups.some((group) => group.id === sourceGroupId)
      ? sourceGroupId
      : fallbackGroupId
    return { ...definition, stableId, groupId }
  })

  const usedGroupIds = new Set(definitions.map(({ groupId }) => groupId))
  const configuredGroups = groups
    .filter((group) => usedGroupIds.has(group.id))
    .map(({ id, name }) => ({ id, name }))
  const normalizedDefaultId = configuredGroups.some((group) => group.id === requestedDefaultId)
    ? requestedDefaultId
    : configuredGroups[0]?.id || DEFAULT_MACHINE_GROUP_ID
  return { definitions, groups: configuredGroups, defaultGroupId: normalizedDefaultId }
}

export function normalizeBusinessHours(source) {
  if (!source || typeof source !== 'object') {
    return {
      enabled: false,
      outside: false,
      closingSoon: false,
      closingGrace: false,
      closesAt: null,
      registrationClosesAt: null
    }
  }
  const enabled = source.enabled === true
  return {
    enabled,
    outside: enabled && (source.outside === true || source.outsideBusinessHours === true),
    closingSoon: enabled && (source.closing_soon === true || source.closingSoon === true),
    closingGrace: enabled && (source.closing_grace === true || source.closingGrace === true),
    closesAt: source.closes_at ?? source.closesAt ?? null,
    registrationClosesAt: source.registration_closes_at ?? source.registrationClosesAt ?? null
  }
}

export function normalizeLogEvent(source) {
  return {
    cursor: toNonNegativeInteger(source?.cursor),
    eventId: source?.event_id ?? source?.eventId ?? null,
    occurredAt: source?.occurred_at ?? source?.occurredAt ?? null,
    machineId: source?.machine_id ?? source?.machineId ?? null,
    machineStableId: normalizeInternalId(
      source?.machine_stable_id ?? source?.machineStableId
    ),
    machineName: formatMiddleDots(
      String(source?.machine_name ?? source?.machineName ?? '').trim()
    ) || null,
    type: String(source?.type || 'OTHER').toUpperCase(),
    title: formatMiddleDots(String(source?.title || '队列已更新')),
    detail: formatMiddleDots(String(source?.detail || '')),
    operationSource: String(
      source?.operation_source ?? source?.operationSource ?? 'ON_SITE_TERMINAL'
    ).toUpperCase(),
    registrationIds: Array.isArray(source?.registration_ids)
      ? source.registration_ids.map(String)
      : []
  }
}

// The machines of a snapshot as the page shows them, with their groups.
export function normalizeSnapshotMachines(data) {
  const definitionsWithSources = machineDefinitionsFromSources(data?.machines)
  const layout = normalizeMachineLayout(data, definitionsWithSources)
  const machines = applyPairedWaitingPositions(
    layout.definitions.map((definition, index) => (
      normalizeMachine(definition, definitionsWithSources[index].source)
    ))
  )
  return { layout, machines }
}

// The fields of a snapshot beside its machines, as the page keeps them.
export function normalizeSnapshotFields(data) {
  return {
    queueId: data?.queue_id ?? data?.queueId ?? null,
    machineConfigurationRevision: Math.max(
      1,
      toNonNegativeInteger(
        data?.machine_configuration_revision ?? data?.machineConfigurationRevision
      ) || 1
    ),
    registrationOpen: data?.registration_open ?? data?.registrationOpen ?? true,
    onlineCheckIn: normalizeOnlineCheckIn(data?.online_check_in ?? data?.onlineCheckIn),
    businessHours: normalizeBusinessHours(data?.business_hours ?? data?.businessHours),
    terminal: data?.terminal ?? { online: true },
    venue: data?.venue && typeof data.venue === 'object' ? {
      name: String(data.venue.name || '').trim(),
      code: String(data.venue.code || '').trim()
    } : null,
    capabilities: data?.capabilities || {},
    testData: data?.test_data === true || data?.testData === true,
    // When the server received the snapshot; one without a time counts from now.
    capturedAt: data?.received_at ?? data?.receivedAt ??
      data?.captured_at ?? data?.capturedAt ?? new Date().toISOString()
  }
}

// How fresh the page's snapshot is. [capturedAt] is when the server received it.
export function queueSnapshotAgeMillis(capturedAt, nowMillis) {
  const date = parseDate(capturedAt)
  return date ? Math.max(0, nowMillis - date.getTime()) : null
}

export function queueSnapshotStale(hasSnapshot, ageMillis) {
  return hasSnapshot && (
    ageMillis === null || ageMillis > SNAPSHOT_STALE_AFTER
  )
}

export function queueTerminalOnline(hasSnapshot, snapshotStale, terminal) {
  return hasSnapshot && !snapshotStale && terminal?.online !== false
}

export function queueTerminalStatusLabel(hasSnapshot, snapshotStale, terminal) {
  if (!hasSnapshot) return '尚未接入'
  if (snapshotStale) return '状态待更新'
  return terminal?.online === false ? '离线' : '在线'
}

export function queueOutsideBusinessHours(businessHours) {
  return businessHours.enabled && businessHours.outside
}

export function queueClosingGrace(businessHours, terminalOnline) {
  return terminalOnline &&
    businessHours.enabled &&
    businessHours.outside &&
    businessHours.closingGrace
}

export function queueClosingSoon(businessHours, terminalOnline) {
  return terminalOnline &&
    businessHours.enabled &&
    !businessHours.outside &&
    businessHours.closingSoon
}

// [state] in the functions below is what the page holds: hasSnapshot, loading, loadError,
// snapshotStale, terminalOnline, capabilities, businessHours, closingGrace,
// outsideBusinessHours, registrationOpen and machines.
export function queueOnlineRegistrationAvailable(state) {
  return state.hasSnapshot &&
    state.terminalOnline &&
    state.capabilities?.online_registration === true &&
    !state.closingGrace &&
    state.registrationOpen !== false &&
    state.machines.some((machine) => (
      machine.synced && machine.operational && machine.registrationCount < 20
    ))
}

export function queueOnlineRegistrationSummary(state) {
  if (state.snapshotStale) return '队列数据已过期，暂不能线上加入排队'
  if (!state.hasSnapshot || !state.terminalOnline) return '现场终端离线，暂不能线上加入排队'
  if (state.closingGrace) return '闭店收尾期间不再接收新的排队登记'
  if (state.capabilities?.online_registration !== true) return '现场暂未开放线上登记'
  if (state.registrationOpen === false) {
    return state.outsideBusinessHours ? '当前不接收新的排队登记' : '当前采用现场自然排队'
  }
  if (!state.machines.some((machine) => (
    machine.synced && machine.operational && machine.registrationCount < 20
  ))) return '当前没有可以接收新登记的机台'
  const { minutes } = state.onlineCheckIn ?? ONLINE_CHECK_IN_BEFORE_1_1_0
  return `使用现场玩家资料加入；创建登记后须在 ${minutes} 分钟内、轮到游玩之前到现场签到`
}

export function queueAvailability(state) {
  if (!state.hasSnapshot) {
    return { label: state.loading ? '正在连接排队终端' : '现场终端暂未接入', tone: 'offline' }
  }
  if (state.snapshotStale) return { label: '队列数据已过期', tone: 'offline' }
  if (state.loadError) return { label: '连接暂时中断', tone: 'closed' }
  if (!state.terminalOnline) return { label: '现场终端离线', tone: 'offline' }
  if (state.businessHours.enabled && state.businessHours.outside) {
    return { label: '不在营业时间', tone: 'outside' }
  }
  if (state.registrationOpen === false) return { label: '当前采用现场自然排队', tone: 'closed' }
  return null
}

export function queueTotalRegistrationCount(machines) {
  return machines.reduce((total, machine) => total + machine.registrationCount, 0)
}

export function queueMachineCountSummary(machines) {
  return machines.length === 1
    ? '当前使用 1 台机台'
    : `${machines.length} 台机台的等待顺序彼此独立`
}

export function queueVenueHeading(venue) {
  const name = typeof venue?.name === 'string' ? venue.name.trim() : ''
  const code = typeof venue?.code === 'string' ? venue.code.trim() : ''
  if (!name && !code) return null
  return {
    name: name || '当前机厅',
    code: code || null
  }
}

export function queueWaitingPositionCounts(machines) {
  return Object.fromEntries(
    machines.filter((machine) => machine.synced).map((machine) => [
      machine.id,
      (machine.ownWaitingPositions || machine.waitingPositions).length
    ])
  )
}

export function queueMachineGroupName(machineGroups, machine) {
  return machineGroups.find((group) => group.id === machine.groupId)?.name || '分组 1'
}

// Every registration of the page with where it is: in a playing position or a waiting one,
// under the name the page gives that place, with its wait.
export function queueRegistrationLocations(machines) {
  const locations = []
  machines.forEach((machine) => {
    machine.playing.forEach((registration) => {
      locations.push({
        registration,
        machine,
        kind: 'PLAYING',
        label: `游玩位置 ${machine.id}`,
        estimate: 0,
        estimateUncertain: false,
        registrations: machine.playing
      })
    })
    machine.waitingPositions.forEach((position, index) => {
      position.registrations.forEach((registration) => {
        const estimate = registrationWaitEstimate(
          registration,
          position.estimatedWaitMinutes,
          position.estimatedWaitUncertain,
          position.estimatedWaitUpperMinutes
        )
        locations.push({
          registration,
          machine,
          kind: 'WAITING',
          label: `位置 ${machine.id}${index + 1}`,
          estimate: estimate.minutes,
          estimateUncertain: estimate.uncertain,
          estimateUpper: estimate.upper,
          registrations: position.registrations,
          commonPlayPreview: position.commonPlayPreview
        })
      })
    })
  })
  return locations
}

// Every registration the page shows, for 与朋友共同游玩 and 修改登记昵称; see `pageRegistrations`
// in queueActionAvailability.js.
export function queuePageRegistrationsOf(locations) {
  return locations.map((location) => ({
    registrationId: location.registration.registrationId,
    displayId: location.registration.displayId,
    machineId: location.machine.id,
    waiting: location.kind === 'WAITING',
    positionLabel: location.label,
    preference: location.registration.preference,
    fixedPair: location.registration.fixedPair === true,
    pendingCheckIn: location.registration.onlineRegistrationPendingCheckIn === true,
    deferredOnce: location.registration.deferredOnce === true,
    skipsOneTurn: location.registration.skipsOneTurn === true,
    temporarilyAway: location.registration.temporarilyAway === true
  }))
}

export function queueRegistrationNamesById(machines) {
  const names = new Map()
  for (const machine of machines) {
    for (const registration of [
      ...machine.playing,
      ...machine.waitingPositions.flatMap((position) => position.registrations)
    ]) {
      if (registration.registrationId) names.set(registration.registrationId, registration.displayId)
    }
  }
  return names
}

// The small line of a waiting registration at [machine] that will pass over registrations that
// play alone: 将越过“小王”, in place of its play preference. Null otherwise.
export function queueRegistrationPassingText(registration, machine, namesById) {
  if (!machine || !registration?.passingOver?.length) return null
  if (machine.playing.some((playing) => (
    playing.registrationId && playing.registrationId === registration.registrationId
  ))) return null
  return soloPassTileText(
    namesById.get(registration.passingOver[0]),
    registration.passingOver.length
  )
}

// Which registration of the page is the signed-in account's own: an account is resolved only
// by the registration ids the server names for it ([accountRegistrationIds], of the account's
// own queue API). With more than one, none is chosen.
export function queueAccountSelfResolution(locations, accountRegistrationIds) {
  const accountIds = new Set(accountRegistrationIds)
  const accountMatches = locations.filter((location) => (
    accountIds.has(location.registration.registrationId)
  ))
  return {
    location: accountMatches.length === 1 ? accountMatches[0] : null,
    ambiguous: accountMatches.length > 1 || accountRegistrationIds.length > 1
  }
}

// Where the page shows each of the account's registrations, by registration id: the account's
// own panels name the position and time as the page does, including the renumbering around
// previews of the other machine.
export function queuePagePlacesOf(machines, locations, accountRegistrationIds) {
  const ids = new Set(accountRegistrationIds)
  const places = {}
  for (const location of locations) {
    const registrationId = location.registration.registrationId
    if (!registrationId || !ids.has(registrationId)) continue
    const playing = location.kind === 'PLAYING'
    places[registrationId] = {
      machineId: location.machine.id,
      playing,
      label: location.label,
      estimate: playing ? null : location.estimate ?? null,
      estimateUncertain: !playing && location.estimateUncertain === true,
      estimateUpper: playing ? null : location.estimateUpper ?? null,
      previewPosition: queuePairedPreviewPosition(machines, registrationId),
      fixedPartnerName: queueFixedPartnerName(locations, location.registration),
      checkInRestarted: hasRestartedOnlineCheckInWindow(location.registration)
    }
  }
  return places
}

// The name of the other registration of the fixed pair of [registration] (a registration of the
// public queue), or null.
export function queueFixedPartnerName(locations, registration) {
  if (!registration?.fixedPair || !registration.fixedPairId) return null
  const partner = locations.find((location) => (
    location.registration.fixedPairId === registration.fixedPairId &&
    location.registration.registrationId !== registration.registrationId
  ))
  return partner?.registration.displayId || null
}

// Where the other machine of a pair shows the preview of the registration with
// [registrationId], such as B1; null when no machine shows one.
export function queuePairedPreviewPosition(machines, registrationId) {
  if (!registrationId) return null
  for (const machine of machines) {
    const index = machine.waitingPositions.findIndex((position) => (
      (position.pairedPreviews || []).some((preview) => preview.registrationId === registrationId)
    ))
    if (index >= 0) return `${machine.id}${index + 1}`
  }
  return null
}

// The small line of a registration's tile.
export function queueRegistrationLabel(registration, machine, machines, namesById) {
  return (registration.onlineRegistrationPendingCheckIn ? '线上登记·待签到' : null) ||
    absenceLabel(registration, false) ||
    // The coming move stands in place of the play preference, and ahead of an earlier no-show.
    (registrationIsAnnounced(registration, machine)
      ? pairedQueueEntryNotice(
          queuePairedPreviewPosition(machines, registration.registrationId) ?? `机台 ${machine.pairedMachineId}`
        )
      : null) ||
    // Why the registration stands ahead of one that plays alone, in place of the preference.
    queueRegistrationPassingText(registration, machine, namesById) ||
    (registration.noShowCount > 0 ? `未到场 ${registration.noShowCount} 次` : null) ||
    (registration.fixedPair ? '固定组合' : null) ||
    (registration.preference === 'SOLO' ? '单人游玩' : '允许他人加入')
}

export function queuePlayingLabel(machine, terminalOnline, nowMillis) {
  const base = `游玩位置 ${machine.id}`
  if (!machine.playing.length) return base
  if (!terminalOnline) return `${base}·状态待更新`
  if (!machine.operational) return `${base}·已暂停`
  const startedAt = parseDate(machine.playingStartedAt)
  if (!startedAt) return base
  const minutes = Math.max(0, Math.floor((nowMillis - startedAt.getTime()) / 60000))
  return minutes === 0 ? `${base}·刚刚` : `${base}·已游玩 ${minutes} 分钟`
}

// The right side of the playing position's heading, as the terminal writes it (刚刚开始,
// 已游玩 N 分钟); the heading itself stays 游玩位置 A (1.2.0 redraw). Empty with nobody playing.
export function queuePlayingStatus(machine, terminalOnline, nowMillis) {
  if (!machine.playing.length) return ''
  if (!terminalOnline) return '状态待更新'
  if (!machine.operational) return '已暂停'
  const startedAt = parseDate(machine.playingStartedAt)
  if (!startedAt) return ''
  const minutes = Math.max(0, Math.floor((nowMillis - startedAt.getTime()) / 60000))
  return minutes === 0 ? '刚刚开始' : `已游玩 ${minutes} 分钟`
}

export function queuePlayingOvertime(machine, terminalOnline, nowMillis) {
  if (!terminalOnline) return false
  if (!machine.operational) return false
  const startedAt = parseDate(machine.playingStartedAt)
  return Boolean(startedAt && nowMillis - startedAt.getTime() > 20 * 60 * 1000)
}

// Why a waiting position shows no estimate at the moment, or null when it shows one. [state]
// holds snapshotStale and terminalOnline.
export function queuePositionEstimateUnavailableText(minutes, registrations, machine, state) {
  if (state.snapshotStale) return '数据已过期，暂时无法估算'
  if (!state.terminalOnline) return '终端恢复同步后重新估算'
  if (machine?.operational === false) return '机台恢复使用后重新估算'
  if (registrations.some((registration) => registration.temporarilyAway)) {
    return '暂时离开，无法估算'
  }
  if (minutes === null || minutes === undefined) return '暂时无法估算'
  return null
}

// [uncertain] is the terminal's mark that the estimate may be inaccurate; it then reads as the
// earliest time.
export function queuePositionEstimateText(minutes, registrations, machine, uncertain, state) {
  const unavailable = queuePositionEstimateUnavailableText(minutes, registrations, machine, state)
  if (unavailable) return unavailable
  if (uncertain) return pairedQueueUncertainEstimateText(minutes)
  if (minutes <= 0) return '预计很快可以游玩'
  return `${formatWaitAmount(minutes)}后游玩`
}

// Whether the estimate shown is one marked as possibly inaccurate.
export function queuePositionEstimateUncertain(minutes, registrations, machine, uncertain, state) {
  return uncertain === true &&
    queuePositionEstimateUnavailableText(minutes, registrations, machine, state) === null
}

// When a registration was created or last played, as the terminal's registration menu writes
// it: 刚刚, “5 分钟前” up to half an hour, then the clock time, with the date from a day on.
export function queueRegistrationTimeText(value, fallback, nowMillis) {
  const date = parseDate(value)
  if (!date) return fallback
  const difference = Math.max(0, nowMillis - date.getTime())
  if (difference < 60000) return '刚刚'
  if (difference <= 30 * 60000) return `${Math.floor(difference / 60000)} 分钟前`
  const clock = pairedQueueClockTime(date.getTime())
  return difference < 24 * 60 * 60000
    ? clock
    : `${date.getMonth() + 1} 月 ${date.getDate()} 日 ${clock}`
}

// With whom the registration at [location] plays or will play, for 我的排队.
export function queueSelfPartnerText(location) {
  if (!location) return null
  const partners = location.registrations.filter((registration) => (
    registration.registrationId !== location.registration.registrationId
  ))
  if (partners.length) {
    const action = location.kind === 'PLAYING' ? '正在与' : '将与'
    return `${action}${partners.map((partner) => `“${partner.displayId}”`).join('、')}共同游玩`
  }
  if (location.commonPlayPreview) {
    return `预计与“${location.commonPlayPreview.displayId}”共同游玩`
  }
  return '当前没有共同游玩的登记'
}

// The three texts of 我的排队. [state] holds: location (of queueRegistrationLocations, or null),
// identity and markedSelf (the browser's mark; null for an account), terminalOnline,
// snapshotStale, ambiguous, accountSessionActive, queueId, lastEvent and partnerText.
export function queueSelfStatusTitle(state) {
  const location = state.location
  const identity = state.identity
  if (!state.terminalOnline) return '队列状态等待更新'
  if (!location) {
    if (state.ambiguous) {
      return state.accountSessionActive ? '当前账户有多份登记' : '发现多份同名登记'
    }
    if (state.accountSessionActive) return '当前队列中没有本人的登记'
    if (identity?.queueId !== state.queueId) return '当前队列中还没有本人的登记'
    if (state.lastEvent) return eventOutcomeTitle(state.lastEvent)
    return '本人的登记当前不在队列中'
  }
  const registration = location.registration
  if (!location.machine.operational) return `${location.machine.name} 已停止使用`
  if (registration.onlineRegistrationPendingCheckIn) return '线上登记仍待现场签到'
  if (registration.temporarilyAway) return '当前处于暂时离开状态'
  if (registration.skipsOneTurn) return '将轮空一次'
  if (registration.deferredOnce) return '将暂缓一次'
  if (location.kind === 'PLAYING') return '现在轮到本人游玩'
  return queuePositionEstimateText(
    location.estimate,
    location.registrations,
    location.machine,
    location.estimateUncertain,
    state
  )
}

export function queueSelfStatusDetail(state) {
  const location = state.location
  if (!state.terminalOnline) {
    return location
      ? `最后一次同步时，本人的登记在${location.label}。终端恢复同步后，请再确认当前安排。`
      : `${state.snapshotStale ? '队列长时间没有更新' : '现场终端暂时离线'}，暂时无法确认本人的当前状态。${state.accountSessionActive ? '恢复同步后会重新显示本人的登记。' : '标记会继续保留。'}`
  }
  if (!location) {
    if (state.ambiguous) {
      return state.accountSessionActive
        ? '当前账户关联到多份登记，网页不会自动选择其中一份。请在现场终端处理。'
        : `当前有多份昵称为“${state.markedSelf?.displayId}”的登记。请打开属于本人的登记，并再次选择“标记为自己”。`
    }
    // The title says it already (当前队列中没有本人的登记).
    if (state.accountSessionActive) return ''
    if (state.markedSelf?.queueId !== state.queueId) {
      return '标记会继续保留；使用相同昵称加入当前队列后，位置和预计时间会自动恢复更新。'
    }
    const event = state.lastEvent
    if (event) {
      return `${event.detail} 标记会继续保留；使用相同昵称再次加入排队后，位置和预计时间会自动恢复更新。`
    }
    return '标记会继续保留；使用相同昵称再次加入排队后，位置和预计时间会自动恢复更新。'
  }
  const registration = location.registration
  if (!location.machine.operational) {
    const playingTimerNotice = location.machine.playing.length
      ? '本轮游玩计时会在恢复正常使用后从头开始。'
      : ''
    const checkInTimerNotice = registration.onlineRegistrationPendingCheckIn
      ? '机台停止使用期间，签到计时暂停；恢复正常使用后会从头开始。'
      : ''
    return `停止原因：${stopReasonLabel(
      location.machine.stopReason,
      location.machine.stopReasonDetail
    )}。登记顺序仍然保留。${playingTimerNotice}${checkInTimerNotice}`
  }
  if (registration.onlineRegistrationPendingCheckIn) {
    return onlineCheckInLimitText({
      restarted: hasRestartedOnlineCheckInWindow(registration),
      tellsHowToCheckIn: true,
      signedIn: state.accountSessionActive === true,
      rule: state.onlineCheckIn,
      skippedTurns: registration.temporaryAwaySkippedTurns
    })
  }
  if (registration.temporarilyAway) {
    const skipped = registration.temporaryAwaySkippedTurns
    return skipped > 0
      ? `这份登记每次轮到时都会移至队尾，当前已轮空 ${skipped} 次；第 4 次轮到时仍未取消暂时离开，登记会自动移除。`
      : '这份登记每次轮到时都会移至队尾；取消暂时离开后，才能再次进入游玩位置。'
  }
  if (registration.skipsOneTurn) {
    return [SKIP_ONE_TURN_EXPLANATION, skipOneTurnLimitNotice(registration.temporaryAwaySkippedTurns)]
      .filter(Boolean)
      .join('')
  }
  if (registration.deferredOnce) return '下一次轮到这份登记时不会进入游玩位置。这份登记保持当前顺序，并在跳过这次机会后自动解除暂缓。'
  if (location.kind === 'PLAYING') return state.partnerText
  return state.partnerText
}

// The part of queueSelfStatusDetail that is shown in bold: what happens at the turn of an online
// registration that has not checked in; empty where the detail does not say it.
export function queueSelfStatusHighlight(state) {
  const { location } = state
  if (
    !state.terminalOnline || !location || !location.machine.operational ||
    !location.registration.onlineRegistrationPendingCheckIn
  ) return ''
  return onlineCheckInTurnNotice(state.onlineCheckIn, location.registration.temporaryAwaySkippedTurns)
}

export function queueSelfTone(state) {
  const location = state.location
  if (!state.terminalOnline) return 'warning'
  if (!location) {
    if (state.ambiguous) return 'warning'
    return state.lastEvent?.type.startsWith('NO_SHOW') ||
      state.lastEvent?.type === 'TEMPORARY_AWAY_EXPIRED' ||
      state.lastEvent?.type === 'ONLINE_CHECK_IN_TIMED_OUT' ||
      state.lastEvent?.type === 'ONLINE_CHECK_IN_MISSED'
      ? 'danger'
      : 'muted'
  }
  if (location.registration.onlineRegistrationPendingCheckIn) return 'online'
  if (location.registration.noShowCount > 0) return 'danger'
  if (!location.machine.operational || location.registration.temporarilyAway ||
    location.registration.skipsOneTurn || location.registration.deferredOnce) return 'warning'
  return location.kind === 'PLAYING' ? 'playing' : 'normal'
}

export function queueLogMachineLabel(machines, event) {
  if (!event.machineId) return '系统'
  if (event.machineStableId) {
    const currentMachine = machines.find(
      (machine) => machine.stableId === event.machineStableId
    )
    if (currentMachine) return currentMachine.name
    if (event.machineName) return `${event.machineName}（已删除）`
    return '已删除的机台'
  }
  return machines.find((machine) => machine.id === event.machineId)?.name ||
    event.machineName ||
    `机台 ${event.machineId}`
}

export function stopReasonLabel(reason, detail = null) {
  const normalizedReason = String(reason || '').toUpperCase()
  const labels = {
    NOT_POWERED_ON: '机台未开机',
    NETWORK_DISCONNECTED: '机台断网',
    MAINTENANCE: '机台维护',
    OTHER: '其他原因'
  }
  const label = labels[normalizedReason] || '原因未记录'
  const normalizedDetail = String(detail || '').trim().slice(0, 40)
  // The reason written in, when there is one, rather than 其他原因 (terminal, 2026-11-28).
  return normalizedReason === 'OTHER' && normalizedDetail ? normalizedDetail : label
}

export function machineSummary(machine) {
  if (!machine.synced) return '尚未同步现场状态'
  // A position that holds only registrations of the other machine is a forecast, not a place
  // taken on this machine.
  const waitingPositionCount = machine.waitingPositions
    .filter((position) => position.registrations.length).length
  const queueSummary = `${waitingPositionCount} 个等待位置·${machine.registrationCount} 份登记`
  if (!machine.operational) return formatMiddleDots(`${queueSummary}·已停止使用`)
  return machine.registrationCount > 0 ? queueSummary : '当前空闲'
}

export function machineGameTypeLabel(configuration) {
  if (configuration.gameType === 'OTHER') return configuration.customGameType || '其他'
  return {
    MAIMAI_DX: '舞萌 DX',
    CHUNITHM: '中二节奏',
    ONGEKI: 'Ongeki',
    DANCE_CUBE: '舞立方',
    TAIKO_NO_TATSUJIN: '太鼓达人'
  }[configuration.gameType] || '舞萌 DX'
}

export function machineServerLabel(configuration) {
  if (configuration.server === 'HIDDEN') return null
  if (configuration.server === 'OTHER') return configuration.customServer || '其他'
  return {
    CHINA: '中国',
    INTERNATIONAL: '国际',
    JAPAN: '日本',
    DABING: '大饼',
    RINNET: 'RinNET'
  }[configuration.server] || null
}

export function machineRoundTimeLabel(configuration) {
  if (configuration.capacity === 1) {
    return `单人游玩 ${configuration.soloRoundMinutes} 分钟`
  }
  return `单人游玩 ${configuration.soloRoundMinutes} 分钟；共同游玩 ${configuration.sharedRoundMinutes} 分钟`
}

export function positionLabel(machine, position, index) {
  return `位置 ${machine.id}${index + 1}${position.fixedPair ? '·固定组合' : ''}`
}

// [includeSkippedTurns] adds the count of skipped turns, as the registration's detail does; the
// small line of a tile leaves it out, as on the terminal (registrationAbsenceStatusLabel).
export function absenceLabel(registration, includeSkippedTurns = true) {
  const skippedTurns = includeSkippedTurns && registration.temporaryAwaySkippedTurns > 0
    ? `·已轮空 ${registration.temporaryAwaySkippedTurns} 次`
    : ''
  if (registration.temporarilyAway) return `暂时离开${skippedTurns}`
  // A state set for the next turn reads with 将 until that turn has come.
  if (registration.skipsOneTurn) return `将轮空一次${skippedTurns}`
  if (registration.deferredOnce) return '将暂缓一次'
  return null
}

// For a registration that waits at [machine]: whether a preview at the other machine of the
// pair announces that it may be moved there.
// A preview whose count the terminal holds (a round has run over): announced, but without its
// earliest moment. Its grey entry says 暂停安排 (2026-11-28).
export function previewIsPaused(preview) {
  return preview?.pairedArrangementAnnounced === true &&
    !(typeof preview.pairedArrangementNotBefore === 'number' && Number.isFinite(preview.pairedArrangementNotBefore))
}

export function pairedPreviewTileState(preview) {
  return previewIsPaused(preview) ? PAIRED_QUEUE_PREVIEW_PAUSED_TILE_STATE : preferenceLabel(preview)
}

export function registrationIsAnnounced(registration, machine) {
  return Boolean(
    machine?.pairedMachineId &&
    registration?.pairedArrangementAnnounced &&
    registration.alsoQueuesAtPairedMachine &&
    !registration.skipsPairedMachineThisRound &&
    !registration.onlineRegistrationPendingCheckIn &&
    !absenceLabel(registration)
  )
}

export function registrationTone(registration) {
  if (registration.onlineRegistrationPendingCheckIn) return 'online'
  if (
    registration.temporarilyAway ||
    registration.skipsOneTurn ||
    registration.deferredOnce
  ) return 'absence'
  if (registration.noShowCount > 0) return 'warning'
  return 'normal'
}

// The wait shown for one registration: its own where the terminal sent one, otherwise that of
// its position. A position shows the earlier of its two registrations; where the earlier one may
// be arranged to the other machine of a pair, the other one does not play earlier for that, and
// the terminal sends its own wait (own_estimated_wait_minutes; review 2026-11-27). The account
// dialog keeps the same value (accountQueueEstimate).
export function registrationWaitEstimate(registration, positionMinutes, positionUncertain, positionUpper = null) {
  const ownMinutes = registration?.ownEstimatedWaitMinutes
  if (ownMinutes !== null && ownMinutes !== undefined) {
    return {
      minutes: ownMinutes,
      uncertain: registration.ownEstimatedWaitUncertain === true,
      upper: registration.ownEstimatedWaitUpperMinutes ?? null
    }
  }
  return {
    minutes: positionMinutes,
    uncertain: positionUncertain === true,
    upper: positionUncertain === true ? positionUpper ?? null : null
  }
}

// The line under an uncertain wait in a detail view: the wait if the system arranges nobody
// between the two machines with its condition where the terminal sent one, otherwise the general
// note (as on the terminal).
export function uncertainEstimateNote(subject, upper) {
  return noArrangementWaitNote(subject, upper) || PAIRED_QUEUE_UNCERTAIN_ESTIMATE_NOTE
}

export function registrationTypeLabel(registration) {
  return registration.registrationType === 'PLAYER_PROFILE' ? '玩家资料登记' : '临时登记'
}

export function preferenceLabel(registration) {
  if (registration.fixedPair) return '与朋友共同游玩'
  return registration.preference === 'SOLO' ? '单人游玩' : '允许他人加入'
}

// The pill of a registration's detail. A member of a fixed pair is labelled 固定组合, as its
// block on the terminal; the partner pill beside it names the friend, so 与朋友共同游玩 would say
// the same thing twice.
export function preferencePillLabel(registration) {
  return registration.fixedPair ? '固定组合' : preferenceLabel(registration)
}

export function registrationPartnerText(detail) {
  if (!detail || detail.kind !== 'registration') return null
  const partners = detail.locationRegistrations.filter((registration) => (
    registration.registrationId !== detail.registration.registrationId
  ))
  if (partners.length) {
    const names = partners.map((partner) => `“${partner.displayId}”`).join('、')
    // A fixed pair plays together by choice: the terminal writes 与“X”共同游玩 (G13).
    if (detail.registration.fixedPair) return `与${names}共同游玩`
    const action = detail.isPlaying ? '正在与' : '将与'
    return `${action}${names}共同游玩`
  }
  if (detail.commonPlayPreview) {
    return `预计与“${detail.commonPlayPreview.displayId}”共同游玩`
  }
  return null
}

export function noShowResultLabel(registration) {
  if (!registration.noShowCount) return null
  return registration.lastNoShowActionWasDefer
    ? `未到场 ${registration.noShowCount} 次，上次为暂缓一次`
    : `未到场 ${registration.noShowCount} 次，上次为移至队尾`
}

export function eventOutcomeTitle(event) {
  const labels = {
    NO_SHOW_DEFERRED: '已被标记为未到场，并已暂缓一次',
    NO_SHOW_MOVED_TO_TAIL: '已被标记为未到场，并已移至队尾',
    NO_SHOW_REMOVED: '已被标记为未到场，登记已被移除',
    TEMPORARY_AWAY_EXPIRED: '暂时离开期间第 4 次轮到，登记已自动移除',
    ONLINE_REGISTRATION_ADDED: '线上登记已经创建，请按时到现场签到',
    ONLINE_CHECK_IN_COMPLETED: '已完成现场签到',
    ONLINE_CHECK_IN_TIMED_OUT: '超过签到时限仍未签到，登记已自动移除',
    ONLINE_CHECK_IN_MISSED: '轮到进入游玩位置时未签到，登记已自动移除',
    REGISTRATION_REMOVED: '这份登记已不在队列中',
    REGISTRATION_CLOSED: '登记排队已经关闭',
    QUEUE_RESET: '现场已经开始新的队列'
  }
  return labels[event.type] || event.title
}

export function eventTypeLabel(type) {
  const labels = {
    REGISTRATION_ADDED: '创建登记',
    REGISTRATION_REMOVED: '移除登记',
    REGISTRATION_UPDATED: '登记变动',
    QUEUE_REORDERED: '顺序调整',
    PLAYING_CHANGED: '游玩位置',
     NO_SHOW_DEFERRED: '未到场·暂缓一次',
     NO_SHOW_MOVED_TO_TAIL: '未到场·移至队尾',
     NO_SHOW_REMOVED: '未到场·移除登记',
    TEMPORARY_AWAY_EXPIRED: '暂时离开·自动移除',
    ONLINE_REGISTRATION_ADDED: '线上登记',
    ONLINE_CHECK_IN_COMPLETED: '现场签到',
    ONLINE_CHECK_IN_TIMED_OUT: '签到超时',
    ONLINE_CHECK_IN_MISSED: '轮到时未签到',
    ABSENCE_CHANGED: '暂缓一次、轮空一次或暂时离开',
    MACHINE_STOPPED: '机台停止使用',
    MACHINE_RESTORED: '机台恢复使用',
    REGISTRATION_OPENED: '开放登记',
    REGISTRATION_CLOSED: '关闭登记',
    QUEUE_RESTORED: '恢复队列',
    QUEUE_RESET: '新队列',
    OTHER: '队列变动'
  }
  return labels[type] || '队列变动'
}

export function operationSourceLabel(source) {
  return {
    ON_SITE_TERMINAL: '现场终端',
    QQ_BOT: 'QQ Bot',
    SYSTEM_AUTOMATIC: '系统自动',
    // 移动端: the player app's operations, as terminals from 1.1.0 report them.
    MOBILE_APP: '移动端',
    WEBSITE_REMOTE: '网页端',
    MOBILE_DEVICE: '移动设备',
    MANAGEMENT_APP: '管理端'
  }[source] || '现场终端'
}

export function hasRestartedOnlineCheckInWindow(registration) {
  const createdAt = registration?.createdAt
  const startedAt = registration?.onlineCheckInStartedAt
  return typeof createdAt === 'number' && Number.isFinite(createdAt) &&
    typeof startedAt === 'number' && Number.isFinite(startedAt) &&
    startedAt !== createdAt
}
