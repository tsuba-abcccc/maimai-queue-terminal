<script setup>
import {
  ArrowLeft,
  Check,
  CircleCheck,
  Clock3,
  RefreshCw,
  Search,
  Smartphone,
  TriangleAlert,
  UserPlus,
  X
} from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import MobileProfileSettings from './MobileProfileSettings.vue'
import { notificationSettings } from './notificationKinds.js'
import OperationIcon from './OperationIcon.vue'
import { followOnSiteCheckIn } from './onSiteCheckIn.js'
import PairedQueueTickBox from './PairedQueueTickBox.vue'
import SoloPassTickBox from './SoloPassTickBox.vue'
import { formatMiddleDots, normalizeMachineConfiguration } from './machineConfiguration.js'
import { pairedQueueClockTime } from './pairedQueueCopy.js'
import {
  PREFERENCE_OPTIONS,
  PREFERENCE_RECOMMENDED_BADGE,
  REMEMBER_PREFERENCE_LABEL,
  rememberPreferenceOffered
} from './queueActionAvailability.js'
import { terminalSupportsQueueOperation } from './soloPassCopy.js'
import {
  CONFIRMING_REGISTRATION_DETAIL,
  CONFIRMING_RESULT_TITLE,
  fetchWithTimeout,
  isConnectionLost,
  retryWhileConnectionLost
} from './commandDelivery.js'
import {
  CLOSING_WARNING_CONFIRM,
  CLOSING_WARNING_TITLE,
  NEW_REGISTRATION_WAIT_LABEL,
  NEW_REGISTRATION_WAIT_NOTE,
  closingWarningText,
  newRegistrationWaitText,
  newRegistrationWaitTextWithPaired,
  waitExtendsPastClosing
} from './waitEstimateCopy.js'

const props = defineProps({
  // The session of 使用移动设备登记, or empty while the page opens [onSiteCode].
  token: { type: String, default: '' },
  // The terminal's on-site code (S7, 1.1.0): ?on_site=<code>, with &machine=<A> on step 2 of the
  // terminal's join flow. It checks in the signed-in player's online registration, or opens a
  // session for the code's machine or for a machine chosen here.
  onSiteCode: { type: String, default: '' },
  onSiteMachine: { type: String, default: '' }
})

const QUEUE_API_URL = import.meta.env.VITE_QUEUE_STATUS_API_URL ||
  (typeof window !== 'undefined' ? `${window.location.origin}/api/queue-status` : '/api/queue-status')
const PLAYER_ACCOUNT_API_URL = import.meta.env.VITE_PLAYER_ACCOUNT_API_URL ||
  QUEUE_API_URL.replace(/queue-status\/?(?:\?.*)?$/, 'player-account')
const MOBILE_API_BASE = import.meta.env.VITE_QUEUE_MOBILE_API_BASE ||
  QUEUE_API_URL.replace(/queue-status\/?(?:\?.*)?$/, 'queue-mobile/sessions')
const ON_SITE_API_URL = QUEUE_API_URL.replace(/queue-status\/?(?:\?.*)?$/, 'queue-mobile/on-site')
const COMMAND_API_BASE = import.meta.env.VITE_QUEUE_ONLINE_COMMAND_API_BASE ||
  QUEUE_API_URL.replace(/queue-status\/?(?:\?.*)?$/, 'queue-online/commands')
const PROFILE_COOKIE = 'maimai_q_mobile_profile'
const RESULT_POLL_INTERVAL = 1500
const DEFAULT_NOTIFICATIONS = Object.freeze(notificationSettings(null))
const PROFILE_FORM_ERROR_CODES = new Set([
  'QQ_ALREADY_USED',
  'NICKNAME_ALREADY_USED',
  'NICKNAME_IN_QUEUE',
  'PROFILE_SETTINGS_INVALID'
])
const step = ref('LOADING')
const session = ref(null)
const profiles = ref([])
const selectedProfile = ref(null)
const searchText = ref('')
const searching = ref(false)
const errorDetail = ref('')
const resultDetail = ref('')
const requestId = ref(createRequestId())
// While the registration, or the reading of its result, gets no answer and is made again
// (website review W-L7).
const confirming = ref(false)
// The registration last sent, for 重新提交 when its result is unknown; kept in memory only.
let submittedPayload = null
const rememberedProfileId = ref(readRememberedProfileId())
const selectedPreference = ref(null)
// The tick box of this registration: whether the system may arrange it between this machine
// and the machine paired with it. Unticked unless the player ticks it; no profile stores it.
const allowsPairedArrangement = ref(false)
// The tick box that lets registrations behind pass over this one, as on the status page: it
// starts from the profile's last answer; a new profile starts unticked.
const allowsPassing = ref(false)
// 将本次选择保存为默认游玩偏好: unticked whenever a profile is chosen, as on the terminal.
const rememberPreference = ref(false)
// What the terminal can carry out (capabilities.queue_operations of the session).
const sessionCapabilities = ref(null)
// The machines with the wait of a new registration, and the business hours, as the online join
// reads them (machines[].estimated_wait_minutes, business_hours.closes_at). Older servers leave
// both out: the page then shows no wait and asks nothing about closing time.
const sessionMachines = ref([])
const sessionBusinessHours = ref(null)
// The session in use: [props.token], or the one the on-site code opened.
const sessionToken = ref(props.token)
// Without a signed-in player the server finds profiles only by a search (decided 2026-11-28).
const searchOnly = ref(false)
// A session opened from a code without a machine: the player chooses it on the confirm page,
// after the profile, as on the terminal (join-flow-redesign-2026-12).
const machineChosenOnPhone = ref(false)
const chosenMachineId = ref(null)
// Why the confirm page selected its machine, such as 已选择上次加入的机台.
const machineCaption = ref('')
const checkInFailureTitle = ref('')
// 登录并签到: the account signed in to on this page, with the code still at hand.
const signInForm = reactive({ qq: '', password: '', submitting: false, error: '' })
let signInReturnStep = 'SELECT'
// The warning that the new registration may not play before closing time, asked once before
// the registration is submitted; 仍然继续 is not asked again.
const closingWarningVisible = ref(false)
const closingWarningAcknowledged = ref(false)
const draftMode = ref(null)
const completionDraft = reactive(createCompletionDraft())
const newProfileDraft = reactive(createNewProfileDraft())
let searchTimer
let resultTimer
let searchSequence = 0

const sessionEndpoint = computed(() => (
  `${MOBILE_API_BASE}/${encodeURIComponent(sessionToken.value)}`
))

// The machines to choose from, as the online join lists them: what waits there and the wait of
// a new registration, or why a machine cannot be chosen.
// The page's title while a scan checks an online registration in.
const checkingIn = computed(() => ['SIGN_IN', 'CHECKING_IN', 'CHECKED_IN', 'CHECK_IN_FAILED'].includes(step.value))

const machineChoices = computed(() => sessionMachines.value.map((machine) => {
  const count = Number(machine?.registration_count) || 0
  const minutes = newRegistrationWaitMinutes(machine)
  const available = machine.available === true
  // May end after closing time: it can be chosen, the warning comes before the registration.
  const late = available && waitExtendsPastClosing(minutes, closesAtMillis.value)
  return {
    id: machine.id,
    name: formatMiddleDots(String(machine.name || machine.id)),
    available,
    late,
    minutes,
    description: !available
      ? String(machine.unavailable_reason || '当前不可加入')
      : late
      ? `可能晚于 ${pairedQueueClockTime(closesAtMillis.value)} 闭店`
      : (count === 0 ? '当前没有登记，可以直接开始。' : `${count} 份登记`),
    wait: available && minutes !== null ? newRegistrationWaitText(minutes) : ''
  }
}))

const displayedProfiles = computed(() => {
  const remembered = rememberedProfileId.value
  return [...profiles.value].sort((first, second) => {
    if (first.profileId === remembered) return -1
    if (second.profileId === remembered) return 1
    return 0
  })
})

const confirmationProfile = computed(() => {
  if (draftMode.value === 'NEW') {
    return {
      nickname: newProfileDraft.nickname.trim(),
      gender: newProfileDraft.gender,
      defaultPreference: newProfileDraft.default_preference,
      qqNumber: newProfileDraft.qq_number.trim(),
      setupComplete: true
    }
  }
  return selectedProfile.value
})

const machineConfiguration = computed(() => normalizeMachineConfiguration(
  session.value?.machine_configuration ?? session.value?.machineConfiguration,
  {
    id: session.value?.machine_id ?? session.value?.machineId,
    name: session.value?.machine_name ?? session.value?.machineName
  }
))

const sessionMachineName = computed(() => formatMiddleDots(
  String(session.value?.machine_name ?? session.value?.machineName ?? '当前机台')
))

const singlePlayerMachine = computed(() => machineConfiguration.value.capacity === 1)

const needsCurrentPreference = computed(() => (
  !singlePlayerMachine.value &&
  confirmationProfile.value?.defaultPreference === 'ASK_EVERY_TIME'
))

// What each play preference means, in the words of 更改游玩偏好 and the terminal's join step.
const PREFERENCE_DESCRIPTIONS = Object.fromEntries(
  PREFERENCE_OPTIONS.map((option) => [option.value, option.description])
)

// Under the title 确认加入排队, in the terminal's two sentences.
const confirmationSubtitle = computed(() => (
  singlePlayerMachine.value
    ? `请确认玩家资料。完成后会以单人游玩加入 ${sessionMachineName.value}。`
    : `请确认玩家资料和本次游玩偏好。完成后会加入 ${sessionMachineName.value}。`
))

// The machine that forms a pair with this session's machine, if the venue has set one up.
const pairedMachineName = computed(() => {
  const name = session.value?.paired_machine_name ?? session.value?.pairedMachineName
  return name ? formatMiddleDots(String(name)) : null
})

// The tick box is offered only where the system can arrange registrations between this
// machine and the one paired with it.
const showsPairedTickBox = computed(() => (
  session.value?.paired_machine_queueing_available === true && Boolean(pairedMachineName.value)
))

// This registration's play preference, as it will be submitted.
const effectivePreference = computed(() => (
  singlePlayerMachine.value
    ? 'SOLO'
    : needsCurrentPreference.value
    ? selectedPreference.value
    : confirmationProfile.value?.defaultPreference
))

// Offered where the terminal knows the choice and only for 单人游玩 on a machine for two.
const passingAvailable = computed(() => (
  !singlePlayerMachine.value &&
  terminalSupportsQueueOperation(sessionCapabilities.value, 'SET_ALLOWS_PASSING')
))

const showsPassingTickBox = computed(() => (
  passingAvailable.value && effectivePreference.value === 'SOLO'
))

// A profile that always plays alone gets the tick box on its own, as on the status page.
const passingForSoloDefault = computed(() => (
  showsPassingTickBox.value && !needsCurrentPreference.value
))

// The tick row under the play preference, where the terminal offers it: the profile asks every
// time and the machine takes two players (rememberPreferenceOffered).
const rememberOffered = computed(() => (
  rememberPreferenceOffered(needsCurrentPreference.value, sessionCapabilities.value?.queue_operations)
))

function sessionMachineEntry(machineId) {
  if (!machineId) return null
  return sessionMachines.value.find((machine) => machine?.id === machineId) || null
}

function newRegistrationWaitMinutes(machine) {
  const minutes = machine?.estimated_wait_minutes
  return typeof minutes === 'number' && Number.isFinite(minutes) && minutes >= 0
    ? Math.trunc(minutes)
    : null
}

const currentMachineEntry = computed(() => (
  sessionMachineEntry(session.value?.machine_id ?? session.value?.machineId)
))

// 新登记预计等待 of this session's machine, as the online join shows it. With the tick box for
// the two machines on, the registration may play at the other machine first: that machine's wait
// is shown when it is the earlier one, as the earliest.
const newRegistrationWaitSummary = computed(() => {
  const machine = currentMachineEntry.value
  if (machine?.available !== true) return null
  const pairedMachine = showsPairedTickBox.value && allowsPairedArrangement.value
    ? sessionMachineEntry(session.value?.paired_machine_id ?? session.value?.pairedMachineId)
    : null
  return newRegistrationWaitTextWithPaired(
    newRegistrationWaitMinutes(machine),
    pairedMachine?.available === true ? newRegistrationWaitMinutes(pairedMachine) : null
  )
})

// The closing time of the business hours in force, or null.
const closesAtMillis = computed(() => {
  const hours = sessionBusinessHours.value
  const value = hours?.enabled === true ? hours.closes_at : null
  if (typeof value !== 'number' || !Number.isFinite(value)) return null
  return value < 1_000_000_000_000 ? value * 1000 : value
})

// The sentence of the warning, as the online join and the terminal write it. No other machine is
// named in it: where the machine is chosen on this page, the choice stands above the button.
const closingWarningSentence = computed(() => closingWarningText({
  machineName: sessionMachineName.value,
  minutes: newRegistrationWaitMinutes(currentMachineEntry.value),
  closingTime: closesAtMillis.value === null ? null : pairedQueueClockTime(closesAtMillis.value)
}))

function needsClosingWarning() {
  return !closingWarningAcknowledged.value && waitExtendsPastClosing(
    newRegistrationWaitMinutes(currentMachineEntry.value),
    closesAtMillis.value
  )
}

function confirmClosingWarning() {
  closingWarningVisible.value = false
  closingWarningAcknowledged.value = true
  submitRegistration()
}

const newProfileValid = computed(() => (
  inRange(codePointLength(newProfileDraft.nickname.trim()), [1, 18]) &&
  /^\d{5,12}$/.test(newProfileDraft.qq_number.trim()) &&
  ['MALE', 'FEMALE', 'UNDISCLOSED'].includes(newProfileDraft.gender) &&
  ['SOLO', 'OPEN_TO_JOIN', 'ASK_EVERY_TIME'].includes(newProfileDraft.default_preference)
))

const completionValid = computed(() => (
  selectedProfile.value?.qqPresent || /^\d{5,12}$/.test(completionDraft.qq_number.trim())
))

function inRange(value, [minimum, maximum]) {
  return value >= minimum && value <= maximum
}

function createCompletionDraft() {
  return {
    qq_number: '',
    qq_visibility: 'TERMINAL_ONLY',
    ...DEFAULT_NOTIFICATIONS
  }
}

function createNewProfileDraft() {
  return {
    nickname: '',
    gender: 'UNDISCLOSED',
    default_preference: 'ASK_EVERY_TIME',
    qq_number: '',
    qq_visibility: 'PUBLIC_WEBSITE',
    ...DEFAULT_NOTIFICATIONS
  }
}

function resetDraft(target, source) {
  Object.keys(target).forEach((key) => delete target[key])
  Object.assign(target, source)
}

function updateDraft(target, { key, value }) {
  if (Object.prototype.hasOwnProperty.call(target, key)) target[key] = value
}

function createRequestId() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (character) => {
    const random = Math.floor(Math.random() * 16)
    const value = character === 'x' ? random : (random & 0x3) | 0x8
    return value.toString(16)
  })
}

function codePointLength(value) {
  return [...String(value || '')].length
}

function readRememberedProfileId() {
  if (typeof document === 'undefined') return null
  const item = document.cookie.split(';').map((part) => part.trim()).find((part) => (
    part.startsWith(`${PROFILE_COOKIE}=`)
  ))
  if (!item) return null
  try {
    return decodeURIComponent(item.slice(PROFILE_COOKIE.length + 1)) || null
  } catch {
    return null
  }
}

function rememberProfile(profileId) {
  if (!profileId || typeof document === 'undefined') return
  const secure = window.location.protocol === 'https:' ? '; Secure' : ''
  document.cookie = `${PROFILE_COOKIE}=${encodeURIComponent(profileId)}` +
    `; Max-Age=31536000; Path=/; SameSite=Lax${secure}`
  rememberedProfileId.value = profileId
}

function forgetRememberedProfile() {
  if (typeof document === 'undefined') return
  const secure = window.location.protocol === 'https:' ? '; Secure' : ''
  document.cookie = `${PROFILE_COOKIE}=; Max-Age=0; Path=/; SameSite=Lax${secure}`
  rememberedProfileId.value = null
}

// A request without a response throws ConnectionLostError (commandDelivery.js).
async function requestJson(url, options = {}) {
  const response = await fetchWithTimeout(url, {
    cache: 'no-store',
    headers: { Accept: 'application/json', ...(options.headers || {}) },
    ...options
  })
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) {
    const error = new Error(payload.error || '请求暂时无法完成。')
    error.code = payload.code
    error.status = response.status
    throw error
  }
  return payload
}

function normalizeProfile(source) {
  if (!source?.profile_id || !source?.nickname) return null
  return {
    profileId: source.profile_id,
    publicPlayerId: source.public_player_id || null,
    publicPlayerIdAliases: Array.isArray(source.public_player_id_aliases)
      ? source.public_player_id_aliases.filter((value) => /^\d{6}$/.test(value))
      : [],
    nickname: source.nickname,
    gender: source.gender || 'UNDISCLOSED',
    defaultPreference: source.default_preference,
    qqNumber: source.qq_number || null,
    qqPresent: source.qq_present === true,
    qqPublic: source.qq_public === true,
    notificationSettings: notificationSettings(source),
    setupComplete: source.setup_complete === true,
    // Whether this profile's player has already been shown the explanation of the tick box.
    pairedQueueExplanationShown: source.paired_machine_queueing_introduced === true,
    // The same for the explanation of letting others pass.
    passingExplanationShown: source.passing_introduced === true,
    // The player's last answer to the passing tick box.
    lastAllowsPassing: source.last_allows_passing === true,
    // The machine this profile joined last, by its letter; the confirm page selects it again.
    lastJoinedMachineId: source.last_joined_machine_id || null,
    revision: Number(source.profile_revision) || 1,
    usageCount: Number(source.usage_count) || 0,
    lastUsedAt: Number(source.last_used_at) || null
  }
}

async function initialize() {
  step.value = 'LOADING'
  errorDetail.value = ''
  try {
    const result = await requestJson(`${sessionEndpoint.value}/result`)
    if (result.status !== 'OPEN') {
      applyCommandResult(result)
      return
    }
    const loaded = await loadProfiles('')
    if (!loaded) return
    // A code without a machine: the profile comes first and its confirm page chooses the
    // machine, as on the terminal (join-flow-redesign-2026-12).
    await continueWithProfiles()
  } catch (error) {
    if (isTemporaryRequestError(error)) {
      step.value = 'ERROR'
      errorDetail.value = error?.message || '无法打开这次移动设备登记。'
    } else {
      step.value = 'REJECTED'
      resultDetail.value = error?.message || '这次移动设备登记已经结束。'
    }
  }
}

// The signed-in player's profile, or the one this browser remembers, or the choice of profiles.
async function continueWithProfiles() {
  try {
    const accountProfile = await readLoggedInProfile()
    if (accountProfile) {
      const loggedInProfile = findLoggedInProfile(accountProfile)
      if (loggedInProfile) {
        selectProfile(loggedInProfile)
        return
      }
      // The account may belong to another venue or the terminal has not
      // received its latest profile sync. Do not infer identity from QQ or
      // nickname; let the player explicitly choose a local profile instead.
      errorDetail.value = '当前登录的玩家资料暂未出现在当前机厅的玩家资料库中，请重新登录或手动选择玩家资料。'
    }
    const rememberedProfile = accountProfile
      ? null
      : profiles.value.find((profile) => profile.profileId === rememberedProfileId.value)
    if (rememberedProfile) {
      selectProfile(rememberedProfile)
      return
    }
    if (rememberedProfileId.value) forgetRememberedProfile()
    step.value = 'SELECT'
  } catch (error) {
    if (isTemporaryRequestError(error)) {
      step.value = 'ERROR'
      errorDetail.value = error?.message || '无法打开这次移动设备登记。'
    } else {
      step.value = 'REJECTED'
      resultDetail.value = error?.message || '这次移动设备登记已经结束。'
    }
  }
}

async function readLoggedInProfile() {
  try {
    const payload = await requestJson(PLAYER_ACCOUNT_API_URL, {
      credentials: 'include'
    })
    return payload?.account?.profile || null
  } catch {
    // A missing account is the normal anonymous path. An unavailable account
    // endpoint must not prevent the QR registration flow from working.
    return null
  }
}

function findLoggedInProfile(accountProfile) {
  const profileId = String(accountProfile?.profile_id || '')
  const publicPlayerId = String(accountProfile?.public_player_id || '')
  if (profileId) {
    const exactProfile = profiles.value.find((profile) => profile.profileId === profileId)
    if (exactProfile) return exactProfile
  }
  if (!/^\d{6}$/.test(publicPlayerId)) return null
  return profiles.value.find((profile) => (
    profile.publicPlayerId === publicPlayerId ||
    profile.publicPlayerIdAliases.includes(publicPlayerId)
  )) || null
}

async function loadProfiles(query) {
  const sequence = ++searchSequence
  searching.value = true
  try {
    const url = new URL(sessionEndpoint.value, window.location.href)
    if (query.trim()) url.searchParams.set('q', query.trim())
    // Without a signed-in player, the one profile this browser chose last time is still given.
    if (rememberedProfileId.value) url.searchParams.set('remembered', rememberedProfileId.value)
    // The player account's cookie goes along, so that a signed-in player's own profile is listed
    // (the server lists profiles without a search only for a signed-in player).
    const payload = await requestJson(url, { credentials: 'include' })
    if (sequence !== searchSequence) return
    session.value = payload.session || null
    searchOnly.value = payload.search_only === true
    machineChosenOnPhone.value = Boolean(session.value) &&
      !(session.value.machine_id ?? session.value.machineId)
    sessionCapabilities.value = payload.capabilities || null
    sessionMachines.value = Array.isArray(payload.machines) ? payload.machines : []
    sessionBusinessHours.value = payload.business_hours || null
    if (machineChosenOnPhone.value && chosenMachineId.value) applyChosenMachine()
    profiles.value = Array.isArray(payload.profiles)
      ? payload.profiles.map(normalizeProfile).filter(Boolean)
      : []
    const canonicalRememberedProfile = payload.profile_aliases?.[rememberedProfileId.value]
    if (
      canonicalRememberedProfile &&
      profiles.value.some((profile) => profile.profileId === canonicalRememberedProfile)
    ) {
      rememberProfile(canonicalRememberedProfile)
    }
    errorDetail.value = ''
    return true
  } catch (error) {
    if (sequence !== searchSequence) return
    errorDetail.value = error?.message || '玩家资料库暂时无法读取。'
    if (!session.value) step.value = 'ERROR'
    return false
  } finally {
    if (sequence === searchSequence) searching.value = false
  }
}

function selectProfile(profile) {
  selectedProfile.value = profile
  if (machineChosenOnPhone.value) preselectMachine(profile)
  allowsPairedArrangement.value = false
  rememberPreference.value = false
  allowsPassing.value = profile.lastAllowsPassing === true
  selectedPreference.value = singlePlayerMachine.value
    ? 'SOLO'
    : profile.defaultPreference === 'ASK_EVERY_TIME'
    ? null
    : profile.defaultPreference
  errorDetail.value = ''
  if (profile.setupComplete) {
    draftMode.value = 'EXISTING'
    step.value = 'CONFIRM'
    return
  }
  resetDraft(completionDraft, {
    ...createCompletionDraft(),
    ...profile.notificationSettings,
    qq_visibility: profile.qqPublic ? 'PUBLIC_WEBSITE' : 'TERMINAL_ONLY'
  })
  draftMode.value = 'COMPLETE'
  step.value = 'COMPLETE'
}

function beginNewProfile() {
  selectedProfile.value = null
  allowsPairedArrangement.value = false
  rememberPreference.value = false
  allowsPassing.value = false
  selectedPreference.value = null
  requestId.value = createRequestId()
  resetDraft(newProfileDraft, createNewProfileDraft())
  draftMode.value = 'NEW'
  step.value = 'NEW'
  errorDetail.value = ''
}

function continueNewProfile() {
  if (!newProfileValid.value) return
  if (machineChosenOnPhone.value) preselectMachine(null)
  selectedPreference.value = singlePlayerMachine.value
    ? 'SOLO'
    : newProfileDraft.default_preference === 'ASK_EVERY_TIME'
    ? null
    : newProfileDraft.default_preference
  errorDetail.value = ''
  step.value = 'CONFIRM'
}

function continueProfileCompletion() {
  if (!completionValid.value) return
  errorDetail.value = ''
  step.value = 'CONFIRM'
}

function returnFromConfirmation() {
  if (draftMode.value === 'NEW') step.value = 'NEW'
  else if (draftMode.value === 'COMPLETE') step.value = 'COMPLETE'
  else step.value = 'SELECT'
}

function notificationPayload(draft) {
  return {
    qq_visibility: draft.qq_visibility,
    ...notificationSettings(draft)
  }
}

async function submitRegistration() {
  const profile = confirmationProfile.value
  const preference = singlePlayerMachine.value
    ? 'SOLO'
    : needsCurrentPreference.value
    ? selectedPreference.value
    : profile?.defaultPreference
  if (machineChosenOnPhone.value && !chosenMachineId.value) {
    errorDetail.value = '请先选择机台。'
    return
  }
  if (!profile || !['SOLO', 'OPEN_TO_JOIN'].includes(preference)) {
    errorDetail.value = '请选择本次游玩偏好。'
    return
  }
  // As the online join asks before it submits a registration that may come too late.
  if (needsClosingWarning()) {
    closingWarningVisible.value = true
    return
  }
  const payload = {
    request_id: requestId.value,
    preference
  }
  // The machine chosen here, for a session opened from a code without one.
  if (machineChosenOnPhone.value) payload.machine_id = chosenMachineId.value
  // Sent only when ticked: the terminal then stores the chosen preference as the profile's
  // default.
  if (rememberOffered.value && rememberPreference.value) payload.remember_preference = true
  // The tick box belongs to this registration alone. It is sent only where it was offered.
  if (showsPairedTickBox.value) {
    payload.also_queues_at_paired_machine = allowsPairedArrangement.value
  }
  // Sent, ticked or not, wherever the box was offered; the profile remembers the answer.
  if (passingAvailable.value && preference === 'SOLO') {
    payload.allows_passing = allowsPassing.value
  }
  if (draftMode.value === 'NEW') {
    payload.new_profile = {
      nickname: newProfileDraft.nickname.trim(),
      gender: newProfileDraft.gender,
      default_preference: newProfileDraft.default_preference,
      qq_number: newProfileDraft.qq_number.trim(),
      ...notificationPayload(newProfileDraft)
    }
  } else {
    payload.profile_id = selectedProfile.value.profileId
    payload.expected_profile_revision = selectedProfile.value.revision
    if (draftMode.value === 'COMPLETE') {
      payload.profile_completion = notificationPayload(completionDraft)
      if (!selectedProfile.value.qqPresent) {
        payload.profile_completion.qq_number = completionDraft.qq_number.trim()
      }
    }
  }

  await sendRegistration(payload)
}

// Sends the registration. A request that gets no answer is sent again unchanged, with the same
// request_id, so that the server returns the registration it already holds instead of creating
// another; meanwhile the page says the result is being confirmed (website review W-L7).
async function sendRegistration(payload, resending = false) {
  submittedPayload = payload
  step.value = 'SUBMITTING'
  confirming.value = resending
  errorDetail.value = ''
  try {
    const result = await retryWhileConnectionLost(() => requestJson(`${sessionEndpoint.value}/submit`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    }), { onConnectionLost: () => { confirming.value = true } })
    confirming.value = false
    applyCommandResult(result)
  } catch (error) {
    confirming.value = false
    if (PROFILE_FORM_ERROR_CODES.has(error?.code) && draftMode.value === 'NEW') {
      step.value = 'NEW'
      errorDetail.value = error.message
      return
    }
    if (PROFILE_FORM_ERROR_CODES.has(error?.code) && draftMode.value === 'COMPLETE') {
      step.value = 'COMPLETE'
      errorDetail.value = error.message
      return
    }
    if (['PLAYER_ALREADY_REGISTERED', 'PLAYER_OPERATION_PENDING'].includes(error?.code)) {
      step.value = 'CONFIRM'
      errorDetail.value = error.message
      return
    }
    if (isConnectionLost(error)) {
      // The registration may have been created; 重新提交 sends the same request again.
      step.value = 'SUBMIT_ERROR'
      resultDetail.value = '暂时无法确认登记是否已经提交。'
    } else if (isTemporaryRequestError(error)) {
      step.value = 'SUBMIT_ERROR'
      resultDetail.value = error?.message || '暂时无法确认登记是否已经提交。'
    } else {
      step.value = 'ERROR'
      errorDetail.value = error?.message || '这次登记未能提交，请重新核对资料。'
    }
  }
}

// 重新提交 when the result is unknown: the same request, with the same request_id.
function resendRegistration() {
  if (submittedPayload) sendRegistration(submittedPayload, true)
  else submitRegistration()
}

function applyCommandResult(result) {
  window.clearTimeout(resultTimer)
  resultTimer = null
  const status = result?.status
  if (status === 'PENDING' || status === 'CLAIMED') {
    step.value = 'PENDING'
    resultDetail.value = '正在等待现场终端确认。'
    resultTimer = window.setTimeout(pollResult, RESULT_POLL_INTERVAL)
    return
  }
  if (status === 'APPLIED') {
    if (result.profile_id) rememberProfile(result.profile_id)
    step.value = 'SUCCESS'
    resultDetail.value = result.result_detail || '已通过移动设备加入排队。'
    return
  }
  if (status === 'REJECTED' || status === 'TIMED_OUT' || status === 'UNAVAILABLE') {
    step.value = 'REJECTED'
    resultDetail.value = result.result_detail || '现场终端没有执行这次登记。'
    return
  }
  step.value = 'ERROR'
  errorDetail.value = '这次移动设备登记的状态无法识别，请在终端重新打开。'
}

// A reading that gets no answer is made again, a little later each time, while the page says the
// result is being confirmed (website review W-L7).
async function pollResult() {
  try {
    const result = await retryWhileConnectionLost(
      () => requestJson(`${sessionEndpoint.value}/result`),
      { onConnectionLost: () => { confirming.value = true } }
    )
    confirming.value = false
    applyCommandResult(result)
  } catch (error) {
    confirming.value = false
    if (isTemporaryRequestError(error)) {
      step.value = 'RESULT_ERROR'
      resultDetail.value = error?.message || '暂时无法读取终端处理结果。'
    } else {
      step.value = 'REJECTED'
      resultDetail.value = error?.message || '这次移动设备登记已经结束。'
    }
  }
}

function isTemporaryRequestError(error) {
  return !Number.isInteger(error?.status) || error.status >= 500
}

function retryResult() {
  step.value = 'PENDING'
  resultDetail.value = '正在重新读取现场终端的处理结果。'
  pollResult()
}

function leaveFlow() {
  const url = new URL(window.location.href)
  url.searchParams.delete('mobile_registration')
  url.searchParams.delete('on_site')
  url.searchParams.delete('machine')
  window.location.assign(`${url.pathname}${url.search}${url.hash}`)
}

function preferenceLabel(value) {
  if (value === 'SOLO') return '单人游玩'
  if (value === 'OPEN_TO_JOIN') return '允许他人加入'
  return '每次询问'
}

function genderLabel(value) {
  if (value === 'MALE') return '男'
  if (value === 'FEMALE') return '女'
  return '不愿透露'
}

function genderSymbol(value) {
  if (value === 'MALE') return '♂'
  if (value === 'FEMALE') return '♀'
  return ''
}

function recentUsageText(profile) {
  if (!profile.lastUsedAt) return profile.usageCount ? `已使用 ${profile.usageCount} 次` : '尚未使用'
  return `${new Date(profile.lastUsedAt).toLocaleDateString('zh-CN')} 使用过`
}

watch(searchText, (value) => {
  window.clearTimeout(searchTimer)
  if (step.value !== 'SELECT') return
  searchTimer = window.setTimeout(() => loadProfiles(value), 280)
})

// The session's machine fields from the machine chosen here, so that the rest of the page reads
// them as it reads a session opened for a machine.
function applyChosenMachine() {
  if (!session.value) return
  const machine = sessionMachineEntry(chosenMachineId.value)
  if (!machine) {
    session.value = {
      ...session.value,
      machine_id: null,
      machine_name: null,
      machine_configuration: null,
      paired_machine_id: null,
      paired_machine_name: null
    }
    return
  }
  const paired = sessionMachineEntry(machine.paired_machine_id)
  session.value = {
    ...session.value,
    machine_id: machine.id,
    machine_name: machine.name,
    machine_configuration: machine.configuration,
    paired_machine_id: paired ? paired.id : null,
    paired_machine_name: paired ? paired.name : null
  }
}

// The machine the confirm page selects for a code without one: the one the profile joined last,
// else the shortest new wait; never one that cannot be chosen or may end after closing time
// (join-flow-redesign-2026-12, as the terminal). None when no machine can be selected so.
function preselectMachine(profile) {
  const candidates = machineChoices.value.filter((machine) => machine.available && !machine.late)
  const last = profile?.lastJoinedMachineId
    ? candidates.find((machine) => machine.id === profile.lastJoinedMachineId)
    : null
  const shortest = [...candidates].sort((first, second) => (
    (first.minutes ?? Number.MAX_SAFE_INTEGER) - (second.minutes ?? Number.MAX_SAFE_INTEGER)
  ))[0]
  const chosen = last || shortest || null
  chosenMachineId.value = chosen ? chosen.id : null
  machineCaption.value = !chosen
    ? ''
    : last
    ? '已选择上次加入的机台'
    : profile && !profile.lastJoinedMachineId
    ? '没有上次加入的记录，已选择新登记预计等待最短的机台'
    : '已选择新登记预计等待最短的机台'
  closingWarningAcknowledged.value = false
  applyChosenMachine()
}

// A machine chosen on the confirm page: the tick box of a pair starts again, and the preference
// follows a machine for one player, as on the terminal.
function chooseMachine(machine) {
  if (!machine.available || machine.id === chosenMachineId.value) return
  const wasForOnePlayer = singlePlayerMachine.value
  chosenMachineId.value = machine.id
  machineCaption.value = '已改选'
  applyChosenMachine()
  allowsPairedArrangement.value = false
  closingWarningAcknowledged.value = false
  errorDetail.value = ''
  if (singlePlayerMachine.value) {
    selectedPreference.value = 'SOLO'
  } else if (wasForOnePlayer) {
    const preference = confirmationProfile.value?.defaultPreference
    selectedPreference.value = preference === 'ASK_EVERY_TIME' ? null : preference || null
  }
}

function csrfHeaders() {
  const cookie = document.cookie.split('; ').find((part) => part.startsWith('maimai_q_session_csrf='))
  return cookie ? { 'X-CSRF-Token': decodeURIComponent(cookie.slice('maimai_q_session_csrf='.length)) } : {}
}

// The terminal's on-site code: the server checks it, then checks in the signed-in player's
// online registration, or opens a session for this page (S7).
async function openOnSiteCode() {
  step.value = 'LOADING'
  errorDetail.value = ''
  let payload
  try {
    payload = await requestJson(ON_SITE_API_URL, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
      body: JSON.stringify({
        request_id: createRequestId(),
        code: props.onSiteCode,
        ...(props.onSiteMachine ? { machine_id: props.onSiteMachine } : {})
      })
    })
  } catch (error) {
    step.value = 'ON_SITE_ERROR'
    errorDetail.value = error?.message || '无法打开这次移动设备登记。'
    return
  }
  const url = new URL(window.location.href)
  url.searchParams.delete('on_site')
  url.searchParams.delete('machine')
  if (payload.kind === 'CHECK_IN') {
    // 登录并签到: the session opened before signing in is not continued by a reload.
    url.searchParams.delete('mobile_registration')
    window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`)
    await followCheckIn(payload.command?.command_id)
    return
  }
  // The page goes on as for the terminal's own link, which a reload opens again.
  sessionToken.value = payload.session_token
  url.searchParams.set('mobile_registration', payload.session_token)
  window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`)
  await initialize()
}

async function followCheckIn(commandId) {
  step.value = 'CHECKING_IN'
  const result = await followOnSiteCheckIn(() => (
    requestJson(`${COMMAND_API_BASE}/${encodeURIComponent(commandId)}`, { credentials: 'include' })
  ))
  if (result.kind === 'DONE') {
    step.value = 'CHECKED_IN'
    return
  }
  checkInFailureTitle.value = result.title
  resultDetail.value = result.detail
  step.value = 'CHECK_IN_FAILED'
}

function beginSignIn() {
  signInReturnStep = step.value
  signInForm.error = ''
  step.value = 'SIGN_IN'
}

// Signs in and opens the code again: the player's waiting online registration is checked in, and
// without one the page goes on as for a signed-in player (the code is accepted for a few minutes).
async function signInAndCheckIn() {
  if (signInForm.submitting) return
  if (!/^\d{5,12}$/.test(signInForm.qq)) {
    signInForm.error = '请输入 5 至 12 位数字的 QQ 号。'
    return
  }
  signInForm.submitting = true
  signInForm.error = ''
  try {
    await requestJson(`${PLAYER_ACCOUNT_API_URL}/login`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ qq: signInForm.qq, password: signInForm.password })
    })
  } catch (error) {
    signInForm.error = error?.message || '暂时无法登录，请稍后重试。'
    return
  } finally {
    signInForm.submitting = false
  }
  signInForm.password = ''
  await openOnSiteCode()
}

onMounted(() => (props.onSiteCode ? openOnSiteCode() : initialize()))
onBeforeUnmount(() => {
  window.clearTimeout(searchTimer)
  window.clearTimeout(resultTimer)
})
</script>

<template>
  <Teleport to="body">
    <div class="mobile-registration-shell">
      <main class="mobile-registration-page">
        <header class="mobile-registration-header">
          <div class="mobile-registration-brand">
            <div>
              <h1><svg class="mobile-title-icon" width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M17 1.01L7 1c-1.1 0-2 .9-2 2v18c0 1.1.9 2 2 2h10c1.1 0 2-.9 2-2V3c0-1.1-.9-1.99-2-1.99zM16 18H8c-.55 0-1-.45-1-1V7c0-.55.45-1 1-1h8c.55 0 1 .45 1 1v10c0 .55-.45 1-1 1z" /></svg>{{ checkingIn ? '现场签到' : '使用移动设备登记' }}</h1>
              <p v-if="!checkingIn && session && !(machineChosenOnPhone && !chosenMachineId)">{{ sessionMachineName }}</p>
              <p v-else-if="!checkingIn">连接现场终端</p>
            </div>
          </div>
          <button type="button" title="返回队列" aria-label="返回队列" @click="leaveFlow">
            <X :size="20" aria-hidden="true" />
          </button>
        </header>

        <section v-if="step === 'LOADING' || step === 'SUBMITTING'" class="mobile-registration-result" aria-live="polite">
          <span class="is-progress" aria-hidden="true"><RefreshCw :size="25" /></span>
          <h2>{{ step === 'LOADING' ? '正在读取玩家资料库' : confirming ? CONFIRMING_RESULT_TITLE : '正在提交登记' }}</h2>
          <p>{{ step === 'LOADING' ? '请稍候。' : confirming ? CONFIRMING_REGISTRATION_DETAIL : '请保持页面打开，重复提交不会创建多份登记。' }}</p>
        </section>

        <section v-else-if="step === 'ERROR'" class="mobile-registration-result is-error" aria-live="assertive">
          <span aria-hidden="true"><TriangleAlert :size="25" /></span>
          <h2>无法继续移动设备登记</h2>
          <p>{{ errorDetail }}</p>
          <button class="mobile-primary" type="button" @click="initialize">重试</button>
          <button class="mobile-secondary" type="button" @click="leaveFlow">返回队列</button>
        </section>

        <template v-else-if="step === 'SELECT'">
          <section class="mobile-registration-intro">
            <div>
              <span>现场登记</span>
              <h2>选择玩家资料</h2>
              <p>{{ searchOnly ? '搜索并选择本人的玩家资料。' : '从当前机厅的玩家资料库中选择。' }}此浏览器会记住上次成功使用的玩家资料，下次打开时直接进入确认页面，也可以返回选择其他玩家资料。</p>
            </div>
            <button type="button" @click="beginNewProfile"><UserPlus :size="17" aria-hidden="true" />创建玩家资料</button>
          </section>
          <label class="mobile-search">
            <Search :size="18" aria-hidden="true" />
            <input v-model="searchText" type="search" maxlength="32" autocomplete="off" placeholder="搜索昵称、QQ 号或玩家编号" />
            <RefreshCw v-if="searching" :size="16" class="is-spinning" aria-label="正在搜索" />
          </label>
          <p v-if="searchOnly && (!searchText.trim() || !displayedProfiles.length)" class="mobile-search-hint">输入昵称，或完整的 QQ 号、玩家编号，搜索本人的玩家资料。</p>
          <div v-if="searchOnly && onSiteCode" class="mobile-check-in-offer">
            <p>已有线上登记的玩家，登录玩家账户后即可完成签到。</p>
            <button class="mobile-primary" type="button" @click="beginSignIn"><OperationIcon name="check-in" :size="18" />登录并签到</button>
            <p>还没有玩家账户时，请在现场终端点击本人的登记。</p>
          </div>
          <p v-if="errorDetail" class="mobile-form-error" role="alert">{{ errorDetail }}</p>
          <div v-if="displayedProfiles.length" class="mobile-profile-grid">
            <button v-for="profile in displayedProfiles" :key="profile.profileId" type="button"
              :class="{ 'is-remembered': profile.profileId === rememberedProfileId }" @click="selectProfile(profile)">
              <span v-if="profile.profileId === rememberedProfileId" class="mobile-profile-remembered">上次使用</span>
              <strong>{{ profile.nickname }}<em :class="`is-${profile.gender.toLowerCase()}`">{{ genderSymbol(profile.gender) }}</em></strong>
              <small>{{ formatMiddleDots(`${preferenceLabel(profile.defaultPreference)}·${recentUsageText(profile)}`) }}</small>
              <small v-if="profile.publicPlayerId">玩家编号：{{ profile.publicPlayerId }}</small>
              <small v-if="profile.qqNumber">QQ：{{ profile.qqNumber }}</small>
              <span v-if="!profile.setupComplete" class="mobile-profile-incomplete">需要补全资料</span>
            </button>
          </div>
          <div v-else-if="!(searchOnly && !searchText.trim())" class="mobile-empty">
            <strong>{{ searching ? '正在搜索' : '没有找到玩家资料' }}</strong>
            <p>{{ searching ? '请稍候。' : '可以更换关键词，或创建一份玩家资料。' }}</p>
          </div>
        </template>

        <template v-else-if="step === 'NEW'">
          <section class="mobile-step-heading">
            <button type="button" aria-label="返回选择玩家资料" @click="step = 'SELECT'"><ArrowLeft :size="19" /></button>
            <div><span>创建资料</span><h2>填写玩家资料</h2><p>所有设置会保存到现场玩家资料库。</p></div>
          </section>
          <form class="mobile-form" @submit.prevent="continueNewProfile">
            <label><span>玩家昵称</span><input v-model="newProfileDraft.nickname" maxlength="18" autocomplete="off" placeholder="输入现场容易辨认的昵称" /></label>
            <fieldset><legend>性别</legend><div class="mobile-choice-row is-three">
              <button v-for="value in ['MALE', 'FEMALE', 'UNDISCLOSED']" :key="value" type="button"
                :class="{ active: newProfileDraft.gender === value }" @click="newProfileDraft.gender = value">{{ genderLabel(value) }}</button>
            </div></fieldset>
            <label><span>QQ 号</span><input v-model="newProfileDraft.qq_number" inputmode="numeric" maxlength="12" autocomplete="off" placeholder="5 至 12 位数字" @input="newProfileDraft.qq_number = newProfileDraft.qq_number.replace(/\D/g, '').slice(0, 12)" /><small>QQ 用于现场联系、Bot 识别和排队通知。</small></label>
            <fieldset><legend>默认游玩偏好</legend><div class="mobile-choice-row is-three">
              <button v-for="value in ['SOLO', 'OPEN_TO_JOIN', 'ASK_EVERY_TIME']" :key="value" type="button"
                :class="{ active: newProfileDraft.default_preference === value }" @click="newProfileDraft.default_preference = value">{{ preferenceLabel(value) }}</button>
            </div></fieldset>
            <MobileProfileSettings :settings="newProfileDraft"
              @change="updateDraft(newProfileDraft, $event)" />
            <p v-if="errorDetail" class="mobile-form-error" role="alert">{{ errorDetail }}</p>
            <button class="mobile-primary" type="submit" :disabled="!newProfileValid">继续核对</button>
          </form>
        </template>

        <template v-else-if="step === 'COMPLETE'">
          <section class="mobile-step-heading">
            <button type="button" aria-label="返回选择玩家资料" @click="step = 'SELECT'"><ArrowLeft :size="19" /></button>
            <div><span>补全资料</span><h2>{{ selectedProfile.nickname }}</h2><p>确认 QQ 显示范围和排队通知设置后，才能继续使用这份资料。</p></div>
          </section>
          <form class="mobile-form" @submit.prevent="continueProfileCompletion">
            <label v-if="!selectedProfile.qqPresent"><span>QQ 号</span><input v-model="completionDraft.qq_number" inputmode="numeric" maxlength="12" autocomplete="off" placeholder="5 至 12 位数字" @input="completionDraft.qq_number = completionDraft.qq_number.replace(/\D/g, '').slice(0, 12)" /></label>
            <p v-else class="mobile-information"><Check :size="17" aria-hidden="true" />原有 QQ 会继续保留，无需重新填写。</p>
            <MobileProfileSettings :settings="completionDraft"
              @change="updateDraft(completionDraft, $event)" />
            <p v-if="errorDetail" class="mobile-form-error" role="alert">{{ errorDetail }}</p>
            <button class="mobile-primary" type="submit" :disabled="!completionValid">继续核对</button>
          </form>
        </template>

        <template v-else-if="step === 'CONFIRM'">
          <section class="mobile-step-heading">
            <button type="button" aria-label="返回修改" @click="returnFromConfirmation"><ArrowLeft :size="19" /></button>
            <div><span>信息核对</span><h2>确认加入排队</h2><p>{{ confirmationSubtitle }}</p></div>
          </section>
          <section class="mobile-confirmation">
            <dl>
              <div><dt>玩家昵称</dt><dd>{{ confirmationProfile.nickname }} {{ genderSymbol(confirmationProfile.gender) }}</dd></div>
              <div v-if="confirmationProfile.publicPlayerId"><dt>玩家编号</dt><dd>{{ confirmationProfile.publicPlayerId }}</dd></div>
              <div v-if="!machineChosenOnPhone"><dt>排队机台</dt><dd>{{ sessionMachineName }}</dd></div>
              <div><dt>默认游玩偏好</dt><dd>{{ preferenceLabel(confirmationProfile.defaultPreference) }}</dd></div>
              <div v-if="draftMode === 'NEW'"><dt>QQ</dt><dd>{{ confirmationProfile.qqNumber }}</dd></div>
            </dl>
            <!-- A code without a machine: the machine is chosen here, after the profile, as on the
              terminal's confirm page (join-flow-redesign-2026-12). -->
            <section v-if="machineChosenOnPhone" class="mobile-machine-choice">
              <h3><span>机台</span><small v-if="machineCaption">{{ machineCaption }}</small></h3>
              <div class="mobile-machine-list">
                <button v-for="machine in machineChoices" :key="machine.id" type="button" :disabled="!machine.available"
                  :class="{ 'is-selected': machine.id === chosenMachineId }" :aria-pressed="machine.id === chosenMachineId"
                  @click="chooseMachine(machine)">
                  <span><strong>{{ machine.name }}</strong><small :class="{ 'is-late': machine.late }">{{ machine.description }}</small></span>
                  <span v-if="machine.wait" class="mobile-machine-wait"><small>{{ NEW_REGISTRATION_WAIT_LABEL }}</small><strong>{{ machine.wait }}</strong></span>
                </button>
              </div>
            </section>
            <fieldset v-if="needsCurrentPreference || showsPairedTickBox || passingForSoloDefault">
              <legend>本次游玩偏好</legend>
              <div v-if="needsCurrentPreference" class="mobile-preference-cards" :class="{ 'is-stacked': passingAvailable }">
                <!-- In the terminal's order and words: 单人游玩 first, then 允许他人加入, which is
                  marked 推荐. The tick box sits inside 单人游玩, as on the terminal and the status page. -->
                <div class="mobile-preference-option" :class="{ active: selectedPreference === 'SOLO' }">
                  <button type="button" @click="selectedPreference = 'SOLO'"><strong>单人游玩</strong><span>{{ PREFERENCE_DESCRIPTIONS.SOLO }}</span></button>
                  <SoloPassTickBox v-if="showsPassingTickBox" v-model="allowsPassing"
                    :explanation-shown="draftMode !== 'NEW' && selectedProfile?.passingExplanationShown === true"
                    :explanation-key="draftMode === 'NEW' ? 'new-profile' : (selectedProfile?.profileId || '')" />
                </div>
                <button type="button" :class="{ active: selectedPreference === 'OPEN_TO_JOIN' }" @click="selectedPreference = 'OPEN_TO_JOIN'"><strong>允许他人加入<em class="mobile-preference-recommended">{{ PREFERENCE_RECOMMENDED_BADGE }}</em></strong><span>{{ PREFERENCE_DESCRIPTIONS.OPEN_TO_JOIN }}</span></button>
              </div>
              <label v-if="rememberOffered" class="mobile-remember">
                <input v-model="rememberPreference" type="checkbox" />
                <span>{{ REMEMBER_PREFERENCE_LABEL }}</span>
              </label>
              <div v-if="passingForSoloDefault" class="mobile-solo-default">
                <p>本次将使用“单人游玩”。</p>
                <SoloPassTickBox v-model="allowsPassing"
                  :explanation-shown="draftMode !== 'NEW' && selectedProfile?.passingExplanationShown === true"
                  :explanation-key="draftMode === 'NEW' ? 'new-profile' : (selectedProfile?.profileId || '')" />
              </div>
              <PairedQueueTickBox v-if="showsPairedTickBox" v-model="allowsPairedArrangement"
                :paired-machine-name="pairedMachineName"
                :explanation-shown="draftMode !== 'NEW' && selectedProfile?.pairedQueueExplanationShown === true"
                :explanation-key="draftMode === 'NEW' ? 'new-profile' : (selectedProfile?.profileId || '')" />
            </fieldset>
            <p v-if="singlePlayerMachine" class="mobile-information">
              <Smartphone :size="17" aria-hidden="true" />
              {{ sessionMachineName }} 仅能容纳一人游玩，本次将使用“单人游玩”。玩家资料中的默认游玩偏好不会改变。
            </p>
            <!-- Under the choices that change it, as in the online join. -->
            <div v-if="newRegistrationWaitSummary" class="mobile-wait-summary" aria-live="polite">
              <span>{{ NEW_REGISTRATION_WAIT_LABEL }}</span>
              <strong>{{ newRegistrationWaitSummary }}</strong>
              <small>{{ NEW_REGISTRATION_WAIT_NOTE }}</small>
            </div>
            <p class="mobile-information"><Smartphone :size="17" aria-hidden="true" />这份登记在现场扫码创建，提交成功后无需签到。</p>
            <p v-if="errorDetail" class="mobile-form-error" role="alert">{{ errorDetail }}</p>
            <button class="mobile-primary" type="button" :disabled="(needsCurrentPreference && !selectedPreference) || (machineChosenOnPhone && !chosenMachineId)" @click="submitRegistration">完成并加入排队</button>
          </section>
        </template>

        <section v-else-if="step === 'PENDING'" class="mobile-registration-result" aria-live="polite">
          <span class="is-progress" aria-hidden="true"><Clock3 :size="25" /></span>
          <h2>{{ confirming ? CONFIRMING_RESULT_TITLE : '正在等待现场终端确认' }}</h2>
          <p>{{ confirming ? CONFIRMING_REGISTRATION_DETAIL : '请保持页面打开。现场终端会再次检查机台状态、玩家资料和重复登记，完成后会显示最终结果。' }}</p>
        </section>

        <section v-else-if="step === 'SUBMIT_ERROR'" class="mobile-registration-result is-error" aria-live="assertive">
          <span aria-hidden="true"><TriangleAlert :size="25" /></span>
          <h2>暂时无法确认提交结果</h2>
          <p>{{ resultDetail }}</p>
          <p class="mobile-information"><RefreshCw :size="17" aria-hidden="true" />重新提交不会创建重复的登记。</p>
          <button class="mobile-primary" type="button" @click="resendRegistration">重新提交</button>
          <button class="mobile-secondary" type="button" @click="leaveFlow">返回队列</button>
        </section>

        <section v-else-if="step === 'RESULT_ERROR'" class="mobile-registration-result is-error" aria-live="assertive">
          <span aria-hidden="true"><TriangleAlert :size="25" /></span>
          <h2>暂时无法读取处理结果</h2>
          <p>{{ resultDetail }}</p>
          <button class="mobile-primary" type="button" @click="retryResult">重新读取处理结果</button>
          <button class="mobile-secondary" type="button" @click="leaveFlow">返回队列</button>
        </section>

        <section v-else-if="step === 'SUCCESS'" class="mobile-registration-result is-success" aria-live="polite">
          <span aria-hidden="true"><CircleCheck :size="26" /></span>
          <h2>已加入排队</h2>
          <p>{{ resultDetail }}</p>
          <p class="mobile-information"><Smartphone :size="17" aria-hidden="true" />这份登记在现场扫码创建，无需签到。</p>
          <button class="mobile-primary" type="button" @click="leaveFlow">查看排队状态</button>
        </section>

        <template v-else-if="step === 'SIGN_IN'">
          <section class="mobile-step-heading">
            <button type="button" aria-label="返回" @click="step = signInReturnStep"><ArrowLeft :size="19" /></button>
            <div><span>现场签到</span><h2>登录玩家账户</h2><p>登录后，为本人待签到的线上登记完成签到。</p></div>
          </section>
          <form class="mobile-form" @submit.prevent="signInAndCheckIn">
            <label><span>QQ 号</span><input v-model="signInForm.qq" inputmode="numeric" maxlength="12" autocomplete="username" placeholder="5 至 12 位数字" @input="signInForm.qq = signInForm.qq.replace(/\D/g, '').slice(0, 12)" /></label>
            <label><span>密码</span><input v-model="signInForm.password" type="password" maxlength="128" autocomplete="current-password" placeholder="输入玩家账户的密码" /></label>
            <p v-if="signInForm.error" class="mobile-form-error" role="alert">{{ signInForm.error }}</p>
            <button class="mobile-primary" type="submit" :disabled="signInForm.submitting || !signInForm.qq || !signInForm.password"><OperationIcon name="check-in" :size="18" />{{ signInForm.submitting ? '正在登录' : '登录并签到' }}</button>
          </form>
        </template>

        <section v-else-if="step === 'CHECKING_IN'" class="mobile-registration-result" aria-live="polite">
          <span class="is-progress" aria-hidden="true"><Clock3 :size="25" /></span>
          <h2>正在等待现场终端确认</h2>
          <p>请保持页面打开。</p>
        </section>

        <section v-else-if="step === 'CHECKED_IN'" class="mobile-registration-result is-success" aria-live="polite">
          <span aria-hidden="true"><CircleCheck :size="26" /></span>
          <h2>现场签到已完成</h2>
          <p>这份线上登记已完成现场签到。</p>
          <button class="mobile-primary" type="button" @click="leaveFlow">查看排队状态</button>
        </section>

        <section v-else-if="step === 'CHECK_IN_FAILED'" class="mobile-registration-result is-error" aria-live="assertive">
          <span aria-hidden="true"><TriangleAlert :size="25" /></span>
          <h2>{{ checkInFailureTitle }}</h2>
          <p>{{ resultDetail }}</p>
          <button class="mobile-primary" type="button" @click="leaveFlow">返回队列</button>
        </section>

        <section v-else-if="step === 'ON_SITE_ERROR'" class="mobile-registration-result is-error" aria-live="assertive">
          <span aria-hidden="true"><TriangleAlert :size="25" /></span>
          <h2>无法继续移动设备登记</h2>
          <p>{{ errorDetail }}</p>
          <button class="mobile-primary" type="button" @click="leaveFlow">返回队列</button>
        </section>

        <section v-else-if="step === 'REJECTED'" class="mobile-registration-result is-error" aria-live="assertive">
          <span aria-hidden="true"><TriangleAlert :size="25" /></span>
          <h2>这次登记没有执行</h2>
          <p>{{ resultDetail }}</p>
          <p class="mobile-information"><Smartphone :size="17" aria-hidden="true" />这次移动设备登记已经结束。如需重新登记，请在现场终端重新打开“使用移动设备登记”。</p>
          <button class="mobile-primary" type="button" @click="leaveFlow">返回队列</button>
        </section>
      </main>
      <div v-if="closingWarningVisible" class="mobile-warning-backdrop" @click.self="closingWarningVisible = false">
        <section class="mobile-warning-dialog" role="alertdialog" aria-modal="true" :aria-label="CLOSING_WARNING_TITLE">
          <h2>{{ CLOSING_WARNING_TITLE }}</h2>
          <p>{{ closingWarningSentence }}</p>
          <div>
            <button type="button" @click="closingWarningVisible = false">取消</button>
            <button type="button" class="primary" @click="confirmClosingWarning">{{ CLOSING_WARNING_CONFIRM }}</button>
          </div>
        </section>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.mobile-registration-shell {
  --mobile-bg: #f5f5f7;
  --mobile-card: #fff;
  --mobile-text: #1d1d1f;
  --mobile-secondary: #6e6e73;
  --mobile-tertiary: #8e8e93;
  --mobile-separator: #d2d2d7;
  --mobile-blue: #007aff;
  --mobile-soft-blue: #eaf3ff;
  --mobile-green: #248a3d;
  --mobile-soft-green: #edf8ef;
  --mobile-red: #c9342c;
  position: fixed;
  z-index: 10000;
  inset: 0;
  overflow-y: auto;
  color: var(--mobile-text);
  background: var(--mobile-bg);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
}
.mobile-registration-page { width: min(100%, 880px); min-height: 100%; margin: 0 auto; padding: 22px 24px 48px; }
.mobile-registration-header { display: flex; min-height: 62px; align-items: center; justify-content: space-between; gap: 16px; border-bottom: 1px solid var(--mobile-separator); }
.mobile-registration-brand { display: flex; min-width: 0; align-items: center; gap: 11px; }
/* Plain and in the title's colour, as every title icon (PlayerAccountDialog.vue, account-title-icon:
   centred on the middle of the characters); the path is the terminal's SmartphoneRoundIcon. */
.mobile-title-icon { margin-right: 10px; vertical-align: calc(0.36em - 11px); }
.mobile-registration-brand h1, .mobile-registration-brand p { margin: 0; }
.mobile-registration-brand h1 { font-size: 19px; font-weight: 650; line-height: 1.35; }
.mobile-registration-brand p { margin-top: 2px; color: var(--mobile-secondary); font-size: 12px; }
.mobile-registration-header > button, .mobile-step-heading > button { display: grid; width: 40px; height: 40px; flex: 0 0 auto; place-items: center; border: 0; border-radius: 50%; color: var(--mobile-secondary); background: transparent; cursor: pointer; }
.mobile-registration-header > button:hover, .mobile-step-heading > button:hover { background: rgba(118, 118, 128, .09); }
.mobile-registration-intro { display: flex; margin-top: 25px; align-items: end; justify-content: space-between; gap: 18px; }
.mobile-registration-intro span, .mobile-step-heading span { color: var(--mobile-blue); font-size: 12px; font-weight: 650; }
.mobile-registration-intro h2, .mobile-registration-intro p, .mobile-step-heading h2, .mobile-step-heading p { margin: 0; }
.mobile-registration-intro h2, .mobile-step-heading h2 { margin-top: 3px; font-size: 24px; font-weight: 650; line-height: 1.3; }
.mobile-registration-intro p, .mobile-step-heading p { max-width: 48em; margin-top: 5px; color: var(--mobile-secondary); font-size: 13px; line-height: 1.6; }
.mobile-registration-intro > button { display: flex; min-height: 40px; padding: 0 14px; align-items: center; gap: 7px; border: 0; border-radius: 8px; color: #fff; background: var(--mobile-blue); cursor: pointer; font-size: 13px; font-weight: 620; white-space: nowrap; }
.mobile-search { display: grid; height: 48px; margin-top: 19px; padding: 0 13px; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; gap: 9px; border: 1px solid var(--mobile-separator); border-radius: 9px; background: var(--mobile-card); }
.mobile-search > svg { color: var(--mobile-tertiary); }
.mobile-search input { min-width: 0; height: 100%; border: 0; outline: 0; color: var(--mobile-text); background: transparent; font: inherit; font-size: 14px; }
.mobile-profile-grid { display: grid; margin-top: 14px; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 9px; }
.mobile-profile-grid > button { position: relative; display: flex; min-width: 0; min-height: 104px; padding: 14px; align-items: flex-start; justify-content: center; flex-direction: column; border: 1px solid var(--mobile-separator); border-radius: 8px; color: var(--mobile-text); background: var(--mobile-card); text-align: left; cursor: pointer; }
.mobile-profile-grid > button:hover { border-color: color-mix(in srgb, var(--mobile-blue) 48%, var(--mobile-separator)); background: color-mix(in srgb, var(--mobile-soft-blue) 36%, var(--mobile-card)); }
.mobile-profile-grid > button.is-remembered { border-color: color-mix(in srgb, var(--mobile-blue) 42%, var(--mobile-separator)); }
.mobile-profile-grid strong { max-width: 100%; overflow: hidden; font-size: 16px; font-weight: 630; text-overflow: ellipsis; white-space: nowrap; }
.mobile-profile-grid strong em { margin-left: 4px; color: var(--mobile-tertiary); font-style: normal; }
.mobile-profile-grid strong em.is-male { color: #1677d2; }
.mobile-profile-grid strong em.is-female { color: #d7558b; }
.mobile-profile-grid small { max-width: 100%; margin-top: 4px; overflow: hidden; color: var(--mobile-secondary); font-size: 12px; line-height: 1.4; text-overflow: ellipsis; white-space: nowrap; }
.mobile-profile-remembered { position: absolute; top: 9px; right: 10px; color: var(--mobile-blue); font-size: 11px; font-weight: 620; }
.mobile-profile-incomplete { margin-top: 7px; color: #9a5b00; font-size: 11px; font-weight: 620; }
.mobile-empty { margin-top: 14px; padding: 38px 20px; border: 1px solid var(--mobile-separator); border-radius: 8px; background: var(--mobile-card); text-align: center; }
.mobile-empty strong { font-size: 14px; }
.mobile-empty p { margin: 5px 0 0; color: var(--mobile-secondary); font-size: 13px; }
.mobile-step-heading { display: grid; margin-top: 25px; grid-template-columns: 40px minmax(0, 1fr); align-items: start; gap: 8px; }
.mobile-step-heading > button { margin-top: 4px; }
.mobile-form, .mobile-confirmation { display: grid; margin-top: 20px; gap: 16px; }
.mobile-form > label { display: grid; gap: 7px; }
.mobile-form > label > span, .mobile-form legend, .mobile-confirmation legend { color: var(--mobile-secondary); font-size: 13px; font-weight: 610; }
.mobile-form input { width: 100%; height: 46px; padding: 0 13px; border: 1px solid var(--mobile-separator); border-radius: 8px; outline: 0; color: var(--mobile-text); background: var(--mobile-card); font: inherit; font-size: 14px; }
.mobile-form input:focus { border-color: var(--mobile-blue); box-shadow: 0 0 0 3px rgba(0, 122, 255, .12); }
.mobile-form label small { color: var(--mobile-secondary); font-size: 12px; line-height: 1.5; }
.mobile-form fieldset, .mobile-confirmation fieldset { min-width: 0; margin: 0; padding: 0; border: 0; }
.mobile-form legend, .mobile-confirmation legend { margin-bottom: 8px; padding: 0; }
.mobile-choice-row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.mobile-choice-row.is-three { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.mobile-choice-row button { min-height: 44px; padding: 8px 10px; border: 1px solid var(--mobile-separator); border-radius: 8px; color: var(--mobile-text); background: var(--mobile-card); cursor: pointer; font-size: 13px; }
.mobile-choice-row button.active { border-color: color-mix(in srgb, var(--mobile-blue) 62%, var(--mobile-separator)); color: var(--mobile-blue); background: var(--mobile-soft-blue); font-weight: 620; }
.mobile-confirmation { padding: 18px; border: 1px solid var(--mobile-separator); border-radius: 8px; background: var(--mobile-card); }
.mobile-confirmation dl { margin: 0; }
.mobile-confirmation dl > div { display: grid; min-height: 43px; padding: 8px 0; grid-template-columns: minmax(110px, auto) minmax(0, 1fr); align-items: center; gap: 14px; border-bottom: 1px solid var(--mobile-separator); }
.mobile-confirmation dt, .mobile-confirmation dd { margin: 0; font-size: 13px; line-height: 1.5; }
.mobile-confirmation dt { color: var(--mobile-tertiary); }
.mobile-confirmation dd { overflow-wrap: anywhere; text-align: right; }
.mobile-preference-cards { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.mobile-preference-cards button { display: flex; min-height: 66px; padding: 10px 12px; justify-content: center; flex-direction: column; border: 1px solid var(--mobile-separator); border-radius: 8px; color: var(--mobile-text); background: var(--mobile-bg); text-align: left; cursor: pointer; }
.mobile-preference-cards button.active { border-color: var(--mobile-blue); background: var(--mobile-soft-blue); }
.mobile-preference-cards.is-stacked { grid-template-columns: minmax(0, 1fr); }
.mobile-preference-option { min-width: 0; border: 1px solid var(--mobile-separator); border-radius: 8px; background: var(--mobile-bg); }
.mobile-preference-option.active { border-color: var(--mobile-blue); background: var(--mobile-soft-blue); }
.mobile-preference-cards .mobile-preference-option > button { width: 100%; border: 0; background: transparent; }
.mobile-preference-option > .solo-pass-tick-box { margin: 0 12px 10px; }
.mobile-remember { display: flex; margin-top: 8px; padding: 11px 12px; align-items: center; gap: 9px; border-radius: 8px; color: var(--mobile-text); background: var(--mobile-bg); cursor: pointer; font-size: 13px; line-height: 1.55; }
.mobile-remember input { width: 17px; height: 17px; flex: none; margin: 0; accent-color: var(--mobile-blue); }
.mobile-wait-summary { display: grid; padding: 11px 12px; gap: 2px; border: 1px solid var(--mobile-separator); border-radius: 8px; background: var(--mobile-bg); }
.mobile-wait-summary span { color: var(--mobile-secondary); font-size: 12px; line-height: 1.45; }
.mobile-wait-summary strong { font-size: 17px; font-weight: 640; line-height: 1.4; }
.mobile-wait-summary small { color: var(--mobile-tertiary); font-size: 12px; line-height: 1.5; }
.mobile-warning-backdrop { position: fixed; z-index: 10001; inset: 0; display: grid; padding: 18px; place-items: center; background: rgb(0 0 0 / 42%); }
.mobile-warning-dialog { width: min(100%, 420px); padding: 20px; border-radius: 14px; color: var(--mobile-text); background: var(--mobile-card); box-shadow: 0 18px 54px rgb(0 0 0 / 22%); }
.mobile-warning-dialog h2 { margin: 0; font-size: 20px; font-weight: 650; line-height: 1.3; }
.mobile-warning-dialog p { margin: 8px 0 0; color: var(--mobile-secondary); font-size: 13px; line-height: 1.65; }
.mobile-warning-dialog > div { display: grid; margin-top: 18px; grid-template-columns: 1fr 1fr; gap: 8px; }
.mobile-warning-dialog button { min-height: 46px; border: 0; border-radius: 8px; color: var(--mobile-text); background: #e8e8ed; cursor: pointer; font-size: 14px; font-weight: 620; }
.mobile-warning-dialog button.primary { color: #fff; background: var(--mobile-blue); }
.mobile-solo-default { display: grid; gap: 8px; }
.mobile-solo-default > p { margin: 0; color: var(--mobile-secondary); font-size: 12px; line-height: 1.5; }
.mobile-solo-default > .solo-pass-tick-box { padding: 10px 12px; border: 1px solid var(--mobile-separator); border-radius: 8px; background: var(--mobile-bg); }
.mobile-preference-cards strong, .mobile-preference-cards span { display: block; }
.mobile-preference-cards strong { font-size: 14px; }
.mobile-preference-cards span { margin-top: 3px; color: var(--mobile-secondary); font-size: 11px; }
.mobile-preference-recommended { display: inline-block; margin-left: 7px; padding: 1px 8px; border-radius: 100px; color: var(--mobile-blue); background: color-mix(in srgb, var(--mobile-blue) 13%, transparent); font-size: 11px; font-style: normal; font-weight: 650; line-height: 1.5; vertical-align: 1px; }
.mobile-information { display: flex; margin: 0; padding: 11px 12px; align-items: flex-start; gap: 8px; border-left: 3px solid var(--mobile-blue); color: var(--mobile-secondary); background: var(--mobile-soft-blue); font-size: 12px; line-height: 1.6; }
.mobile-information > svg { margin-top: 1px; flex: 0 0 auto; color: var(--mobile-blue); }
.mobile-check-in-offer { display: grid; margin-top: 18px; padding: 14px; gap: 10px; border-radius: 10px; color: var(--mobile-secondary); background: var(--mobile-soft-blue); font-size: 13px; line-height: 1.55; }
.mobile-check-in-offer p { margin: 0; }
.mobile-primary { gap: 8px; }
.mobile-form-error { margin: 0; padding: 10px 11px; border-radius: 8px; color: var(--mobile-red); background: #fff0ef; font-size: 12px; line-height: 1.5; }
.mobile-primary, .mobile-secondary { display: flex; width: 100%; min-height: 46px; padding: 0 14px; align-items: center; justify-content: center; border: 0; border-radius: 8px; cursor: pointer; font-size: 14px; font-weight: 620; }
.mobile-primary { color: #fff; background: var(--mobile-blue); }
.mobile-primary:disabled { color: var(--mobile-tertiary); background: #e8e8ed; cursor: default; }
.mobile-secondary { color: var(--mobile-text); background: #e8e8ed; }
.mobile-registration-result { display: flex; min-height: 430px; padding: 52px 20px; align-items: center; justify-content: center; flex-direction: column; text-align: center; }
.mobile-registration-result > span { display: grid; width: 54px; height: 54px; place-items: center; border-radius: 50%; color: var(--mobile-blue); background: var(--mobile-soft-blue); }
.mobile-registration-result > span.is-progress svg, .is-spinning { animation: mobile-spin 1s linear infinite; }
.mobile-registration-result h2 { margin: 16px 0 0; font-size: 20px; font-weight: 650; }
.mobile-registration-result > p { max-width: 42em; margin: 7px 0 0; color: var(--mobile-secondary); font-size: 13px; line-height: 1.65; }
.mobile-registration-result > .mobile-information { width: min(100%, 520px); margin-top: 18px; text-align: left; }
.mobile-registration-result > button { width: min(100%, 420px); margin-top: 18px; }
.mobile-registration-result > button + button { margin-top: 8px; }
.mobile-registration-result.is-success > span { color: var(--mobile-green); background: var(--mobile-soft-green); }
.mobile-registration-result.is-error > span { color: var(--mobile-red); background: #fff0ef; }
@media (max-width: 700px) {
  .mobile-registration-page { padding: 12px 14px 36px; }
  .mobile-registration-header { min-height: 58px; }
  .mobile-registration-intro { align-items: stretch; flex-direction: column; }
  .mobile-registration-intro > button { justify-content: center; }
  .mobile-profile-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .mobile-choice-row.is-three { grid-template-columns: 1fr; }
}
@media (max-width: 390px) {
  .mobile-profile-grid { grid-template-columns: minmax(0, 1fr); }
  .mobile-preference-cards { grid-template-columns: 1fr; }
}
@media (prefers-reduced-motion: reduce) {
  .mobile-registration-result > span.is-progress svg, .is-spinning { animation: none; }
}
@keyframes mobile-spin { to { transform: rotate(360deg); } }
.mobile-machine-list { display: grid; margin-top: 18px; gap: 9px; }
.mobile-machine-list > button { display: flex; min-height: 72px; padding: 14px 16px; align-items: center; justify-content: space-between; gap: 14px; border: 1px solid var(--mobile-separator); border-radius: 8px; color: var(--mobile-text); background: var(--mobile-card); text-align: left; cursor: pointer; }
.mobile-machine-list > button:hover:not(:disabled) { border-color: color-mix(in srgb, var(--mobile-blue) 48%, var(--mobile-separator)); background: color-mix(in srgb, var(--mobile-soft-blue) 36%, var(--mobile-card)); }
.mobile-machine-list > button:disabled { color: var(--mobile-tertiary); cursor: not-allowed; }
.mobile-machine-list > button > span:first-child { display: grid; gap: 4px; }
.mobile-machine-list strong { font-size: 16px; font-weight: 630; }
.mobile-machine-list small { color: var(--mobile-secondary); font-size: 12px; }
.mobile-machine-wait { display: grid; justify-items: end; gap: 2px; white-space: nowrap; }
.mobile-machine-wait strong { font-size: 15px; }
.mobile-machine-choice { margin-top: 18px; }
.mobile-machine-choice h3 { display: flex; margin: 0; flex-wrap: wrap; align-items: baseline; column-gap: 10px; row-gap: 2px; font-size: 15px; font-weight: 630; }
.mobile-machine-choice h3 > span { flex: none; }
.mobile-machine-choice h3 small { color: var(--mobile-tertiary); font-size: 12px; font-weight: 400; }
.mobile-machine-choice .mobile-machine-list { margin-top: 10px; }
.mobile-machine-list > button.is-selected { border: 2px solid var(--mobile-blue); padding: 13px 15px; background: color-mix(in srgb, var(--mobile-soft-blue) 50%, var(--mobile-card)); }
.mobile-machine-list small.is-late { color: #9a5b00; }
.mobile-search-hint { margin: 12px 0 0; color: var(--mobile-secondary); font-size: 13px; line-height: 1.6; }
/* Keeps the end of a sentence together, so that no line holds only one or two characters. */
</style>
