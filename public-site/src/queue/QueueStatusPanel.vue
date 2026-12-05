<script setup>
import {
  ArrowLeft,
  ChevronRight,
  CircleCheck,
  EllipsisVertical,
  Info,
  MapPin,
  Pencil,
  Plus,
  RefreshCw,
  TriangleAlert,
  UserPlus,
  UserRound,
  UserRoundCheck,
  Users,
  WifiOff,
  X
} from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import MobileRegistrationFlow from './MobileRegistrationFlow.vue'
import MobileProfileCreationFlow from './MobileProfileCreationFlow.vue'
import PlayerAccountDialog from './PlayerAccountDialog.vue'
import FriendPairFlow from './FriendPairFlow.vue'
import OperationCircleButton from './OperationCircleButton.vue'
import OperationCircleRow from './OperationCircleRow.vue'
import OperationIcon from './OperationIcon.vue'
import OperationTitle from './OperationTitle.vue'
import PairedQueueTickBox from './PairedQueueTickBox.vue'
import PostponeChoiceCards from './PostponeChoiceCards.vue'
import PreferenceOptions from './PreferenceOptions.vue'
import RegistrationRenameForm from './RegistrationRenameForm.vue'
import SoloPassTickBox from './SoloPassTickBox.vue'
import QueueMachineCard from './QueueMachineCard.vue'
import QueueLogPage from './QueueLogPage.vue'
import QueueVenuePage from './QueueVenuePage.vue'
import QueueInstallPage from './QueueInstallPage.vue'
import QueueScanPage from './QueueScanPage.vue'
import { leavePage, openPage, pageRoute, replacePage, returnToHome } from './pageRoute.js'
import { applySiteUpdate, installOffered, isStandalone, siteUpdateWaiting } from './pwa.js'
import PushSwitch from './PushSwitch.vue'
import './ui.css'
import {
  PAIRED_QUEUE_LEAD_MINUTES,
  PAIRED_QUEUE_PILL,
  PAIRED_QUEUE_PREVIEW_DESTINATION_LABEL,
  PAIRED_QUEUE_PREVIEW_HOME_LABEL,
  PAIRED_QUEUE_PREVIEW_MOVE_SECTION,
  PAIRED_QUEUE_PREVIEW_OPEN_REGISTRATION,
  PAIRED_QUEUE_PREVIEW_PAUSED_TILE_STATE,
  PAIRED_QUEUE_UNCERTAIN_ESTIMATE_NOTE,
  pairedQueueClockTime,
  pairedQueuePreviewFootnote,
  pairedQueuePreviewIntro,
  pairedQueuePreviewMoveSentence,
  pairedQueuePreviewPartnerLine,
  pairedQueuePreviewProgress,
  pairedQueuePreviewStartLabel,
  pairedQueuePreviewWaits,
  pairedQueueUncertainEstimateText,
  pairedQueueAnnouncementSentence,
  pairedQueueEntryNotice,
  pairedQueueStatusParts,
  pairedQueueTransferNotice
} from './pairedQueueCopy.js'
import {
  CLOSING_WARNING_CONFIRM,
  CLOSING_WARNING_TITLE,
  NEW_REGISTRATION_WAIT_LABEL,
  NEW_REGISTRATION_WAIT_NOTE,
  closingWarningText,
  machineQueueSummary,
  newRegistrationWaitText,
  newRegistrationWaitTextWithPaired,
  formatWaitAmount,
  noArrangementWaitNote,
  onlineMissingWaitNote,
  waitExtendsPastClosing
} from './waitEstimateCopy.js'
import {
  soloPassStatesByRegistrationId,
  soloPassStatusParts,
  soloPassTileText,
  terminalSupportsFixedPairPassing,
  terminalSupportsQueueOperation
} from './soloPassCopy.js'
import { compactMiddleDots, formatMiddleDots, normalizeMachineConfiguration } from './machineConfiguration.js'
import {
  FRIEND_PAIR_SECTION_LABEL,
  ONLINE_REGISTRATION_CHECKED_IN_FACT,
  POSTPONEMENT_CANCEL_OPERATIONS,
  PREFERENCE_OPTIONS,
  PREFERENCE_RECOMMENDED_BADGE,
  QUEUE_ACTION_MODE_BY_OPERATION,
  REGISTRATION_RENAME_ENTRY_LABEL,
  SKIP_ONE_TURN_EXPLANATION,
  skipOneTurnLimitNotice,
  STOPPED_MACHINE_ACTION_NOTICE,
  TRANSFER_CHOOSER_TITLE,
  TRANSFER_FIXED_PAIR_NOTE,
  TRANSFER_WAIT_LABEL,
  fixedPairPassingChanged,
  friendPairCandidateRows,
  friendPairEntry,
  friendPairOffered,
  initialPassingChoices,
  initialPreferenceChoice,
  leaveConfirmation,
  onlineCheckInExistingText,
  onlineCheckInExpiryText,
  onlineCheckInLimitParts,
  onlineCheckInNoticeTitle,
  onlineCheckInStateText,
  onlineCheckInTurnNotice,
  ONLINE_CHECK_IN_BEFORE_1_1_0,
  onlineCheckInForOtherText,
  onlineCheckInHow,
  postponeChoiceCards,
  postponeChooserHeading,
  postponeConfirmation,
  preferenceChangeCommands,
  preferenceChangeReleasesFixedPair,
  preferenceChooserText,
  queueActionUnavailableReason,
  registrationRenameOffered,
  releaseFixedPairConfirmation,
  transferChooserRows,
  transferConfirmation,
  transferEntryLabel,
  transferEntryUnavailableReason,
  transferTargetUnavailableReason
} from './queueActionAvailability.js'
import {
  QUEUE_COMMAND_SUBMITTED_NOTICE,
  queueCommandOutcome,
  queueCommandRun,
  queueCommandRunNotice,
  runQueueCommands
} from './queueCommandChain.js'
import {
  CONFIRMING_REGISTRATION_DETAIL,
  CONFIRMING_RESULT_TITLE,
  fetchWithTimeout,
  isConnectionLost,
  retryDelay,
  retryWhileConnectionLost,
  waitForConnection
} from './commandDelivery.js'

import {
  DEFAULT_MACHINE_GROUP_ID,
  SUPPORTED_MACHINE_IDS,
  absenceLabel,
  createEmptyMachine,
  defaultMachineDefinitions,
  defaultMachineStableId,
  eventOutcomeTitle,
  eventTypeLabel,
  hasRestartedOnlineCheckInWindow,
  machineGameTypeLabel,
  machineRoundTimeLabel,
  machineServerLabel,
  machineSummary,
  noShowResultLabel,
  normalizeInternalId,
  normalizeLogEvent,
  normalizePairedMachineId,
  normalizeQqNumber,
  normalizeSnapshotFields,
  normalizeSnapshotMachines,
  operationSourceLabel,
  pairedPreviewTileState,
  parseDate,
  positionLabel,
  preferenceLabel,
  preferencePillLabel,
  queueAccountSelfResolution,
  queueAvailability,
  queueClosingGrace,
  queueClosingSoon,
  queueFixedPartnerName,
  queueLogMachineLabel,
  queueMachineCountSummary,
  queueMachineGroupName,
  queueOnlineRegistrationAvailable,
  queueOnlineRegistrationSummary,
  queueOutsideBusinessHours,
  queuePagePlacesOf,
  queuePageRegistrationsOf,
  queuePairedPreviewPosition,
  queuePlayingLabel,
  queuePlayingOvertime,
  queuePlayingStatus,
  queuePositionEstimateText,
  queuePositionEstimateUnavailableText,
  queuePositionEstimateUncertain,
  queueRegistrationLabel,
  queueRegistrationLocations,
  queueRegistrationNamesById,
  queueRegistrationPassingText,
  queueRegistrationTimeText,
  queueSelfPartnerText,
  queueSelfStatusDetail,
  queueSelfStatusHighlight,
  queueSelfStatusTitle,
  queueSelfTone,
  queueSnapshotAgeMillis,
  queueSnapshotStale,
  queueTerminalOnline,
  queueTerminalStatusLabel,
  queueTotalRegistrationCount,
  queueVenueHeading,
  queueWaitingPositionCounts,
  registrationIsAnnounced,
  registrationPartnerText,
  registrationTone,
  registrationTypeLabel,
  registrationWaitEstimate,
  stopReasonLabel,
  toNonNegativeInteger,
  uncertainEstimateNote
} from './queueSnapshot.js'
import {
  TEST_BEGUN_JOIN_TEXT,
  TEST_BEGUN_TITLE,
  TEST_ENDED_JOIN_TEXT,
  TEST_ENDED_TITLE,
  TEST_NOTICE_LINE,
  TEST_NOTICE_TEXT,
  TEST_NOTICE_TITLE
} from './testNotice.js'
// The confirmations reached from the cards under 延后游玩; their 返回 goes back to the cards.
const POSTPONE_CONFIRMATION_MODES = ['defer', 'skip_one_turn', 'temporary_leave']

// What each play preference means, in the words of 更改游玩偏好; the join step says the same.
const PREFERENCE_DESCRIPTIONS = Object.fromEntries(
  PREFERENCE_OPTIONS.map((option) => [option.value, option.description])
)

const QUEUE_API_URL = import.meta.env.VITE_QUEUE_STATUS_API_URL ||
  (typeof window !== 'undefined' ? `${window.location.origin}/api/queue-status` : '/api/queue-status')
const PLAYER_ACCOUNT_API_URL = import.meta.env.VITE_PLAYER_ACCOUNT_API_URL ||
  QUEUE_API_URL.replace(/queue-status\/?(?:\?.*)?$/, 'player-account')
const QUEUE_LOG_API_URL = import.meta.env.VITE_QUEUE_LOG_API_URL ||
  QUEUE_API_URL.replace(/queue-status\/?(?:\?.*)?$/, 'queue-logs')
const QUEUE_VERSIONS_API_URL = import.meta.env.VITE_QUEUE_VERSIONS_API_URL ||
  QUEUE_API_URL.replace(/queue-status\/?(?:\?.*)?$/, 'queue-versions')
// The version list every client reads (docs/plans/version-api-plan.md); the older address
// above is used only when a venue server does not have it yet.
const VERSIONS_API_URL = import.meta.env.VITE_VERSIONS_API_URL ||
  QUEUE_API_URL.replace(/queue-status\/?(?:\?.*)?$/, 'versions')
// The version of this page, set at build time (vite.config.js). A copy of these files built
// elsewhere may not set it; the page then does not compare itself.
// eslint-disable-next-line no-undef
const PAGE_VERSION = typeof __QUEUE_SITE_VERSION__ === 'string' ? __QUEUE_SITE_VERSION__ : null
const QUEUE_ONLINE_PROFILE_API_URL = import.meta.env.VITE_QUEUE_ONLINE_PROFILE_API_URL ||
  QUEUE_API_URL.replace(/queue-status\/?(?:\?.*)?$/, 'queue-online/profile')
const QUEUE_ONLINE_JOIN_API_URL = import.meta.env.VITE_QUEUE_ONLINE_JOIN_API_URL ||
  QUEUE_API_URL.replace(/queue-status\/?(?:\?.*)?$/, 'queue-online/join')
const QUEUE_ONLINE_COMMAND_API_BASE = import.meta.env.VITE_QUEUE_ONLINE_COMMAND_API_BASE ||
  QUEUE_API_URL.replace(/queue-status\/?(?:\?.*)?$/, 'queue-online/commands')
const OPERATION_FEEDBACK_TTL_MS = 10_000
const REFRESH_INTERVAL = 10000
const ONLINE_COMMAND_POLL_INTERVAL = 1500
const SELF_STORAGE_KEY = 'maimai-q:marked-registration:v1'
const MAX_SELF_REGISTRATION_HISTORY = 24
const logSourceDefinitions = [
  { value: 'ALL', label: '全部来源' },
  { value: 'ON_SITE_TERMINAL', label: '现场终端' },
  { value: 'QQ_BOT', label: 'QQ Bot' },
  { value: 'SYSTEM_AUTOMATIC', label: '系统自动' },
  { value: 'MOBILE_APP', label: '移动端' },
  { value: 'WEBSITE_REMOTE', label: '网页端' },
  { value: 'MOBILE_DEVICE', label: '移动设备' },
  { value: 'MANAGEMENT_APP', label: '管理端' }
]

const machines = ref(defaultMachineDefinitions.slice(0, 2).map(createEmptyMachine))
const machineGroups = ref([{ id: DEFAULT_MACHINE_GROUP_ID, name: '分组 1' }])
const defaultMachineGroupId = ref(DEFAULT_MACHINE_GROUP_ID)
const activeMachineGroupId = ref(DEFAULT_MACHINE_GROUP_ID)
const registrationOpen = ref(null)
const mobileDownloadUrl = ref(null)
const onlineCheckIn = ref(ONLINE_CHECK_IN_BEFORE_1_1_0)
const businessHours = ref({
  enabled: false,
  outside: false,
  closingSoon: false,
  closingGrace: false,
  closesAt: null,
  registrationClosesAt: null
})
const terminal = ref(null)
const venue = ref(null)
const capabilities = ref({})
const testData = ref(false)
// The queue of the test that is or was shown.
const testQueueId = ref(null)
const capturedAt = ref(null)
const queueId = ref(null)
const machineConfigurationRevision = ref(1)
const hasSnapshot = ref(false)
const loading = ref(true)
const refreshing = ref(false)
const loadError = ref(false)
const activeView = ref('queue')
const selectedDetail = ref(null)
const detailActionMode = ref(null)
const detailActionTargetMachineId = ref('')
const detailActionPreference = ref('SOLO')
// The tick box in the preference panel of the player's own registration.
const detailActionPairedQueue = ref(false)
// The tick box inside 单人游玩 in the same panel: whether registrations behind may pass over it.
const detailActionPassing = ref(false)
// The same choice of a fixed pair, shown with the pair's state: one choice for both
// registrations of the pair.
const detailActionPairPassing = ref(false)
// Commands run on the page (queueCommandChain.js): one goes on when the detail or the account
// dialog that started it is closed, and nothing else is sent until it ends.
const detailActionSubmitting = computed(() => queueCommandRun.value !== null)
const detailActionError = ref('')
const detailActionNotice = ref('')
const operationFeedback = ref([])
const versionDialogVisible = ref(false)
const clientVersions = ref(null)
const clientVersionsLoading = ref(false)
const clientVersionsError = ref(false)
const pendingSelfRegistration = ref(null)
const markedSelf = ref(null)
const playerAccount = ref(null)
const playerAccountQueueState = ref(null)
const accountSelfIdentity = ref(null)
const playerAccountSessionReady = ref(false)
const currentLogs = ref([])
const currentLogsQueueId = ref(null)
const currentLogsNextCursor = ref(null)
const logsLoading = ref(false)
const logsLoadingMore = ref(false)
const logsError = ref(false)
// 查看日志 in a registration's details: that registration's public log (2026-11-28, as the
// terminal's registration menu; registration-log-mockup.html).
const REGISTRATION_LOG_ACTION = '查看日志'
const REGISTRATION_LOG_INTRO = '这份登记从创建到现在的日志，最新的在前。仅显示与公开排队状态有关的变动。'
const registrationLogs = ref([])
const registrationLogsCursor = ref(null)
const registrationLogsLoading = ref(false)
const registrationLogsError = ref(false)
const logFilter = ref('ALL')
const logSourceFilter = ref('ALL')
const markedSelfLogs = ref([])
const selfStorageAvailable = ref(true)
const currentTime = ref(Date.now())
const onlineJoinVisible = ref(false)
const onlineJoinStep = ref('LOOKUP')
const onlineJoinAudience = ref('OTHER')
const onlineJoinQq = ref('')
const onlineJoinMachineId = ref('A')
const onlineJoinProfile = ref(null)
const onlineJoinMachines = ref([])
const onlineJoinGroups = ref([])
const onlineJoinExistingRegistration = ref(null)
const onlineJoinPreference = ref(null)
// The tick box of the registration being created, remembered with the machine and the
// profile it was ticked for: choosing another machine or profile leaves it unticked again, and
// every new join starts unticked (website review W6).
const onlineJoinPairedAnswer = ref(null)
// The tick box inside 单人游玩 of the registration being created, remembered in the same way.
// Unticked unless the player ticks it; choosing 允许他人加入 clears it.
const onlineJoinPassingAnswer = ref(null)
// 将本次选择保存为默认游玩偏好 of the registration being created, remembered in the same way; every
// new join starts unticked, as on the terminal.
// The warning that a new registration at a machine may not play before closing time, as on the
// terminal: { machineId, continuation }, where the continuation is choosing that machine or
// submitting the registration. A machine whose warning was answered with 仍然继续 does not
// warn again during this join.
const onlineJoinClosingWarning = ref(null)
const onlineJoinClosingAcknowledgedMachineIds = ref([])
const onlineJoinLoading = ref(false)
const onlineJoinError = ref('')
const onlineJoinCommandId = ref(null)
const onlineJoinQueueId = ref(null)
const onlineJoinMachineConfigurationRevision = ref(null)
const onlineJoinResultDetail = ref('')
const onlineJoinResultRegistrationId = ref(null)
const onlineJoinTerminalApplied = ref(false)
// While the online registration, or the reading of its result, gets no answer and is made again
// (website review W-L7).
const onlineJoinConfirming = ref(false)
const mobileRegistrationToken = ref('')
// The terminal's on-site code (S7, 1.1.0): ?on_site=<code>[&machine=<A>], opened by the scan page.
const onSiteCode = ref('')
const onSiteMachine = ref('')
const mobileProfileCreationToken = ref('')
const playerAccountBindingToken = ref('')
const playerAccountDialogVisible = ref(false)
const playerAccountFocusRegistrationId = ref('')
let refreshTimer
let clockTimer
let onlineCommandTimer
// The online registration last sent, { requestId, payload }, for 重新提交 when its result is
// unknown; kept in memory only.
let onlineJoinPendingRequest = null
// Readings of the online registration's result in a row that got no answer.
let onlineJoinPollFailures = 0
const operationFeedbackTimers = new Map()

function addOperationFeedback(kind, title, detail, retry = false) {
  const item = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
    kind,
    title,
    detail,
    retry
  }
  operationFeedback.value = [item, ...operationFeedback.value].slice(0, 3)
  const timer = window.setTimeout(() => {
    operationFeedbackTimers.delete(item.id)
    operationFeedback.value = operationFeedback.value.filter((entry) => entry.id !== item.id)
  }, OPERATION_FEEDBACK_TTL_MS)
  operationFeedbackTimers.set(item.id, timer)
  for (const [id, discardedTimer] of operationFeedbackTimers) {
    if (!operationFeedback.value.some((entry) => entry.id === id)) {
      window.clearTimeout(discardedTimer)
      operationFeedbackTimers.delete(id)
    }
  }
}

function dismissOperationFeedback(id) {
  const timer = operationFeedbackTimers.get(id)
  if (timer) window.clearTimeout(timer)
  operationFeedbackTimers.delete(id)
  operationFeedback.value = operationFeedback.value.filter((entry) => entry.id !== id)
}

function clearOperationFeedback() {
  for (const timer of operationFeedbackTimers.values()) window.clearTimeout(timer)
  operationFeedbackTimers.clear()
  operationFeedback.value = []
}

function retrySafeRefresh() {
  // A retry only reads authoritative state; it never repeats a queued command.
  loadQueue()
  if (playerAccount.value) refreshLoggedInPlayerQueue()
}

// Back in front: a phone pauses the timers of a page it puts away (the home-screen app above
// all), so the queue is read at once rather than up to 10 seconds later, the 10 seconds count
// from now, and the shown times move on. A page restored from the browser's back-forward cache
// (pageshow, persisted) counts as coming back too.
function refreshOnReturn(event) {
  if (event?.type === 'pageshow' && !event.persisted) return
  if (document.visibilityState !== 'visible') return
  currentTime.value = Date.now()
  loadQueue(true)
  if (refreshTimer) window.clearInterval(refreshTimer)
  refreshTimer = window.setInterval(() => loadQueue(true), REFRESH_INTERVAL)
}

// 刷新 in 更多, only when opened from the home screen: there the browser has no reload of its own.
// It reloads the whole site, as the browser's own reload does.
const openedFromHomeScreen = isStandalone()
function reloadSite() {
  moreMenuOpen.value = false
  window.location.reload()
}

const totalRegistrationCount = computed(() => queueTotalRegistrationCount(machines.value))

const machineCountSummary = computed(() => queueMachineCountSummary(machines.value))

const venueHeading = computed(() => queueVenueHeading(venue.value))

const configuredMachineGroups = computed(() => machineGroups.value.map((group) => ({
  ...group,
  machines: machines.value.filter((machine) => machine.groupId === group.id)
})).filter((group) => group.machines.length > 0))

const activeMachineGroup = computed(() => (
  configuredMachineGroups.value.find((group) => group.id === activeMachineGroupId.value) ||
  configuredMachineGroups.value[0] || null
))

const visibleMachines = computed(() => activeMachineGroup.value?.machines ?? machines.value)

// 机厅与系统 → 版本信息, as the approved mockup (versions-mockup.html, 2026-11-28) and the apps
// (VersionInfo.kt) show it: the same labels, lines and caption.
const VERSION_STATUS_LABELS = {
  LATEST: ['已是最新版本', 'latest'],
  UPDATE_AVAILABLE: ['有新版本', 'update-available'],
  PROJECT_UPDATE: ['项目已发布新版本', 'update-available'],
  AHEAD: ['高于公开版本', 'ahead'],
  UNAVAILABLE: ['暂时不可用', 'unknown'],
  UNKNOWN: ['暂时无法确认', 'unknown']
}

function versionText(source) {
  const version = normalizeClientVersion(source?.version)
  if (!version) return null
  return Number.isInteger(source.build) && source.build > 0 ? `${version}（构建 ${source.build}）` : version
}

function compareClientVersions(left, right) {
  const parts = (value) => normalizeClientVersion(value)?.split(/[-+]/)[0].split('.').map(Number)
  const a = parts(left)
  const b = parts(right)
  if (!a || !b) return null
  for (let index = 0; index < 3; index += 1) {
    if (a[index] !== b[index]) return a[index] < b[index] ? -1 : 1
  }
  return 0
}

const clientVersionCaption = computed(() => {
  if (clientVersions.value?.format !== 1) return null
  const published = clientVersions.value.published
  if (!published?.enabled) return '机厅未开启项目最新版本查询，以下只显示机厅当前的版本。'
  if (published.checked_at) return `项目最新版本查询于 ${fullTimeText(published.checked_at)}。`
  return '暂时无法查询项目最新版本，以下只显示机厅当前的版本。'
})

const clientVersionRows = computed(() => {
  const source = clientVersions.value
  if (source?.format === 1 && Array.isArray(source.components)) {
    return source.components.filter((component) => component && component.name).map((component) => {
      let [statusLabel, tone] = VERSION_STATUS_LABELS[component.status] || VERSION_STATUS_LABELS.UNKNOWN
      const lines = []
      let notice = typeof component.notice === 'string' && component.notice ? component.notice : null
      let refresh = false
      if (component.available !== false) {
        const current = versionText(component.current)
        lines.push(['当前版本', current || (component.key === 'terminal' ? '尚未上报' : '未知')])
        const offered = component.key === 'terminal' ? versionText(component.offered) : null
        if (offered && offered !== current) lines.push(['可安装版本', offered])
        const published = versionText(component.published)
        if (published) lines.push(['项目最新版本', published])
        if (component.key === 'terminal' && component.current?.reported_at) {
          lines.push(['最后上报', fullTimeText(component.current.reported_at)])
        }
        // The open page is older than the one deployed here: refreshing brings the new one.
        if (component.key === 'website' && PAGE_VERSION &&
          compareClientVersions(PAGE_VERSION, component.current?.version) === -1) {
          ;[statusLabel, tone] = VERSION_STATUS_LABELS.UPDATE_AVAILABLE
          lines.push(['当前页面', normalizeClientVersion(PAGE_VERSION)])
          notice = '当前打开的页面版本较旧，刷新后即可使用新版本。'
          refresh = true
        }
      }
      return { key: component.key, name: component.name, statusLabel, tone, lines, notice, refresh }
    })
  }
  return legacyClientVersionRows.value
})

// For a venue server without /api/versions (1.0.1 and earlier).
const legacyClientVersionRows = computed(() => {
  const definitions = [
    { key: 'terminal', name: '现场终端' },
    { key: 'website', name: '网页端' },
    { key: 'bot', name: 'QQ Bot' }
  ]
  return definitions.map((definition) => {
    const source = clientVersions.value?.components?.[definition.key]
    const status = ['LATEST', 'UPDATE_AVAILABLE', 'AHEAD'].includes(source?.status)
      ? source.status
      : 'UNKNOWN'
    return {
      key: definition.key,
      name: typeof source?.name === 'string' && source.name.trim()
        ? source.name.trim()
        : definition.name,
      statusLabel: VERSION_STATUS_LABELS[status][0],
      tone: VERSION_STATUS_LABELS[status][1],
      lines: [
        ['当前版本', normalizeClientVersion(source?.current_version) || '未知'],
        ['最新版本', normalizeClientVersion(source?.latest_version) || '未知'],
        ['最后上报', fullTimeText(source?.updated_at ?? null, '尚未上报')]
      ],
      notice: null,
      refresh: false
    }
  })
})

const snapshotAgeMillis = computed(() => queueSnapshotAgeMillis(capturedAt.value, currentTime.value))

const snapshotStale = computed(() => queueSnapshotStale(hasSnapshot.value, snapshotAgeMillis.value))

const terminalOnline = computed(() => (
  queueTerminalOnline(hasSnapshot.value, snapshotStale.value, terminal.value)
))

const terminalStatusLabel = computed(() => (
  queueTerminalStatusLabel(hasSnapshot.value, snapshotStale.value, terminal.value)
))

const onlineRegistrationAvailable = computed(() => queueOnlineRegistrationAvailable(queuePageState()))

const onlineRegistrationSummary = computed(() => queueOnlineRegistrationSummary(queuePageState()))

const onlineJoinMachineOptions = computed(() => {
  const remote = onlineJoinMachines.value
  if (remote.length) return remote
  return machines.value.map((machine) => ({
    id: machine.id,
    stableId: machine.stableId,
    groupId: machine.groupId,
    name: machine.name,
    configuration: machine.configuration,
    capacity: machine.capacity,
    operational: machine.operational,
    registrationCount: machine.registrationCount,
    // The public queue carries no wait of a new registration; the rows leave it out until the
    // profile has been looked up, which returns the machines with it.
    estimatedWaitMinutes: null,
    estimatedWaitKnown: false,
    available: !businessHoursClosingGrace.value && machine.synced &&
      machine.operational && machine.registrationCount < 20,
    unavailableReason: !machine.operational
      ? '机台已停止使用'
      : machine.registrationCount >= 20 ? '登记已满' : null
  }))
})

const selectedOnlineJoinMachine = computed(() => (
  onlineJoinMachineOptions.value.find((machine) => machine.id === onlineJoinMachineId.value) || null
))

const onlineJoinSinglePlayerMachine = computed(() => (
  selectedOnlineJoinMachine.value?.capacity === 1
))

const onlineJoinNeedsPreference = computed(() => (
  !onlineJoinSinglePlayerMachine.value &&
  onlineJoinProfile.value?.defaultPreference === 'ASK_EVERY_TIME'
))

// The machine that forms a pair with the chosen one, if the venue has set one up.
const onlineJoinPairedMachine = computed(() => {
  const pairedMachineId = selectedOnlineJoinMachine.value?.pairedMachineId
  if (!pairedMachineId) return null
  return onlineJoinMachineOptions.value.find((machine) => machine.id === pairedMachineId) || null
})

// Whether the system may arrange the registration being created between the chosen machine
// and the machine paired with it. Unticked unless the player ticks it; no profile stores it.
const onlineJoinPairedTick = computed({
  get() {
    const answer = onlineJoinPairedAnswer.value
    return Boolean(
      answer &&
      answer.machineId === onlineJoinMachineId.value &&
      answer.profileId === (onlineJoinProfile.value?.profileId ?? null) &&
      answer.queuesAtBoth
    )
  },
  set(queuesAtBoth) {
    if (!onlineJoinPairedMachine.value || onlineJoinLoading.value) return
    onlineJoinPairedAnswer.value = {
      machineId: onlineJoinMachineId.value,
      profileId: onlineJoinProfile.value?.profileId ?? null,
      queuesAtBoth: queuesAtBoth === true
    }
    // Another answer is another request for the server.
    onlineJoinCommandId.value = null
    onlineJoinError.value = ''
  }
})

// The tick box that lets others pass sits inside 单人游玩 of the preference step, where the
// terminal knows the choice.
const onlineJoinPassingAvailable = computed(() => (
  (onlineJoinNeedsPreference.value || onlineJoinSoloByDefault.value) &&
  terminalSupportsQueueOperation(capabilities.value, 'SET_ALLOWS_PASSING')
))

// A profile that always plays alone gets the same tick box, on its own, as on the terminal.
const onlineJoinSoloByDefault = computed(() => (
  !onlineJoinSinglePlayerMachine.value &&
  onlineJoinProfile.value?.defaultPreference === 'SOLO'
))

const onlineJoinPassing = computed({
  get() {
    const answer = onlineJoinPassingAnswer.value
    if (!onlineJoinPassingAvailable.value) return false
    if (!onlineJoinSoloByDefault.value && onlineJoinPreference.value !== 'SOLO') return false
    const answered = answer &&
      answer.machineId === onlineJoinMachineId.value &&
      answer.profileId === (onlineJoinProfile.value?.profileId ?? null)
    // Until the player answers here, the box shows the profile's last answer (maintainer,
    // 2026-11-26: "如果是玩家资料的话，这个勾选框记忆上次状态").
    return answered ? answer.allowsPassing === true : onlineJoinProfile.value?.lastAllowsPassing === true
  },
  set(allowsPassing) {
    if (!onlineJoinPassingAvailable.value || onlineJoinLoading.value) return
    onlineJoinPassingAnswer.value = {
      machineId: onlineJoinMachineId.value,
      profileId: onlineJoinProfile.value?.profileId ?? null,
      allowsPassing: allowsPassing === true
    }
    // Another answer is another request for the server.
    onlineJoinCommandId.value = null
    onlineJoinError.value = ''
  }
})

// The online join has no 将本次选择保存为默认游玩偏好 row: anyone may type a QQ number here, and
// a profile's default preference is not theirs to change. A signed-in player changes it under
// 资料设置 (maintainer, 2026-11-28: “干脆把这一行去掉都没事”). The phone page, used on site,
// keeps the row as the terminal does.

const onlineJoinCanSubmit = computed(() => (
  selectedOnlineJoinMachine.value?.available === true &&
  (!onlineJoinNeedsPreference.value || ['SOLO', 'OPEN_TO_JOIN'].includes(onlineJoinPreference.value))
))

// What the functions of queueSnapshot.js read of the page: the snapshot as the page holds it,
// and how fresh it is.
function queuePageState() {
  return {
    hasSnapshot: hasSnapshot.value,
    loading: loading.value,
    loadError: loadError.value,
    snapshotStale: snapshotStale.value,
    terminalOnline: terminalOnline.value,
    capabilities: capabilities.value,
    businessHours: businessHours.value,
    closingGrace: businessHoursClosingGrace.value,
    outsideBusinessHours: outsideBusinessHours.value,
    registrationOpen: registrationOpen.value,
    onlineCheckIn: onlineCheckIn.value,
    machines: machines.value
  }
}

const availability = computed(() => queueAvailability(queuePageState()))

const outsideBusinessHours = computed(() => queueOutsideBusinessHours(businessHours.value))

const businessHoursClosingGrace = computed(() => (
  queueClosingGrace(businessHours.value, terminalOnline.value)
))

const businessHoursClosingSoon = computed(() => (
  queueClosingSoon(businessHours.value, terminalOnline.value)
))

// The day of the last update when the data is stale, as people say it (maintainer, 2026-11-29):
// 今天、昨天、前天, then the date; the year only when it is not this year.
function staleDayText(date, now) {
  const startOfDay = (value) => new Date(value.getFullYear(), value.getMonth(), value.getDate()).getTime()
  const days = Math.round((startOfDay(new Date(now)) - startOfDay(date)) / 86400000)
  if (days === 0) return '今天'
  if (days === 1) return '昨天'
  if (days === 2) return '前天'
  const monthDay = `${date.getMonth() + 1} 月 ${date.getDate()} 日`
  return date.getFullYear() === new Date(now).getFullYear() ? monthDay : `${date.getFullYear()} 年 ${monthDay}`
}

const capturedTimeText = computed(() => {
  const date = parseDate(capturedAt.value)
  if (!date) return '--:--'
  if (snapshotStale.value) {
    const clock = date.toLocaleTimeString('zh-CN', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false
    })
    return `更新于 ${staleDayText(date, currentTime.value)} ${clock}`
  }
  return date.toLocaleTimeString('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  })
})

const registrationLocations = computed(() => queueRegistrationLocations(machines.value))

const markedSelfResolution = computed(() => {
  // Logged-in accounts are resolved only by server-issued registration IDs.
  // QQ/nickname matching remains available only for the legacy local marker.
  if (playerAccount.value) {
    return queueAccountSelfResolution(registrationLocations.value, accountRegistrationIds())
  }
  const identity = markedSelf.value
  if (!identity) return { location: null, ambiguous: false }

  const exactLocation = registrationLocations.value.find((location) => (
    location.registration.registrationId === identity.registrationId
  ))
  if (exactLocation) return { location: exactLocation, ambiguous: false }

  const qqNumber = normalizeQqNumber(identity.qqNumber)
  if (qqNumber) {
    const qqMatches = registrationLocations.value.filter((location) => (
      location.registration.qqNumber === qqNumber
    ))
    if (qqMatches.length === 1) return { location: qqMatches[0], ambiguous: false }
    if (qqMatches.length > 1) return { location: null, ambiguous: true }
  }

  const nickname = normalizePlayerNickname(identity.displayId)
  if (!nickname) return { location: null, ambiguous: false }
  const nicknameMatches = registrationLocations.value.filter((location) => (
    normalizePlayerNickname(location.registration.displayId) === nickname
  ))
  if (nicknameMatches.length === 1) {
    return { location: nicknameMatches[0], ambiguous: false }
  }
  return { location: null, ambiguous: nicknameMatches.length > 1 }
})

const markedSelfLocation = computed(() => markedSelfResolution.value.location)
const markedSelfAmbiguous = computed(() => markedSelfResolution.value.ambiguous)
const activeSelfIdentity = computed(() => playerAccount.value ? accountSelfIdentity.value : markedSelf.value)
const accountSessionActive = computed(() => Boolean(playerAccount.value))

const markedSelfLastEvent = computed(() => {
  const registrationIds = knownSelfRegistrationIds()
  if (!registrationIds.length) return null
  return markedSelfLogs.value.find((event) => (
    event.registrationIds.some((registrationId) => registrationIds.includes(registrationId))
  )) || null
})

const markedSelfPartnerText = computed(() => queueSelfPartnerText(markedSelfLocation.value))

const onlineJoinPostApplyEvent = computed(() => {
  const registrationId = onlineJoinResultRegistrationId.value
  if (!registrationId) return null
  if (
    onlineJoinQueueId.value && queueId.value &&
    onlineJoinQueueId.value !== queueId.value
  ) {
    // Made in a test that is over, or hidden by one that began.
    const joinedInTest = onlineJoinQueueId.value === testQueueId.value
    return {
      type: 'QUEUE_RESET',
      title: joinedInTest ? TEST_ENDED_TITLE : testData.value ? TEST_BEGUN_TITLE : '现场已经开始新的队列',
      detail: joinedInTest
        ? TEST_ENDED_JOIN_TEXT
        : testData.value ? TEST_BEGUN_JOIN_TEXT : '现场已经开始新的队列，这份线上登记不再有效。',
      registrationIds: [registrationId]
    }
  }
  if (registrationLocations.value.some(({ registration }) => (
    registration.registrationId === registrationId
  ))) return null
  const terminalExitTypes = new Set([
    'ONLINE_CHECK_IN_TIMED_OUT',
    'ONLINE_CHECK_IN_MISSED',
    'REGISTRATION_REMOVED',
    'REGISTRATION_CLOSED',
    'QUEUE_RESET'
  ])
  return [...markedSelfLogs.value, ...currentLogs.value]
    .filter((event, index, events) => (
      events.findIndex((candidate) => candidate.eventId === event.eventId) === index
    ))
    .sort((first, second) => (second.cursor || 0) - (first.cursor || 0))
    .find((event) => (
      terminalExitTypes.has(event.type) && event.registrationIds.includes(registrationId)
    )) || null
})

const filteredLogs = computed(() => {
  const machineFiltered = logFilter.value === 'ALL'
    ? currentLogs.value
    : logFilter.value === 'SYSTEM'
      ? currentLogs.value.filter((event) => !event.machineId)
      : currentLogs.value.filter((event) => {
          if (event.machineStableId) return event.machineStableId === logFilter.value
          const selectedMachine = machines.value.find(
            (machine) => machine.stableId === logFilter.value
          )
          return event.machineId === selectedMachine?.id
        })
  return logSourceFilter.value === 'ALL'
    ? machineFiltered
    : machineFiltered.filter((event) => event.operationSource === logSourceFilter.value)
})

const logMachineFilters = computed(() => [
  { value: 'ALL', label: '全部' },
  ...machines.value.map((machine) => ({
    value: machine.stableId,
    label: `机台 ${machine.id}`
  })),
  { value: 'SYSTEM', label: '机厅' }
])

const onlineJoinMachineGroups = computed(() => {
  const groups = onlineJoinGroups.value.length
    ? onlineJoinGroups.value
    : configuredMachineGroups.value.map(({ id, name }) => ({ id, name }))
  const fallbackGroup = groups[0] || { id: DEFAULT_MACHINE_GROUP_ID, name: '分组 1' }
  const validGroupIds = new Set(groups.map((group) => group.id))
  return groups.map((group) => ({
    ...group,
    machines: onlineJoinMachineOptions.value.filter((machine) => (
      (validGroupIds.has(machine.groupId) ? machine.groupId : fallbackGroup.id) === group.id
    )).map((machine) => ({ ...machine, row: onlineJoinMachineRow(machine) }))
  })).filter((group) => group.machines.length > 0)
})

// The number of waiting positions of each machine by machine id: the machine's own positions,
// without previews of the other machine of a pair, as the terminal counts them in its machine
// lists. The account dialog takes them from here.
const waitingPositionCounts = computed(() => queueWaitingPositionCounts(machines.value))

// One row of the machine list while joining, as the terminal's 选择机台: what waits at the
// machine and the wait of a new registration, or the reason and a grey badge for a machine that
// is stopped or full.
function onlineJoinMachineRow(machine) {
  if (snapshotStale.value) return { description: '队列数据已过期', badge: '', wait: '' }
  if (!terminalOnline.value) return { description: '现场终端离线', badge: '', wait: '' }
  if (!machine.operational) {
    const pageMachine = machines.value.find((candidate) => candidate.id === machine.id)
    return {
      description: `机台已停止使用：${stopReasonLabel(pageMachine?.stopReason, pageMachine?.stopReasonDetail)}。`,
      badge: '已停止使用',
      wait: ''
    }
  }
  if (machine.registrationCount >= 20) {
    return { description: '机台已有 20 份登记，暂不能创建新的登记。', badge: '登记已满', wait: '' }
  }
  if (!machine.available) {
    return { description: machine.unavailableReason || '当前不可加入', badge: '', wait: '' }
  }
  return {
    description: machineQueueSummary({
      registrationCount: machine.registrationCount,
      waitingPositionCount: waitingPositionCounts.value[machine.id],
      emptyText: '当前没有登记，可以直接开始。'
    }),
    badge: '',
    wait: machine.estimatedWaitKnown === false ? '' : newRegistrationWaitText(machine.estimatedWaitMinutes)
  }
}

// 新登记预计等待 of the chosen machine, as the terminal shows it while joining. With the tick box
// for the two machines on, the registration may play at the other machine first: that machine's
// wait is shown when it is the earlier one, as the earliest.
const onlineJoinWaitSummary = computed(() => {
  const machine = selectedOnlineJoinMachine.value
  if (!machine?.available) return null
  const pairedMachine = onlineJoinPairedTick.value ? onlineJoinPairedMachine.value : null
  return newRegistrationWaitTextWithPaired(
    machine.estimatedWaitMinutes,
    pairedMachine?.available ? pairedMachine.estimatedWaitMinutes : null
  )
})

// Under the title 确认加入排队, in the terminal's two sentences.
const onlineJoinConfirmSubtitle = computed(() => {
  const machineName = selectedOnlineJoinMachine.value?.name
  if (!machineName) return ''
  return onlineJoinSinglePlayerMachine.value
    ? `请确认玩家资料。完成后会以单人游玩加入 ${machineName}。`
    : `请确认玩家资料和本次游玩偏好。完成后会加入 ${machineName}。`
})

// Whether a new registration at [machine] is likely to be reached only after closing time, by
// the terminal's rule (estimatedWaitExtendsPastClosing): its wait, counted from now, ends later
// than the closing time of the business hours in force.
function onlineJoinLikelyAfterClosing(machine) {
  const closesAt = parseDate(businessHours.value.closesAt)
  return waitExtendsPastClosing(machine?.estimatedWaitMinutes, closesAt ? closesAt.getTime() : null)
}

function onlineJoinNeedsClosingWarning(machine) {
  return Boolean(machine) &&
    !onlineJoinClosingAcknowledgedMachineIds.value.includes(machine.id) &&
    onlineJoinLikelyAfterClosing(machine)
}

// The sentence of the warning, as the terminal's JoinClosingWarningDialog writes it for one
// machine. Other machines are offered only where a new registration is not late there as well.
const onlineJoinClosingWarningText = computed(() => {
  const machine = onlineJoinMachineOptions.value.find((candidate) => (
    candidate.id === onlineJoinClosingWarning.value?.machineId
  ))
  if (!machine) return ''
  const closesAt = parseDate(businessHours.value.closesAt)
  return closingWarningText({
    machineName: machine.name,
    minutes: machine.estimatedWaitMinutes,
    closingTime: closesAt ? pairedQueueClockTime(closesAt.getTime()) : null,
    alternativeMachineNames: onlineJoinMachineOptions.value
      .filter((candidate) => (
        candidate.available && candidate.id !== machine.id && !onlineJoinLikelyAfterClosing(candidate)
      ))
      .map((candidate) => candidate.name)
  })
})

function applyServerData(data) {
  const sources = data?.machines
  if (!sources || typeof sources !== 'object') throw new Error('Invalid queue snapshot')

  const previousQueueId = queueId.value
  const fields = normalizeSnapshotFields(data)
  const nextQueueId = fields.queueId
  const nextMachineConfigurationRevision = fields.machineConfigurationRevision
  if (previousQueueId && nextQueueId && previousQueueId !== nextQueueId) {
    selectedDetail.value = null
    currentLogs.value = []
    currentLogsQueueId.value = null
    currentLogsNextCursor.value = null
  }
  const { layout, machines: normalizedMachines } = normalizeSnapshotMachines(data)
  if (
    ['CONFIRM', 'EXISTING'].includes(onlineJoinStep.value) &&
    (
      (onlineJoinQueueId.value && nextQueueId !== onlineJoinQueueId.value) ||
      (
        onlineJoinMachineConfigurationRevision.value &&
        nextMachineConfigurationRevision !== onlineJoinMachineConfigurationRevision.value
      )
    )
  ) {
    invalidateOnlineJoinConfirmation('现场队列或机台配置已更新，请重新查询玩家资料后再提交。')
  }
  machines.value = normalizedMachines
  machineConfigurationRevision.value = nextMachineConfigurationRevision
  machineGroups.value = layout.groups
  defaultMachineGroupId.value = layout.defaultGroupId
  const availableGroupIds = new Set(layout.groups.map((group) => group.id))
  if (!hasSnapshot.value || !availableGroupIds.has(activeMachineGroupId.value)) {
    activeMachineGroupId.value = layout.defaultGroupId
  }
  const machineIds = new Set(normalizedMachines.map((machine) => machine.id))
  const machineStableIds = new Set(normalizedMachines.map((machine) => machine.stableId))
  if (!['ALL', 'SYSTEM'].includes(logFilter.value) && !machineStableIds.has(logFilter.value)) {
    logFilter.value = 'ALL'
  }
  if (!machineIds.has(onlineJoinMachineId.value)) {
    onlineJoinMachineId.value = normalizedMachines.find((machine) => (
      machine.synced && machine.operational && machine.registrationCount < 20
    ))?.id || normalizedMachines[0].id
  }
  registrationOpen.value = fields.registrationOpen
  onlineCheckIn.value = fields.onlineCheckIn
  businessHours.value = fields.businessHours
  terminal.value = fields.terminal
  venue.value = fields.venue
  capabilities.value = fields.capabilities
  const testEnded = testData.value && !fields.testData
  testData.value = fields.testData
  if (fields.testData) testQueueId.value = nextQueueId
  queueId.value = nextQueueId
  if (testEnded) {
    // Back to the mark of before the test.
    markedSelf.value = null
    markedSelfLogs.value = []
    pendingSelfRegistration.value = null
    restoreMarkedSelf()
  }
  capturedAt.value = fields.capturedAt
  hasSnapshot.value = true
  loadError.value = false
  reconcileSelectedDetail()
  reconcileMarkedSelfIdentity()
}

async function loadQueue(silent = false) {
  if (refreshing.value) return
  refreshing.value = true
  if (!silent && !hasSnapshot.value) loading.value = true
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), 5000)

  try {
    const response = await fetch(QUEUE_API_URL, {
      cache: 'no-store',
      headers: { Accept: 'application/json' },
      signal: controller.signal
    })
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    applyServerData(await response.json())
    if (playerAccount.value) await refreshLoggedInPlayerQueue()
    await refreshMarkedSelfLogs()
    if (pageRoute.name === 'log') await loadCurrentLogs(true)
  } catch {
    loadError.value = true
  } finally {
    window.clearTimeout(timeout)
    loading.value = false
    refreshing.value = false
  }
}

function normalizeClientVersion(value) {
  if (typeof value !== 'string') return null
  const trimmed = value.trim()
  if (
    trimmed.length > 32 ||
    !/^v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$/.test(trimmed)
  ) return null
  return trimmed.startsWith('v') ? trimmed.slice(1) : trimmed
}

async function loadClientVersions() {
  if (clientVersionsLoading.value) return
  clientVersionsLoading.value = true
  clientVersionsError.value = false
  const controller = new AbortController()
  // The venue server may ask GitHub for the project's latest release first (up to 5 seconds).
  const timeout = window.setTimeout(() => controller.abort(), 9000)
  try {
    const request = (url) => fetch(url, {
      cache: 'no-store',
      headers: { Accept: 'application/json' },
      signal: controller.signal
    })
    let response = await request(VERSIONS_API_URL)
    if (response.status === 404) response = await request(QUEUE_VERSIONS_API_URL)
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    const data = await response.json()
    if (!data?.components || typeof data.components !== 'object') {
      throw new Error('Invalid version response')
    }
    clientVersions.value = data
  } catch {
    clientVersionsError.value = true
  } finally {
    window.clearTimeout(timeout)
    clientVersionsLoading.value = false
  }
}

function reloadPage() {
  window.location.reload()
}

// The player app's package this venue offers, from the manifest the app itself checks for updates
// (mobile-updates/mobile-update.json beside the site); null where the venue offers none.
async function loadMobileDownload() {
  try {
    const response = await fetch('/mobile-updates/mobile-update.json', { cache: 'no-store' })
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    const { tag, asset } = await response.json()
    mobileDownloadUrl.value = /^[A-Za-z0-9_-][A-Za-z0-9._-]*$/.test(tag) &&
      /^[A-Za-z0-9_-][A-Za-z0-9._-]*\.apk$/.test(asset)
      ? `/mobile-updates/${tag}/${asset}`
      : null
  } catch {
    mobileDownloadUrl.value = null
  }
}

function openVersionDialog() {
  versionDialogVisible.value = true
  loadClientVersions()
  loadMobileDownload()
}

function closeVersionDialog() {
  versionDialogVisible.value = false
}

function syncAccountSelfIdentity() {
  const account = playerAccount.value
  const state = playerAccountQueueState.value
  if (!account || !state) {
    accountSelfIdentity.value = null
    return
  }
  const registrations = Array.isArray(state.registrations) ? state.registrations : []
  const profile = account.profile || {}
  const registrationIds = registrations
    .map((registration) => registration?.registration_id)
    .filter((registrationId) => typeof registrationId === 'string' && registrationId)
  const onlyRegistration = registrations.length === 1 ? registrations[0] : null
  accountSelfIdentity.value = {
    isAccount: true,
    queueId: state.queue?.queue_id || queueId.value,
    registrationId: onlyRegistration?.registration_id || null,
    registrationIds,
    displayId: onlyRegistration?.display_id || profile.nickname || '已登录玩家',
    qqNumber: normalizeQqNumber(profile.qq_number),
    machineId: onlyRegistration?.machine_id || null
  }
}

function handlePlayerAccountSession(account) {
  const currentProfile = playerAccount.value?.profile || null
  const nextProfile = account?.profile || null
  const profileKey = (profile) => profile?.public_player_id || profile?.qq_number || ''
  const accountChanged = profileKey(currentProfile) !== profileKey(nextProfile)
  playerAccount.value = account || null
  if (!account) {
    playerAccountQueueState.value = null
    accountSelfIdentity.value = null
    markedSelfLogs.value = []
    return
  }
  if (accountChanged) {
    playerAccountQueueState.value = null
    accountSelfIdentity.value = null
  }
  syncAccountSelfIdentity()
}

function handlePlayerAccountQueueState(state) {
  playerAccountQueueState.value = state || null
  syncAccountSelfIdentity()
  // The dialog reads its queue again after every command; the public queue follows, so that
  // what the dialog learns from it (whether its registration is being passed over) is as new.
  if (state && playerAccountDialogVisible.value) loadQueue(true)
}

async function refreshLoggedInPlayerQueue() {
  if (!playerAccount.value) return
  try {
    const response = await fetch(`${PLAYER_ACCOUNT_API_URL}/queue`, {
      credentials: 'include',
      cache: 'no-store',
      headers: { Accept: 'application/json' }
    })
    if (response.status === 401) {
      handlePlayerAccountSession(null)
      return
    }
    if (!response.ok) return
    handlePlayerAccountQueueState(await response.json())
  } catch {
    // The public queue remains usable if the optional account refresh fails.
  }
}

async function refreshLoggedInPlayerSession() {
  if (playerAccountBindingToken.value) return
  try {
    const response = await fetch(PLAYER_ACCOUNT_API_URL, {
      credentials: 'include',
      cache: 'no-store',
      headers: { Accept: 'application/json' }
    })
    if (response.status === 401) return
    if (!response.ok) return
    const payload = await response.json()
    if (!payload?.account) return
    handlePlayerAccountSession(payload.account)
    await refreshLoggedInPlayerQueue()
  } catch {
    // Account detection is best effort and must never block queue status.
  } finally {
    playerAccountSessionReady.value = true
  }
}

function openPlayerAccount(focusRegistrationId = '') {
  playerAccountFocusRegistrationId.value = focusRegistrationId || ''
  playerAccountDialogVisible.value = true
}

function closePlayerAccount() {
  playerAccountDialogVisible.value = false
  playerAccountFocusRegistrationId.value = ''
  if (playerAccountBindingToken.value) {
    playerAccountBindingToken.value = ''
    const url = new URL(window.location.href)
    url.searchParams.delete('account_binding')
    window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`)
  }
}

function handlePlayerAccountBound() {
  playerAccountBindingToken.value = ''
  const url = new URL(window.location.href)
  url.searchParams.delete('account_binding')
  window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`)
}

async function fetchLogs(targetQueueId, before = null, limit = 50, registrationId = null) {
  const url = new URL(QUEUE_LOG_API_URL, window.location.href)
  if (targetQueueId) url.searchParams.set('queue_id', targetQueueId)
  url.searchParams.set('limit', String(limit))
  if (before) url.searchParams.set('before', String(before))
  if (registrationId) url.searchParams.set('registration_id', registrationId)
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), 5000)
  try {
    const response = await fetch(url, {
      cache: 'no-store',
      headers: { Accept: 'application/json' },
      signal: controller.signal
    })
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    const data = await response.json()
    return {
      logs: Array.isArray(data?.logs) ? data.logs.map(normalizeLogEvent) : [],
      nextCursor: toNonNegativeInteger(data?.next_cursor),
      queueId: data?.queue_id ?? targetQueueId
    }
  } finally {
    window.clearTimeout(timeout)
  }
}

async function loadCurrentLogs(reset = true) {
  if (!queueId.value || logsLoading.value || logsLoadingMore.value) return
  const requestedQueueId = queueId.value
  if (reset) logsLoading.value = true
  else logsLoadingMore.value = true
  logsError.value = false
  try {
    const result = await fetchLogs(
      requestedQueueId,
      reset ? null : currentLogsNextCursor.value
    )
    if (requestedQueueId !== queueId.value) return
    currentLogs.value = reset
      ? result.logs
      : [...currentLogs.value, ...result.logs.filter((event) => (
        !currentLogs.value.some((existing) => existing.eventId === event.eventId)
      ))]
    currentLogsQueueId.value = requestedQueueId
    currentLogsNextCursor.value = result.nextCursor
  } catch {
    logsError.value = true
  } finally {
    logsLoading.value = false
    logsLoadingMore.value = false
  }
}

// Opens the log of the registration whose details are open, in the same details.
function openRegistrationLog() {
  const detail = selectedDetail.value
  if (detail?.kind !== 'registration' || !detail.registration.registrationId) return
  resetDetailAction()
  selectedDetail.value = {
    kind: 'registrationLog',
    title: detail.registration.displayId,
    machine: detail.machine,
    registration: detail.registration
  }
  registrationLogs.value = []
  registrationLogsCursor.value = null
  loadRegistrationLogs(true)
}

async function loadRegistrationLogs(reset = true) {
  const detail = selectedDetail.value
  if (detail?.kind !== 'registrationLog' || registrationLogsLoading.value) return
  const registrationId = detail.registration.registrationId
  registrationLogsLoading.value = true
  registrationLogsError.value = false
  try {
    const result = await fetchLogs(
      queueId.value,
      reset ? null : registrationLogsCursor.value,
      50,
      registrationId
    )
    const current = selectedDetail.value
    if (current?.kind !== 'registrationLog' || current.registration.registrationId !== registrationId) return
    // A server without the filter lists everything: keep this registration's entries only. The
    // restore of the whole queue at each start of the terminal names every registration but says
    // nothing about this one, and is left out as on the terminal.
    const own = result.logs.filter((event) => (
      event.registrationIds.includes(registrationId) &&
      !(event.type === 'QUEUE_RESTORED' && !event.machineId)
    ))
    registrationLogs.value = reset
      ? own
      : [...registrationLogs.value, ...own.filter((event) => (
        !registrationLogs.value.some((existing) => existing.eventId === event.eventId)
      ))]
    registrationLogsCursor.value = result.nextCursor
  } catch {
    registrationLogsError.value = true
  } finally {
    registrationLogsLoading.value = false
  }
}

// 返回: back to the details of the registration, as the terminal goes back to its menu.
function closeRegistrationLog() {
  const detail = selectedDetail.value
  if (detail?.kind !== 'registrationLog') return
  const location = registrationLocations.value.find(({ registration }) => (
    registration.registrationId === detail.registration.registrationId
  ))
  if (!location) {
    selectedDetail.value = null
    return
  }
  openRegistration(
    location.machine,
    location.registration,
    location.label,
    location.kind === 'PLAYING' ? null : location.estimate,
    location.kind !== 'PLAYING' && location.estimateUncertain,
    location.registrations,
    location.commonPlayPreview,
    location.kind === 'PLAYING'
  )
}

async function refreshMarkedSelfLogs() {
  if (playerAccount.value && !accountSelfIdentity.value) {
    markedSelfLogs.value = []
    return
  }
  const identity = accountSelfIdentity.value || markedSelf.value
  if (!identity?.queueId) {
    markedSelfLogs.value = []
    return
  }
  try {
    const result = await fetchLogs(identity.queueId, null, 100)
    const trackedQueueId = accountSelfIdentity.value?.queueId || markedSelf.value?.queueId
    if (trackedQueueId === identity.queueId) {
      markedSelfLogs.value = result.logs
      if (identity.queueId === currentLogsQueueId.value) {
        currentLogs.value = result.logs
        currentLogsNextCursor.value = result.nextCursor
      }
    }
  } catch {
    markedSelfLogs.value = []
  }
}

function switchView(view) {
  activeView.value = view
  if (view === 'logs') loadCurrentLogs(true)
}

function selectMachineGroup(groupId) {
  if (configuredMachineGroups.value.some((group) => group.id === groupId)) {
    activeMachineGroupId.value = groupId
  }
}

function showMachineGroup(machine) {
  if (machine?.groupId) selectMachineGroup(machine.groupId)
}

function restoreMarkedSelf() {
  try {
    const parsed = JSON.parse(window.localStorage.getItem(SELF_STORAGE_KEY) || 'null')
    if (
      parsed && typeof parsed.queueId === 'string' &&
      typeof parsed.registrationId === 'string' && typeof parsed.displayId === 'string'
    ) {
      persistMarkedSelf(parsed)
    }
  } catch {
    selfStorageAvailable.value = false
    try {
      window.localStorage.removeItem(SELF_STORAGE_KEY)
    } catch {
      // Some browsers disable local storage entirely. The mark can still work for this page view.
    }
  }
}

function requestMarkAsSelf(registration) {
  if (accountSessionActive.value) return
  if (!registration.registrationId || !queueId.value) return
  const nextIdentity = {
    queueId: queueId.value,
    registrationId: registration.registrationId,
    registrationIds: [
      registration.registrationId,
      ...knownSelfRegistrationIds()
    ],
    displayId: registration.displayId,
    qqNumber: normalizeQqNumber(registration.qqNumber),
    markedAt: Date.now(),
    machineId: selectedDetail.value?.machine?.id || null
  }
  if (
    markedSelf.value &&
    !isSameMarkedPlayer(markedSelf.value, nextIdentity)
  ) {
    pendingSelfRegistration.value = nextIdentity
    selectedDetail.value = null
    return
  }
  saveMarkedSelf(nextIdentity)
  showMachineGroup(selectedDetail.value?.machine)
  selectedDetail.value = null
}

function confirmReplaceMarkedSelf() {
  if (pendingSelfRegistration.value) {
    saveMarkedSelf(pendingSelfRegistration.value)
    showMachineGroup(machines.value.find((machine) => (
      machine.id === pendingSelfRegistration.value.machineId
    )))
  }
  pendingSelfRegistration.value = null
}

function saveMarkedSelf(identity) {
  persistMarkedSelf(identity)
  refreshMarkedSelfLogs()
}

function persistMarkedSelf(identity) {
  const normalizedIdentity = normalizeMarkedSelfIdentity(identity)
  markedSelf.value = normalizedIdentity
  // A mark of a test sync is gone with it; the one kept in the browser is the venue's.
  if (testData.value) return
  try {
    window.localStorage.setItem(SELF_STORAGE_KEY, JSON.stringify(normalizedIdentity))
    selfStorageAvailable.value = true
  } catch {
    selfStorageAvailable.value = false
  }
}

function normalizeMarkedSelfIdentity(identity) {
  const registrationIds = [...new Set([
    identity?.registrationId,
    ...(Array.isArray(identity?.registrationIds) ? identity.registrationIds : [])
  ].filter((registrationId) => typeof registrationId === 'string' && registrationId))]
    .slice(0, MAX_SELF_REGISTRATION_HISTORY)
  return {
    ...identity,
    qqNumber: normalizeQqNumber(identity?.qqNumber),
    registrationIds
  }
}

function isSameMarkedPlayer(first, second) {
  const firstQqNumber = normalizeQqNumber(first?.qqNumber)
  const secondQqNumber = normalizeQqNumber(second?.qqNumber)
  if (firstQqNumber && secondQqNumber) return firstQqNumber === secondQqNumber
  return normalizePlayerNickname(first?.displayId) === normalizePlayerNickname(second?.displayId)
}

function accountRegistrationIds() {
  return Array.isArray(playerAccountQueueState.value?.registrations)
    ? playerAccountQueueState.value.registrations
      .map((registration) => registration.registration_id)
      .filter((registrationId) => typeof registrationId === 'string' && registrationId)
    : []
}

function knownSelfRegistrationIds(identity = accountSelfIdentity.value || markedSelf.value) {
  const accountIds = accountRegistrationIds()
  if (playerAccount.value) return [...new Set(accountIds)]
  if (!identity) return [...new Set(accountIds)]
  return [...new Set([
    ...accountIds,
    ...normalizeMarkedSelfIdentity(identity).registrationIds
  ])]
}

function normalizePlayerNickname(value) {
  return String(value || '').trim().normalize('NFC').toLocaleLowerCase('zh-CN')
}

function reconcileSelectedDetail() {
  const detail = selectedDetail.value
  if (!detail) return
  // The log stays as loaded; 返回 finds the registration again.
  if (detail.kind === 'registrationLog') return

  if (detail.kind === 'pairedPreview') {
    // The explanation stays open only while the entry it explains is still shown.
    const machine = machines.value.find(({ id }) => id === detail.machine.id)
    const preview = machine?.waitingPositions
      .flatMap((position) => position.pairedPreviews || [])
      .find(({ registrationId }) => registrationId === detail.registration.registrationId)
    if (!machine || !preview) {
      selectedDetail.value = null
      return
    }
    openPairedPreview(machine, preview)
    return
  }

  if (detail.kind === 'machine') {
    const machine = machines.value.find(({ stableId }) => stableId === detail.machine.stableId)
    if (!machine) {
      selectedDetail.value = null
      return
    }
    openMachineDetails(machine)
    return
  }

  if (detail.kind === 'registration') {
    const location = registrationLocations.value.find(({ registration }) => (
      registration.registrationId && registration.registrationId === detail.registration.registrationId
    ))
    if (!location) {
      selectedDetail.value = null
      return
    }
    openRegistration(
      location.machine,
      location.registration,
      location.label,
      location.kind === 'PLAYING' ? null : location.estimate,
      location.kind !== 'PLAYING' && location.estimateUncertain,
      location.registrations,
      location.commonPlayPreview,
      location.kind === 'PLAYING',
      true
    )
    return
  }

  const machine = machines.value.find(({ id }) => id === detail.machine.id)
  const position = detail.isPlaying
    ? null
    : machine?.waitingPositions.find(({ positionId }) => positionId === detail.positionId)
  if (!machine || (detail.isPlaying ? machine.playing.length === 0 : !position)) {
    selectedDetail.value = null
    return
  }
  openPosition(machine, position)
}

function reconcileMarkedSelfIdentity() {
  if (playerAccount.value) return
  const identity = markedSelf.value
  const location = markedSelfResolution.value.location
  if (!identity || !location?.registration.registrationId || !queueId.value) return

  const registration = location.registration
  if (
    identity.queueId === queueId.value &&
    identity.registrationId === registration.registrationId &&
    identity.displayId === registration.displayId &&
    normalizeQqNumber(identity.qqNumber) === registration.qqNumber
  ) return

  persistMarkedSelf({
    ...identity,
    queueId: queueId.value,
    registrationId: registration.registrationId,
    registrationIds: [registration.registrationId, ...knownSelfRegistrationIds(identity)],
    displayId: registration.displayId,
    qqNumber: registration.qqNumber,
    lastMatchedAt: Date.now()
  })
}

function clearMarkedSelf() {
  markedSelf.value = null
  markedSelfLogs.value = []
  pendingSelfRegistration.value = null
  if (testData.value) return
  try {
    window.localStorage.removeItem(SELF_STORAGE_KEY)
  } catch {
    selfStorageAvailable.value = false
  }
}

function isMarkedRegistration(registration) {
  if (accountRegistrationIds().includes(registration.registrationId)) return true
  return Boolean(markedSelfLocation.value?.registration.registrationId &&
    markedSelfLocation.value.registration.registrationId === registration.registrationId)
}

function isAccountRegistration(registration) {
  return accountRegistrationIds().includes(registration.registrationId)
}

function machineGroupName(machine) {
  return queueMachineGroupName(machineGroups.value, machine)
}

function playingLabel(machine) {
  return queuePlayingLabel(machine, terminalOnline.value, currentTime.value)
}

function playingOvertime(machine) {
  return queuePlayingOvertime(machine, terminalOnline.value, currentTime.value)
}

// For every registration that lets others pass over it: whether that is only allowed, about to
// happen or happening now, read from the other registrations' passing_over.
const soloPassStates = computed(() => soloPassStatesByRegistrationId(machines.value))

const registrationNamesById = computed(() => queueRegistrationNamesById(machines.value))

// The small line of a waiting registration at [machine] that will pass over registrations that
// play alone: 将越过“小王”, in place of its play preference. Null otherwise.
function registrationPassingText(registration, machine) {
  return queueRegistrationPassingText(registration, machine, registrationNamesById.value)
}

// The sentence of the registration's menu about passing, in three parts. Where to cancel it is
// told only to the player of that registration, who can act on it (usability U10).
function detailSoloPassParts(detail) {
  if (!detail || detail.kind !== 'registration') return null
  return soloPassStatusParts(soloPassStates.value[detail.registration.registrationId], {
    tellsHowToCancel: Boolean(accountQueueRegistrationFor(detail.registration)),
    fixedPair: detail.registration.fixedPair === true
  })
}

// Where the page shows each of the player's own registrations: the account dialog names its
// position and time as the page does, including the renumbering around previews of the other
// machine (website review W4).
const queuePagePlaces = computed(() => (
  queuePagePlacesOf(machines.value, registrationLocations.value, accountRegistrationIds())
))

// Every registration the page shows, for 与朋友共同游玩 (the other registrations that wait at the
// same machine, each with its position as the page names it) and 修改登记昵称 (the nicknames in
// use) in the two action panels; see `pageRegistrations` in queueActionAvailability.js. The
// account's own queue API lists only the player's registrations.
const queuePageRegistrations = computed(() => queuePageRegistrationsOf(registrationLocations.value))

// The name of the other registration of the fixed pair of [registration] (a registration of the
// public queue), or null: the account's own queue API names only the player's registration.
function fixedPartnerName(registration) {
  return queueFixedPartnerName(registrationLocations.value, registration)
}

// Where the other machine of a pair shows the preview of the registration with
// [registrationId], such as B1; null when no machine shows one. Named as the terminal names it
// (maintainer, 2026-11-25: "合理引用位置编号").
function pairedPreviewPosition(registrationId) {
  return queuePairedPreviewPosition(machines.value, registrationId)
}

function registrationLabel(registration, machine = null) {
  return queueRegistrationLabel(registration, machine, machines.value, registrationNamesById.value)
}

// Registration tiles follow the terminal's rule (usability U5): a tile is as wide as the longer
// of its two lines, the nickname counted up to six characters, so that a nickname of up to six
// characters never ends in an ellipsis and the small line is shown in full. Tiles that do not
// fit side by side in their position take a row each (see .queue-registration-grid).
const TILE_FONT_FAMILY = '-apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans SC", sans-serif'
const TILE_NICKNAME_FONT = `570 14px ${TILE_FONT_FAMILY}`
// The small line is set at 570 where it is coloured; measured at that weight in every case.
const TILE_SMALL_LINE_FONT = `570 10px ${TILE_FONT_FAMILY}`
// Padding 10 on the left, 28 on the right for the arrow, and the border; 10 on the right for a
// preview without an arrow.
const TILE_HORIZONTAL_SPACE = 40
const TILE_WITHOUT_ARROW_HORIZONTAL_SPACE = 22
const TILE_MIN_WIDTH = 96
const TILE_NICKNAME_CHARACTERS = 6
const tileTextWidths = new Map()
let tileMeasureContext

function tileTextWidth(text, font) {
  const key = `${font}|${text}`
  if (tileTextWidths.has(key)) return tileTextWidths.get(key)
  if (tileMeasureContext === undefined) {
    tileMeasureContext = typeof document === 'undefined'
      ? null
      : document.createElement('canvas').getContext('2d')
  }
  let width = Array.from(text).length * (font === TILE_NICKNAME_FONT ? 14 : 10)
  if (tileMeasureContext) {
    tileMeasureContext.font = font
    width = Math.ceil(tileMeasureContext.measureText(text).width)
  }
  if (tileTextWidths.size > 2000) tileTextWidths.clear()
  tileTextWidths.set(key, width)
  return width
}

// The width a tile asks for, as the CSS value of --tile-width.
function registrationTileWidth(nickname, smallLine, horizontalSpace = TILE_HORIZONTAL_SPACE) {
  const shownNickname = Array.from(String(nickname || ''))
    .slice(0, TILE_NICKNAME_CHARACTERS)
    .join('')
  const textWidth = Math.max(
    tileTextWidth(shownNickname, TILE_NICKNAME_FONT),
    tileTextWidth(String(smallLine || ''), TILE_SMALL_LINE_FONT)
  )
  return `${Math.max(TILE_MIN_WIDTH, textWidth + horizontalSpace + 1)}px`
}

// What the estimate of a waiting position reads of the page (queueSnapshot.js).
function queueEstimateState() {
  return { snapshotStale: snapshotStale.value, terminalOnline: terminalOnline.value }
}

// Why a waiting position shows no estimate at the moment, or null when it shows one.
function positionEstimateUnavailableText(minutes, registrations = [], machine = null) {
  return queuePositionEstimateUnavailableText(minutes, registrations, machine, queueEstimateState())
}

// [uncertain] is the terminal's mark that the estimate may be inaccurate; it then reads as the
// earliest time.
function positionEstimateText(minutes, registrations = [], machine = null, uncertain = false) {
  return queuePositionEstimateText(minutes, registrations, machine, uncertain, queueEstimateState())
}

// Why a position plays earlier than one ahead of it, as the terminal says it (earlierThanAheadNote):
// a registration ahead is sure to be arranged to the other machine, or one of the other machine is
// about to arrive here, while the page still shows the order as it stands (review X-B1,
// 2026-11-28). Every such case is told (maintainer, 2026-11-28: “只要非寻常情况都按格式标明”):
// only moves between the two machines of a pair can put a later position ahead in time.
function earlierThanAheadNote(detail) {
  if (!detail || detail.isPlaying) return null
  const machine = detail.machine
  const keys = detail.kind === 'position'
    ? (detail.registrations || []).map((registration) => registration.registrationId)
    : [detail.registration?.registrationId]
  if (keys.some((key) => !key)) return null
  const minutes = detail.kind === 'position' ? detail.estimate : detail.estimatedWaitMinutes
  const registrations = detail.kind === 'position' ? detail.registrations : detail.locationRegistrations
  if (minutes === null || minutes === undefined) return null
  if (positionEstimateUnavailableText(minutes, registrations, machine) !== null) return null
  const positions = machine?.waitingPositions || []
  const index = positions.findIndex((position) => (
    position.registrations.some((registration) => keys.includes(registration.registrationId))
  ))
  if (index <= 0) return null
  const ahead = positions.slice(0, index)
  if (!ahead.some((position) => (position.estimatedWaitMinutes ?? -1) > minutes)) return null
  return detail.kind === 'position'
    ? '受系统在两台机台之间安排登记的影响，这个位置预计早于前方的部分位置游玩。'
    : '受系统在两台机台之间安排登记的影响，这份登记预计早于前方的部分登记游玩。'
}

// Whether the estimate shown is one marked as possibly inaccurate. A detail view then adds
// PAIRED_QUEUE_UNCERTAIN_ESTIMATE_NOTE once; list cells leave the note out.
function positionEstimateUncertain(minutes, registrations = [], machine = null, uncertain = false) {
  return queuePositionEstimateUncertain(minutes, registrations, machine, uncertain, queueEstimateState())
}

// The earlier time for when the pending online registrations ahead do not check in, for a
// whole position: only when every registration of it would play earlier.
function positionOnlineMissingNote(detail) {
  if (detail.isPlaying) return null
  if (positionEstimateUnavailableText(detail.estimate, detail.registrations, detail.machine) !== null) return null
  const minutes = (detail.registrations || []).map((registration) => registration.waitMinutesIfOnlineMissing)
  if (!minutes.length || minutes.some((value) => value === null || value === undefined)) return null
  return onlineMissingWaitNote('这个位置', Math.min(...minutes))
}

// The same for one registration.
function registrationOnlineMissingNote(detail) {
  if (positionEstimateUnavailableText(detail.estimatedWaitMinutes, detail.locationRegistrations, detail.machine) !== null) return null
  return onlineMissingWaitNote('这份登记', detail.registration?.waitMinutesIfOnlineMissing)
}

// When a registration was created or last played, as the terminal's registration menu writes
// it (formatRegistrationTime): 刚刚, “5 分钟前” up to half an hour, then the clock time, with the
// date from a day on.
function registrationTimeText(value, fallback) {
  return queueRegistrationTimeText(value, fallback, currentTime.value)
}

function fullTimeText(value, fallback = '尚无记录') {
  const date = parseDate(value)
  if (!date) return fallback
  return date.toLocaleString('zh-CN', {
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  })
}

function openPosition(machine, position = null) {
  const isPlaying = position === null
  const registrations = isPlaying ? machine.playing : position.registrations
  if (!registrations.length) return
  selectedDetail.value = {
    kind: 'position',
    title: isPlaying ? `游玩位置 ${machine.id}` : positionLabel(machine, position, position.index),
    machine,
    registrations,
    isPlaying,
    estimate: isPlaying ? null : position.estimatedWaitMinutes,
    estimateUncertain: !isPlaying && position.estimatedWaitUncertain === true,
    estimateUpper: isPlaying ? null : position.estimatedWaitUpperMinutes ?? null,
    playingText: isPlaying ? playingLabel(machine) : null,
    positionId: isPlaying ? null : position.positionId,
    commonPlayPreview: isPlaying ? null : position.commonPlayPreview
  }
}

function openMachineDetails(machine) {
  selectedDetail.value = {
    kind: 'machine',
    title: machine.name,
    machine
  }
}

function openPairedPreview(machine, preview) {
  if (!preview) return
  selectedDetail.value = {
    kind: 'pairedPreview',
    // The nickname, as the details of any registration (approved mockup, 2026-11-28).
    title: preview.displayId,
    machine,
    registration: preview
  }
}

// A machine by its configured name (备注·机台 B), as the terminal names the machines in these
// sentences and as the account dialog does; the registration tiles keep the short 机台 B.
function machineNameById(machineId) {
  return machines.value.find((machine) => machine.id === machineId)?.name || `机台 ${machineId}`
}

// What the details of a preview tell, as the terminal's dialog does: the position the
// registration holds at its machine and the one it may go to, with their waits where they agree
// with the preview, when the move may happen, and the bar up to that moment.
function pairedPreviewDetail(detail) {
  const registration = detail.registration
  const previewMachineName = detail.machine.name
  const previewPosition = pairedPreviewPosition(registration.registrationId)
  const location = registrationLocations.value.find((entry) => (
    entry.kind === 'WAITING' && entry.registration.registrationId === registration.registrationId
  )) ?? null
  const shownAt = detail.machine.waitingPositions.find((position) => (
    (position.pairedPreviews || []).some((preview) => preview.registrationId === registration.registrationId)
  ))
  const partner = shownAt?.registrations?.[0] ?? null
  const waits = pairedQueuePreviewWaits(
    registration.estimatedWaitHereMinutes === null || registration.estimatedWaitHereMinutes === undefined
      ? null
      : { minutes: registration.estimatedWaitHereMinutes, uncertain: registration.estimatedWaitHereUncertain },
    location && location.estimate !== null && location.estimate !== undefined
      ? { minutes: location.estimate, uncertain: location.estimateUncertain }
      : null
  )
  // The terminal sends the earliest moment once it has timed the preview, and none while it
  // holds the count; the preview started the lead time before that moment.
  const announced = registration.pairedArrangementAnnounced === true
  const notBefore = announced ? registration.pairedArrangementNotBefore : null
  const timed = typeof notBefore === 'number' && Number.isFinite(notBefore)
  const startedAt = timed ? notBefore - PAIRED_QUEUE_LEAD_MINUTES * 60000 : null
  return {
    intro: pairedQueuePreviewIntro({
      homeMachineName: machineNameById(registration.homeMachineId),
      previewMachineName
    }),
    location,
    homePosition: location?.label ?? null,
    homeLines: [machineNameById(registration.homeMachineId), waits.home].filter(Boolean),
    destinationPosition: previewPosition ? `位置 ${previewPosition}` : null,
    destinationLines: [
      previewMachineName,
      waits.destination,
      partner ? pairedQueuePreviewPartnerLine(partner.displayId) : null
    ].filter(Boolean),
    moveSentence: pairedQueuePreviewMoveSentence({
      previewPosition: previewPosition ?? '',
      notBeforeMillis: timed ? notBefore : null,
      nowMillis: currentTime.value,
      paused: announced && !timed
    }),
    // No bar while the count is held (the page does not know where it stopped; the terminal
    // shows it standing still); empty before the preview is timed.
    progress: timed
      ? pairedQueuePreviewProgress(startedAt, notBefore, currentTime.value)
      : (announced ? null : 0),
    startLabel: pairedQueuePreviewStartLabel(startedAt),
    endLabel: timed ? pairedQueueClockTime(notBefore) : null,
    footnote: pairedQueuePreviewFootnote(previewMachineName)
  }
}

const selectedPairedPreview = computed(() => (
  selectedDetail.value?.kind === 'pairedPreview' ? pairedPreviewDetail(selectedDetail.value) : null
))

// 查看这份登记: the details of the registration itself, at its own machine.
function openPairedPreviewRegistration() {
  const location = selectedPairedPreview.value?.location
  if (!location) return
  if (isOwnLocation(location.registration)) {
    closeDetail()
    openOwnRegistration()
    return
  }
  showMachineGroup(location.machine)
  openRegistration(
    location.machine,
    location.registration,
    location.label,
    location.estimate,
    location.estimateUncertain,
    location.registrations,
    location.commonPlayPreview,
    false
  )
}

// What the detail of a registration says while a preview at the other machine announces a
// move. The player's own registration says the same inside its status line instead.
function detailArrangementSentence(detail) {
  if (!detail || detail.kind !== 'registration' || detail.isPlaying) return ''
  if (!registrationIsAnnounced(detail.registration, detail.machine)) return ''
  if (accountPairedQueueStatusParts(accountQueueRegistrationFor(detail.registration))) return ''
  return pairedQueueAnnouncementSentence({
    pairedMachineName: machineNameById(detail.machine.pairedMachineId),
    notBeforeMillis: detail.registration.pairedArrangementNotBefore,
    nowMillis: currentTime.value,
    previewPosition: pairedPreviewPosition(detail.registration.registrationId)
  })
}

function resetDetailAction() {
  detailActionMode.value = null
  detailActionTargetMachineId.value = ''
  detailActionPreference.value = 'SOLO'
  detailActionError.value = ''
  detailActionNotice.value = ''
}

function accountQueueRegistrationFor(registration) {
  if (!registration?.registrationId) return null
  return playerAccountQueueState.value?.registrations?.find((candidate) => (
    candidate.registration_id === registration.registrationId
  )) || null
}

// The name of the machine that forms a pair with the registration's machine, if there is one.
function accountPairedMachineName(registration) {
  const pairedMachineId = registration?.paired_machine_id
  if (!pairedMachineId) return null
  return playerAccountQueueState.value?.queue?.machines?.find((machine) => (
    machine.id === pairedMachineId
  ))?.name || null
}

// One small line on the player's own registration whose tick box is on: what the system may
// do with it, and where the box can be cleared again. It also says so while the system leaves
// the registration at its own machine until it has played a round.
function accountPairedQueueStatusParts(registration) {
  if (!registration?.also_queues_at_paired_machine) return null
  const pairedMachineName = accountPairedMachineName(registration)
  if (!pairedMachineName) return null
  return pairedQueueStatusParts({
    pairedMachineName,
    skipsThisRound: registration.skips_paired_machine_this_round === true,
    announced: registration.paired_arrangement_announced === true,
    notBeforeMillis: registration.paired_arrangement_not_before ?? null,
    nowMillis: currentTime.value,
    previewPosition: pairedPreviewPosition(registration.registration_id)
  })
}

function detailActionPrompt(registration, mode) {
  if (!registration) return null
  const postponement = postponeConfirmation(registration, mode)
  if (postponement) return postponement
  if (mode === 'leave') return leaveConfirmation(registration)
  return null
}

function detailTransferPrompt(registration) {
  const target = playerAccountQueueState.value?.queue?.machines?.find((machine) => (
    machine.id === detailActionTargetMachineId.value
  ))
  if (!target) return null
  // The tick box is on: say what a transfer by hand means for it.
  const pairedMachineName = registration.also_queues_at_paired_machine
    ? accountPairedMachineName(registration)
    : null
  return transferConfirmation(
    registration,
    target,
    pairedMachineName
      ? pairedQueueTransferNotice({
          displayId: registration.display_id || registration.displayId,
          sourceMachineName: registration.machine_name,
          pairedMachineName,
          destinationIsPairedMachine: target.id === registration.paired_machine_id,
          destinationMachineName: target.name
        })
      : ''
  )
}

// The time limit of a pending online registration in the detail, in the terminal's words; the
// player's own registration adds where and how to check in.
function detailCheckInLimitParts(detail) {
  return onlineCheckInLimitParts({
    restarted: hasRestartedOnlineCheckInWindow(detail.registration),
    tellsHowToCheckIn: isMarkedRegistration(detail.registration),
    signedIn: accountSessionActive.value,
    rule: onlineCheckIn.value,
    skippedTurns: detail.registration.temporaryAwaySkippedTurns
  })
}

// The machines of 选择要转至的机台, each with what waits there and the wait after moving, or
// the reason why it cannot take the registration.
function detailTransferRows(registration) {
  return transferChooserRows(registration, detailOtherMachines(registration), waitingPositionCounts.value)
}

function chooseDetailTransferTarget(row) {
  if (row.reason || detailActionSubmitting.value) return
  detailActionTargetMachineId.value = row.id
}

// Why the entry for moving machines is grey, or an empty string.
function detailTransferUnavailableReason(registration) {
  return detailActionUnavailableReason(registration, 'transfer') ||
    transferEntryUnavailableReason(registration, detailOtherMachines(registration))
}

// With only one other machine there is nothing to choose: the confirmation opens at once, as
// on the terminal. A machine that cannot take the registration says so before (website review
// W5), as the terminal's grey entry does.
function requestDetailTransfer(registration) {
  const reason = transferEntryUnavailableReason(registration, detailOtherMachines(registration))
  if (reason && !detailActionUnavailableReason(registration, 'transfer')) {
    detailActionError.value = reason
    detailActionNotice.value = ''
    return
  }
  const others = detailOtherMachines(registration)
  detailActionTargetMachineId.value = others.length === 1 ? others[0].id : ''
  requestDetailAction('transfer')
}

// Why the chosen machine cannot take the registration, should that have changed since the
// confirmation opened; the confirmation is then grey.
function detailTransferTargetReason(registration) {
  const target = playerAccountQueueState.value?.queue?.machines?.find((machine) => (
    machine.id === detailActionTargetMachineId.value
  ))
  return transferTargetUnavailableReason(registration, target)
}

function submitDetailTransfer(registration) {
  const reason = detailTransferTargetReason(registration)
  if (reason) {
    detailActionError.value = reason
    detailActionNotice.value = ''
    return
  }
  submitDetailQueueAction(registration, 'TRANSFER_MACHINE', {
    target_machine_id: detailActionTargetMachineId.value,
    expected_target_machine_stable_id: playerAccountQueueState.value?.queue?.machines?.find((machine) => (
      machine.id === detailActionTargetMachineId.value
    ))?.stable_id
  })
}

function detailAccountCsrfHeaders() {
  if (typeof document === 'undefined') return {}
  const cookie = document.cookie.split(';').map((part) => part.trim()).find((part) => (
    part.startsWith('maimai_q_session_csrf=')
  ))
  if (!cookie) return {}
  try {
    return { 'X-CSRF-Token': decodeURIComponent(cookie.slice('maimai_q_session_csrf='.length)) }
  } catch {
    return {}
  }
}

// Every command on the player's own registration runs through queueCommandChain.js, which
// carries on when the detail is closed (website review W3).
function submitDetailQueueCommands(accountRegistration, commands, pairedMachineName = null) {
  const state = playerAccountQueueState.value
  if (!accountRegistration || !state?.queue || detailActionSubmitting.value || !commands?.length) return
  const unavailableReason = detailActionUnavailableReason(
    accountRegistration,
    QUEUE_ACTION_MODE_BY_OPERATION[commands[0].operation]
  )
  if (unavailableReason) {
    detailActionError.value = unavailableReason
    detailActionNotice.value = ''
    return
  }
  detailActionError.value = ''
  detailActionNotice.value = QUEUE_COMMAND_SUBMITTED_NOTICE
  runQueueCommands({
    source: 'registration-detail',
    registration: accountRegistration,
    state,
    commands,
    pairedMachineName,
    queueOperations: capabilities.value?.queue_operations,
    accountApiUrl: PLAYER_ACCOUNT_API_URL,
    commandApiBase: QUEUE_ONLINE_COMMAND_API_BASE,
    csrfHeaders: detailAccountCsrfHeaders
  })
}

function submitDetailQueueAction(accountRegistration, operation, extra = {}) {
  submitDetailQueueCommands(accountRegistration, [{ operation, extra }])
}

// The progress line of the open detail while a command on its registration runs, also when the
// detail was opened after the command was sent.
// While a request without an answer is sent again, the line says so and why nothing else can be
// sent (website review W-L7).
const detailActionNoticeText = computed(() => {
  const run = queueCommandRun.value
  const ownRun = run && selectedDetail.value?.kind === 'registration' &&
    selectedDetail.value.registration.registrationId === run.registrationId
  if (ownRun && run.confirming) return queueCommandRunNotice()
  if (detailActionNotice.value) return detailActionNotice.value
  return ownRun ? queueCommandRunNotice() : ''
})

// The outcome of a run on the player's own registration. The banner tells it unless the account
// dialog that started it is still open and tells it there; the open detail of the registration
// shows what was applied beside what was not.
watch(queueCommandOutcome, (outcome) => {
  if (!outcome) return
  const detail = selectedDetail.value
  if (detail?.kind === 'registration' && detail.registration.registrationId === outcome.registrationId) {
    detailActionMode.value = null
    detailActionNotice.value = outcome.notice
    detailActionError.value = outcome.error
  }
  if (outcome.source !== 'account-dialog' || !playerAccountDialogVisible.value) {
    if (outcome.kind === 'error') {
      addOperationFeedback('error', outcome.title, `${outcome.notice}${outcome.error}请刷新最新状态后重新确认。`, true)
    } else if (outcome.kind === 'unknown') {
      // The command may have been carried out: the banner says how to check, with 刷新最新状态.
      addOperationFeedback('unknown', outcome.title, `${outcome.notice}${outcome.error}`, true)
    } else {
      addOperationFeedback(outcome.kind, outcome.title, outcome.notice)
    }
  }
  if (outcome.loginRequired) {
    handlePlayerAccountSession(null)
  } else {
    refreshLoggedInPlayerQueue()
  }
  loadQueue(true)
})

// The preference panel holds the play preference of the registration and, where its machine
// has a paired machine, the tick box that lets the system arrange it between the two.
function openDetailPreferenceAction(accountRegistration) {
  if (!accountRegistration) return
  detailActionPreference.value = initialPreferenceChoice(accountRegistration)
  detailActionPairedQueue.value = accountRegistration.also_queues_at_paired_machine === true
  const passingChoices = initialPassingChoices(accountRegistration)
  detailActionPassing.value = passingChoices.passing
  detailActionPairPassing.value = passingChoices.pairPassing
  requestDetailAction('preference')
}

// The tick box that lets others pass is offered inside 单人游玩 where the preference can be
// chosen and the terminal knows the choice.
function detailPassingOffered(accountRegistration) {
  return accountRegistration?.machine_capacity > 1 &&
    terminalSupportsQueueOperation(capabilities.value, 'SET_ALLOWS_PASSING')
}

// A member of a fixed pair is offered the pair's tick box where the terminal lets a fixed pair
// allow passing.
function detailPairPassingOffered(accountRegistration) {
  return accountRegistration?.fixed_pair === true && detailPassingOffered(accountRegistration) &&
    terminalSupportsFixedPairPassing(capabilities.value)
}

// A new fixed pair is asked whether it lets others pass where the terminal lets a fixed pair
// allow passing, as on the terminal's confirmation.
function detailNewPairPassingOffered(accountRegistration) {
  return detailPassingOffered(accountRegistration) &&
    terminalSupportsFixedPairPassing(capabilities.value)
}

// 与朋友共同游玩, the row under 也可以 in 更改游玩偏好: offered where the terminal has declared the
// operation, greyed with its reason.
function detailFriendPairOffered(accountRegistration) {
  return friendPairOffered(accountRegistration, capabilities.value?.queue_operations)
}

function detailFriendPairEntry(accountRegistration) {
  return friendPairEntry(accountRegistration, queuePageRegistrations.value)
}

function requestDetailFriendPair(accountRegistration) {
  if (detailFriendPairEntry(accountRegistration).reason) return
  requestDetailAction('friend_pair')
}

function submitDetailFriendPair(accountRegistration, { partnerRegistrationId, allowsPassing }) {
  submitDetailQueueAction(accountRegistration, 'CREATE_FIXED_PAIR', {
    partner_registration_id: partnerRegistrationId,
    // Sent, ticked or not, wherever the pair's box was offered.
    ...(allowsPassing === null ? {} : { allows_passing: allowsPassing })
  })
}

// 修改登记昵称: the pencil beside the heading of the player's own registration, as on the
// terminal's registration menu.
function detailRenameOffered(detail) {
  if (!detail || detail.kind !== 'registration' || !accountSessionActive.value) return false
  return registrationRenameOffered(
    accountQueueRegistrationFor(detail.registration),
    capabilities.value?.queue_operations
  )
}

// The form opens among the registration's actions, further down in the detail.
function openDetailRename() {
  requestDetailAction('rename')
  nextTick(() => {
    document.querySelector('.queue-detail-account-actions')?.scrollIntoView({ block: 'nearest' })
  })
}

function submitDetailRename(accountRegistration, displayId) {
  submitDetailQueueAction(accountRegistration, 'RENAME_REGISTRATION', { display_id: displayId })
}

function detailPairPassingChanged(accountRegistration) {
  return fixedPairPassingChanged({
    registration: accountRegistration,
    preference: detailActionPreference.value,
    pairPassing: detailPairPassingOffered(accountRegistration) ? detailActionPairPassing.value : null
  })
}

function detailPairedQueueChanged(accountRegistration) {
  return Boolean(accountPairedMachineName(accountRegistration)) &&
    detailActionPairedQueue.value !== (accountRegistration.also_queues_at_paired_machine === true)
}

// On a machine for one player the panel holds nothing but the tick box. A member of a fixed
// pair opens the panel with neither preference chosen; until it chooses one, only a change of
// a tick box can be confirmed: the one for the two machines, or the pair's own.
function detailPreferenceChangeIsEmpty(accountRegistration) {
  if (!accountRegistration) return true
  const preferenceChosen = accountRegistration.machine_capacity > 1 &&
    Boolean(detailActionPreference.value)
  return !preferenceChosen && !detailPairedQueueChanged(accountRegistration) &&
    !detailPairPassingChanged(accountRegistration)
}

// One confirmation, up to three commands for the terminal: the play preference and the two tick
// boxes, each sent once the one before has been applied (preferenceChangeCommands).
function submitDetailPreferenceChange(accountRegistration) {
  const pairedMachineName = accountPairedMachineName(accountRegistration)
  submitDetailQueueCommands(accountRegistration, preferenceChangeCommands({
    registration: accountRegistration,
    preference: detailActionPreference.value,
    pairedTick: pairedMachineName ? detailActionPairedQueue.value : null,
    passing: detailPassingOffered(accountRegistration) ? detailActionPassing.value : null,
    pairPassing: detailPairPassingOffered(accountRegistration) ? detailActionPairPassing.value : null
  }), pairedMachineName)
}

// A member of a fixed pair that has chosen a preference releases the pair: the terminal asks a
// second question first, and so does the panel. Otherwise the change is sent at once.
function confirmDetailPreferenceChange(accountRegistration) {
  if (preferenceChangeReleasesFixedPair(accountRegistration, detailActionPreference.value)) {
    openDetailAction('release_pair')
    return
  }
  submitDetailPreferenceChange(accountRegistration)
}

function detailReleasePairPrompt(accountRegistration) {
  return releaseFixedPairConfirmation(
    accountRegistration,
    detailActionPreference.value,
    fixedPartnerName(selectedDetail.value?.registration)
  )
}

function openDetailAction(mode) {
  detailActionMode.value = mode
  detailActionError.value = ''
  detailActionNotice.value = ''
}

// Cancelling 暂缓一次, 轮空一次 or 暂时离开 takes effect at once, as on the terminal.
function cancelDetailPostponement(mode) {
  const registration = selectedDetail.value?.kind === 'registration'
    ? accountQueueRegistrationFor(selectedDetail.value.registration)
    : null
  const unavailableReason = detailActionUnavailableReason(registration, mode)
  if (unavailableReason) {
    detailActionError.value = unavailableReason
    detailActionNotice.value = ''
    return
  }
  detailActionError.value = ''
  detailActionNotice.value = ''
  submitDetailQueueAction(registration, POSTPONEMENT_CANCEL_OPERATIONS[mode], {})
}

function detailOtherMachines(registration) {
  return playerAccountQueueState.value?.queue?.machines?.filter(
    (machine) => machine.id !== registration?.machine_id
  ) || []
}

function requestDetailAction(mode) {
  const registration = selectedDetail.value?.kind === 'registration'
    ? accountQueueRegistrationFor(selectedDetail.value.registration)
    : null
  const unavailableReason = detailActionUnavailableReason(registration, mode)
  if (unavailableReason) {
    detailActionError.value = unavailableReason
    detailActionNotice.value = ''
    return
  }
  openDetailAction(mode)
}

// Why the action of this mode cannot be carried out for the registration right now; empty
// when it can.
function detailActionUnavailableReason(registration, mode) {
  const state = playerAccountQueueState.value
  return queueActionUnavailableReason({
    terminalOnline: Boolean(state?.queue?.terminal_online),
    remoteActions: Boolean(state?.queue?.remote_actions),
    registration,
    mode,
    queueOperations: capabilities.value?.queue_operations
  })
}

function openRegistration(
  machine,
  registration,
  locationLabel,
  estimatedWaitMinutes = null,
  estimateUncertain = false,
  locationRegistrations = [],
  commonPlayPreview = null,
  isPlaying = false,
  preserveAction = false
) {
  if (!preserveAction) resetDetailAction()
  // The detail of a waiting registration tells that registration's wait, which may be later
  // than the one its position shows.
  // The position's second time comes from where the page lists the registration.
  const positionUpper = isPlaying
    ? null
    : registrationLocations.value.find((location) => location.registration === registration)?.estimateUpper ?? null
  const estimate = isPlaying
    ? { minutes: estimatedWaitMinutes, uncertain: estimateUncertain === true, upper: null }
    : registrationWaitEstimate(registration, estimatedWaitMinutes, estimateUncertain, positionUpper)
  selectedDetail.value = {
    kind: 'registration',
    title: registration.displayId,
    machine,
    locationLabel,
    estimatedWaitMinutes: estimate.minutes,
    estimateUncertain: estimate.uncertain,
    estimateUpper: estimate.upper,
    locationRegistrations,
    commonPlayPreview,
    isPlaying,
    registration
  }
}

function openRegistrationFromPosition(registration) {
  const detail = selectedDetail.value
  if (!detail || detail.kind !== 'position') return
  // The own registration is 我的排队, never a dialog over the queue (review 2026-12-05).
  if (isOwnLocation(registration)) {
    closeDetail()
    openOwnRegistration()
    return
  }
  openRegistration(
    detail.machine,
    registration,
    compactMiddleDots(detail.title).replace('·固定组合', ''),
    detail.isPlaying ? null : detail.estimate,
    !detail.isPlaying && detail.estimateUncertain,
    detail.registrations,
    detail.commonPlayPreview,
    detail.isPlaying
  )
}

function closeDetail() {
  resetDetailAction()
  selectedDetail.value = null
}

// What the three texts of 我的排队 read of the page (queueSnapshot.js).
function queueSelfState() {
  return {
    location: markedSelfLocation.value,
    identity: activeSelfIdentity.value,
    markedSelf: markedSelf.value,
    terminalOnline: terminalOnline.value,
    snapshotStale: snapshotStale.value,
    onlineCheckIn: onlineCheckIn.value,
    ambiguous: markedSelfAmbiguous.value,
    accountSessionActive: accountSessionActive.value,
    queueId: queueId.value,
    lastEvent: markedSelfLastEvent.value,
    partnerText: markedSelfPartnerText.value
  }
}

function markedSelfStatusTitle() {
  return queueSelfStatusTitle(queueSelfState())
}

function markedSelfStatusDetail() {
  return queueSelfStatusDetail(queueSelfState())
}

// markedSelfStatusDetail with the part that is shown in bold set apart.
function markedSelfStatusParts() {
  const text = markedSelfStatusDetail() || ''
  const highlighted = queueSelfStatusHighlight(queueSelfState())
  const start = highlighted ? text.indexOf(highlighted) : -1
  if (start < 0) return { before: text, highlighted: '', after: '' }
  return { before: text.slice(0, start), highlighted, after: text.slice(start + highlighted.length) }
}

function markedSelfTone() {
  return queueSelfTone(queueSelfState())
}

function logMachineLabel(event) {
  return queueLogMachineLabel(machines.value, event)
}

function eventIsMarkedSelf(event) {
  const registrationIds = knownSelfRegistrationIds()
  return registrationIds.length > 0 && event.registrationIds.some((registrationId) => (
    registrationIds.includes(registrationId)
  ))
}

function createRequestId() {
  if (typeof window.crypto?.randomUUID === 'function') return window.crypto.randomUUID()
  const bytes = new Uint8Array(16)
  window.crypto.getRandomValues(bytes)
  bytes[6] = (bytes[6] & 0x0f) | 0x40
  bytes[8] = (bytes[8] & 0x3f) | 0x80
  const value = [...bytes].map((byte) => byte.toString(16).padStart(2, '0')).join('')
  return `${value.slice(0, 8)}-${value.slice(8, 12)}-${value.slice(12, 16)}-${value.slice(16, 20)}-${value.slice(20)}`
}

function normalizeOnlineMachine(source) {
  const id = String(source?.id || '').toUpperCase()
  const name = formatMiddleDots(String(source?.name || `机台 ${id}`))
  const configuration = normalizeMachineConfiguration(source, { id, name })
  const registrationCount = toNonNegativeInteger(
    source?.registration_count ?? source?.registrationCount
  ) ?? 0
  const operational = source?.operational !== false
  const available = source?.available === true && operational && registrationCount < 20
  return {
    id,
    stableId: normalizeInternalId(source?.stable_id ?? source?.stableId) ||
      machines.value.find((machine) => machine.id === id)?.stableId ||
      defaultMachineStableId(id),
    groupId: normalizeInternalId(source?.group_id ?? source?.groupId) ||
      machines.value.find((machine) => machine.id === id)?.groupId ||
      DEFAULT_MACHINE_GROUP_ID,
    name,
    configuration,
    capacity: configuration.capacity,
    operational,
    registrationCount,
    estimatedWaitMinutes: toNonNegativeInteger(
      source?.estimated_wait_minutes ?? source?.estimatedWaitMinutes
    ),
    available,
    unavailableReason: source?.unavailable_reason ?? source?.unavailableReason ??
      (!operational ? '机台已停止使用' : registrationCount >= 20 ? '登记已满' : null),
    pairedMachineId: normalizePairedMachineId(
      source?.paired_machine_id ?? source?.pairedMachineId
    )
  }
}

function normalizeOnlineGroups(data, remoteMachines) {
  const source = data?.machine_groups ?? data?.machineGroups
  const groups = []
  const seenIds = new Set()
  if (Array.isArray(source)) {
    source.forEach((group) => {
      const id = normalizeInternalId(group?.id)
      const name = String(group?.name || '').trim()
      if (id && name && !seenIds.has(id)) {
        groups.push({ id, name: name.slice(0, 12) })
        seenIds.add(id)
      }
    })
  }
  if (!groups.length) {
    return configuredMachineGroups.value.map(({ id, name }) => ({ id, name }))
  }
  const usedIds = new Set(remoteMachines.map((machine) => machine.groupId))
  return groups.filter((group) => usedIds.has(group.id))
}

function normalizeOnlineProfile(source) {
  if (!source || typeof source !== 'object') return null
  const qqNumber = normalizeQqNumber(source.qq_number ?? source.qqNumber)
  const nickname = String(source.nickname || '').trim()
  const defaultPreference = String(
    source.default_preference ?? source.defaultPreference ?? ''
  ).toUpperCase()
  if (!qqNumber || !nickname || !['SOLO', 'OPEN_TO_JOIN', 'ASK_EVERY_TIME'].includes(defaultPreference)) {
    return null
  }
  return {
    profileId: source.profile_id ?? source.profileId ?? null,
    publicPlayerId: source.public_player_id ?? source.publicPlayerId ?? null,
    nickname,
    qqNumber,
    gender: String(source.gender || 'UNDISCLOSED').toUpperCase(),
    defaultPreference,
    // Whether this profile's player has already been shown the explanation of the tick box.
    pairedQueueExplanationShown: source.paired_machine_queueing_introduced === true,
    // The same for the explanation of letting others pass.
    passingExplanationShown: source.passing_introduced === true,
    // The player's last answer to the passing tick box; the box starts from it.
    lastAllowsPassing: source.last_allows_passing === true,
    // The machine this profile joined last, by its letter, and when; the confirm page selects it
    // again, as the terminal does.
    lastJoinedMachineId: source.last_joined_machine_id || null,
    lastJoinedAt: Number(source.last_joined_at) || null,
    setupComplete: Number(source.setup_version ?? source.setupVersion ?? 0) >= 1
  }
}

async function readJsonResponse(response) {
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const error = new Error(data?.error || `服务器暂时无法处理请求（HTTP ${response.status}），请稍后重试。`)
    error.code = data?.code || null
    error.status = response.status
    throw error
  }
  return data || {}
}

function firstAvailableOnlineMachineId() {
  return onlineJoinMachineOptions.value.find((machine) => machine.available)?.id ||
    onlineJoinMachineOptions.value[0]?.id || machines.value[0]?.id || 'A'
}

function resetOnlineJoin(audience = 'OTHER') {
  if (onlineCommandTimer) window.clearTimeout(onlineCommandTimer)
  onlineCommandTimer = null
  onlineJoinStep.value = 'LOOKUP'
  onlineJoinAudience.value = audience
  onlineJoinQq.value = ''
  onlineJoinMachineId.value = firstAvailableOnlineMachineId()
  onlineJoinProfile.value = null
  onlineJoinMachines.value = []
  onlineJoinGroups.value = []
  onlineJoinExistingRegistration.value = null
  onlineJoinPreference.value = null
  onlineJoinPairedAnswer.value = null
  onlineJoinPassingAnswer.value = null
  onlineJoinClosingWarning.value = null
  onlineJoinClosingAcknowledgedMachineIds.value = []
  onlineJoinLoading.value = false
  onlineJoinError.value = ''
  onlineJoinCommandId.value = null
  onlineJoinQueueId.value = null
  onlineJoinMachineConfigurationRevision.value = null
  onlineJoinResultDetail.value = ''
  onlineJoinResultRegistrationId.value = null
  onlineJoinTerminalApplied.value = false
  onlineJoinConfirming.value = false
  onlineJoinPendingRequest = null
  onlineJoinPollFailures = 0
  onlineJoinMachineCaption.value = ''
}

function invalidateOnlineJoinConfirmation(message) {
  if (!['CONFIRM', 'EXISTING'].includes(onlineJoinStep.value)) return
  onlineJoinClosingWarning.value = null
  onlineJoinStep.value = onlineJoinAudience.value === 'SELF' ? 'SELF_ERROR' : 'LOOKUP'
  onlineJoinProfile.value = null
  onlineJoinMachines.value = []
  onlineJoinGroups.value = []
  onlineJoinExistingRegistration.value = null
  onlineJoinPreference.value = null
  onlineJoinCommandId.value = null
  onlineJoinQueueId.value = null
  onlineJoinMachineConfigurationRevision.value = null
  onlineJoinResultRegistrationId.value = null
  onlineJoinTerminalApplied.value = false
  onlineJoinError.value = message
}

async function openOnlineJoin() {
  if (!onlineRegistrationAvailable.value) return
  if (!playerAccountSessionReady.value) await refreshLoggedInPlayerSession()
  const desiredAudience = playerAccount.value?.profile?.qq_number ? 'SELF' : 'OTHER'
  const canResumeCurrentResult = onlineJoinAudience.value === desiredAudience &&
    ['PENDING', 'REJECTED', 'UNKNOWN'].includes(onlineJoinStep.value)
  if (canResumeCurrentResult) {
    onlineJoinVisible.value = true
    return
  }
  resetOnlineJoin(desiredAudience)
  onlineJoinVisible.value = true
  if (desiredAudience === 'SELF') {
    onlineJoinQq.value = playerAccount.value.profile.qq_number
    onlineJoinStep.value = 'SELF_LOADING'
    queryOnlineProfile()
  }
}

function closeOnlineJoin() {
  onlineJoinClosingWarning.value = null
  onlineJoinVisible.value = false
}

function beginOtherOnlineJoin() {
  resetOnlineJoin('OTHER')
  onlineJoinVisible.value = true
}

function handleOnlineJoinQqInput(event) {
  onlineJoinQq.value = String(event.target.value || '').replace(/\D/g, '').slice(0, 12)
  onlineJoinError.value = ''
}

// Choosing a machine at which a new registration may not play before closing time asks first, as
// on the terminal.
function selectOnlineJoinMachine(machine) {
  if (!machine.available || onlineJoinLoading.value) return
  if (machine.id !== onlineJoinMachineId.value && onlineJoinNeedsClosingWarning(machine)) {
    onlineJoinClosingWarning.value = { machineId: machine.id, continuation: 'SELECT' }
    return
  }
  applyOnlineJoinMachine(machine)
}

// 仍然继续: the machine is not asked about again during this join, and what the warning held
// back goes on.
function confirmOnlineJoinClosingWarning() {
  const warning = onlineJoinClosingWarning.value
  if (!warning) return
  onlineJoinClosingWarning.value = null
  onlineJoinClosingAcknowledgedMachineIds.value = [
    ...onlineJoinClosingAcknowledgedMachineIds.value,
    warning.machineId
  ]
  if (warning.continuation === 'SUBMIT') {
    submitOnlineJoin()
    return
  }
  const machine = onlineJoinMachineOptions.value.find((candidate) => candidate.id === warning.machineId)
  if (machine?.available) {
    applyOnlineJoinMachine(machine)
    onlineJoinMachineCaption.value = '已改选'
  }
}

function applyOnlineJoinMachine(machine) {
  onlineJoinMachineId.value = machine.id
  onlineJoinPreference.value = machine.capacity === 1
    ? 'SOLO'
    : onlineJoinProfile.value?.defaultPreference === 'ASK_EVERY_TIME'
      ? null
      : onlineJoinProfile.value?.defaultPreference || null
  onlineJoinCommandId.value = null
  onlineJoinError.value = ''
}

function selectOnlineJoinPreference(preference) {
  onlineJoinPreference.value = preference
  if (preference !== 'SOLO') onlineJoinPassingAnswer.value = null
  onlineJoinCommandId.value = null
  onlineJoinError.value = ''
}

async function queryOnlineProfile() {
  if (!onlineRegistrationAvailable.value) {
    onlineJoinError.value = `${onlineRegistrationSummary.value}，请等待页面刷新后重试。`
    return
  }
  const qqNumber = normalizeQqNumber(onlineJoinQq.value)
  if (!qqNumber) {
    onlineJoinError.value = '请输入 5 至 12 位数字的 QQ 号。'
    return
  }
  onlineJoinLoading.value = true
  onlineJoinError.value = ''
  try {
    const response = await fetch(QUEUE_ONLINE_PROFILE_API_URL, {
      method: 'POST',
      cache: 'no-store',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: JSON.stringify({ qq: qqNumber })
    })
    const data = await readJsonResponse(response)
    const profile = normalizeOnlineProfile(data.profile)
    if (!profile) throw new Error('服务器返回的玩家资料不完整，请在现场终端检查资料。')
    onlineJoinProfile.value = profile
    onlineJoinQueueId.value = data.queue_id ?? data.queueId ?? queueId.value
    onlineJoinMachineConfigurationRevision.value = Math.max(
      1,
      toNonNegativeInteger(
        data.machine_configuration_revision ?? data.machineConfigurationRevision
      ) || machineConfigurationRevision.value
    )
    const remoteMachines = Array.isArray(data.machines)
      ? data.machines.map(normalizeOnlineMachine)
        .filter((machine) => SUPPORTED_MACHINE_IDS.includes(machine.id))
        .sort((first, second) => (
          SUPPORTED_MACHINE_IDS.indexOf(first.id) - SUPPORTED_MACHINE_IDS.indexOf(second.id)
        ))
      : []
    onlineJoinMachines.value = remoteMachines
    onlineJoinGroups.value = normalizeOnlineGroups(data, remoteMachines)
    onlineJoinExistingRegistration.value = data.existing_registration ??
      data.existingRegistration ?? null
    // The profile comes first, the machine after (join-flow-redesign-2026-12): the confirm page
    // selects one by the terminal's rule, and the preference follows it.
    preselectOnlineJoinMachine(profile)
    if (!selectedOnlineJoinMachine.value) {
      onlineJoinPreference.value = profile.defaultPreference === 'ASK_EVERY_TIME'
        ? null
        : profile.defaultPreference
    }
    onlineJoinStep.value = onlineJoinExistingRegistration.value ? 'EXISTING' : 'CONFIRM'
  } catch (error) {
    if (onlineJoinAudience.value === 'SELF' && onlineJoinStep.value === 'SELF_LOADING') {
      onlineJoinStep.value = 'SELF_ERROR'
    }
    onlineJoinError.value = error?.message || '暂时无法查询玩家资料，请稍后重试。'
  } finally {
    onlineJoinLoading.value = false
  }
}

function retryOwnOnlineJoin() {
  if (!playerAccount.value?.profile?.qq_number) {
    beginOtherOnlineJoin()
    return
  }
  onlineJoinAudience.value = 'SELF'
  onlineJoinQq.value = playerAccount.value.profile.qq_number
  onlineJoinError.value = ''
  onlineJoinStep.value = 'SELF_LOADING'
  queryOnlineProfile()
}

function backToOnlineLookup() {
  onlineJoinAudience.value = 'OTHER'
  onlineJoinStep.value = 'LOOKUP'
  onlineJoinProfile.value = null
  onlineJoinMachines.value = []
  onlineJoinGroups.value = []
  onlineJoinExistingRegistration.value = null
  onlineJoinPreference.value = null
  onlineJoinQueueId.value = null
  onlineJoinMachineConfigurationRevision.value = null
  onlineJoinCommandId.value = null
  onlineJoinResultRegistrationId.value = null
  onlineJoinTerminalApplied.value = false
  onlineJoinError.value = ''
}

function retryRejectedOnlineJoin() {
  if (onlineJoinAudience.value === 'SELF') {
    retryOwnOnlineJoin()
  } else {
    backToOnlineLookup()
  }
}

function playerGenderText(gender) {
  if (gender === 'MALE') return '♂'
  if (gender === 'FEMALE') return '♀'
  return '—'
}

function playerGenderLabel(gender) {
  if (gender === 'MALE') return '男'
  if (gender === 'FEMALE') return '女'
  return '不愿透露'
}

function profilePreferenceText(preference) {
  if (preference === 'SOLO') return '单人游玩'
  if (preference === 'OPEN_TO_JOIN') return '允许他人加入'
  return '每次询问'
}

function existingOnlineRegistrationText() {
  const existing = onlineJoinExistingRegistration.value
  if (!existing) return ''
  const machineId = existing.machine_id ?? existing.machineId
  const position = existing.position
  const positionIndex = existing.position_index ?? existing.positionIndex
  // Named as the page names it, where the page shows the registration at the same machine and
  // in the same kind of position: previews of the other machine of a pair take a number as well,
  // so the page's number can be higher than the server's, which counts the machine's own
  // positions (as in the account dialog; website review W4).
  const registrationId = existing.registration_id ?? existing.registrationId
  const location = registrationId
    ? registrationLocations.value.find(({ registration }) => (
      registration.registrationId === registrationId
    ))
    : null
  if (
    location &&
    location.machine.id === machineId &&
    (location.kind === 'PLAYING') === (position === 'PLAYING')
  ) return location.label
  if (position === 'PLAYING') return `游玩位置 ${machineId}`
  return `位置 ${machineId}${positionIndex || ''}`
}

function markOnlinePlayerAsSelf(registration = null, allowReplacementPrompt = true) {
  if (playerAccount.value) return true
  const profile = onlineJoinProfile.value
  const targetQueueId = onlineJoinQueueId.value || queueId.value
  if (!profile || !targetQueueId) return false
  const registrationId = registration?.registration_id ?? registration?.registrationId ?? ''
  const machineId = registration?.machine_id ?? registration?.machineId ?? onlineJoinMachineId.value
  const playerIdentity = {
    queueId: targetQueueId,
    registrationId,
    registrationIds: [registrationId].filter(Boolean),
    displayId: profile.nickname,
    qqNumber: profile.qqNumber,
    markedAt: Date.now(),
    machineId
  }
  const continuesExistingMark = !markedSelf.value || isSameMarkedPlayer(
    markedSelf.value,
    playerIdentity
  )
  if (!continuesExistingMark) {
    if (allowReplacementPrompt) pendingSelfRegistration.value = playerIdentity
    return false
  }
  persistMarkedSelf({
    ...playerIdentity,
    registrationIds: [registrationId, ...knownSelfRegistrationIds()].filter(Boolean)
  })
  showMachineGroup(machines.value.find((machine) => machine.id === machineId))
  return true
}

function openExistingOnlineRegistration(registration = null) {
  const registrationId = registration?.registration_id ?? registration?.registrationId ?? ''
  const location = registrationId
    ? registrationLocations.value.find(({ registration: candidate }) => (
      candidate.registrationId === registrationId
    ))
    : null

  // Anonymous self lookups retain the existing local marker behavior. A lookup
  // made for someone else must never turn that person's registration into ours.
  if (onlineJoinAudience.value === 'SELF' && !playerAccount.value &&
    !markOnlinePlayerAsSelf(registration)) {
    closeOnlineJoin()
    return
  }

  closeOnlineJoin()
  if (!location) {
    loadQueue(true)
    returnToHome()
    return
  }
  showMachineGroup(location.machine)
  // The player's own registration is 我的排队; anybody else's opens over the queue.
  if (
    isMarkedRegistration(location.registration) &&
    markedSelfLocation.value?.registration.registrationId === location.registration.registrationId
  ) {
    replacePage('mine')
    syncOwnDetail()
    return
  }
  returnToHome()
  openRegistration(
    location.machine,
    location.registration,
    location.label,
    location.kind === 'PLAYING' ? null : location.estimate,
    location.kind !== 'PLAYING' && location.estimateUncertain,
    location.registrations,
    location.commonPlayPreview,
    location.kind === 'PLAYING'
  )
}

function openActiveSelfDetail() {
  const location = markedSelfLocation.value
  if (!location) return
  showMachineGroup(location.machine)
  openRegistration(
    location.machine,
    location.registration,
    location.label,
    location.kind === 'PLAYING' ? null : location.estimate,
    location.kind !== 'PLAYING' && location.estimateUncertain,
    location.registrations,
    location.commonPlayPreview,
    location.kind === 'PLAYING'
  )
}

function scheduleOnlineCommandPoll() {
  if (!onlineJoinCommandId.value) return
  if (onlineCommandTimer) window.clearTimeout(onlineCommandTimer)
  onlineCommandTimer = window.setTimeout(pollOnlineJoinCommand, ONLINE_COMMAND_POLL_INTERVAL)
}

function findAppliedOnlineRegistration(command) {
  const resultRegistrationId = command?.result_registration_id ?? command?.resultRegistrationId
  if (resultRegistrationId) {
    return registrationLocations.value.find(({ registration }) => (
      registration.registrationId === resultRegistrationId
    )) || null
  }

  const profileNickname = normalizePlayerNickname(onlineJoinProfile.value?.nickname)
  if (!profileNickname) return null
  const targetMachineId = command?.payload?.machine_id ?? command?.payload?.machineId ??
    onlineJoinMachineId.value
  const matches = registrationLocations.value.filter(({ registration, machine }) => (
    machine.id === targetMachineId &&
    registration.onlineRegistrationPendingCheckIn &&
    normalizePlayerNickname(registration.displayId) === profileNickname
  ))
  return matches.length === 1 ? matches[0] : null
}

async function pollOnlineJoinCommand() {
  const commandId = onlineJoinCommandId.value
  if (!commandId) return
  try {
    const response = await fetchWithTimeout(`${QUEUE_ONLINE_COMMAND_API_BASE}/${encodeURIComponent(commandId)}`, {
      cache: 'no-store',
      headers: { Accept: 'application/json' }
    })
    const command = await readJsonResponse(response)
    if (commandId !== onlineJoinCommandId.value) return
    onlineJoinPollFailures = 0
    onlineJoinConfirming.value = false
    if (command.status === 'PENDING') {
      scheduleOnlineCommandPoll()
      return
    }
    if (command.status === 'APPLIED') {
      onlineJoinTerminalApplied.value = true
      const appliedLocation = findAppliedOnlineRegistration(command)
      const resultRegistrationId = command?.result_registration_id ?? command?.resultRegistrationId
      onlineJoinResultRegistrationId.value = resultRegistrationId || null
      onlineJoinResultDetail.value = command.result_detail || '线上登记已经加入等待顺序。'
      onlineJoinStep.value = 'SUCCESS'
      showMachineGroup(machines.value.find((machine) => machine.id === onlineJoinMachineId.value))
      markOnlinePlayerAsSelf(
        appliedLocation?.registration || { registrationId: resultRegistrationId || '' },
        false
      )
      onlineJoinCommandId.value = null
      loadQueue(true)
      return
    }
    onlineJoinTerminalApplied.value = false
    onlineJoinResultRegistrationId.value = null
    onlineJoinResultDetail.value = command.result_detail || '现场终端没有执行这次线上登记。'
    onlineJoinCommandId.value = null
    onlineJoinStep.value = 'REJECTED'
  } catch (error) {
    if (commandId !== onlineJoinCommandId.value) return
    if (!isConnectionLost(error)) {
      scheduleOnlineCommandPoll()
      return
    }
    // The reading got no answer: the dialog says the result is being confirmed, and the reading
    // is made again, a little later each time, at once when the browser is online again or the
    // page is shown again (website review W-L7).
    onlineJoinPollFailures += 1
    onlineJoinConfirming.value = true
    if (onlineCommandTimer) window.clearTimeout(onlineCommandTimer)
    onlineCommandTimer = null
    await waitForConnection(retryDelay(onlineJoinPollFailures))
    if (commandId === onlineJoinCommandId.value && !onlineCommandTimer) pollOnlineJoinCommand()
  }
}

async function submitOnlineJoin() {
  if (!onlineRegistrationAvailable.value) {
    onlineJoinError.value = `${onlineRegistrationSummary.value}，请等待页面刷新后重试。`
    return
  }
  const profile = onlineJoinProfile.value
  const machine = selectedOnlineJoinMachine.value
  if (!profile || !machine?.available) {
    onlineJoinError.value = '所选机台当前不能接收新的登记，请重新查询。'
    return
  }
  if (
    !onlineJoinQueueId.value ||
    !onlineJoinMachineConfigurationRevision.value
  ) {
    invalidateOnlineJoinConfirmation('登记确认信息已经失效，请重新查询玩家资料后再提交。')
    return
  }
  if (
    queueId.value !== onlineJoinQueueId.value ||
    machineConfigurationRevision.value !== onlineJoinMachineConfigurationRevision.value
  ) {
    invalidateOnlineJoinConfirmation('现场队列或机台配置已更新，请重新查询玩家资料后再提交。')
    return
  }
  const currentMachine = machines.value.find((candidate) => candidate.id === machine.id)
  if (!currentMachine || currentMachine.stableId !== machine.stableId) {
    invalidateOnlineJoinConfirmation('所选机台已经变化，请重新查询玩家资料后再提交。')
    return
  }
  const preference = machine.capacity === 1
    ? 'SOLO'
    : onlineJoinNeedsPreference.value
    ? onlineJoinPreference.value
    : machine.capacity === 1
      ? 'SOLO'
      : profile.defaultPreference
  if (!['SOLO', 'OPEN_TO_JOIN'].includes(preference)) {
    onlineJoinError.value = '请选择本次游玩偏好。'
    return
  }
  // The machine chosen for the player when the dialog opened was never asked about.
  if (onlineJoinNeedsClosingWarning(machine)) {
    onlineJoinClosingWarning.value = { machineId: machine.id, continuation: 'SUBMIT' }
    return
  }
  const requestId = onlineJoinCommandId.value || createRequestId()
  onlineJoinCommandId.value = requestId
  const requestPayload = {
    request_id: requestId,
    qq: profile.qqNumber,
    machine_id: machine.id,
    preference,
    expected_queue_id: onlineJoinQueueId.value,
    expected_machine_configuration_revision: onlineJoinMachineConfigurationRevision.value,
    expected_machine_stable_id: machine.stableId
  }
  // The tick box belongs to this registration alone. It is sent only where it was offered.
  if (onlineJoinPairedMachine.value) {
    requestPayload.also_queues_at_paired_machine = onlineJoinPairedTick.value
  }
  // Sent, ticked or not, wherever the box was offered: the terminal then remembers the answer
  // for the profile. The box is offered only where the terminal knows the choice.
  if (preference === 'SOLO' && onlineJoinPassingAvailable.value) {
    requestPayload.allows_passing = onlineJoinPassing.value
  }
  await deliverOnlineJoin(requestId, requestPayload)
}

// Sends the online registration and follows it. A request that gets no answer is sent again
// unchanged, with the same request_id, so that the server returns the command it already holds
// instead of creating a second registration; meanwhile the dialog says the result is being
// confirmed, and when the server stays out of reach it says the result is unknown and offers
// 重新提交, which sends the same request once more (website review W-L7).
async function deliverOnlineJoin(requestId, requestPayload, resending = false) {
  onlineJoinTerminalApplied.value = false
  onlineJoinConfirming.value = resending
  onlineJoinLoading.value = true
  onlineJoinError.value = ''
  const following = () => onlineJoinCommandId.value === requestId
  const sendRequest = (payload) => {
    onlineJoinPendingRequest = { requestId, payload }
    return retryWhileConnectionLost(async () => readJsonResponse(await fetchWithTimeout(QUEUE_ONLINE_JOIN_API_URL, {
      method: 'POST',
      cache: 'no-store',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    })), {
      isActive: following,
      onConnectionLost: () => {
        onlineJoinConfirming.value = true
        onlineJoinStep.value = 'PENDING'
      }
    })
  }
  try {
    let command
    try {
      command = await sendRequest(requestPayload)
    } catch (error) {
      if (
        error?.status !== 400 ||
        error?.message !== '请求包含不支持的线上登记字段'
      ) throw error
      const { expected_machine_stable_id: _ignored, ...legacyPayload } = requestPayload
      command = await sendRequest(legacyPayload)
    }
    if (!following()) return
    onlineJoinConfirming.value = false
    onlineJoinPollFailures = 0
    onlineJoinCommandId.value = command.command_id || requestId
    onlineJoinStep.value = 'PENDING'
    if (command.status === 'APPLIED' || command.status === 'REJECTED') {
      await pollOnlineJoinCommand()
    } else {
      scheduleOnlineCommandPoll()
    }
  } catch (error) {
    if (!following()) return
    onlineJoinConfirming.value = false
    if (isConnectionLost(error)) {
      // The registration may have been created.
      onlineJoinStep.value = 'UNKNOWN'
      return
    }
    // The server answered and refused the request: the confirmation is shown again.
    if (['PENDING', 'UNKNOWN'].includes(onlineJoinStep.value)) onlineJoinStep.value = 'CONFIRM'
    if (error?.code === 'QUEUE_CONTEXT_CHANGED') {
      invalidateOnlineJoinConfirmation(
        error?.message || '现场队列或机台配置已更新，请重新查询玩家资料后再提交。'
      )
    } else {
      onlineJoinError.value = error?.message || '线上登记暂时无法提交，请稍后重试。'
    }
  } finally {
    onlineJoinLoading.value = false
  }
}

// 重新提交 when the result is unknown: the same request, with the same request_id.
function resendOnlineJoin() {
  const pending = onlineJoinPendingRequest
  if (!pending || pending.requestId !== onlineJoinCommandId.value || onlineJoinLoading.value) return
  onlineJoinStep.value = 'PENDING'
  deliverOnlineJoin(pending.requestId, pending.payload, true)
}

// ================================================================ 1.2.0 pages
// The website drawn again after the terminal (docs/plans/web-redesign-2026-12.md, mockups
// docs/mockups/web-*-2026-12.html): the queue is the home page; the own registration and its
// operations, 加入排队, the player account, the operation log and 机厅与系统 are full pages
// (pageRoute.js); read-only details and last confirmations stay dialogs.
const PAGE_NAMES = ['home', 'mine', 'join', 'account', 'log', 'venue', 'install', 'scan']
const knownPage = computed(() => PAGE_NAMES.includes(pageRoute.name))
// Every page but the queue has the white background of the terminal's pages; 扫码 is the camera.
const pageIsWhite = computed(() => knownPage.value && !['home', 'scan'].includes(pageRoute.name))
const moreMenuOpen = ref(false)
const moreMenuPosition = ref({ top: '64px', right: '14px' })
const myCardElement = ref(null)
const myCardVisible = ref(true)
const joinUnavailableVisible = ref(false)
const alreadyQueuedVisible = ref(false)
// The machine whose details opened 加入排队; the confirm page selects it first.
const onlineJoinPresetMachineId = ref('')
// Why the confirm page selected its machine, as the terminal writes it under 机台.
const onlineJoinMachineCaption = ref('')
// A newer version of the website is waiting (the service worker, pwa.js).
const siteUpdateAvailable = siteUpdateWaiting
let myCardObserver = null

const accountInitial = computed(() => (
  Array.from(String(playerAccount.value?.profile?.nickname || '').trim())[0] || '玩'
))

// The terminal's top bar sentence: 2 台机台·当前共 15 份登记.
const topCountLine = computed(() => (
  `${machines.value.length} 台机台·当前共 ${totalRegistrationCount.value} 份登记`
))

const latestFeedback = computed(() => operationFeedback.value[0] || null)

function feedbackTone(item) {
  if (item.kind === 'success') return 'success'
  if (item.kind === 'pending') return 'blue'
  return 'warn'
}

function groupSummary(group) {
  const count = group.machines.reduce((sum, machine) => sum + machine.registrationCount, 0)
  return `机台 ${group.machines.map((machine) => machine.id).join('、')}·${count} 份登记`
}

// The configured name splits into the remark, shown in grey, and the machine: 左侧·机台 A.
function machineRemark(machine) {
  const index = machine.name.lastIndexOf('·')
  return index > 0 ? machine.name.slice(0, index) : ''
}

function machineShortName(machine) {
  const index = machine.name.lastIndexOf('·')
  return index > 0 ? machine.name.slice(index + 1) : machine.name
}

// The colour of a registration tile, as the terminal's registration blocks: green for an online
// registration not checked in, orange for 暂缓/轮空/暂时离开, deep yellow for a no-show record,
// blue lines for one that may move or let others pass.
function tileKind(registration, machine) {
  const tone = registrationTone(registration)
  if (tone === 'online') return 'online'
  if (tone === 'absence') return 'absence'
  if (tone === 'warning') return 'noshow'
  if (registrationIsAnnounced(registration, machine) || registrationPassingText(registration, machine)) return 'moves'
  return 'plain'
}

function machineNewWaitText(machine) {
  if (snapshotStale.value || !terminalOnline.value || !machine.operational || !machine.synced) return ''
  if (businessHoursClosingGrace.value || machine.newRegistrationWaitMinutes === null) return ''
  return newRegistrationWaitText(machine.newRegistrationWaitMinutes)
}

function machineCountLine(machine) {
  if (machine.synced && !machine.operational) {
    const waiting = machine.waitingPositions.filter((position) => position.registrations.length).length
    const head = machine.registrationCount > 0
      ? `${waiting} 个等待位置·${machine.registrationCount} 份登记`
      : '当前没有登记'
    return formatMiddleDots(`${head}·停止原因：${stopReasonLabel(machine.stopReason, machine.stopReasonDetail)}`)
  }
  return machineSummary(machine)
}

// What QueueMachineCard reads of the page; the wording stays here.
const machineCardText = {
  playingStatus: (machine) => queuePlayingStatus(machine, terminalOnline.value, currentTime.value),
  playingOvertime: (machine) => playingOvertime(machine),
  positionLabel: (machine, position, index) => positionLabel(machine, position, index),
  // Times are not shown while the queue is out of date (the notice above says so).
  positionRight: (machine, position) => (
    snapshotStale.value || !terminalOnline.value || !position.registrations.length
      ? ''
      : positionEstimateText(position.estimatedWaitMinutes, position.registrations, machine, position.estimatedWaitUncertain)
  ),
  registrationLabel: (registration, machine) => registrationLabel(registration, machine),
  tileKind,
  isSelf: (registration) => isMarkedRegistration(registration),
  isNew: () => false,
  previewState: (preview) => pairedPreviewTileState(preview),
  countLine: machineCountLine,
  newWaitText: machineNewWaitText,
  closingGrace: () => businessHoursClosingGrace.value,
  closingSoon: () => businessHoursClosingSoon.value && !businessHoursClosingGrace.value
}

// 扫码 (docs/mockups/web-scan-2026-12.html): the button beside 登录, 扫码签到 on 我的排队 and the
// row of 加入排队 open the same page; a code read there opens in this page (QueueScanPage.vue).
function openScan() {
  moreMenuOpen.value = false
  openPage('scan')
}

// The row under 也可以 on 加入排队, in the words of the player app's join choice (JoinSheets.kt):
// a player already at the venue joins by scanning, without checking in.
const SCAN_JOIN_ROW = {
  title: '扫描现场终端上的二维码',
  text: '扫描现场终端首页的二维码后，在手机上选择机台。提交成功后无需签到。'
}

function runMyCardAction() {
  if (myCard.value?.action === SCAN_CHECK_IN_ACTION) openScan()
  else clearMarkedSelf()
}

function toggleMoreMenu(event) {
  if (moreMenuOpen.value) {
    moreMenuOpen.value = false
    return
  }
  const rect = event.currentTarget.getBoundingClientRect()
  moreMenuPosition.value = {
    top: `${Math.round(rect.bottom + 6)}px`,
    right: `${Math.max(8, Math.round(window.innerWidth - rect.right))}px`
  }
  moreMenuOpen.value = true
}

// ---------------------------------------------------------------- 我的排队
// Where the own registration is, in the card's words: 右侧·机台 B·位置 B1.
function selfPlaceText(location) {
  return compactMiddleDots(location.label).replace('·固定组合', '')
}

// The wait of the own registration, as its details count it.
function selfWaitText(location) {
  if (location.kind === 'PLAYING') return ''
  const positionUpper = location.estimateUpper ?? null
  const estimate = registrationWaitEstimate(location.registration, location.estimate, location.estimateUncertain, positionUpper)
  return positionEstimateText(estimate.minutes, location.registrations, location.machine, estimate.uncertain)
}

// The colours of the card and the status block (web-frame-2026-12.html): blue as usual, green
// for an online registration not checked in, orange for 暂缓/轮空/暂时离开, deep yellow for a
// stopped machine, white when not in the queue or waiting for an update.
function selfTone(location) {
  if (!terminalOnline.value || !location) return 'gray'
  if (!location.machine.operational) return 'warn'
  const registration = location.registration
  if (registration.onlineRegistrationPendingCheckIn) return 'green'
  if (registration.temporarilyAway || registration.skipsOneTurn || registration.deferredOnce) return 'orange'
  return 'blue'
}

// The state of the own registration: its title, the wait where the title is not the wait,
// and the place. Only 游玩中, 暂时离开 and a stopped machine show no time, as on the terminal.
function selfSummary(location) {
  const registration = location.registration
  const tone = selfTone(location)
  const place = selfPlaceText(location)
  const machinePlace = `${location.machine.name}·${place}`
  if (!terminalOnline.value) {
    return { tone, title: '队列状态等待更新', wait: '', place: machinePlace, placeShort: place }
  }
  if (!location.machine.operational) {
    return { tone, title: `${location.machine.name} 已停止使用`, wait: '', place: place, placeShort: place }
  }
  const wait = selfWaitText(location)
  if (registration.temporarilyAway) {
    const skipped = registration.temporaryAwaySkippedTurns
    return {
      tone,
      title: '当前处于暂时离开状态',
      wait: '',
      place: skipped > 0 ? `${machinePlace}·已轮空 ${skipped} 次` : machinePlace,
      placeShort: place
    }
  }
  if (location.kind === 'PLAYING') {
    return { tone, title: '现在轮到本人游玩', wait: '', place: machinePlace, placeShort: place }
  }
  const special = registration.onlineRegistrationPendingCheckIn
    ? '线上登记仍待现场签到'
    : registration.skipsOneTurn
      ? '将轮空一次'
      : registration.deferredOnce ? '将暂缓一次' : ''
  return special
    ? { tone, title: special, wait, place: machinePlace, placeShort: place }
    : { tone, title: wait, wait: '', place: machinePlace, placeShort: place }
}

const MARKED_SELF_ACTION = '取消标记'
const SCAN_CHECK_IN_ACTION = '扫码签到'
const MARKED_SELF_FOOT = '标记仅保存在此浏览器中。'
const MARKED_SELF_SESSION_FOOT = '标记仅在本次浏览期间保留。'
// How long the outcome of a registration that left the queue stays on the card of a signed-in
// player; afterwards the card is gone, as for a player who never joined.
const SELF_OUTCOME_SHOWN_MS = 30 * 60 * 1000

const myCard = computed(() => {
  if (!hasSnapshot.value) return null
  const location = markedSelfLocation.value
  const marked = !accountSessionActive.value && Boolean(markedSelf.value)
  const markedFoot = selfStorageAvailable.value ? MARKED_SELF_FOOT : MARKED_SELF_SESSION_FOOT
  if (location) {
    const summary = selfSummary(location)
    const registration = location.registration
    const lines = [summary.wait, summary.place].filter(Boolean)
    let footStrong = ''
    let foot = marked ? markedFoot : ''
    let action = marked ? MARKED_SELF_ACTION : ''
    if (!terminalOnline.value) {
      foot = markedSelfStatusDetail()
    } else if (!location.machine.operational) {
      foot = `停止原因：${stopReasonLabel(location.machine.stopReason, location.machine.stopReasonDetail)}。登记顺序仍然保留。`
    } else if (registration.onlineRegistrationPendingCheckIn) {
      footStrong = `须在 ${onlineCheckIn.value.minutes} 分钟内、轮到游玩之前完成签到。`
      foot = onlineCheckInHow(onlineCheckIn.value, accountSessionActive.value)
      // 扫码签到 opens the scan page (docs/mockups/web-scan-2026-12.html); a marked registration
      // still has 取消标记为自己 on its own page.
      action = SCAN_CHECK_IN_ACTION
    }
    return {
      tone: summary.tone,
      name: registration.displayId,
      title: summary.title,
      lines,
      place: summary.placeShort,
      footStrong,
      foot,
      action,
      opens: true
    }
  }
  // Not in the queue: a marked registration says what became of it; a signed-in player sees a
  // card only while something has just happened to the registration.
  if (markedSelfAmbiguous.value) {
    return {
      tone: 'gray',
      name: accountSessionActive.value ? playerAccount.value?.profile?.nickname || '玩家账户' : markedSelf.value?.displayId || '',
      title: markedSelfStatusTitle(),
      lines: [],
      foot: markedSelfStatusDetail(),
      action: marked ? '取消标记' : '',
      opens: false
    }
  }
  if (accountSessionActive.value) {
    const event = markedSelfLastEvent.value
    const at = parseDate(event?.occurredAt)
    if (!event || !at || currentTime.value - at.getTime() > SELF_OUTCOME_SHOWN_MS) return null
    return {
      tone: 'gray',
      name: playerAccount.value?.profile?.nickname || '',
      title: eventOutcomeTitle(event),
      lines: [],
      foot: event.detail,
      action: '',
      opens: false
    }
  }
  if (!markedSelf.value) return null
  return {
    tone: 'gray',
    name: markedSelf.value.displayId,
    title: markedSelfStatusTitle(),
    lines: [],
    foot: markedSelf.value.queueId !== queueId.value
      ? '使用相同昵称加入当前队列后，位置和预计时间会自动恢复更新。'
      : '使用相同昵称再次加入排队后，位置和预计时间会自动恢复更新。',
    action: '取消标记',
    opens: false
  }
})

// The card turns into the bar at the bottom once it has scrolled out of sight.
watch(myCardElement, (element) => {
  if (myCardObserver) myCardObserver.disconnect()
  myCardObserver = null
  myCardVisible.value = true
  if (!element || typeof IntersectionObserver === 'undefined') return
  myCardObserver = new IntersectionObserver(([entry]) => {
    myCardVisible.value = entry.isIntersecting || entry.boundingClientRect.top > 0
  })
  myCardObserver.observe(element)
})

function openOwnRegistrationDetail(location, preserveAction = false) {
  openRegistration(
    location.machine,
    location.registration,
    selfPlaceText(location),
    location.kind === 'PLAYING' ? null : location.estimate,
    location.kind !== 'PLAYING' && location.estimateUncertain,
    location.registrations,
    location.commonPlayPreview,
    location.kind === 'PLAYING',
    preserveAction
  )
}

// The page 我的排队 shows the own registration as selectedDetail, so that the operations of the
// details (requestDetailAction and the rest) work on it unchanged; 查看日志 turns it into the
// registration's log, as the details did.
function syncOwnDetail() {
  if (pageRoute.name !== 'mine') return
  const location = markedSelfLocation.value
  if (!location) return
  const detail = selectedDetail.value
  const same = detail?.registration?.registrationId === location.registration.registrationId
  if (pageRoute.segments[1] === 'log') {
    if (same && detail.kind === 'registrationLog') return
    openOwnRegistrationDetail(location)
    openRegistrationLog()
    return
  }
  if (same && detail.kind === 'registration') return
  openOwnRegistrationDetail(location, Boolean(pageRoute.segments[1]))
}

function openOwnRegistration() {
  const location = markedSelfLocation.value
  if (!location) return
  moreMenuOpen.value = false
  showMachineGroup(location.machine)
  if (pageRoute.name === 'mine') {
    replacePage('mine')
    syncOwnDetail()
    return
  }
  openPage('mine')
}

// Whether [registration] is the one 我的排队 shows.
function isOwnLocation(registration) {
  return Boolean(
    registration?.registrationId && isMarkedRegistration(registration) &&
    markedSelfLocation.value?.registration.registrationId === registration.registrationId
  )
}

// A tile of the own registration opens 我的排队; any other opens its details over the queue.
function openTile({ machine, registration, position = null, index = 0, playing = false }) {
  if (isOwnLocation(registration)) {
    openOwnRegistration()
    return
  }
  if (playing) {
    openRegistration(machine, registration, `游玩位置 ${machine.id}`, null, false, machine.playing, null, true)
    return
  }
  openRegistration(
    machine,
    registration,
    `位置 ${machine.id}${index + 1}`,
    position.estimatedWaitMinutes,
    position.estimatedWaitUncertain,
    position.registrations,
    position.commonPlayPreview
  )
}

// 标记为自己 in the details of a registration: the registration becomes 我的排队 at once.
function markAndOpenOwn(registration) {
  requestMarkAsSelf(registration)
  if (!pendingSelfRegistration.value) openOwnRegistration()
}

const ownDetail = computed(() => {
  const detail = selectedDetail.value
  if (pageRoute.name !== 'mine' || !detail) return null
  if (!['registration', 'registrationLog'].includes(detail.kind)) return null
  return isMarkedRegistration(detail.registration) ? detail : null
})

// The details over the queue never show the own registration: its tile opens 我的排队.
const isOwnDetail = computed(() => {
  const detail = selectedDetail.value
  return Boolean(detail && ['registration', 'registrationLog'].includes(detail.kind) &&
    isMarkedRegistration(detail.registration))
})

const ownAccountRegistration = computed(() => (
  ownDetail.value && accountSessionActive.value
    ? accountQueueRegistrationFor(ownDetail.value.registration)
    : null
))

// The status block of 我的排队 (web-operations-2026-12.html): the title, then the time and the
// place in one line, then what the terminal says of the state, with the bold part set apart.
const ownStatus = computed(() => {
  const location = markedSelfLocation.value
  if (!ownDetail.value || !location) return { tone: 'gray', title: '', line: '', parts: null }
  const summary = selfSummary(location)
  const registration = location.registration
  const special = !terminalOnline.value || !location.machine.operational ||
    registration.onlineRegistrationPendingCheckIn || registration.temporarilyAway ||
    registration.skipsOneTurn || registration.deferredOnce
  // “当前没有共同游玩的登记” only where the registration lets others join.
  const partner = special || (registration.preference === 'SOLO' && !location.registrations.some((other) => (
    other.registrationId !== registration.registrationId
  ))) ? '' : markedSelfPartnerText.value
  const line = [summary.wait, summary.place, partner].filter(Boolean).join('·')
  const parts = special
    ? markedSelfStatusParts()
    : accountPairedQueueStatusParts(ownAccountRegistration.value)
  return {
    tone: summary.tone,
    title: summary.title,
    line: formatMiddleDots(line),
    parts: parts && (parts.before || parts.highlighted || parts.after) ? parts : null
  }
})

// The round buttons of 我的排队, in the order of the terminal's registration menu.
const ownOperations = computed(() => {
  const registration = ownAccountRegistration.value
  if (!registration) return []
  const reason = (mode) => Boolean(detailActionUnavailableReason(registration, mode))
  const operations = []
  if (!registration.online_registration_pending_check_in) {
    if (registration.machine_capacity > 1 || accountPairedMachineName(registration)) {
      // The current preference in grey under the name, so that the button says what it changes
      // (maintainer, 2026-12-05: “更改游玩偏好 单人游玩”); the same on the terminal and the app.
      operations.push({
        key: 'preference',
        icon: 'change-preference',
        label: '更改游玩偏好',
        sub: preferenceLabel(ownDetail.value.registration),
        off: reason('preference'),
        run: openOwnPreference
      })
    }
    if (registration.position !== 'PLAYING') {
      const others = detailOtherMachines(registration)
      operations.push({
        key: 'transfer',
        icon: 'transfer',
        label: '转至',
        second: others.length === 1 ? others[0].name : '其他机台',
        off: Boolean(detailTransferUnavailableReason(registration)),
        run: openOwnTransfer
      })
    }
    const cancel = registration.deferred_once
      ? ['cancel_defer', '取消暂缓一次']
      : registration.skips_one_turn
        ? ['cancel_skip_one_turn', '取消轮空一次']
        : registration.temporarily_away ? ['cancel_temporary_leave', '取消暂时离开'] : null
    if (cancel) {
      operations.push({
        key: cancel[0],
        icon: 'postpone',
        label: cancel[1],
        off: reason(cancel[0]),
        run: () => {
          cancelDetailPostponement(cancel[0])
          afterOwnSubmit()
        }
      })
    } else if (registration.position !== 'PLAYING') {
      operations.push({ key: 'postpone', icon: 'postpone', label: '延后游玩', off: reason('postpone'), run: openOwnPostpone })
    }
  }
  operations.push({
    key: 'leave',
    icon: 'leave-queue',
    label: '退出排队',
    danger: true,
    off: reason('leave'),
    run: () => requestDetailAction('leave')
  })
  return operations
})

// Why the buttons are grey, under them, as the terminal says it (现场终端暂时离线……).
const ownOperationsReason = computed(() => {
  const registration = ownAccountRegistration.value
  if (!registration || detailActionError.value) return ''
  if (registration.machine_operational === false) return STOPPED_MACHINE_ACTION_NOTICE
  return detailActionUnavailableReason(registration, 'leave')
})

// The progress line while a command on the own registration runs.
const ownRunNotice = computed(() => {
  const run = queueCommandRun.value
  const registrationId = ownDetail.value?.registration.registrationId
  return run && registrationId && run.registrationId === registrationId ? detailActionNoticeText.value : ''
})

const ownPostponeCards = computed(() => {
  const registration = ownAccountRegistration.value
  if (!registration) return []
  return postponeChoiceCards(
    playerAccountQueueState.value?.queue?.queue_rules,
    (mode) => detailActionUnavailableReason(registration, mode)
  )
})

function openOwnPreference() {
  const registration = ownAccountRegistration.value
  if (!registration) return
  openDetailPreferenceAction(registration)
  if (detailActionMode.value === 'preference') openPage('mine/preference')
}

function openOwnTransfer() {
  const registration = ownAccountRegistration.value
  if (!registration) return
  requestDetailTransfer(registration)
  // With one other machine the confirmation opens at once over 我的排队.
  if (detailActionMode.value === 'transfer' && !detailActionTargetMachineId.value) openPage('mine/transfer')
}

function openOwnPostpone() {
  requestDetailAction('postpone')
  if (detailActionMode.value === 'postpone') openPage('mine/postpone')
}

function openOwnRename() {
  requestDetailAction('rename')
  if (detailActionMode.value === 'rename') openPage('mine/rename')
}

function openFriendPair() {
  const registration = ownAccountRegistration.value
  if (!registration) return
  const entry = detailFriendPairEntry(registration)
  if (entry.reason) {
    detailActionError.value = entry.reason
    return
  }
  requestDetailFriendPair(registration)
  if (detailActionMode.value === 'friend_pair') openPage('mine/friend')
}

function chooseOwnTransferTarget(row) {
  if (row.reason) {
    detailActionError.value = row.reason
    return
  }
  detailActionError.value = ''
  chooseDetailTransferTarget(row)
}

function confirmOwnPreferenceChange() {
  const registration = ownAccountRegistration.value
  if (!registration || detailPreferenceChangeIsEmpty(registration)) return
  confirmDetailPreferenceChange(registration)
  afterOwnSubmit()
}

// Once a command has been sent the operation is done here: back to 我的排队, where the progress
// line and then the result banner tell how it went. A refused one stays, saying why.
function afterOwnSubmit() {
  if (!detailActionSubmitting.value) return
  detailActionMode.value = null
  detailActionTargetMachineId.value = ''
  if (pageRoute.name !== 'mine' || !pageRoute.segments[1]) return
  // 与朋友共同游玩 lies two pages above 我的排队 (更改游玩偏好 › 与朋友共同游玩).
  const steps = pageRoute.segments[1] === 'friend' ? 2 : 1
  if ((Number(window.history.state?.maimaiQDepth) || 0) >= steps) window.history.go(-steps)
  else replacePage('mine')
}

const friendPairFlow = ref(null)

// ← 返回 of 我的排队 and its pages: back as the browser goes; the confirmation of 与朋友共同游玩
// first goes back to its list.
function ownPageBack() {
  const sub = pageRoute.segments[1] || ''
  if (sub === 'friend' && friendPairFlow.value?.goBack()) return
  leavePage(sub === 'friend' ? 'mine/preference' : sub ? 'mine' : '')
}

// The last confirmation of an operation, a dialog over its page as on the terminal.
const ownConfirmation = computed(() => {
  const registration = ownAccountRegistration.value
  const mode = detailActionMode.value
  if (!registration || !mode) return null
  if (mode === 'leave' || POSTPONE_CONFIRMATION_MODES.includes(mode)) {
    const prompt = detailActionPrompt(registration, mode)
    if (!prompt) return null
    return {
      title: prompt.title,
      icon: mode === 'leave' ? 'leave-queue' : null,
      lines: [prompt.detail],
      limit: prompt.limitNotice || '',
      note: prompt.note || '',
      confirm: prompt.confirm,
      danger: mode === 'leave',
      run: () => {
        submitDetailQueueAction(registration, prompt.operation, prompt.extra || {})
        afterOwnSubmit()
      }
    }
  }
  if (mode === 'transfer' && detailActionTargetMachineId.value) {
    const prompt = detailTransferPrompt(registration)
    if (!prompt) return null
    return {
      title: prompt.title,
      icon: 'transfer',
      lines: prompt.details.slice(0, 1),
      warning: prompt.warning,
      afterLines: prompt.details.slice(1),
      reason: detailTransferTargetReason(registration),
      confirm: prompt.confirm || '确认转至其他机台',
      run: () => {
        submitDetailTransfer(registration)
        afterOwnSubmit()
      }
    }
  }
  if (mode === 'release_pair') {
    const prompt = detailReleasePairPrompt(registration)
    return {
      title: prompt.title,
      icon: 'dissolve-pair',
      lines: [prompt.detail],
      confirm: prompt.confirm,
      run: () => {
        submitDetailPreferenceChange(registration)
        afterOwnSubmit()
      }
    }
  }
  return null
})

function cancelOwnConfirmation() {
  const mode = detailActionMode.value
  detailActionError.value = ''
  if (POSTPONE_CONFIRMATION_MODES.includes(mode)) detailActionMode.value = 'postpone'
  else if (mode === 'release_pair') detailActionMode.value = 'preference'
  else if (mode === 'transfer' && pageRoute.segments[1] === 'transfer') detailActionTargetMachineId.value = ''
  else {
    detailActionMode.value = null
    detailActionTargetMachineId.value = ''
  }
}

// The mode each page of an operation belongs to; a page reached without it (the browser's
// forward button, a link) goes back to 我的排队.
const OWN_PAGE_MODES = {
  preference: ['preference', 'release_pair'],
  transfer: ['transfer'],
  postpone: ['postpone', ...POSTPONE_CONFIRMATION_MODES],
  rename: ['rename'],
  friend: ['friend_pair'],
  log: [null]
}

watch(() => pageRoute.path, (path, previousPath = '') => {
  moreMenuOpen.value = false
  const [name, sub = ''] = pageRoute.segments
  const [previousName, previousSub = ''] = String(previousPath).split('/')
  onlineJoinVisible.value = name === 'join'
  if (name !== 'join') onlineJoinClosingWarning.value = null
  playerAccountDialogVisible.value = name === 'account'
  if (name === 'mine') {
    if (previousName === 'mine' && previousSub !== sub && !sub) {
      // Back from an operation: nothing of it stays open.
      detailActionMode.value = null
      detailActionTargetMachineId.value = ''
      detailActionError.value = ''
    }
    // Back from 与朋友共同游玩 to 更改游玩偏好, with the choices kept.
    if (sub === 'preference' && previousSub === 'friend' && detailActionMode.value === 'friend_pair') {
      detailActionMode.value = 'preference'
    }
    syncOwnDetail()
    // Reached without its entry (the browser's forward button): back to 我的排队, the entry
    // before it, rather than a second entry of 我的排队.
    if (sub && OWN_PAGE_MODES[sub] && !OWN_PAGE_MODES[sub].includes(detailActionMode.value) && sub !== 'log') {
      leavePage('mine')
    }
    return
  }
  // An address of no page shows the queue as the queue.
  if (!knownPage.value) {
    replacePage('')
    return
  }
  // Signed in on the account page from 加入排队: the join starts again with the own profile.
  if (name === 'join' && previousName === 'account' && accountSessionActive.value &&
    onlineJoinAudience.value === 'OTHER' && onlineJoinStep.value === 'LOOKUP') {
    openOnlineJoin()
  }
  if (previousName === 'mine' && isOwnDetail.value) closeDetail()
  if (name === 'log' && previousName !== 'log') loadCurrentLogs(true)
  if (name === 'venue' && previousName !== 'venue') {
    loadClientVersions()
    loadMobileDownload()
  }
})

watch(markedSelfLocation, () => {
  if (pageRoute.name === 'mine') syncOwnDetail()
})

// ---------------------------------------------------------------- 加入排队
function startJoin(machine = null) {
  moreMenuOpen.value = false
  if (!onlineRegistrationAvailable.value) {
    closeDetail()
    joinUnavailableVisible.value = true
    return
  }
  // A signed-in player already in the queue is told so first, as the terminal does.
  if (accountSessionActive.value && markedSelfLocation.value) {
    closeDetail()
    alreadyQueuedVisible.value = true
    return
  }
  onlineJoinPresetMachineId.value = machine?.id || ''
  closeDetail()
  openPage('join')
  openOnlineJoin()
}

const alreadyQueuedText = computed(() => {
  const location = markedSelfLocation.value
  if (!location) return ''
  return `这名玩家已经有一份有效登记，不能重复加入。“${location.registration.displayId}”当前在 ${location.machine.name} 的${selfPlaceText(location)}。`
})

function alreadyQueuedForOther() {
  alreadyQueuedVisible.value = false
  onlineJoinPresetMachineId.value = ''
  openPage('join')
  beginOtherOnlineJoin()
}

function alreadyQueuedOpenOwn() {
  alreadyQueuedVisible.value = false
  openOwnRegistration()
}

const joinPageTitle = '加入排队'

function leaveJoin() {
  closeOnlineJoin()
  leavePage('')
}

// The machine the confirm page selects: the one whose details opened 加入排队, else the one the
// profile joined last, else the shortest new wait; never one that cannot take a registration
// or may end after closing time (as the terminal's preselectJoinMachine).
function preselectOnlineJoinMachine(profile) {
  const options = onlineJoinMachineOptions.value
  const candidates = options.filter((machine) => machine.available && !onlineJoinLikelyAfterClosing(machine))
  const preset = options.find((machine) => (
    machine.id === onlineJoinPresetMachineId.value && machine.available
  )) || null
  const last = profile?.lastJoinedMachineId
    ? candidates.find((machine) => machine.id === profile.lastJoinedMachineId) || null
    : null
  const shortest = [...candidates].sort((first, second) => (
    (first.estimatedWaitMinutes ?? Number.MAX_SAFE_INTEGER) - (second.estimatedWaitMinutes ?? Number.MAX_SAFE_INTEGER)
  ))[0] || null
  const chosen = preset || last || shortest
  onlineJoinMachineId.value = chosen ? chosen.id : ''
  onlineJoinMachineCaption.value = !chosen
    ? ''
    : preset
      ? '已选择从机台详情进入的机台'
      : last
        ? '已选择上次加入的机台'
        : profile && !profile.lastJoinedMachineId
          ? '没有上次加入的记录，已选择新登记预计等待最短的机台'
          : '已选择新登记预计等待最短的机台'
  if (chosen) applyOnlineJoinMachine(chosen)
}

function chooseOnlineJoinMachine(machine) {
  if (machine.id === onlineJoinMachineId.value) return
  selectOnlineJoinMachine(machine)
  if (onlineJoinMachineId.value === machine.id) onlineJoinMachineCaption.value = '已改选'
}

// 上次加入 on the player card: the machine and the day, as the terminal's profile card.
const onlineJoinLastJoinedText = computed(() => {
  const profile = onlineJoinProfile.value
  if (!profile?.lastJoinedMachineId) return '没有记录'
  const machine = onlineJoinMachineOptions.value.find((candidate) => candidate.id === profile.lastJoinedMachineId)
  const name = machine?.name || `机台 ${profile.lastJoinedMachineId}`
  const at = profile.lastJoinedAt ? new Date(profile.lastJoinedAt) : null
  if (!at || Number.isNaN(at.getTime())) return name
  const today = new Date(currentTime.value)
  const days = Math.round((
    new Date(today.getFullYear(), today.getMonth(), today.getDate()) -
    new Date(at.getFullYear(), at.getMonth(), at.getDate())
  ) / 86400000)
  const day = days <= 0 ? '今天' : days === 1 ? '昨天' : `${days} 天前`
  return `${name}·${day}`
})

// Why 完成并加入排队 is grey, in the summary line above it.
const onlineJoinBlockedReason = computed(() => {
  if (onlineJoinStep.value !== 'CONFIRM') return ''
  if (!selectedOnlineJoinMachine.value?.available) return '请选择当前可以接收新登记的机台。'
  if (onlineJoinNeedsPreference.value && !['SOLO', 'OPEN_TO_JOIN'].includes(onlineJoinPreference.value)) {
    return '请选择本次游玩偏好。'
  }
  return ''
})

// Where the new registration stands, on 线上登记已完成.
const onlineJoinResultPlace = computed(() => {
  const registrationId = onlineJoinResultRegistrationId.value
  if (!registrationId) return ''
  const location = registrationLocations.value.find(({ registration }) => registration.registrationId === registrationId)
  return location ? `${location.machine.name}·${selfPlaceText(location)}` : ''
})

function finishOnlineJoin() {
  const registrationId = onlineJoinResultRegistrationId.value
  if (onlineJoinAudience.value === 'SELF' && registrationId) {
    openExistingOnlineRegistration({ registration_id: registrationId })
    return
  }
  closeOnlineJoin()
  returnToHome()
}

// ---------------------------------------------------------------- 更多
// 今日闭店 in 机厅与系统: the closing time of the business hours in force, as 22:00.
const venueClosesAtText = computed(() => {
  if (!businessHours.value.enabled) return ''
  const closesAt = parseDate(businessHours.value.closesAt)
  if (!closesAt) return ''
  return `${String(closesAt.getHours()).padStart(2, '0')}:${String(closesAt.getMinutes()).padStart(2, '0')}`
})

// 最后上报 of the terminal: when the queue on this page was taken.
const terminalLastReportText = computed(() => {
  const at = parseDate(capturedAt.value)
  if (!at) return ''
  return `${String(at.getHours()).padStart(2, '0')}:${String(at.getMinutes()).padStart(2, '0')}`
})

const logPageText = {
  fullTimeText: (value) => fullTimeText(value),
  machineLabel: (event) => logMachineLabel(event),
  eventTypeLabel: (type) => eventTypeLabel(type),
  sourceLabel: (source) => operationSourceLabel(source),
  isSelf: (event) => eventIsMarkedSelf(event)
}

onBeforeUnmount(() => {
  if (myCardObserver) myCardObserver.disconnect()
})

function closeAccountPage() {
  closePlayerAccount()
  leavePage('')
}

// Escape closes what lies on top: a menu or a dialog. Pages are left with 返回 or the browser.
function handleKeydown(event) {
  if (event.key !== 'Escape') return
  if (moreMenuOpen.value) moreMenuOpen.value = false
  else if (alreadyQueuedVisible.value) alreadyQueuedVisible.value = false
  else if (joinUnavailableVisible.value) joinUnavailableVisible.value = false
  else if (onlineJoinClosingWarning.value) onlineJoinClosingWarning.value = null
  else if (pendingSelfRegistration.value) pendingSelfRegistration.value = null
  else if (pageRoute.name === 'mine' && ownConfirmation.value) cancelOwnConfirmation()
  else if (pageRoute.name === 'home' && selectedDetail.value) {
    if (selectedDetail.value.kind === 'registrationLog') closeRegistrationLog()
    else closeDetail()
  }
}

onMounted(async () => {
  const query = new URLSearchParams(window.location.search)
  mobileRegistrationToken.value = query.get('mobile_registration') || ''
  onSiteCode.value = mobileRegistrationToken.value ? '' : query.get('on_site') || ''
  onSiteMachine.value = onSiteCode.value ? query.get('machine') || '' : ''
  mobileProfileCreationToken.value = query.get('player_profile_creation') || ''
  playerAccountBindingToken.value = query.get('account_binding') || ''
  if (playerAccountBindingToken.value) {
    const url = new URL(window.location.href)
    url.searchParams.delete('account_binding')
    url.hash = '#/account'
    window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`)
    replacePage('account')
  }
  if (mobileRegistrationToken.value || onSiteCode.value || mobileProfileCreationToken.value) {
    await nextTick()
    return
  }
  restoreMarkedSelf()
  await loadQueue()
  await refreshLoggedInPlayerSession()
  // A page opened directly (a bookmark, a reload) starts as its entry would.
  playerAccountDialogVisible.value = pageRoute.name === 'account'
  if (!knownPage.value) {
    replacePage('')
  } else if (pageRoute.name === 'join') {
    if (onlineRegistrationAvailable.value) openOnlineJoin()
    else replacePage('')
  } else if (pageRoute.name === 'log') {
    loadCurrentLogs(true)
  } else if (pageRoute.name === 'venue') {
    loadClientVersions()
    loadMobileDownload()
  } else if (pageRoute.name === 'mine' && pageRoute.segments[1] && pageRoute.segments[1] !== 'log') {
    replacePage('mine')
  }
  syncOwnDetail()
  refreshTimer = window.setInterval(() => loadQueue(true), REFRESH_INTERVAL)
  clockTimer = window.setInterval(() => { currentTime.value = Date.now() }, 30000)
  document.addEventListener('visibilitychange', refreshOnReturn)
  window.addEventListener('pageshow', refreshOnReturn)
  window.addEventListener('keydown', handleKeydown)
  await nextTick()
})

onBeforeUnmount(() => {
  if (refreshTimer) window.clearInterval(refreshTimer)
  if (clockTimer) window.clearInterval(clockTimer)
  document.removeEventListener('visibilitychange', refreshOnReturn)
  window.removeEventListener('pageshow', refreshOnReturn)
  if (onlineCommandTimer) window.clearTimeout(onlineCommandTimer)
  clearOperationFeedback()
  window.removeEventListener('keydown', handleKeydown)
})
</script>

<template>
  <MobileRegistrationFlow v-if="mobileRegistrationToken || onSiteCode" :token="mobileRegistrationToken"
    :on-site-code="onSiteCode" :on-site-machine="onSiteMachine" />
  <MobileProfileCreationFlow v-else-if="mobileProfileCreationToken" :token="mobileProfileCreationToken" />
  <div v-else class="q-app" :class="{ 'q-white': pageIsWhite }">
    <div class="q-shell">

      <!-- ============================================================ 首页 -->
      <template v-if="pageRoute.name === 'home' || !knownPage">
        <header class="q-top">
          <div class="q-top-row">
            <h1>{{ venueHeading?.name || '排队登记' }}</h1>
            <div class="q-top-actions">
              <button class="q-login-btn q-scan-btn" type="button" @click="openScan">
                <OperationIcon name="scan" :size="17" />扫码
              </button>
              <button v-if="accountSessionActive" class="q-account-btn" type="button" aria-label="打开玩家账户"
                @click="openPage('account')">
                <span class="q-avatar" :style="{ width: '36px', height: '36px', fontSize: '16px' }">
                  <img v-if="playerAccount?.profile?.avatar_url" :src="playerAccount.profile.avatar_url" alt="" />
                  <template v-else>{{ accountInitial }}</template>
                </span>
              </button>
              <button v-else class="q-login-btn" type="button" @click="openPage('account')">登录</button>
            </div>
          </div>
          <div class="q-top-row q-top-second">
            <p>{{ topCountLine }}</p>
            <div class="q-btn-group">
              <button class="q-g-main" :class="{ 'is-off': !onlineRegistrationAvailable }" type="button" @click="startJoin()">
                <Plus :size="17" aria-hidden="true" />加入排队
              </button>
              <button class="q-g-more" type="button" aria-label="更多" @click="toggleMoreMenu">
                <EllipsisVertical :size="18" aria-hidden="true" />
              </button>
            </div>
          </div>
        </header>

        <div v-if="siteUpdateAvailable" class="q-notice t-blue">
          <div><b>网页端已更新</b><span>重新载入后使用新版本。</span></div>
          <button class="q-act" type="button" @click="applySiteUpdate">重新载入</button>
        </div>
        <div v-if="hasSnapshot && testData" class="q-notice t-warn">
          <div><b>{{ TEST_NOTICE_TITLE }}</b><span>{{ TEST_NOTICE_TEXT }}</span></div>
        </div>
        <div v-if="hasSnapshot && (snapshotStale || loadError)" class="q-notice t-warn">
          <div>
            <b>{{ loadError ? '连接已中断' : '队列数据已过期' }}</b>
            <span>{{ capturedTimeText }}。以下内容仅供辨认，时间估算已暂停显示{{ loadError ? '；恢复连接后会自动刷新' : '' }}。</span>
          </div>
        </div>
        <div v-if="hasSnapshot && (outsideBusinessHours || registrationOpen === false)" class="q-notice"
          :class="outsideBusinessHours && !(registrationOpen && !businessHoursClosingGrace) ? 't-warn' : 't-gray'">
          <div>
            <b>{{ outsideBusinessHours ? '不在营业时间' : '当前未使用登记排队' }}</b>
            <span v-if="outsideBusinessHours">{{ businessHoursClosingGrace
              ? '今日营业时间已结束，现场正在完成现有队列；收尾期间不再接收新的排队登记。'
              : registrationOpen
                ? '现场已在营业时间外手动开启登记排队。'
                : '登记排队已经关闭；现场手动开启后，可以继续使用登记排队。' }}</span>
            <span v-else>请按照现场顺序排队，并留意其他玩家的安排。</span>
          </div>
        </div>
        <div v-if="latestFeedback" class="q-result" :class="`t-${feedbackTone(latestFeedback)}`" aria-live="polite">
          <div>
            <b>{{ latestFeedback.title }}</b>
            <p>{{ latestFeedback.detail }}</p>
            <button v-if="latestFeedback.retry" class="q-act" type="button" @click="retrySafeRefresh">刷新最新状态</button>
          </div>
          <button class="q-close" type="button" aria-label="关闭操作结果" @click="dismissOperationFeedback(latestFeedback.id)">
            <X :size="16" aria-hidden="true" />
          </button>
        </div>

        <button v-if="myCard" ref="myCardElement" class="q-my" :class="`t-${myCard.tone}`" type="button"
          :aria-label="`我的排队：${myCard.name}`" @click="myCard.opens ? openOwnRegistration() : null">
          <span class="q-my-main">
            <span class="q-my-left">
              <span class="q-my-label">我的排队</span>
              <span class="q-my-name">{{ myCard.name }}</span>
              <span v-if="!myCard.lines.length" class="q-my-outcome">{{ myCard.title }}</span>
            </span>
            <span v-if="myCard.lines.length" class="q-my-right">
              <b>{{ myCard.title }}</b>
              <span v-for="line in myCard.lines" :key="line">{{ line }}</span>
            </span>
            <ChevronRight v-if="myCard.opens" class="q-chev" :size="18" aria-hidden="true" />
          </span>
          <span v-if="myCard.foot || myCard.action" class="q-my-foot">
            <span><strong v-if="myCard.footStrong">{{ myCard.footStrong }}</strong>{{ myCard.foot }}</span>
            <span v-if="myCard.action" class="q-act" role="button" tabindex="0"
              @click.stop="runMyCardAction" @keydown.enter.stop.prevent="runMyCardAction"><OperationIcon
                v-if="myCard.action === SCAN_CHECK_IN_ACTION" name="check-in" :size="15" />{{ myCard.action }}</span>
          </span>
        </button>

        <section v-if="!hasSnapshot" class="q-state" aria-live="polite">
          <h2>{{ loading ? '正在读取现场队列' : loadError ? '无法连接服务端' : '现场终端尚未接入' }}</h2>
          <p>{{ loading ? '正在等待终端返回最新登记状态。'
            : loadError ? '当前没有网络连接，或服务端暂时无法访问。恢复后会自动刷新。'
              : '现场终端与服务端同步后，这里会显示各机台的实时队列。' }}</p>
          <button v-if="loadError && !loading" class="q-secondary" type="button" @click="loadQueue()">重试</button>
        </section>
        <template v-else>
          <nav v-if="configuredMachineGroups.length > 1" class="q-groups" aria-label="机台分组">
            <button v-for="group in configuredMachineGroups" :key="group.id" type="button"
              :class="{ 'is-on': activeMachineGroup?.id === group.id }" :aria-pressed="activeMachineGroup?.id === group.id"
              @click="selectMachineGroup(group.id)">
              <b>{{ group.name }}</b>
              <span>{{ groupSummary(group) }}</span>
            </button>
          </nav>
          <div class="q-machines" :aria-busy="loading">
            <QueueMachineCard v-for="machine in visibleMachines" :key="machine.stableId" :machine="machine" :text="machineCardText"
              @machine="openMachineDetails" @position="openPosition" @registration="openTile" @preview="openPairedPreview" />
          </div>
        </template>

        <button v-if="myCard && myCard.opens && !myCardVisible" class="q-float" :class="`t-${myCard.tone}`" type="button"
          @click="openOwnRegistration()">
          <span><span class="q-my-label">我的排队</span><b>{{ myCard.name }}{{ myCard.place ? `·${myCard.place}` : '' }}</b></span>
          <span class="q-float-right"><b>{{ myCard.title }}</b><ChevronRight :size="18" aria-hidden="true" /></span>
        </button>

        <template v-if="moreMenuOpen">
          <div class="q-menu-dim" @click="moreMenuOpen = false"></div>
          <div class="q-menu" :style="moreMenuPosition" role="menu">
            <button type="button" role="menuitem" @click="moreMenuOpen = false; openPage('log')">
              <span class="q-menu-icon"><OperationIcon name="log" :size="18" />操作日志</span>
            </button>
            <button type="button" role="menuitem" @click="moreMenuOpen = false; openPage('venue')">机厅与系统</button>
            <button v-if="installOffered" type="button" role="menuitem" @click="moreMenuOpen = false; openPage('install')">
              添加到主屏幕<small>从主屏幕打开，断网时也能打开页面。</small>
            </button>
            <button v-if="openedFromHomeScreen" type="button" role="menuitem" @click="reloadSite">刷新</button>
          </div>
        </template>
      </template>

      <!-- ============================================================ 自己的登记 -->
      <template v-else-if="pageRoute.name === 'mine'">
        <div class="q-nav">
          <button class="q-back" type="button" @click="ownPageBack">
            <ArrowLeft :size="18" aria-hidden="true" />返回
          </button>
        </div>
        <div v-if="latestFeedback" class="q-result" :class="`t-${feedbackTone(latestFeedback)}`" aria-live="polite">
          <div>
            <b>{{ latestFeedback.title }}</b>
            <p>{{ latestFeedback.detail }}</p>
            <button v-if="latestFeedback.retry" class="q-act" type="button" @click="retrySafeRefresh">刷新最新状态</button>
          </div>
          <button class="q-close" type="button" aria-label="关闭操作结果" @click="dismissOperationFeedback(latestFeedback.id)">
            <X :size="16" aria-hidden="true" />
          </button>
        </div>

        <!-- Opened directly (a notification, a bookmark): the queue and the account are read
          first, rather than saying there is no own registration (review 2026-12-05). -->
        <section v-if="!hasSnapshot || !playerAccountSessionReady" class="q-state" aria-live="polite">
          <h2>{{ !hasSnapshot && loadError ? '无法连接服务端' : '正在读取现场队列' }}</h2>
          <p>{{ !hasSnapshot && loadError ? '当前没有网络连接，或服务端暂时无法访问。恢复后会自动刷新。' : '正在等待终端返回最新登记状态。' }}</p>
        </section>
        <section v-else-if="!ownDetail" class="q-state">
          <h2>当前队列中没有本人的登记</h2>
          <p>{{ markedSelfStatusDetail() || '登记可能已经结束或被移除。' }}</p>
          <button class="q-secondary" type="button" @click="returnToHome">返回队列</button>
        </section>

        <!-- 自己的登记 -->
        <div v-else-if="!pageRoute.segments[1]" class="q-page">
          <div class="q-reg-top">
            <span class="q-avatar" :style="{ width: '56px', height: '56px', fontSize: '22px' }">
              <img v-if="accountSessionActive && playerAccount?.profile?.avatar_url" :src="playerAccount.profile.avatar_url" alt="" />
              <template v-else>{{ Array.from(ownDetail.registration.displayId)[0] }}</template>
            </span>
            <button v-if="ownAccountRegistration && detailRenameOffered(ownDetail)" class="q-pencil" type="button"
              :aria-label="REGISTRATION_RENAME_ENTRY_LABEL" @click="openOwnRename">
              <Pencil :size="18" aria-hidden="true" />
            </button>
            <h2>{{ ownDetail.registration.displayId }}</h2>
            <div class="q-chips">
              <span class="q-chip">{{ registrationTypeLabel(ownDetail.registration) }}</span>
              <span v-if="ownDetail.registration.alsoQueuesAtPairedMachine && !ownDetail.registration.skipsPairedMachineThisRound && ownDetail.machine.pairedMachineId"
                class="q-chip is-blue">{{ PAIRED_QUEUE_PILL }}</span>
              <span v-if="ownDetail.registration.noShowCount > 0" class="q-chip is-warn">未到场 {{ ownDetail.registration.noShowCount }} 次</span>
            </div>
          </div>
          <p v-if="testData" class="q-hint">{{ TEST_NOTICE_LINE }}</p>
          <div class="q-status" :class="`t-${ownStatus.tone}`">
            <b>{{ ownStatus.title }}</b>
            <span>{{ ownStatus.line }}</span>
            <span v-if="ownStatus.parts" class="q-status-text">{{ ownStatus.parts.before }}<strong v-if="ownStatus.parts.highlighted">{{ ownStatus.parts.highlighted }}</strong>{{ ownStatus.parts.after }}
            </span>
          </div>
          <p v-if="detailSoloPassParts(ownDetail)" class="q-hint">{{ detailSoloPassParts(ownDetail).before }}{{ detailSoloPassParts(ownDetail).highlighted }}{{ detailSoloPassParts(ownDetail).after }}</p>
          <div class="q-rows">
            <div class="q-r"><span>本次游玩偏好</span><b>{{ preferenceLabel(ownDetail.registration) }}</b></div>
            <div class="q-r"><span>创建时间</span><b>{{ registrationTimeText(ownDetail.registration.createdAt, '尚无记录') }}</b></div>
            <div v-if="!ownDetail.isPlaying" class="q-r"><span>上次游玩</span><b>{{ registrationTimeText(ownDetail.registration.lastPlayedAt, '尚未游玩') }}</b></div>
          </div>
          <p v-if="positionEstimateUncertain(ownDetail.estimatedWaitMinutes, ownDetail.locationRegistrations, ownDetail.machine, ownDetail.estimateUncertain)" class="q-hint">
            {{ uncertainEstimateNote('这份登记', ownDetail.estimateUpper) }}
          </p>
          <p v-if="earlierThanAheadNote(ownDetail)" class="q-hint">{{ earlierThanAheadNote(ownDetail) }}</p>
          <div v-if="ownDetail.registration.registrationId" class="q-log-link">
            <button type="button" @click="openPage('mine/log')"><OperationIcon name="log" :size="16" />{{ REGISTRATION_LOG_ACTION }}</button>
          </div>

          <template v-if="accountSessionActive && ownAccountRegistration">
            <div class="q-ops">
              <button v-for="op in ownOperations" :key="op.key" class="q-op" :class="{ 'is-danger': op.danger, 'is-off': op.off }"
                type="button" :disabled="detailActionSubmitting" @click="op.run()">
                <span class="q-op-circle"><OperationIcon :name="op.icon" :size="26" /></span>
                <span class="q-op-name">{{ op.label }}<template v-if="op.second"><br><span class="q-nw">{{ op.second }}</span></template></span>
                <span v-if="op.sub" class="q-op-sub">{{ op.sub }}</span>
              </button>
            </div>
            <p v-if="ownOperationsReason" class="q-ops-reason">{{ ownOperationsReason }}</p>
            <p v-if="detailActionError && !detailActionMode" class="q-ops-reason" role="alert">{{ detailActionError }}</p>
            <p v-if="ownRunNotice" class="q-ops-reason" role="status">{{ ownRunNotice }}</p>
          </template>
          <template v-else-if="!accountSessionActive">
            <div class="q-card">
              <p>登录玩家账户后，可以在这里更改游玩偏好、转至、延后游玩或退出排队。</p>
              <button class="q-secondary" type="button" @click="openPage('account')">登录玩家账户</button>
            </div>
            <div class="q-page-foot">
              <button class="q-text-btn" type="button" @click="clearMarkedSelf(); returnToHome()">取消标记为自己</button>
              <p class="q-hint">标记使用的昵称、QQ 号和登记信息仅保存在此浏览器中。</p>
            </div>
          </template>
        </div>

        <!-- 日志 -->
        <div v-else-if="pageRoute.segments[1] === 'log'" class="q-page">
          <h1 class="q-page-title"><span class="q-title-icon"><OperationIcon name="log" :size="22" /></span>{{ ownDetail.registration.displayId }}</h1>
          <p class="q-intro">{{ REGISTRATION_LOG_INTRO }}</p>
          <p v-if="registrationLogsLoading && !registrationLogs.length" class="q-hint">正在读取日志</p>
          <div v-else-if="registrationLogsError && !registrationLogs.length" class="q-card">
            <h4>暂时无法读取日志</h4>
            <button class="q-secondary" type="button" @click="loadRegistrationLogs(true)">重新读取</button>
          </div>
          <p v-else-if="!registrationLogs.length" class="q-hint">这份登记还没有日志</p>
          <div v-else class="q-log">
            <div v-for="event in registrationLogs" :key="event.eventId" class="q-le">
              <p class="q-le-meta">{{ fullTimeText(event.occurredAt) }}·{{ logMachineLabel(event) }}</p>
              <p class="q-le-title"><b>{{ event.title }}</b></p>
              <p class="q-le-tags"><span class="q-chip">{{ eventTypeLabel(event.type) }}</span><span class="q-chip">{{ operationSourceLabel(event.operationSource) }}</span></p>
              <p class="q-le-detail">{{ event.detail }}</p>
            </div>
          </div>
          <button v-if="registrationLogsCursor && registrationLogs.length" class="q-secondary" style="margin-top: 14px" type="button"
            :disabled="registrationLogsLoading" @click="loadRegistrationLogs(false)">
            {{ registrationLogsLoading ? '正在读取' : '查看更早的日志' }}
          </button>
        </div>

        <!-- 更改游玩偏好 -->
        <div v-else-if="pageRoute.segments[1] === 'preference' && ownAccountRegistration" class="q-page">
          <h1 class="q-page-title"><span class="q-title-icon"><OperationIcon name="change-preference" :size="22" /></span>{{ preferenceChooserText(ownAccountRegistration).title }}</h1>
          <p class="q-intro">{{ preferenceChooserText(ownAccountRegistration).intro }}</p>
          <p v-if="preferenceChooserText(ownAccountRegistration).fixedPairNote" class="q-hint">{{ preferenceChooserText(ownAccountRegistration).fixedPairNote }}</p>
          <SoloPassTickBox v-if="detailPairPassingOffered(ownAccountRegistration) && !detailActionPreference"
            v-model="detailActionPairPassing" fixed-pair :disabled="detailActionSubmitting"
            :explanation-shown="playerAccount?.profile?.passing_introduced === true"
            :explanation-key="playerAccount?.profile?.profile_id || ''" />
          <PreferenceOptions v-if="ownAccountRegistration.machine_capacity > 1" v-model="detailActionPreference"
            v-model:passing="detailActionPassing" :passing-available="detailPassingOffered(ownAccountRegistration)"
            :disabled="detailActionSubmitting"
            :passing-explanation-shown="playerAccount?.profile?.passing_introduced === true"
            :passing-explanation-key="playerAccount?.profile?.profile_id || ''" />
          <p v-else class="q-hint">{{ preferenceChooserText(ownAccountRegistration).singleMachineNote }}</p>
          <PairedQueueTickBox v-if="accountPairedMachineName(ownAccountRegistration)"
            v-model="detailActionPairedQueue" :disabled="detailActionSubmitting"
            :paired-machine-name="accountPairedMachineName(ownAccountRegistration)"
            :fixed-pair="ownAccountRegistration.fixed_pair === true"
            :takes-effect-after-a-round="!ownAccountRegistration.also_queues_at_paired_machine && ownAccountRegistration.position !== 'PLAYING'"
            :explanation-shown="playerAccount?.profile?.paired_machine_queueing_introduced === true"
            :explanation-key="playerAccount?.profile?.profile_id || ''" />
          <template v-if="detailFriendPairOffered(ownAccountRegistration)">
            <p class="q-group-label">{{ FRIEND_PAIR_SECTION_LABEL }}</p>
            <div class="q-list">
              <button class="q-li" :class="{ 'is-off': detailFriendPairEntry(ownAccountRegistration).reason }" type="button"
                :disabled="detailActionSubmitting" @click="openFriendPair">
                <span class="q-icon-tile"><Users :size="22" aria-hidden="true" /></span>
                <span class="q-li-main">
                  <b>{{ detailFriendPairEntry(ownAccountRegistration).title }}</b>
                  <span>{{ detailFriendPairEntry(ownAccountRegistration).description }}</span>
                </span>
                <ChevronRight v-if="!detailFriendPairEntry(ownAccountRegistration).reason" class="q-chev" :size="16" aria-hidden="true" />
              </button>
            </div>
          </template>
          <p v-if="detailActionError" class="q-hint is-warn" role="alert">{{ detailActionError }}</p>
          <div class="q-fixed"><div>
            <button class="q-primary" :class="{ 'is-off': detailPreferenceChangeIsEmpty(ownAccountRegistration) }" type="button"
              :disabled="detailActionSubmitting" @click="confirmOwnPreferenceChange">
              <OperationIcon name="change-preference" :size="18" />确认更改游玩偏好
            </button>
          </div></div>
        </div>

        <!-- 选择要转至的机台 -->
        <div v-else-if="pageRoute.segments[1] === 'transfer' && ownAccountRegistration" class="q-page">
          <h1 class="q-page-title"><span class="q-title-icon"><OperationIcon name="transfer" :size="22" /></span>{{ TRANSFER_CHOOSER_TITLE }}</h1>
          <div class="q-list">
            <button v-for="row in detailTransferRows(ownAccountRegistration)" :key="row.id" class="q-li"
              :class="{ 'is-off': row.reason }" type="button" :disabled="detailActionSubmitting" @click="chooseOwnTransferTarget(row)">
              <span class="q-li-main"><b>{{ row.name }}</b><span>{{ row.description }}</span></span>
              <span v-if="!row.reason" class="q-li-right"><span>{{ TRANSFER_WAIT_LABEL }}</span><b>{{ row.wait }}</b></span>
              <ChevronRight v-if="!row.reason" class="q-chev" :size="16" aria-hidden="true" />
            </button>
          </div>
          <p v-if="ownAccountRegistration.fixed_pair && playerAccountQueueState.queue.machines.some((machine) => machine.id !== ownAccountRegistration.machine_id && machine.available && machine.capacity === 1)" class="q-hint">{{ TRANSFER_FIXED_PAIR_NOTE }}</p>
          <p v-if="detailActionError" class="q-hint is-warn" role="alert">{{ detailActionError }}</p>
        </div>

        <!-- 延后游玩 -->
        <div v-else-if="pageRoute.segments[1] === 'postpone' && ownAccountRegistration" class="q-page">
          <h1 class="q-page-title"><span class="q-title-icon"><OperationIcon name="postpone" :size="22" /></span>{{ postponeChooserHeading(ownAccountRegistration).title }}</h1>
          <p class="q-intro">{{ postponeChooserHeading(ownAccountRegistration).intro }}</p>
          <button v-for="card in ownPostponeCards" :key="card.mode" class="q-postpone-card" :class="{ 'is-off': card.reason }" type="button"
            :disabled="detailActionSubmitting" @click="card.reason ? (detailActionError = card.reason) : requestDetailAction(card.mode)">
            <span class="q-pc-head"><b>{{ card.title }}</b><ChevronRight class="q-chev" :size="16" aria-hidden="true" /></span>
            <p class="q-pc-sum">{{ card.reason || card.summary }}</p>
            <dl><template v-for="[label, text] in card.facts" :key="label"><dt>{{ label }}</dt><dd>{{ text }}</dd></template></dl>
          </button>
          <p v-if="detailActionError && !detailActionMode" class="q-hint is-warn" role="alert">{{ detailActionError }}</p>
        </div>

        <!-- 修改登记昵称 -->
        <div v-else-if="pageRoute.segments[1] === 'rename' && ownAccountRegistration" class="q-page">
          <RegistrationRenameForm :registration="ownAccountRegistration" :page-registrations="queuePageRegistrations"
            :disabled="detailActionSubmitting" @cancel="leavePage('mine')"
            @save="(displayId) => { submitDetailRename(ownAccountRegistration, displayId); afterOwnSubmit() }" />
          <p v-if="detailActionError" class="q-hint is-warn" role="alert">{{ detailActionError }}</p>
        </div>

        <!-- 与朋友共同游玩 -->
        <div v-else-if="pageRoute.segments[1] === 'friend' && ownAccountRegistration" class="q-page">
          <FriendPairFlow ref="friendPairFlow" :rows="friendPairCandidateRows(ownAccountRegistration, queuePageRegistrations)"
            :disabled="detailActionSubmitting"
            :passing-offered="detailNewPairPassingOffered(ownAccountRegistration)"
            :passing-explanation-shown="playerAccount?.profile?.passing_introduced === true"
            :passing-explanation-key="playerAccount?.profile?.profile_id || ''"
            @back="leavePage('mine/preference')"
            @confirm="(choice) => { submitDetailFriendPair(ownAccountRegistration, choice); afterOwnSubmit() }" />
          <p v-if="detailActionError" class="q-hint is-warn" role="alert">{{ detailActionError }}</p>
        </div>

        <section v-else class="q-state">
          <h2>这项操作当前不可用</h2>
          <p>{{ accountSessionActive ? '请返回自己的登记后重试。' : '登录玩家账户后，才能操作这份登记。' }}</p>
          <button class="q-secondary" type="button" @click="replacePage('mine')">返回自己的登记</button>
        </section>
      </template>

      <!-- ============================================================ 加入排队（线上） -->
      <template v-else-if="pageRoute.name === 'join'">
        <div class="q-nav">
          <button class="q-back" type="button" @click="leaveJoin">
            <ArrowLeft :size="18" aria-hidden="true" />返回
          </button>
        </div>
        <div class="q-page">
          <h1 class="q-page-title">{{ joinPageTitle }}</h1>
          <p v-if="['LOOKUP', 'CONFIRM'].includes(onlineJoinStep) && onlineJoinAudience === 'OTHER'" class="q-steps">
            <span :class="{ 'is-on': onlineJoinStep === 'LOOKUP' }">选择玩家资料</span><span class="q-sep">›</span><span :class="{ 'is-on': onlineJoinStep === 'CONFIRM' }">确认</span>
          </p>
          <p v-if="testData" class="q-hint">{{ TEST_NOTICE_LINE }}</p>

          <template v-if="onlineJoinStep === 'SELF_LOADING'">
            <div class="q-spinner"></div>
            <p class="q-intro" style="text-align: center; margin-top: 12px">将使用当前登录的玩家资料，不会显示完整玩家资料库。</p>
          </template>

          <template v-else-if="onlineJoinStep === 'SELF_ERROR'">
            <div class="q-status t-warn"><b class="q-status-title">暂时无法确认本人资料</b><span>{{ onlineJoinError }}</span></div>
            <div class="q-button-stack">
              <button class="q-primary" type="button" :disabled="onlineJoinLoading" @click="retryOwnOnlineJoin">重新读取本人资料</button>
              <button class="q-secondary" type="button" @click="beginOtherOnlineJoin">为他人创建线上登记</button>
            </div>
          </template>

          <form v-else-if="onlineJoinStep === 'LOOKUP'" @submit.prevent="queryOnlineProfile">
            <div v-if="!accountSessionActive" class="q-card">
              <h4>登录玩家账户</h4>
              <p>登录后使用本人的玩家资料加入，到现场扫码即可签到。</p>
              <button class="q-secondary" type="button" @click="openPage('account')">登录玩家账户</button>
            </div>
            <div class="q-section"><b>使用 QQ 号查找玩家资料</b></div>
            <label class="q-label" for="q-online-qq">QQ 号</label>
            <input id="q-online-qq" class="q-input" :value="onlineJoinQq" inputmode="numeric" autocomplete="off" maxlength="12"
              placeholder="输入玩家资料绑定的 QQ 号" @input="handleOnlineJoinQqInput" />
            <p class="q-hint">没有找到资料时，请先在现场终端的玩家资料库中创建并绑定 QQ。</p>
            <div class="q-note"><p>为他人创建线上登记时，{{ onlineCheckInForOtherText(onlineCheckIn) }}</p></div>
            <p v-if="onlineJoinError" class="q-hint is-warn" role="alert">{{ onlineJoinError }}</p>
            <template v-if="!accountSessionActive">
              <p class="q-group-label">也可以</p>
              <div class="q-list">
                <button type="button" class="q-li" @click="openScan">
                  <span class="q-li-main"><b><OperationIcon name="scan" :size="18" />{{ SCAN_JOIN_ROW.title }}</b><span>{{ SCAN_JOIN_ROW.text }}</span></span>
                  <ChevronRight class="q-chev" :size="16" aria-hidden="true" />
                </button>
              </div>
            </template>
            <div class="q-fixed"><div>
              <button class="q-primary" type="submit" :disabled="onlineJoinLoading">{{ onlineJoinLoading ? '正在查询' : '查询玩家资料' }}</button>
            </div></div>
          </form>

          <template v-else-if="onlineJoinStep === 'CONFIRM'">
            <div class="q-card" style="padding-bottom: 4px">
              <div class="q-li" style="padding: 0 0 8px; min-height: 0">
                <span class="q-avatar" :style="{ width: '44px', height: '44px', fontSize: '18px' }">{{ Array.from(onlineJoinProfile.nickname)[0] }}</span>
                <span class="q-li-main">
                  <b>{{ onlineJoinProfile.nickname }}<span v-if="['MALE', 'FEMALE'].includes(onlineJoinProfile.gender)" class="q-gender" :style="{ color: onlineJoinProfile.gender === 'MALE' ? 'var(--q-male)' : 'var(--q-female)', fontSize: '14px' }">{{ playerGenderText(onlineJoinProfile.gender) }}</span></b>
                  <span v-if="onlineJoinProfile.publicPlayerId">玩家编号 {{ onlineJoinProfile.publicPlayerId }}</span>
                </span>
              </div>
              <div class="q-rows">
                <div v-if="onlineJoinAudience === 'OTHER'" class="q-r"><span>QQ</span><b>{{ onlineJoinProfile.qqNumber }}</b></div>
                <div class="q-r"><span>默认游玩偏好</span><b>{{ profilePreferenceText(onlineJoinProfile.defaultPreference) }}</b></div>
                <div class="q-r" style="border-bottom: 0"><span>上次加入</span><b>{{ onlineJoinLastJoinedText }}</b></div>
              </div>
            </div>
            <p v-if="onlineJoinAudience === 'SELF'" style="text-align: right; margin: 2px 2px 0">
              <button class="q-link" type="button" @click="beginOtherOnlineJoin">为他人创建线上登记</button>
            </p>

            <div class="q-section"><b>机台</b><span v-if="onlineJoinMachineCaption">{{ onlineJoinMachineCaption }}</span></div>
            <div class="q-list">
              <button v-for="machine in onlineJoinMachineOptions" :key="machine.stableId || machine.id" class="q-li"
                :class="{ 'is-on': onlineJoinMachineId === machine.id, 'is-off': !machine.available }" type="button"
                :disabled="onlineJoinLoading" @click="machine.available ? chooseOnlineJoinMachine(machine) : (onlineJoinError = onlineJoinMachineRow(machine).description)">
                <span v-if="machine.available" class="q-radio" :class="{ 'is-on': onlineJoinMachineId === machine.id }"></span>
                <span class="q-li-main"><b>{{ machine.name }}</b><span>{{ onlineJoinMachineRow(machine).description }}</span></span>
                <span v-if="machine.available && onlineJoinMachineRow(machine).wait" class="q-li-right">
                  <span>{{ NEW_REGISTRATION_WAIT_LABEL }}</span>
                  <b :class="{ 'is-soon': onlineJoinMachineRow(machine).wait === '很快可以游玩' }">{{ onlineJoinMachineRow(machine).wait }}</b>
                </span>
                <span v-else-if="!machine.available" class="q-li-right"><b>不能选择</b></span>
              </button>
            </div>
            <PairedQueueTickBox v-if="onlineJoinPairedMachine" v-model="onlineJoinPairedTick"
              :disabled="onlineJoinLoading" :paired-machine-name="onlineJoinPairedMachine.name"
              :explanation-shown="onlineJoinProfile?.pairedQueueExplanationShown === true"
              :explanation-key="onlineJoinProfile?.profileId || ''" />

            <div class="q-section"><b>本次游玩偏好</b><span v-if="onlineJoinNeedsPreference && !onlineJoinSinglePlayerMachine">这份资料设为每次询问</span></div>
            <div v-if="onlineJoinSinglePlayerMachine" class="q-note">
              <p>{{ selectedOnlineJoinMachine.name }} 仅能容纳一人游玩，本次将使用“单人游玩”。玩家资料中的默认游玩偏好不会改变。</p>
            </div>
            <template v-else-if="onlineJoinNeedsPreference">
              <PreferenceOptions :model-value="onlineJoinPreference" @update:model-value="selectOnlineJoinPreference"
                v-model:passing="onlineJoinPassing" :passing-available="onlineJoinPassingAvailable" recommended
                :disabled="onlineJoinLoading"
                :passing-explanation-shown="onlineJoinProfile?.passingExplanationShown === true"
                :passing-explanation-key="onlineJoinProfile?.profileId || ''" />
            </template>
            <template v-else>
              <div class="q-note">
                <p>本次将使用“{{ profilePreferenceText(onlineJoinProfile.defaultPreference) }}”。</p>
                <p>这是玩家资料中的默认游玩偏好；加入排队以后，可以在“我的排队”中更改游玩偏好。</p>
              </div>
              <SoloPassTickBox v-if="onlineJoinSoloByDefault && onlineJoinPassingAvailable" v-model="onlineJoinPassing" class="is-plain"
                :disabled="onlineJoinLoading"
                :explanation-shown="onlineJoinProfile?.passingExplanationShown === true"
                :explanation-key="onlineJoinProfile?.profileId || ''" />
            </template>

            <div class="q-section"><b>签到</b></div>
            <div class="q-status t-green">
              <b class="q-status-title">{{ onlineCheckInNoticeTitle(onlineCheckIn) }}</b>
              <span>创建后，这份登记会显示为“线上登记·待签到”。请在创建线上登记后的 {{ onlineCheckIn.minutes }} 分钟内完成现场签到，超过时限仍未签到的登记会自动移除。<strong>{{ onlineCheckInTurnNotice(onlineCheckIn) }}</strong>{{ onlineCheckInHow(onlineCheckIn, onlineJoinAudience === 'SELF') }}完成签到后，这份登记在游玩一轮之前不能延后；第一次轮到时未到场，只能移除登记，不能暂缓一次或移至队尾。</span>
              <span v-if="!onlineJoinProfile.setupComplete"><br>这份玩家资料尚未补全排队通知设置和 QQ 显示范围。线上登记可以先创建；到场后须先在终端补全资料，才能签到。</span>
            </div>
            <template v-if="onlineJoinAudience === 'SELF'">
              <p class="q-group-label">也可以</p>
              <div class="q-list">
                <button type="button" class="q-li" @click="openScan">
                  <span class="q-li-main"><b><OperationIcon name="scan" :size="18" />{{ SCAN_JOIN_ROW.title }}</b><span>{{ SCAN_JOIN_ROW.text }}</span></span>
                  <ChevronRight class="q-chev" :size="16" aria-hidden="true" />
                </button>
              </div>
            </template>
            <div v-if="onlineJoinAudience === 'OTHER'" class="q-status t-warn">
              <b class="q-status-title">请确认已取得本人同意</b>
              <span>线上登记只代表排队意向，不代表本人已到场。请把机台和签到规则告知对方，并由对方本人到现场完成签到。</span>
            </div>
            <div class="q-fixed"><div>
              <p v-if="onlineJoinError || onlineJoinBlockedReason" class="q-sum is-warn">{{ onlineJoinError || onlineJoinBlockedReason }}</p>
              <p v-else-if="selectedOnlineJoinMachine" class="q-sum">“{{ onlineJoinProfile.nickname }}”将加入 <b>{{ selectedOnlineJoinMachine.name }}</b>，新登记预计等待 <b>{{ onlineJoinWaitSummary || '暂时无法估算' }}</b>。</p>
              <button class="q-primary" :class="{ 'is-off': !onlineJoinCanSubmit }" type="button"
                :disabled="onlineJoinLoading" @click="onlineJoinCanSubmit ? submitOnlineJoin() : (onlineJoinError = onlineJoinBlockedReason)">
                {{ onlineJoinLoading ? '正在提交' : '完成并加入排队' }}
              </button>
            </div></div>
          </template>

          <template v-else-if="onlineJoinStep === 'EXISTING'">
            <div class="q-status t-blue">
              <b class="q-status-title">这名玩家已经有一份有效登记，不能重复加入。</b>
              <span>“{{ onlineJoinProfile?.nickname || onlineJoinExistingRegistration.display_id }}”当前在 {{ machineNameById(onlineJoinExistingRegistration.machine_id ?? onlineJoinExistingRegistration.machineId) }} 的{{ existingOnlineRegistrationText() }}。<template v-if="onlineJoinExistingRegistration.online_registration_pending_check_in">{{ onlineCheckInExistingText(onlineCheckIn) }}<strong>{{ onlineCheckInTurnNotice(onlineCheckIn, onlineJoinExistingRegistration.temporary_away_skipped_turns || 0) }}</strong></template></span>
            </div>
            <div class="q-button-stack">
              <button class="q-primary" type="button" @click="openExistingOnlineRegistration(onlineJoinExistingRegistration)">
                {{ onlineJoinAudience === 'OTHER' ? '查看这份登记' : '查看我的排队' }}
              </button>
              <button v-if="onlineJoinAudience === 'SELF'" class="q-secondary" type="button" @click="beginOtherOnlineJoin">为他人创建线上登记</button>
            </div>
          </template>

          <template v-else-if="onlineJoinStep === 'PENDING'">
            <div class="q-state" style="margin: 16px 0 0">
              <h2>{{ onlineJoinTerminalApplied ? '终端已保存，正在同步队列' : onlineJoinConfirming ? CONFIRMING_RESULT_TITLE : '正在等待现场终端确认' }}</h2>
              <p>{{ onlineJoinTerminalApplied ? '终端已确认创建，正在刷新最新队列位置。'
                : onlineJoinConfirming ? CONFIRMING_REGISTRATION_DETAIL
                  : '请保持页面打开。终端处理完成后，这里会显示最终结果；重复点击不会创建多份登记。' }}</p>
              <div class="q-spinner" style="margin-top: 0"></div>
            </div>
          </template>

          <template v-else-if="onlineJoinStep === 'UNKNOWN'">
            <div class="q-status t-warn"><b class="q-status-title">暂时无法确认登记是否已经提交</b><span>重新提交不会创建重复的登记。</span></div>
            <div class="q-button-stack">
              <button class="q-primary" type="button" :disabled="onlineJoinLoading" @click="resendOnlineJoin">重新提交</button>
            </div>
          </template>

          <template v-else-if="onlineJoinStep === 'REJECTED'">
            <div class="q-status t-warn"><b class="q-status-title">这次线上登记没有执行</b><span>{{ onlineJoinResultDetail }}</span></div>
            <div class="q-button-stack">
              <button class="q-primary" type="button" @click="retryRejectedOnlineJoin">{{ onlineJoinAudience === 'SELF' ? '重新读取本人资料' : '重新查询' }}</button>
            </div>
          </template>

          <template v-else>
            <div class="q-state" style="margin: 16px 0 12px; box-shadow: none">
              <h2>{{ onlineJoinPostApplyEvent ? eventOutcomeTitle(onlineJoinPostApplyEvent) : '线上登记已完成' }}</h2>
              <p>{{ onlineJoinPostApplyEvent?.detail || '已加入等待顺序。' }}</p>
            </div>
            <div v-if="!onlineJoinPostApplyEvent" class="q-status t-green">
              <b class="q-status-title">线上登记仍待现场签到</b>
              <span v-if="onlineJoinResultPlace">{{ onlineJoinResultPlace }}</span>
              <span><strong>须在 {{ onlineCheckIn.minutes }} 分钟内、轮到游玩之前完成签到。</strong>{{ onlineCheckInHow(onlineCheckIn, onlineJoinAudience === 'SELF') }}</span>
            </div>
            <div class="q-fixed"><div>
              <button class="q-primary" type="button" @click="finishOnlineJoin">{{ onlineJoinAudience === 'SELF' ? '查看我的排队' : '返回队列' }}</button>
            </div></div>
          </template>
        </div>
      </template>

      <!-- ============================================================ 其他页面 -->
      <PlayerAccountDialog v-else-if="pageRoute.name === 'account'"
        :binding-token="playerAccountBindingToken"
        :section="pageRoute.segments[1] || ''"
        :capabilities="capabilities"
        :testing="testData"
        @close="closeAccountPage"
        @bound="handlePlayerAccountBound"
        @session="handlePlayerAccountSession"
        @queue-state="handlePlayerAccountQueueState"
      >
        <template #push><PushSwitch :api-url="PLAYER_ACCOUNT_API_URL" /></template>
      </PlayerAccountDialog>
      <QueueLogPage v-else-if="pageRoute.name === 'log'"
        :logs="filteredLogs" :loading="logsLoading" :loading-more="logsLoadingMore" :error="logsError"
        :has-more="Boolean(currentLogsNextCursor)" :machine-filters="logMachineFilters" :source-filters="logSourceDefinitions"
        :machine-filter="logFilter" :source-filter="logSourceFilter" :all-logs-count="currentLogs.length"
        :text="logPageText"
        @back="leavePage('')" @machine-filter="(value) => (logFilter = value)" @source-filter="(value) => (logSourceFilter = value)"
        @reload="loadCurrentLogs(true)" @more="loadCurrentLogs(false)" />
      <QueueVenuePage v-else-if="pageRoute.name === 'venue'"
        :venue="venueHeading" :terminal-status="terminalStatusLabel" :last-report="terminalLastReportText" :machine-count="machines.length"
        :closes-at="venueClosesAtText"
        :caption="clientVersionCaption" :rows="clientVersionRows" :loading="clientVersionsLoading" :error="clientVersionsError"
        :has-versions="Boolean(clientVersions)" :mobile-download-url="mobileDownloadUrl"
        @back="leavePage('')" @reload-page="reloadPage" @reload="loadClientVersions" />
      <QueueInstallPage v-else-if="pageRoute.name === 'install'" @back="leavePage('')" />
      <QueueScanPage v-else-if="pageRoute.name === 'scan'" @back="leavePage('')" />
    </div>

    <!-- ============================================================ 弹窗 -->
    <!-- Read-only details over the queue, as the terminal's dialogs. -->
    <div v-if="selectedDetail && pageRoute.name === 'home' && !isOwnDetail" class="q-dim" @click.self="closeDetail">
      <section class="q-dialog" role="dialog" aria-modal="true" :aria-label="selectedDetail.title">
        <!-- 另一机台的预览 -->
        <template v-if="selectedDetail.kind === 'pairedPreview' && selectedPairedPreview">
          <div class="q-reg-top is-left"><h2>{{ selectedDetail.title }}</h2><p class="q-sub">{{ selectedPairedPreview.intro }}</p></div>
          <div v-if="selectedPairedPreview.homePosition && selectedPairedPreview.destinationPosition" class="q-pv">
            <div class="q-pv-box"><span>{{ PAIRED_QUEUE_PREVIEW_HOME_LABEL }}</span><b>{{ selectedPairedPreview.homePosition }}</b>
              <small v-for="line in selectedPairedPreview.homeLines" :key="line">{{ line }}</small></div>
            <div class="q-pv-box is-on"><span>{{ PAIRED_QUEUE_PREVIEW_DESTINATION_LABEL }}</span><b>{{ selectedPairedPreview.destinationPosition }}</b>
              <small v-for="line in selectedPairedPreview.destinationLines" :key="line">{{ line }}</small></div>
          </div>
          <p class="q-group-label">{{ PAIRED_QUEUE_PREVIEW_MOVE_SECTION }}</p>
          <p class="q-pv-move">{{ selectedPairedPreview.moveSentence }}</p>
          <template v-if="selectedPairedPreview.progress !== null">
            <div class="q-pv-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100"
              :aria-valuenow="Math.round(selectedPairedPreview.progress * 100)"><i :style="{ width: `${selectedPairedPreview.progress * 100}%` }"></i></div>
            <div class="q-pv-ends"><span>{{ selectedPairedPreview.startLabel }}</span><span v-if="selectedPairedPreview.endLabel">{{ selectedPairedPreview.endLabel }}</span></div>
          </template>
          <p class="q-hint">{{ selectedPairedPreview.footnote }}</p>
          <button v-if="selectedPairedPreview.location" class="q-secondary is-gap" style="margin-top: 12px" type="button"
            @click="openPairedPreviewRegistration">{{ PAIRED_QUEUE_PREVIEW_OPEN_REGISTRATION }}</button>
        </template>

        <!-- 他人的登记的日志 -->
        <template v-else-if="selectedDetail.kind === 'registrationLog'">
          <h2 class="q-dialog-title"><OperationIcon name="log" :size="22" />{{ selectedDetail.title }}</h2>
          <p>{{ REGISTRATION_LOG_INTRO }}</p>
          <p v-if="registrationLogsLoading && !registrationLogs.length">正在读取日志</p>
          <p v-else-if="registrationLogsError && !registrationLogs.length">暂时无法读取日志</p>
          <p v-else-if="!registrationLogs.length">这份登记还没有日志</p>
          <div v-else class="q-log">
            <div v-for="event in registrationLogs" :key="event.eventId" class="q-le">
              <p class="q-le-meta">{{ fullTimeText(event.occurredAt) }}·{{ logMachineLabel(event) }}</p>
              <p class="q-le-title"><b>{{ event.title }}</b></p>
              <p class="q-le-tags"><span class="q-chip">{{ eventTypeLabel(event.type) }}</span><span class="q-chip">{{ operationSourceLabel(event.operationSource) }}</span></p>
              <p class="q-le-detail">{{ event.detail }}</p>
            </div>
          </div>
          <button v-if="registrationLogsCursor && registrationLogs.length" class="q-secondary is-gap" type="button"
            :disabled="registrationLogsLoading" @click="loadRegistrationLogs(false)">{{ registrationLogsLoading ? '正在读取' : '查看更早的日志' }}</button>
          <div class="q-dialog-close"><button class="q-text-btn" type="button" @click="closeRegistrationLog">返回</button></div>
        </template>

        <!-- 机台 -->
        <template v-else-if="selectedDetail.kind === 'machine'">
          <div class="q-reg-top is-left">
            <h2><span v-if="machineRemark(selectedDetail.machine)" style="color: var(--q-muted); font-weight: 400">{{ machineRemark(selectedDetail.machine) }}</span><template v-if="machineRemark(selectedDetail.machine)">·</template>{{ machineShortName(selectedDetail.machine) }}</h2>
            <p class="q-sub">机台 {{ selectedDetail.machine.id }}·{{ machineGroupName(selectedDetail.machine) }}</p>
            <div class="q-chips">
              <span class="q-chip">{{ machineGameTypeLabel(selectedDetail.machine.configuration) }}</span>
              <span class="q-chip" :class="{ 'is-absence': !selectedDetail.machine.operational }">{{ selectedDetail.machine.operational ? '正常使用' : '已停止使用' }}</span>
            </div>
          </div>
          <div class="q-rows">
            <div v-if="selectedDetail.machine.operational && machineCardText.newWaitText(selectedDetail.machine)" class="q-r"><span>新登记预计等待</span><b>{{ machineCardText.newWaitText(selectedDetail.machine) }}</b></div>
            <div v-if="!selectedDetail.machine.operational" class="q-r"><span>停止原因</span><b>{{ stopReasonLabel(selectedDetail.machine.stopReason, selectedDetail.machine.stopReasonDetail) }}</b></div>
            <div class="q-r"><span>游玩容量</span><b>{{ selectedDetail.machine.configuration.capacity }} 人</b></div>
            <div class="q-r"><span>计划游玩时间</span><b>{{ machineRoundTimeLabel(selectedDetail.machine.configuration) }}</b></div>
            <div class="q-r"><span>机台编号</span><b>{{ selectedDetail.machine.id }}</b></div>
            <div class="q-r"><span>机台备注</span><b>{{ selectedDetail.machine.configuration.remark || '未填写' }}</b></div>
            <div v-if="machineServerLabel(selectedDetail.machine.configuration)" class="q-r"><span>服务器</span><b>{{ machineServerLabel(selectedDetail.machine.configuration) }}</b></div>
            <div v-if="selectedDetail.machine.configuration.gameVersionVisible && selectedDetail.machine.configuration.gameVersion" class="q-r"><span>游戏版本</span><b>{{ selectedDetail.machine.configuration.gameVersion }}</b></div>
          </div>
          <button v-if="selectedDetail.machine.operational" class="q-primary" style="margin-top: 14px" :class="{ 'is-off': !onlineRegistrationAvailable }"
            type="button" @click="startJoin(selectedDetail.machine)">
            <Plus :size="18" aria-hidden="true" />加入排队
          </button>
        </template>

        <!-- 位置 -->
        <template v-else-if="selectedDetail.kind === 'position'">
          <div class="q-reg-top is-left">
            <h2>{{ selectedDetail.title }}</h2>
            <p class="q-sub">{{ selectedDetail.isPlaying ? selectedDetail.playingText : positionEstimateText(selectedDetail.estimate, selectedDetail.registrations, selectedDetail.machine, selectedDetail.estimateUncertain) }}</p>
            <div class="q-chips">
              <span class="q-chip">{{ selectedDetail.registrations.length }} 个登记</span>
              <span v-if="selectedDetail.registrations.some((registration) => registration.temporarilyAway)" class="q-chip is-absence">包含暂时离开</span>
              <span v-if="selectedDetail.registrations.some((registration) => registration.skipsOneTurn)" class="q-chip is-absence">包含将轮空一次</span>
              <span v-if="selectedDetail.registrations.some((registration) => registration.deferredOnce)" class="q-chip is-absence">包含将暂缓一次</span>
              <span v-if="selectedDetail.registrations.some((registration) => registration.noShowCount > 0)" class="q-chip is-warn">包含未到场记录</span>
              <span v-if="selectedDetail.registrations.some((registration) => registration.onlineRegistrationPendingCheckIn)" class="q-chip is-online">包含待签到登记</span>
              <span v-if="selectedDetail.commonPlayPreview" class="q-chip">预计与“{{ selectedDetail.commonPlayPreview.displayId }}”共同游玩</span>
            </div>
          </div>
          <div class="q-list">
            <button v-for="registration in selectedDetail.registrations" :key="registration.registrationId || registration.displayId"
              class="q-li" type="button" @click="openRegistrationFromPosition(registration)">
              <span class="q-li-main"><b>{{ registration.displayId }}</b><span>{{ registrationLabel(registration, selectedDetail.machine) }}</span></span>
              <ChevronRight class="q-chev" :size="16" aria-hidden="true" />
            </button>
          </div>
          <p v-if="!selectedDetail.isPlaying && positionEstimateUncertain(selectedDetail.estimate, selectedDetail.registrations, selectedDetail.machine, selectedDetail.estimateUncertain)" class="q-hint">
            {{ uncertainEstimateNote('这个位置', selectedDetail.estimateUpper) }}
          </p>
          <p v-if="earlierThanAheadNote(selectedDetail)" class="q-hint">{{ earlierThanAheadNote(selectedDetail) }}</p>
          <p v-if="positionOnlineMissingNote(selectedDetail)" class="q-hint">{{ positionOnlineMissingNote(selectedDetail) }}</p>
        </template>

        <!-- 他人的登记 -->
        <template v-else-if="selectedDetail.kind === 'registration'">
          <div class="q-reg-top is-left">
            <h2>{{ selectedDetail.title }}</h2>
            <div class="q-chips">
              <span class="q-chip">{{ registrationTypeLabel(selectedDetail.registration) }}</span>
              <span v-if="selectedDetail.registration.onlineRegistrationPendingCheckIn" class="q-chip is-online">{{ onlineCheckInStateText(selectedDetail.registration.temporaryAwaySkippedTurns) }}</span>
              <span v-else-if="selectedDetail.registration.onlineRegistrationCheckedIn" class="q-chip is-online">{{ ONLINE_REGISTRATION_CHECKED_IN_FACT }}</span>
              <span v-if="absenceLabel(selectedDetail.registration)" class="q-chip is-absence">{{ absenceLabel(selectedDetail.registration) }}</span>
              <span v-if="selectedDetail.registration.noShowCount > 0" class="q-chip is-warn">未到场 {{ selectedDetail.registration.noShowCount }} 次</span>
            </div>
          </div>
          <p v-if="testData" class="q-hint">{{ TEST_NOTICE_LINE }}</p>
          <div class="q-status" :class="selectedDetail.isPlaying ? 't-blue' : 't-blue'">
            <b>{{ selectedDetail.isPlaying ? '正在游玩' : positionEstimateText(selectedDetail.estimatedWaitMinutes, selectedDetail.locationRegistrations, selectedDetail.machine, selectedDetail.estimateUncertain) }}</b>
            <span>{{ selectedDetail.machine.name }}·{{ selectedDetail.locationLabel }}<template v-if="registrationPartnerText(selectedDetail)">·{{ registrationPartnerText(selectedDetail) }}</template></span>
          </div>
          <p v-if="detailArrangementSentence(selectedDetail)" class="q-hint">{{ detailArrangementSentence(selectedDetail) }}</p>
          <div class="q-rows">
            <div class="q-r"><span>本次游玩偏好</span><b>{{ preferenceLabel(selectedDetail.registration) }}</b></div>
            <div v-if="selectedDetail.registration.qqNumber" class="q-r"><span>QQ</span><b>{{ selectedDetail.registration.qqNumber }}</b></div>
            <div class="q-r"><span>创建时间</span><b>{{ registrationTimeText(selectedDetail.registration.createdAt, '尚无记录') }}</b></div>
            <div v-if="!selectedDetail.isPlaying" class="q-r"><span>上次游玩</span><b>{{ registrationTimeText(selectedDetail.registration.lastPlayedAt, '尚未游玩') }}</b></div>
          </div>
          <div v-if="selectedDetail.registration.registrationId" class="q-log-link">
            <button type="button" @click="openRegistrationLog"><OperationIcon name="log" :size="16" />{{ REGISTRATION_LOG_ACTION }}</button>
          </div>
          <p v-if="positionEstimateUncertain(selectedDetail.estimatedWaitMinutes, selectedDetail.locationRegistrations, selectedDetail.machine, selectedDetail.estimateUncertain)" class="q-hint">
            {{ uncertainEstimateNote('这份登记', selectedDetail.estimateUpper) }}
          </p>
          <p v-if="earlierThanAheadNote(selectedDetail)" class="q-hint">{{ earlierThanAheadNote(selectedDetail) }}</p>
          <p v-if="registrationOnlineMissingNote(selectedDetail)" class="q-hint">{{ registrationOnlineMissingNote(selectedDetail) }}</p>
          <template v-if="!accountSessionActive && selectedDetail.registration.registrationId">
            <button class="q-secondary" style="margin-top: 12px" type="button" @click="markAndOpenOwn(selectedDetail.registration)">标记为自己</button>
            <p class="q-hint" style="text-align: center">标记使用的昵称、QQ 号和登记信息仅保存在此浏览器中。</p>
          </template>
        </template>
        <div v-if="selectedDetail.kind !== 'registrationLog'" class="q-dialog-close">
          <button class="q-text-btn" type="button" @click="closeDetail">关闭</button>
        </div>
      </section>
    </div>

    <!-- Last confirmations of the own registration's operations. -->
    <div v-if="pageRoute.name === 'mine' && ownAccountRegistration && ownConfirmation" class="q-dim" @click.self="cancelOwnConfirmation">
      <section class="q-dialog" role="alertdialog" aria-modal="true" :aria-label="ownConfirmation.title">
        <h2 class="q-dialog-title"><OperationIcon v-if="ownConfirmation.icon" :name="ownConfirmation.icon" :size="22" />{{ ownConfirmation.title }}</h2>
        <p v-for="line in ownConfirmation.lines" :key="line">{{ line }}</p>
        <p v-if="ownConfirmation.limit" class="is-small" style="color: var(--q-absence)">{{ ownConfirmation.limit }}</p>
        <div v-if="ownConfirmation.warning" class="q-warn-box">{{ ownConfirmation.warning }}</div>
        <p v-for="line in ownConfirmation.afterLines || []" :key="`after-${line}`">{{ line }}</p>
        <p v-if="ownConfirmation.note" class="is-small">{{ ownConfirmation.note }}</p>
        <p v-if="ownConfirmation.reason" class="is-small" style="color: var(--q-warn)">{{ ownConfirmation.reason }}</p>
        <p v-if="detailActionError" class="is-small" style="color: var(--q-warn)" role="alert">{{ detailActionError }}</p>
        <button :class="ownConfirmation.danger ? 'q-danger' : ['q-primary', { 'is-off': ownConfirmation.reason }]" type="button"
          :disabled="detailActionSubmitting" @click="ownConfirmation.reason ? null : ownConfirmation.run()">
          <OperationIcon v-if="ownConfirmation.icon" :name="ownConfirmation.icon" :size="18" />{{ ownConfirmation.confirm }}
        </button>
        <div class="q-dialog-close"><button class="q-text-btn" type="button" @click="cancelOwnConfirmation">取消</button></div>
      </section>
    </div>

    <!-- 可能无法在闭店前游玩 -->
    <div v-if="pageRoute.name === 'join' && onlineJoinClosingWarning" class="q-dim" @click.self="onlineJoinClosingWarning = null">
      <section class="q-dialog" role="alertdialog" aria-modal="true" :aria-label="CLOSING_WARNING_TITLE">
        <h2 class="q-dialog-title">{{ CLOSING_WARNING_TITLE }}</h2>
        <p>{{ onlineJoinClosingWarningText }}</p>
        <button class="q-primary" type="button" @click="confirmOnlineJoinClosingWarning">{{ CLOSING_WARNING_CONFIRM }}</button>
        <div class="q-dialog-close"><button class="q-text-btn" type="button" @click="onlineJoinClosingWarning = null">取消</button></div>
      </section>
    </div>

    <!-- 暂时不能线上加入排队 -->
    <div v-if="joinUnavailableVisible" class="q-dim" @click.self="joinUnavailableVisible = false">
      <section class="q-dialog" role="alertdialog" aria-modal="true" aria-label="暂时不能线上加入排队">
        <h2 class="q-dialog-title">暂时不能线上加入排队</h2>
        <p>{{ onlineRegistrationSummary }}。</p>
        <div class="q-dialog-close"><button class="q-text-btn" type="button" @click="joinUnavailableVisible = false">关闭</button></div>
      </section>
    </div>

    <!-- 已在排队 -->
    <div v-if="alreadyQueuedVisible" class="q-dim" @click.self="alreadyQueuedVisible = false">
      <section class="q-dialog" role="alertdialog" aria-modal="true" aria-label="已在排队">
        <h2 class="q-dialog-title">已在排队</h2>
        <p>{{ alreadyQueuedText }}</p>
        <button class="q-primary" type="button" @click="alreadyQueuedOpenOwn">查看我的排队</button>
        <button class="q-secondary is-gap" type="button" @click="alreadyQueuedForOther">为他人创建线上登记</button>
        <div class="q-dialog-close"><button class="q-text-btn" type="button" @click="alreadyQueuedVisible = false">取消</button></div>
      </section>
    </div>

    <!-- 更换“我的排队”标记 -->
    <div v-if="pendingSelfRegistration" class="q-dim" @click.self="pendingSelfRegistration = null">
      <section class="q-dialog" role="alertdialog" aria-modal="true" aria-label="更换我的登记">
        <h2 class="q-dialog-title">更换“我的排队”标记？</h2>
        <p>当前标记的是“{{ markedSelf?.displayId }}”。确认后，将改为跟踪“{{ pendingSelfRegistration.displayId }}”。</p>
        <button class="q-primary" type="button" @click="confirmReplaceMarkedSelf(); openOwnRegistration()">确认更换</button>
        <div class="q-dialog-close"><button class="q-text-btn" type="button" @click="pendingSelfRegistration = null">保留原标记</button></div>
      </section>
    </div>
  </div>
</template>
