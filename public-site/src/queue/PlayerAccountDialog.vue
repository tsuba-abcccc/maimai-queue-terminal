<script setup>
// 玩家账户 as pages (1.2.0 redraw, docs/mockups/web-account-2026-12.html): the account's own page
// with the avatar and four entries, each setting on a page of its own (资料设置, 排队通知,
// 隐私与终端权限, 修改密码), the sign-in in two steps (QQ, then the password), and 绑定玩家账户
// as a page (docs/mockups/web-join-2026-12.html). 我的排队 and its operations are not part of the
// account any more: they are the page 我的排队 of the queue (QueueStatusPanel.vue).
// The host shows this component on the page account, with `section` the page under it.
import { ArrowLeft, ChevronRight } from '@lucide/vue'
import { computed, onMounted, ref, watch } from 'vue'
import { TEST_NOTICE_LINE } from './testNotice.js'
import { NOTIFICATION_KINDS, notificationSettings } from './notificationKinds.js'
import MobileProfileSettings from './MobileProfileSettings.vue'
import { followOnSiteCheckIn } from './onSiteCheckIn.js'
import { leavePage, openPage } from './pageRoute.js'

// The host passes props this page no longer reads (the queue it showed before 1.2.0); they are
// not attributes of the page either.
defineOptions({ inheritAttrs: false })

const props = defineProps({
  bindingToken: { type: String, default: '' },
  // The page under 玩家账户: '' (the account), 'profile', 'notifications', 'privacy' or 'password'.
  section: { type: String, default: '' },
  // The status page's `capabilities`; kept for the host, not read here.
  capabilities: { type: Object, default: () => ({}) },
  // The page shows a test sync: nothing done here is kept.
  testing: { type: Boolean, default: false }
})
const emit = defineEmits(['close', 'bound', 'session', 'queue-state'])

const SECTIONS = ['profile', 'notifications', 'privacy', 'password']
// The fields each settings page saves; a page saves only its own, so that an edit left unsaved
// on another page is never sent with it.
const SECTION_FIELDS = {
  profile: ['nickname', 'gender', 'default_preference', 'qq_number', 'qq_visibility'],
  notifications: ['notification_enabled', ...NOTIFICATION_KINDS.map((kind) => kind.field)],
  privacy: ['visited_venues_public', 'terminal_editing_allowed']
}
const GENDER_OPTIONS = [['MALE', '男'], ['FEMALE', '女'], ['UNDISCLOSED', '不愿透露']]
const PREFERENCE_OPTIONS = [['SOLO', '单人游玩'], ['OPEN_TO_JOIN', '允许他人加入'], ['ASK_EVERY_TIME', '每次询问']]
// In the terminal's order (QueueTerminalUi: 仅终端显示 first), as the profile forms.
const QQ_VISIBILITY_OPTIONS = [['TERMINAL_ONLY', '仅终端显示'], ['PUBLIC_WEBSITE', '允许网页端显示']]
const UNSAVED_LEAVE_CONFIRMATION = '当前页面有未保存的内容，确定离开吗？'

const QUEUE_API_URL = import.meta.env.VITE_QUEUE_STATUS_API_URL ||
  (typeof window !== 'undefined' ? `${window.location.origin}/api/queue-status` : '/api/queue-status')
const ACCOUNT_API_URL = import.meta.env.VITE_PLAYER_ACCOUNT_API_URL ||
  QUEUE_API_URL.replace(/queue-status\/?(?:\?.*)?$/, 'player-account')
const QUEUE_COMMAND_STATUS_API_URL = import.meta.env.VITE_QUEUE_ONLINE_COMMAND_API_BASE ||
  QUEUE_API_URL.replace(/queue-status\/?(?:\?.*)?$/, 'queue-online/commands')

const loading = ref(true)
const submitting = ref(false)
const error = ref('')
const account = ref(null)
const binding = ref(null)
const qq = ref('')
const password = ref('')
const passwordConfirmation = ref('')
const loginStep = ref('QQ')
// What a QQ without an account has: 'PROFILE' (only a local player profile) or 'NONE'; null
// from a server that only says whether there is an account (maintainer, 2026-11-29).
const lookupState = ref(null)
const forgotPasswordVisible = ref(false)
const bindingCompleted = ref(false)
// The check-in of the online registration whose 扫码签到 on the terminal opened this binding:
// null, or { kind: 'WAITING' | 'DONE' | 'FAILED' | 'PENDING', title, detail }.
const bindingCheckIn = ref(null)
const profileDraft = ref(null)
const originalProfile = ref(null)
const profileSubmitting = ref(false)
const profileError = ref('')
const profileNotice = ref('')
const currentPassword = ref('')
const passwordForm = ref({ current: '', next: '', confirmation: '' })
const passwordSubmitting = ref(false)
const passwordError = ref('')
const passwordNotice = ref('')
const avatarInput = ref(null)
const avatarSubmitting = ref(false)
const avatarError = ref('')
const avatarNotice = ref('')
const avatarLoadFailed = ref(false)
const csrfToken = ref('')

// The page shown: binding, its check-in, the sign-in, or the account and its pages.
const page = computed(() => {
  if (props.bindingToken && !bindingCompleted.value) return 'binding'
  if (bindingCheckIn.value) return 'checkIn'
  if (!account.value) return 'login'
  return SECTIONS.includes(props.section) ? props.section : 'home'
})

function cookieValue(name) {
  const prefix = `${encodeURIComponent(name)}=`
  return document.cookie.split(';').map((value) => value.trim())
    .find((value) => value.startsWith(prefix))?.slice(prefix.length) || ''
}

function csrfHeaders() {
  const token = csrfToken.value || cookieValue('maimai_q_session_csrf')
  return token ? { 'X-CSRF-Token': decodeURIComponent(token) } : {}
}

function createProfileDraft(profile) {
  if (!profile) return null
  return {
    nickname: profile.nickname || '',
    gender: profile.gender || 'UNDISCLOSED',
    default_preference: profile.default_preference || 'ASK_EVERY_TIME',
    qq_number: profile.qq_number || '',
    qq_visibility: profile.qq_visibility || 'PUBLIC_WEBSITE',
    ...notificationSettings(profile),
    terminal_editing_allowed: profile.terminal_editing_allowed === true,
    visited_venues_public: profile.visited_venues_public !== false
  }
}

// Each settings page starts from what the account holds now.
function resetDrafts() {
  const draft = createProfileDraft(account.value?.profile)
  profileDraft.value = draft
  originalProfile.value = draft ? { ...draft } : null
  currentPassword.value = ''
  passwordForm.value = { current: '', next: '', confirmation: '' }
  profileError.value = ''
  profileNotice.value = ''
  passwordError.value = ''
  passwordNotice.value = ''
}

function setAccount(nextAccount) {
  account.value = nextAccount
  avatarLoadFailed.value = false
  resetDrafts()
  emit('session', nextAccount)
}

function clearAccountSession() {
  setAccount(null)
  loginStep.value = 'QQ'
  password.value = ''
  forgotPasswordVisible.value = false
  csrfToken.value = ''
  emit('queue-state', null)
}

async function accountRequest(path = '', options = {}) {
  const { headers = {}, ...requestOptions } = options
  const isMultipart = typeof FormData !== 'undefined' && requestOptions.body instanceof FormData
  const response = await fetch(`${ACCOUNT_API_URL}${path}`, {
    credentials: 'include',
    ...requestOptions,
    headers: { ...(isMultipart ? {} : { 'Content-Type': 'application/json' }), ...headers }
  })
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) {
    const requestError = new Error(payload.error || '暂时无法连接服务器，请稍后重试。')
    requestError.code = payload.code
    throw requestError
  }
  return payload
}

// The account's registrations, for the queue page's 我的排队 (it reads them on its own as well;
// this tells it at once after signing in or binding).
async function loadQueueState() {
  if (!account.value) {
    emit('queue-state', null)
    return
  }
  try {
    emit('queue-state', await accountRequest('/queue'))
  } catch (loadQueueError) {
    if (loadQueueError.code === 'ACCOUNT_LOGIN_REQUIRED') clearAccountSession()
  }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    if (props.bindingToken) {
      const response = await accountRequest(`/bindings/${encodeURIComponent(props.bindingToken)}`)
      binding.value = response
      qq.value = response.profile?.qq_number || ''
      return
    }
    const response = await accountRequest()
    csrfToken.value = response.csrf_token || ''
    setAccount(response.account)
    qq.value = response.account?.profile?.qq_number || ''
    await loadQueueState()
  } catch (loadError) {
    if (!props.bindingToken && loadError.code === 'ACCOUNT_LOGIN_REQUIRED') {
      setAccount(null)
    } else {
      error.value = loadError.message
    }
  } finally {
    loading.value = false
  }
}

async function login() {
  if (submitting.value || loginStep.value !== 'PASSWORD') return
  submitting.value = true
  error.value = ''
  try {
    const response = await accountRequest('/login', {
      method: 'POST',
      body: JSON.stringify({ qq: qq.value.trim(), password: password.value })
    })
    csrfToken.value = response.csrf_token || ''
    setAccount(response.account)
    password.value = ''
    await loadQueueState()
  } catch (loginError) {
    error.value = loginError.message
  } finally {
    submitting.value = false
  }
}

async function lookupLoginAccount() {
  if (submitting.value) return
  const normalizedQq = qq.value.trim()
  if (!/^\d{5,12}$/.test(normalizedQq)) {
    error.value = '请输入 5 至 12 位数字的 QQ 号。'
    return
  }
  submitting.value = true
  error.value = ''
  forgotPasswordVisible.value = false
  try {
    const response = await accountRequest('/login-lookup', {
      method: 'POST',
      body: JSON.stringify({ qq: normalizedQq })
    })
    if (response.bound === true) {
      loginStep.value = 'PASSWORD'
      password.value = ''
    } else {
      lookupState.value = ['PROFILE', 'NONE'].includes(response.state) ? response.state : null
      loginStep.value = 'UNBOUND'
    }
  } catch (lookupError) {
    error.value = lookupError.message
  } finally {
    submitting.value = false
  }
}

function resetLoginStep() {
  if (submitting.value) return
  loginStep.value = 'QQ'
  password.value = ''
  error.value = ''
  forgotPasswordVisible.value = false
}

function handleLoginQqInput(event) {
  qq.value = String(event.target.value || '').replace(/\D/g, '').slice(0, 12)
  if (event.target.value !== qq.value) event.target.value = qq.value
  error.value = ''
}

async function completeBinding() {
  if (submitting.value) return
  if (password.value !== passwordConfirmation.value) {
    error.value = '两次输入的密码不一致。'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    const response = await accountRequest(
      `/bindings/${encodeURIComponent(props.bindingToken)}/complete`,
      { method: 'POST', body: JSON.stringify({ password: password.value }) }
    )
    csrfToken.value = response.csrf_token || ''
    setAccount(response.account)
    bindingCompleted.value = true
    password.value = ''
    passwordConfirmation.value = ''
    emit('bound')
    if (response.check_in) followBindingCheckIn(response.check_in)
    await loadQueueState()
  } catch (bindingError) {
    error.value = bindingError.message
  } finally {
    submitting.value = false
  }
}

// The server has sent the check-in on, or says why it could not; the account is bound either way.
async function followBindingCheckIn(checkIn) {
  const commandId = checkIn.command?.command_id
  if (!commandId) {
    bindingCheckIn.value = { kind: 'FAILED', title: '签到没有完成', detail: checkIn.error || '' }
    return
  }
  bindingCheckIn.value = { kind: 'WAITING' }
  bindingCheckIn.value = await followOnSiteCheckIn(async () => {
    const response = await fetch(`${QUEUE_COMMAND_STATUS_API_URL}/${encodeURIComponent(commandId)}`, {
      cache: 'no-store',
      credentials: 'include',
      headers: { Accept: 'application/json' }
    })
    if (!response.ok) throw new Error('unreadable')
    return response.json()
  })
  await loadQueueState()
}

async function logout() {
  if (submitting.value || avatarSubmitting.value) return
  submitting.value = true
  error.value = ''
  try {
    await accountRequest('/logout', {
      method: 'POST',
      headers: csrfHeaders()
    })
    clearAccountSession()
  } catch (logoutError) {
    error.value = logoutError.message
  } finally {
    submitting.value = false
  }
}

function avatarInitial(profile) {
  const nickname = String(profile?.nickname || '').trim()
  return nickname ? Array.from(nickname)[0] : '?'
}

function openAvatarPicker() {
  if (avatarSubmitting.value || !account.value) return
  avatarError.value = ''
  avatarNotice.value = ''
  avatarInput.value?.click()
}

async function handleAvatarInput(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || !account.value?.profile) return
  avatarError.value = ''
  avatarNotice.value = ''
  if (!file.type.startsWith('image/')) {
    avatarError.value = '请选择图片文件。'
    return
  }
  if (file.size > 8 * 1024 * 1024) {
    avatarError.value = '头像文件不能超过 8 MB。'
    return
  }
  avatarSubmitting.value = true
  try {
    const body = new FormData()
    body.append('expected_profile_revision', String(account.value.profile.profile_revision))
    body.append('avatar', file, file.name || 'avatar')
    const response = await accountRequest('/avatar', {
      method: 'POST',
      headers: csrfHeaders(),
      body
    })
    setAccount(response.account)
    avatarNotice.value = response.changed ? '头像已更新。' : '头像没有变化。'
  } catch (uploadError) {
    avatarError.value = uploadError.message
    if (uploadError.code === 'PLAYER_PROFILE_CHANGED') await load()
  } finally {
    avatarSubmitting.value = false
  }
}

// The fields of the page shown that differ from the account.
function changedSectionFields() {
  const fields = SECTION_FIELDS[page.value] || []
  const changed = {}
  fields.forEach((key) => {
    if (profileDraft.value?.[key] !== originalProfile.value?.[key]) changed[key] = profileDraft.value[key]
  })
  return changed
}

const qqChanged = computed(() => (
  Boolean(profileDraft.value && originalProfile.value) &&
  profileDraft.value.qq_number !== originalProfile.value.qq_number
))

async function saveSection() {
  if (profileSubmitting.value || !profileDraft.value || !account.value?.profile) return
  profileError.value = ''
  profileNotice.value = ''
  const changedFields = changedSectionFields()
  if (!Object.keys(changedFields).length) {
    profileNotice.value = '没有需要保存的修改。'
    return
  }
  if (Object.prototype.hasOwnProperty.call(changedFields, 'qq_number')) {
    if (!currentPassword.value) {
      profileError.value = '修改 QQ 前需要输入当前账户密码。'
      return
    }
    changedFields.current_password = currentPassword.value
  }
  profileSubmitting.value = true
  try {
    const response = await accountRequest('/profile', {
      method: 'PATCH',
      headers: csrfHeaders(),
      body: JSON.stringify({
        expected_profile_revision: account.value.profile.profile_revision,
        ...changedFields
      })
    })
    setAccount(response.account)
    profileNotice.value = response.changed
      ? '资料已保存，现场终端会在下一次与服务端同步后更新。'
      : '没有需要保存的修改。'
  } catch (saveError) {
    profileError.value = saveError.message
    if (saveError.code === 'PLAYER_PROFILE_CHANGED') await load()
  } finally {
    profileSubmitting.value = false
  }
}

async function changePassword() {
  if (passwordSubmitting.value) return
  passwordSubmitting.value = true
  passwordError.value = ''
  passwordNotice.value = ''
  try {
    const response = await accountRequest('/password', {
      method: 'POST',
      headers: csrfHeaders(),
      body: JSON.stringify({
        current_password: passwordForm.value.current,
        new_password: passwordForm.value.next,
        new_password_confirmation: passwordForm.value.confirmation
      })
    })
    setAccount(response.account)
    passwordNotice.value = response.message || '密码已修改。'
  } catch (passwordChangeError) {
    passwordError.value = passwordChangeError.message
  } finally {
    passwordSubmitting.value = false
  }
}

function hasUnsavedForm() {
  if (page.value === 'binding') return Boolean(password.value || passwordConfirmation.value)
  if (page.value === 'password') {
    return Boolean(passwordForm.value.current || passwordForm.value.next || passwordForm.value.confirmation)
  }
  return Object.keys(changedSectionFields()).length > 0 || Boolean(currentPassword.value)
}

// ← 返回: a settings page goes back to the account; the account, the sign-in and the binding
// leave for the queue.
function goBack() {
  if (avatarSubmitting.value) return
  if (hasUnsavedForm() && !window.confirm(UNSAVED_LEAVE_CONFIRMATION)) return
  if (SECTIONS.includes(page.value)) {
    leavePage('account')
    return
  }
  emit('close')
}

function openSection(section) {
  error.value = ''
  avatarError.value = ''
  avatarNotice.value = ''
  openPage(`account/${section}`)
}

function changeSetting({ key, value }) {
  if (profileDraft.value) profileDraft.value[key] = value
}

const notificationsSummary = computed(() => (
  account.value?.profile?.notification_enabled === false ? '已关闭' : '已开启'
))

const accountSubtitle = computed(() => {
  const profile = account.value?.profile
  if (!profile) return ''
  return `玩家编号 ${profile.public_player_id || '等待分配'}·QQ ${profile.qq_number}`
})

const unboundNote = computed(() => {
  if (lookupState.value === 'PROFILE') {
    return {
      title: '这个 QQ 仅绑定了本地玩家资料',
      text: '请在现场终端的玩家资料库中打开这份资料，选择“绑定玩家账户”并扫码设置密码。完成后，再使用 QQ 和密码登录。'
    }
  }
  if (lookupState.value === 'NONE') {
    return {
      title: '这个 QQ 尚未绑定玩家资料',
      text: '请在现场终端创建玩家资料时，用手机扫描二维码创建玩家账户。完成后，再使用 QQ 和密码登录。'
    }
  }
  return {
    title: '这个 QQ 尚未绑定玩家账户',
    text: '请先在现场终端打开对应的玩家资料，选择“绑定玩家账户”并扫码设置密码。完成绑定后，再使用 QQ 和密码登录。'
  }
})

// A settings page always opens on what the account holds, without the notices of another page.
watch(() => props.section, () => {
  resetDrafts()
  error.value = ''
  if (typeof window !== 'undefined') window.scrollTo(0, 0)
})

onMounted(() => {
  load()
})
</script>

<template>
  <div class="account-page">
    <div class="q-nav">
      <button class="q-back" type="button" :disabled="avatarSubmitting" @click="goBack">
        <ArrowLeft :size="18" aria-hidden="true" />返回
      </button>
    </div>

    <div class="q-page">
      <p v-if="testing" class="q-hint account-test-line">{{ TEST_NOTICE_LINE }}</p>

      <div v-if="loading" class="account-loading" aria-live="polite">
        <div class="q-spinner"></div>
        <p>正在读取账户信息</p>
      </div>

      <!-- 绑定玩家账户 -->
      <template v-else-if="page === 'binding'">
        <h1 class="q-page-title">绑定玩家账户</h1>
        <form v-if="binding" @submit.prevent="completeBinding">
          <div class="account-player-card">
            <div class="account-player-top">
              <span class="q-avatar" :style="{ width: '44px', height: '44px', fontSize: '18px' }">{{ avatarInitial(binding.profile) }}</span>
              <span>
                <b>{{ binding.profile.nickname }}</b>
                <small>玩家编号 {{ binding.profile.public_player_id || '等待分配' }}</small>
              </span>
            </div>
            <div class="account-player-row"><span>绑定 QQ</span><b>{{ binding.profile.qq_number }}</b></div>
          </div>
          <p class="q-intro account-intro-after-card">
            请核对这是本人的现场玩家资料。设置密码后，这份资料将绑定玩家账户；之后使用 QQ 和密码登录。{{ binding.check_in ? '绑定后自动完成现场签到。' : '' }}
          </p>
          <label class="q-label" for="account-binding-password">设置密码</label>
          <input id="account-binding-password" v-model="password" class="q-input" type="password" autocomplete="new-password"
            minlength="8" maxlength="128" placeholder="至少 8 个字符" required />
          <label class="q-label" for="account-binding-confirmation">再次输入密码</label>
          <input id="account-binding-confirmation" v-model="passwordConfirmation" class="q-input" type="password"
            autocomplete="new-password" minlength="8" maxlength="128" placeholder="再次输入密码" required />
          <p v-if="error" class="q-hint account-error" role="alert">{{ error }}</p>
          <div class="q-fixed"><div>
            <button class="q-primary" type="submit" :disabled="submitting">{{ submitting ? '正在绑定' : '确认绑定' }}</button>
          </div></div>
        </form>
        <div v-else-if="error" class="q-status t-warn" role="alert"><b class="q-status-title">无法绑定玩家账户</b><span>{{ error }}</span></div>
      </template>

      <!-- The check-in that follows a binding opened by 扫码签到 on the terminal. -->
      <template v-else-if="page === 'checkIn'">
        <div class="account-result" aria-live="polite">
          <template v-if="bindingCheckIn.kind === 'WAITING'">
            <h2>正在等待现场终端确认</h2>
            <p>玩家账户已绑定，正在完成现场签到。请保持页面打开。</p>
            <div class="q-spinner"></div>
          </template>
          <template v-else-if="bindingCheckIn.kind === 'DONE'">
            <h2>现场签到已完成</h2>
            <p>玩家账户已绑定，这份线上登记已完成现场签到。</p>
          </template>
          <template v-else>
            <h2>{{ bindingCheckIn.title }}</h2>
            <p>玩家账户已绑定。{{ bindingCheckIn.detail }}<template v-if="bindingCheckIn.kind === 'FAILED'">请扫描现场终端首页的二维码完成签到。</template></p>
          </template>
        </div>
        <div v-if="bindingCheckIn.kind !== 'WAITING'" class="q-fixed"><div>
          <button class="q-primary" type="button" @click="emit('close')">查看排队状态</button>
        </div></div>
      </template>

      <!-- 登录玩家账户: the QQ first, then the password. -->
      <template v-else-if="page === 'login'">
        <h1 class="q-page-title">登录玩家账户</h1>
        <form v-if="loginStep === 'QQ'" @submit.prevent="lookupLoginAccount">
          <p class="q-intro">先输入 QQ 号，确认是否已经绑定玩家账户。</p>
          <label class="q-label" for="account-login-qq">QQ</label>
          <input id="account-login-qq" class="q-input" :value="qq" type="text" inputmode="numeric" autocomplete="username"
            maxlength="12" placeholder="输入 QQ 号" required @input="handleLoginQqInput" />
          <p v-if="error" class="q-hint account-error" role="alert">{{ error }}</p>
          <div class="q-fixed"><div>
            <button class="q-primary" type="submit" :disabled="submitting">{{ submitting ? '正在查询' : '继续' }}</button>
          </div></div>
        </form>
        <form v-else-if="loginStep === 'PASSWORD'" @submit.prevent="login">
          <p class="q-label">登录 QQ</p>
          <div class="q-qq-row">
            <b>{{ qq }}</b>
            <button type="button" class="q-text-btn account-change-qq" :disabled="submitting" @click="resetLoginStep">更换 QQ</button>
          </div>
          <label class="q-label" for="account-login-password">账户密码</label>
          <input id="account-login-password" v-model="password" class="q-input" type="password" autocomplete="current-password"
            maxlength="128" placeholder="输入账户密码" required autofocus />
          <button type="button" class="q-link account-forgot" :aria-expanded="forgotPasswordVisible ? 'true' : 'false'"
            @click="forgotPasswordVisible = !forgotPasswordVisible">忘记密码？</button>
          <p v-if="forgotPasswordVisible" class="q-hint">忘记密码时，请联系管理员核验身份后重置。网页端暂不支持仅凭 QQ 自行重置密码。</p>
          <p v-if="error" class="q-hint account-error" role="alert">{{ error }}</p>
          <div class="q-fixed"><div>
            <button class="q-primary" type="submit" :disabled="submitting">{{ submitting ? '正在登录' : '登录' }}</button>
          </div></div>
        </form>
        <template v-else>
          <p class="q-label">登录 QQ</p>
          <div class="q-qq-row">
            <b>{{ qq }}</b>
            <button type="button" class="q-text-btn account-change-qq" @click="resetLoginStep">更换 QQ</button>
          </div>
          <div class="q-status t-warn account-unbound">
            <b class="q-status-title">{{ unboundNote.title }}</b>
            <span>{{ unboundNote.text }}</span>
          </div>
        </template>
        <div v-if="!loading && error && !['QQ', 'PASSWORD'].includes(loginStep)" class="q-hint account-error" role="alert">{{ error }}</div>
      </template>

      <!-- 玩家账户 -->
      <template v-else-if="page === 'home'">
        <div class="q-acc-head">
          <span class="q-avatar" :style="{ width: '64px', height: '64px', fontSize: '26px' }">
            <img v-if="account.profile.avatar_url && !avatarLoadFailed" :src="account.profile.avatar_url" alt=""
              @error="avatarLoadFailed = true" />
            <template v-else>{{ avatarInitial(account.profile) }}</template>
          </span>
          <h2>{{ account.profile.nickname }}</h2>
          <p>{{ accountSubtitle }}</p>
          <button class="q-link" type="button" :disabled="avatarSubmitting" @click="openAvatarPicker">
            {{ avatarSubmitting ? '正在上传头像' : '修改头像' }}
          </button>
          <input ref="avatarInput" class="account-avatar-input" type="file" accept="image/*" @change="handleAvatarInput" />
          <p v-if="avatarError" class="q-hint account-error" role="alert">{{ avatarError }}</p>
          <p v-else-if="avatarNotice" class="q-hint" role="status">{{ avatarNotice }}</p>
        </div>
        <p v-if="bindingCompleted" class="account-bound" role="status">玩家账户已绑定</p>
        <div class="q-list">
          <button class="q-li" type="button" @click="openSection('profile')">
            <span class="q-li-main"><b>资料设置</b><span>昵称、性别、默认游玩偏好和 QQ。</span></span>
            <ChevronRight class="account-chev" :size="16" aria-hidden="true" />
          </button>
          <button class="q-li" type="button" @click="openSection('notifications')">
            <span class="q-li-main"><b>排队通知</b></span>
            <span class="q-value">{{ notificationsSummary }}</span>
            <ChevronRight class="account-chev" :size="16" aria-hidden="true" />
          </button>
          <button class="q-li" type="button" @click="openSection('privacy')">
            <span class="q-li-main"><b>隐私与终端权限</b><span>机厅记录是否公开，现场终端能否编辑资料。</span></span>
            <ChevronRight class="account-chev" :size="16" aria-hidden="true" />
          </button>
          <button class="q-li" type="button" @click="openSection('password')">
            <span class="q-li-main"><b>修改密码</b></span>
            <ChevronRight class="account-chev" :size="16" aria-hidden="true" />
          </button>
        </div>
        <p class="q-hint account-note">玩家账户绑定的是当前机厅的玩家资料。跨端同步可能需要终端下一次连接服务端后才会完成。</p>
        <p v-if="error" class="q-hint account-error" role="alert">{{ error }}</p>
        <button class="q-secondary" type="button" :disabled="submitting || avatarSubmitting" @click="logout">
          {{ submitting ? '正在退出' : '退出登录' }}
        </button>
      </template>

      <!-- 资料设置 -->
      <form v-else-if="page === 'profile' && profileDraft" @submit.prevent="saveSection">
        <h1 class="q-page-title">资料设置</h1>
        <label class="q-label" for="account-nickname">昵称</label>
        <input id="account-nickname" v-model.trim="profileDraft.nickname" class="q-input" type="text" maxlength="18"
          autocomplete="nickname" required />
        <p class="q-label">性别</p>
        <div class="q-seg" role="radiogroup" aria-label="性别">
          <button v-for="[value, label] in GENDER_OPTIONS" :key="value" type="button" role="radio"
            :class="{ 'is-on': profileDraft.gender === value }" :aria-checked="profileDraft.gender === value ? 'true' : 'false'"
            @click="profileDraft.gender = value">{{ label }}</button>
        </div>
        <p class="q-label">默认游玩偏好</p>
        <div class="q-seg" role="radiogroup" aria-label="默认游玩偏好">
          <button v-for="[value, label] in PREFERENCE_OPTIONS" :key="value" type="button" role="radio"
            :class="{ 'is-on': profileDraft.default_preference === value }"
            :aria-checked="profileDraft.default_preference === value ? 'true' : 'false'"
            @click="profileDraft.default_preference = value">{{ label }}</button>
        </div>
        <label class="q-label" for="account-qq">QQ</label>
        <input id="account-qq" v-model.trim="profileDraft.qq_number" class="q-input" type="text" inputmode="numeric"
          maxlength="12" autocomplete="off" required />
        <p class="q-hint">QQ 是账户身份的一部分，修改后会同步更新这份玩家资料的联系方式。</p>
        <template v-if="qqChanged">
          <label class="q-label" for="account-current-password">当前账户密码</label>
          <input id="account-current-password" v-model="currentPassword" class="q-input" type="password"
            autocomplete="current-password" maxlength="128" placeholder="修改 QQ 时必须填写" />
        </template>
        <p class="q-label">QQ 显示范围</p>
        <div class="q-seg" role="radiogroup" aria-label="QQ 显示范围">
          <button v-for="[value, label] in QQ_VISIBILITY_OPTIONS" :key="value" type="button" role="radio"
            :class="{ 'is-on': profileDraft.qq_visibility === value }"
            :aria-checked="profileDraft.qq_visibility === value ? 'true' : 'false'"
            @click="profileDraft.qq_visibility = value">{{ label }}</button>
        </div>
        <p v-if="profileError" class="q-hint account-error" role="alert">{{ profileError }}</p>
        <p v-if="profileNotice" class="q-hint account-notice" role="status">{{ profileNotice }}</p>
        <div class="q-fixed"><div>
          <button class="q-primary" type="submit" :disabled="profileSubmitting">{{ profileSubmitting ? '正在保存' : '保存资料' }}</button>
        </div></div>
      </form>

      <!-- 排队通知 -->
      <form v-else-if="page === 'notifications' && profileDraft" @submit.prevent="saveSection">
        <h1 class="q-page-title">排队通知</h1>
        <!-- The switches shared with the profile forms of the scan pages (MobileProfileSettings.vue);
             its own heading 排队通知 is this page's title here. -->
        <div class="account-notification-settings">
          <MobileProfileSettings :settings="profileDraft" :show-visibility="false" :show-heading="false" @change="changeSetting" />
        </div>
        <!-- 这台设备: the switch of web push on this device (pwa.js), given by the host once push
             works; nothing is shown before (docs/mockups/web-account-2026-12.html). -->
        <slot name="push" />
        <p v-if="profileError" class="q-hint account-error" role="alert">{{ profileError }}</p>
        <p v-if="profileNotice" class="q-hint account-notice" role="status">{{ profileNotice }}</p>
        <div class="q-fixed"><div>
          <button class="q-primary" type="submit" :disabled="profileSubmitting">{{ profileSubmitting ? '正在保存' : '保存设置' }}</button>
        </div></div>
      </form>

      <!-- 隐私与终端权限 -->
      <form v-else-if="page === 'privacy' && profileDraft" @submit.prevent="saveSection">
        <h1 class="q-page-title">隐私与终端权限</h1>
        <div class="q-list">
          <button class="q-li account-switch-row" type="button" role="switch"
            :aria-checked="profileDraft.visited_venues_public ? 'true' : 'false'"
            @click="profileDraft.visited_venues_public = !profileDraft.visited_venues_public">
            <span class="q-li-main"><b>公开到访过的机厅</b><span>允许网页端展示本人的机厅记录。</span></span>
            <span class="q-switch" :class="{ 'is-on': profileDraft.visited_venues_public }" aria-hidden="true"></span>
          </button>
          <button class="q-li account-switch-row" type="button" role="switch"
            :aria-checked="profileDraft.terminal_editing_allowed ? 'true' : 'false'"
            @click="profileDraft.terminal_editing_allowed = !profileDraft.terminal_editing_allowed">
            <span class="q-li-main"><b>允许现场终端编辑资料</b><span>关闭后，终端只能查看资料；QQ 始终只能在网页修改。</span></span>
            <span class="q-switch" :class="{ 'is-on': profileDraft.terminal_editing_allowed }" aria-hidden="true"></span>
          </button>
        </div>
        <p v-if="profileError" class="q-hint account-error" role="alert">{{ profileError }}</p>
        <p v-if="profileNotice" class="q-hint account-notice" role="status">{{ profileNotice }}</p>
        <div class="q-fixed"><div>
          <button class="q-primary" type="submit" :disabled="profileSubmitting">{{ profileSubmitting ? '正在保存' : '保存设置' }}</button>
        </div></div>
      </form>

      <!-- 修改密码 -->
      <form v-else-if="page === 'password'" @submit.prevent="changePassword">
        <h1 class="q-page-title">修改密码</h1>
        <p class="q-intro">修改密码后，这个账户在其他设备上的登录会立即退出；当前页面会保持登录。</p>
        <label class="q-label" for="account-password-current">当前密码</label>
        <input id="account-password-current" v-model="passwordForm.current" class="q-input" type="password"
          autocomplete="current-password" maxlength="128" placeholder="输入当前密码" required />
        <label class="q-label" for="account-password-next">新密码</label>
        <input id="account-password-next" v-model="passwordForm.next" class="q-input" type="password"
          autocomplete="new-password" minlength="8" maxlength="128" placeholder="至少 8 个字符" required />
        <label class="q-label" for="account-password-confirmation">再次输入新密码</label>
        <input id="account-password-confirmation" v-model="passwordForm.confirmation" class="q-input" type="password"
          autocomplete="new-password" minlength="8" maxlength="128" placeholder="再次输入新密码" required />
        <p v-if="passwordError" class="q-hint account-error" role="alert">{{ passwordError }}</p>
        <p v-if="passwordNotice" class="q-hint account-notice" role="status">{{ passwordNotice }}</p>
        <div class="q-fixed"><div>
          <button class="q-primary" type="submit" :disabled="passwordSubmitting">{{ passwordSubmitting ? '正在修改' : '修改密码' }}</button>
        </div></div>
      </form>

      <!-- The account could not be read. -->
      <div v-else-if="error" class="q-status t-warn" role="alert"><b class="q-status-title">暂时无法读取账户信息</b><span>{{ error }}</span></div>
    </div>
  </div>
</template>

<style scoped>
.account-test-line { margin: 0 0 8px; }
.account-loading { padding: 40px 0; text-align: center; }
.account-loading .q-spinner { margin-top: 0; }
.account-loading p { margin: 12px 0 0; font-size: 14px; color: var(--q-muted); }
.account-error { color: var(--q-red); }
.account-notice { color: var(--q-success); }
.account-note { margin: 12px 2px 16px; }
.account-bound { margin: 0 0 10px; text-align: center; font-size: 13px; font-weight: 600; color: var(--q-success); }
.q-acc-head .q-link { min-height: 32px; }
.q-acc-head .q-hint { margin-top: 4px; }
.account-avatar-input { position: absolute; width: 1px; height: 1px; overflow: hidden; opacity: 0; pointer-events: none; }
/* The chevron of an entry. */
.account-chev { flex: none; color: var(--q-tert); }
/* A row with a switch: the switch on the right, centred on the row. */
.account-switch-row { gap: 16px; }
/* The page's title already says 排队通知: the shared settings' own heading is left out. */
.q-label + .q-seg { margin-top: 0; }
p.q-label { margin-bottom: 6px; }
.account-change-qq { min-height: 44px; padding: 0 14px; font-size: 15px; font-weight: 500; }
.account-forgot { display: block; margin-top: 10px; min-height: 32px; font-weight: 500; }
.account-unbound { margin-top: 12px; }
/* 绑定玩家账户: the profile as the player card of 加入排队. */
.account-player-card { margin-top: 4px; padding: 12px 14px 4px; border-radius: 16px; background: var(--q-card); box-shadow: inset 0 0 0 1px var(--q-sep); }
.account-player-top { display: flex; align-items: center; gap: 12px; padding-bottom: 10px; border-bottom: 1px solid var(--q-line); }
.account-player-top b { display: block; font-size: 17px; font-weight: 600; overflow-wrap: anywhere; }
.account-player-top small { display: block; margin-top: 1px; font-size: 13px; color: var(--q-muted); }
.account-player-row { display: flex; justify-content: space-between; gap: 16px; padding: 10px 0; font-size: 13px; }
.account-player-row span { color: var(--q-muted); }
.account-player-row b { font-size: 15px; font-weight: 500; }
.account-intro-after-card { margin-top: 10px; }
/* 现场签到 after a binding: the result, as the result pages of 加入排队. */
.account-result { padding: 24px 4px 8px; text-align: center; }
.account-result h2 { margin: 0 0 6px; font-size: 22px; font-weight: 600; }
.account-result p { margin: 0; font-size: 14px; color: var(--q-muted); }
</style>
