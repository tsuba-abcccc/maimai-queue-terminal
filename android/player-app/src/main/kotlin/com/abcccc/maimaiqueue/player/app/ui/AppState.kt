package com.abcccc.maimaiqueue.player.app.ui

import android.content.Context
import android.os.Handler
import android.os.Looper
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.abcccc.maimaiqueue.player.OnlineCheckInCopy
import kotlinx.coroutines.async
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.isActive
import com.abcccc.maimaiqueue.player.ConnectionLostException
import com.abcccc.maimaiqueue.player.MobileUpdate
import com.abcccc.maimaiqueue.player.MobileUpdatePrompt
import com.abcccc.maimaiqueue.player.OnlineJoinAudience
import com.abcccc.maimaiqueue.player.OnlineJoinContext
import com.abcccc.maimaiqueue.player.OnlineJoinStep
import com.abcccc.maimaiqueue.player.PlayerApi
import com.abcccc.maimaiqueue.player.PlayerApiException
import com.abcccc.maimaiqueue.player.QrLink
import com.abcccc.maimaiqueue.player.QrLinkKind
import com.abcccc.maimaiqueue.player.QrLinks
import com.abcccc.maimaiqueue.player.QueueSnapshot
import com.abcccc.maimaiqueue.player.ScanRegistrationFlow
import com.abcccc.maimaiqueue.player.ScanRegistrationRules
import com.abcccc.maimaiqueue.player.ScanStep
import com.abcccc.maimaiqueue.player.ThreadSleepWaiter
import com.abcccc.maimaiqueue.player.app.AppGraph
import com.abcccc.maimaiqueue.player.app.appGraph
import com.abcccc.maimaiqueue.player.app.data.VenueAddresses
import com.abcccc.maimaiqueue.player.app.data.VenueRepository
import com.abcccc.maimaiqueue.player.app.reminders.ReminderPermission
import com.abcccc.maimaiqueue.player.app.storage.SavedVenue
import com.abcccc.maimaiqueue.player.app.update.AppUpdater
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.net.URI

/** Where the app is (the pages of design 二 that are not tabs or sheets). */
sealed interface Screen {
    /** S1: no venue saved yet. */
    data object Welcome : Screen

    /** S2. */
    data object VenueAddress : Screen

    /** S3, S3-b, S3-c. */
    data object Login : Screen

    /** The four tabs. */
    data object Main : Screen

    /** C1, full screen; [returnTo] is where 返回 goes. */
    data class Scan(val returnTo: Screen) : Screen

    /** J1–J3-a: the code of 使用移动设备登记 (AppState.scanJoin). */
    data object ScanJoin : Screen

    /** J4, J4-a: 线上登记 (AppState.onlineJoin). */
    data object OnlineJoin : Screen

    /** S4 (AppState.binding). */
    data object AccountBinding : Screen

    /** S5 (AppState.creation). */
    data object ProfileCreation : Screen

    /** P2–P6, P8 (AppState.profilePage). */
    data object Profile : Screen

    /** Q6 机厅与系统. */
    data object VenueSystem : Screen
}

/** The sheets over the camera (design 3.7). */
sealed interface ScanSheet {
    /** C2: the code belongs to another venue. */
    data class OtherVenue(val link: QrLink, val venue: SavedVenue) : ScanSheet

    /** C2-a: the session of the code has ended; [detail] is the server's reason, if any. */
    data class Ended(val detail: String) : ScanSheet

    /** C2-c: a code of 使用移动设备登记 read before signing in at this venue. */
    data class SignInFirst(val link: QrLink) : ScanSheet

    /** The venue the code names does not answer. */
    data object Unreachable : ScanSheet

    /** A code of 绑定玩家账户 or 创建玩家账户 that cannot be used, with the website's title and the server's sentence. */
    data class Failed(val title: String, val text: String) : ScanSheet
}

enum class LoginStep { QQ, PASSWORD, UNBOUND }

/** The two-step sign-in of the website (PlayerAccountDialog.vue), for one venue. */
class LoginState {
    var step by mutableStateOf(LoginStep.QQ)
    var qq by mutableStateOf("")
    var password by mutableStateOf("")
    var error by mutableStateOf("")
    var submitting by mutableStateOf(false)
    var forgotPasswordVisible by mutableStateOf(false)
    /** PROFILE or NONE when the QQ number has no 玩家账户; null from servers before 2026-11-29. */
    var lookupState by mutableStateOf<String?>(null)

    fun reset() {
        step = LoginStep.QQ
        password = ""
        error = ""
        forgotPasswordVisible = false
    }
}

/** What the screens share: the current venue, its data, and where the app is. */
class AppState(private val context: Context) {
    private val graph: AppGraph = context.appGraph
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    var screen by mutableStateOf<Screen>(Screen.Welcome)
    var tab by mutableStateOf(AppTab.QUEUE)
    var venue by mutableStateOf<SavedVenue?>(null)
        private set
    var repository by mutableStateOf<VenueRepository?>(null)
        private set
    var signedIn by mutableStateOf(false)
        private set

    /**
     * The sheet a button of the ongoing notification asked for (design 4.4), opened once the queue
     * tab shows the player's registration; see [openFromNotification].
     */
    var notificationAction by mutableStateOf<com.abcccc.maimaiqueue.player.QueueActionMode?>(null)

    /**
     * A tap in the notification bar: the queue tab, and [action]'s sheet there. A page where the
     * player is typing or choosing (a join, a profile page, signing in) is left as it is, so that
     * nothing they entered is lost (design 3.3); the app only comes to the front.
     */
    fun openFromNotification(action: com.abcccc.maimaiqueue.player.QueueActionMode?, scan: Boolean = false) {
        val current = screen
        val leavable = current == Screen.Main || current == Screen.VenueSystem || current is Screen.Scan
        if (!leavable) return
        tab = AppTab.QUEUE
        // 扫码签到 of the notification: the camera, and 返回 goes to 排队状态.
        screen = if (scan) Screen.Scan(Screen.Main) else Screen.Main
        notificationAction = action
    }

    // S2
    var address by mutableStateOf("")
    var addressError by mutableStateOf("")
    var addressChecking by mutableStateOf(false)

    val login = LoginState()

    // 玩家资料
    var remindersEnabled by mutableStateOf(graph.preferences.remindersEnabled)
        private set
    var remindersError by mutableStateOf("")
    var privacyError by mutableStateOf("")
    var signOutVisible by mutableStateOf(false)

    /** 排队期间在这台手机上提醒; [allowed] is whether the system lets the app post notifications. */
    fun setReminders(enabled: Boolean, allowed: Boolean) {
        if (enabled && !allowed) {
            remindersError = REMINDERS_BLOCKED
            graph.preferences.remindersEnabled = false
            remindersEnabled = false
            return
        }
        remindersError = ""
        graph.preferences.remindersEnabled = enabled
        remindersEnabled = enabled
        if (enabled) {
            if (!repository?.state?.value?.accountQueue?.registrations.isNullOrEmpty()) {
                com.abcccc.maimaiqueue.player.app.reminders.ReminderService.start(context)
            }
        } else {
            com.abcccc.maimaiqueue.player.app.reminders.ReminderService.stop(context)
        }
    }

    /** A privacy switch, saved at once; it springs back with the reason when the save fails. */
    fun setPrivacy(field: String, value: Boolean) {
        val api = api() ?: return
        val account = repository?.state?.value?.account ?: return
        privacyError = ""
        scope.launch {
            try {
                withContext(Dispatchers.IO) {
                    api.updateProfile(org.json.JSONObject().put(field, value), account.profile.profileRevision)
                }
            } catch (error: Exception) {
                privacyError = messageOf(error)
            }
            repository?.forgetAccount()
            repository?.refresh()
        }
    }

    // 机厅与系统 (Q6)
    val venueSystem = VenueSystemState()

    fun savedVenues(): List<SavedVenue> = graph.preferences.venues()

    fun openVenueSystem() {
        screen = Screen.VenueSystem
        val api = api() ?: return
        venueSystem.loading = true
        scope.launch {
            try {
                venueSystem.versions = withContext(Dispatchers.IO) { api.readVersions() }
                venueSystem.error = false
            } catch (_: Exception) {
                venueSystem.error = true
            } finally {
                venueSystem.loading = false
            }
        }
    }

    /** A saved venue chosen on 机厅与系统: it becomes current and 排队状态 shows it. */
    fun switchToVenue(saved: SavedVenue) {
        useVenue(saved)
        venueSystem.versions = null
        venueSystem.expanded = null
        screen = Screen.Main
        tab = AppTab.QUEUE
        scope.launch { repository?.refresh() }
    }

    // The pages of 玩家资料's rows (P2–P6, P8)
    var profilePage by mutableStateOf<ProfileEditState?>(null)
        private set
    var notificationsError by mutableStateOf("")
    /** The result banner of P1 (design 1.5), after a page saved. */
    var profileBanner by mutableStateOf<ResultBanner?>(null)

    /** The tab a page goes back to: 玩家资料, whose rows open them, unless opened from elsewhere. */
    private var profileReturnTab = AppTab.PROFILE

    fun openProfilePage(page: ProfilePage, returnTab: AppTab = AppTab.PROFILE) {
        notificationsError = ""
        profilePage = ProfileEditState(page, repository?.state?.value?.account?.profile)
        profileReturnTab = returnTab
        screen = Screen.Profile
    }

    fun leaveProfilePage() {
        profilePage = null
        screen = Screen.Main
        tab = profileReturnTab
        profileReturnTab = AppTab.PROFILE
    }

    // 发现新版本 (P9, design 4.8)

    /** The highest build closed with 暂不更新, kept on the phone (MobileUpdatePrompt.shouldOpen). */
    var declinedUpdateVersionCode by mutableLongStateOf(graph.preferences.declinedUpdateVersionCode)
        private set

    /** 暂不更新, or the sheet closed by dragging it down or going back: this build is not offered again. */
    fun declineUpdate(update: MobileUpdate) {
        val declined = MobileUpdatePrompt.declined(graph.preferences.declinedUpdateVersionCode, update)
        graph.preferences.declinedUpdateVersionCode = declined
        declinedUpdateVersionCode = declined
    }

    /** 下载更新: the download starts and 应用详情 shows it; going back returns to the tab the sheet was over. */
    fun downloadUpdate(context: Context) {
        val api = api() ?: return
        AppUpdater.downloadOffered(context, api)
        openProfilePage(ProfilePage.APP_DETAILS, returnTab = tab)
    }

    /** 保存玩家资料 (P2, P3, 默认游玩偏好) and 修改密码 (P6), with the website's checks. */
    fun saveProfilePage() {
        val state = profilePage ?: return
        val api = api() ?: return
        val account = repository?.state?.value?.account ?: return
        if (state.saving) return
        state.error = ""
        state.notice = ""
        if (state.page == ProfilePage.PASSWORD) {
            if (state.newPassword != state.confirmation) {
                state.error = "两次输入的密码不一致。"
                return
            }
            state.saving = true
            scope.launch {
                try {
                    val message = withContext(Dispatchers.IO) {
                        api.changePassword(state.currentPassword, state.newPassword, state.confirmation)
                    }
                    state.notice = message.ifEmpty { "密码已修改。" }
                    state.currentPassword = ""
                    state.newPassword = ""
                    state.confirmation = ""
                } catch (error: Exception) {
                    state.error = messageOf(error)
                } finally {
                    state.saving = false
                }
            }
            return
        }
        val changes = org.json.JSONObject()
        when (state.page) {
            ProfilePage.NICKNAME_GENDER -> {
                val nickname = state.nickname.trim()
                if (nickname.isEmpty()) {
                    state.error = "请填写玩家昵称。"
                    return
                }
                if (nickname != state.originalNickname) changes.put("nickname", nickname)
                if (state.gender != state.originalGender) changes.put("gender", state.gender)
            }
            ProfilePage.QQ -> {
                val qq = state.qq.trim()
                if (qq != state.originalQq) {
                    if (!Regex("^\\d{5,12}$").matches(qq)) {
                        state.error = "请输入 5 至 12 位数字的 QQ 号。"
                        return
                    }
                    if (state.currentPassword.isEmpty()) {
                        state.error = "修改 QQ 前需要输入当前账户密码。"
                        return
                    }
                    changes.put("qq_number", qq).put("current_password", state.currentPassword)
                }
                if (state.qqVisibility != state.originalVisibility) changes.put("qq_visibility", state.qqVisibility)
            }
            ProfilePage.PREFERENCE -> if (state.preference != state.originalPreference) changes.put("default_preference", state.preference)
            else -> return
        }
        if (changes.length() == 0) {
            leaveProfilePage()
            return
        }
        state.saving = true
        scope.launch {
            try {
                withContext(Dispatchers.IO) { api.updateProfile(changes, account.profile.profileRevision) }
                repository?.forgetAccount()
                repository?.refresh()
                leaveProfilePage()
                // The website's sentence after saving, as a banner's title and text.
                profileBanner = ResultBanner(BannerKind.SUCCESS, "资料已保存", "现场终端会在下一次与服务端同步后更新。")
            } catch (error: Exception) {
                state.error = messageOf(error)
            } finally {
                state.saving = false
            }
        }
    }

    /** A switch of P4, saved at once; it springs back with the reason when the save fails. */
    fun setNotification(fields: Map<String, Boolean>) {
        val api = api() ?: return
        val account = repository?.state?.value?.account ?: return
        notificationsError = ""
        scope.launch {
            try {
                withContext(Dispatchers.IO) { api.updateProfile(org.json.JSONObject(fields), account.profile.profileRevision) }
            } catch (error: Exception) {
                notificationsError = messageOf(error)
            }
            repository?.forgetAccount()
            repository?.refresh()
        }
    }

    /** 退出登录 (P7): the app forgets the token whatever the server answers. */
    fun signOut() {
        val api = api()
        val saved = venue ?: return
        signOutVisible = false
        scope.launch {
            withContext(Dispatchers.IO) { runCatching { api?.logout() } }
            graph.tokens.remove(saved.origin)
            signedIn = false
            com.abcccc.maimaiqueue.player.app.reminders.ReminderService.stop(context)
            repository?.forgetAccount()
            repository?.refresh()
        }
    }

    /** 点击头像修改头像: uploads the picked picture (at most 8 MB; the server crops it). */
    fun uploadAvatar(bytes: ByteArray, contentType: String) {
        val api = api() ?: return
        val account = repository?.state?.value?.account ?: return
        scope.launch {
            try {
                withContext(Dispatchers.IO) { api.uploadAvatar(bytes, contentType, account.profile.profileRevision) }
            } catch (error: Exception) {
                privacyError = messageOf(error)
            }
            repository?.forgetAccount()
            repository?.refresh()
        }
    }

    /** 操作日志 of the current venue. */
    val logs = LogsState()

    /** The sheets of one's own registration and the result banner. */
    val ownActions = OwnActions(apiOf = { api() }, repositoryOf = { repository })

    init {
        graph.preferences.currentVenue()?.let { open(it) }
        screen = if (venue == null) Screen.Welcome else Screen.Main
    }

    fun api(): PlayerApi? = venue?.let { graph.api(it.origin) }

    private fun open(saved: SavedVenue) {
        venue = saved
        signedIn = graph.tokens.read(saved.origin) != null
        repository = VenueRepository(
            venue = saved,
            api = graph.api(saved.origin),
            signedIn = { graph.tokens.read(saved.origin) != null },
            cacheFile = File(context.cacheDir, "queue-${saved.origin.hashCode()}.json")
        )
    }

    /** 继续 of S2: the venue answers at [address] when its version list can be read. */
    fun checkAddress() {
        if (addressChecking) return
        // The address is tidied here, when 继续 is pressed, and the field shows the tidied form.
        address = VenueAddresses.normalize(address, keepLocalHttp = com.abcccc.maimaiqueue.player.app.BuildConfig.DEBUG || com.abcccc.maimaiqueue.player.app.BuildConfig.TEST_BUILD)
        val origin = originOf(address) ?: run {
            addressError = ADDRESS_UNREACHABLE
            return
        }
        addressChecking = true
        addressError = ""
        scope.launch {
            val saved = withContext(Dispatchers.IO) { findVenue(origin) }
            addressChecking = false
            if (saved == null) {
                addressError = ADDRESS_UNREACHABLE
            } else {
                useVenue(saved)
                screen = Screen.Login
            }
        }
    }

    /** The venue at [origin], read from its server; null when nothing of maimai Q answers there. */
    fun findVenue(origin: String): SavedVenue? {
        val api = graph.api(origin)
        return try {
            val versions = api.readVersions()
            if (versions.components.isEmpty()) return null
            val snapshot = runCatching { QueueSnapshot.normalizeSnapshotFields(api.readQueueStatus(), System.currentTimeMillis()) }.getOrNull()
            SavedVenue(origin, snapshot?.venue?.name.orEmpty(), snapshot?.venue?.code.orEmpty())
        } catch (_: Exception) {
            null
        }
    }

    fun useVenue(saved: SavedVenue) {
        graph.preferences.saveVenue(saved)
        open(saved)
    }

    /** 继续 of S3: is a web account bound to this QQ number? */
    fun lookUpLogin() {
        val api = api() ?: return
        if (login.submitting) return
        val qq = login.qq.trim()
        if (!Regex("^\\d{5,12}$").matches(qq)) {
            login.error = "请输入 5 至 12 位数字的 QQ 号。"
            return
        }
        login.submitting = true
        login.error = ""
        login.forgotPasswordVisible = false
        scope.launch {
            try {
                val lookup = withContext(Dispatchers.IO) { api.loginLookupResult(qq) }
                login.lookupState = lookup.state
                login.step = if (lookup.bound) LoginStep.PASSWORD else LoginStep.UNBOUND
                login.password = ""
            } catch (error: Exception) {
                login.error = messageOf(error)
            } finally {
                login.submitting = false
            }
        }
    }

    /** 登录 of S3-b. */
    fun signIn() {
        val api = api() ?: return
        val saved = venue ?: return
        if (login.submitting) return
        login.submitting = true
        login.error = ""
        scope.launch {
            try {
                val session = withContext(Dispatchers.IO) { api.login(login.qq.trim(), login.password) }
                graph.tokens.write(saved.origin, session.token, session.expiresAtSeconds)
                signedIn = true
                login.password = ""
                login.reset()
                repository?.forgetAccount()
                screen = Screen.Main
                tab = AppTab.QUEUE
                // 登录后继续 of C2-c: the code read before signing in goes on, once the new
                // sign-in has been read (the old one may still be marked as expired until then).
                val pending = linkAfterSignIn
                linkAfterSignIn = null
                if (pending != null && pending.serverOrigin == saved.origin) {
                    screen = Screen.Scan(Screen.Main)
                    readScan {
                        repository?.refresh()
                        continueWith(pending)
                    }
                } else {
                    launch { repository?.refresh() }
                }
            } catch (error: Exception) {
                login.error = messageOf(error)
            } finally {
                login.submitting = false
            }
        }
    }

    // 扫码 (design 3.7)
    /** The sheet over the camera (C2, C2-a, C2-c). */
    var scanSheet by mutableStateOf<ScanSheet?>(null)
    /** Moves on when 重新扫码 is pressed, so that the same code is read again. */
    var scanRescan by mutableIntStateOf(0)
        private set
    /** A code has been read and what it leads to is on its way (the loading page of 扫码). */
    var scanReading by mutableStateOf(false)
        private set
    private var scanJob: kotlinx.coroutines.Job? = null
    private var scanReadings = 0

    /** Read at a venue that is not the current one, a code for joining the queue only picks the venue. */
    private val QrLink.onlyPicksVenue: Boolean
        get() = kind == QrLinkKind.MOBILE_REGISTRATION || kind == QrLinkKind.ON_SITE
    /** A code of 使用移动设备登记 read before signing in; 登录后继续 goes on with it. */
    private var linkAfterSignIn: QrLink? = null

    /** J1–J3-a of the code being handled; kept while waiting in the background. */
    var scanJoin by mutableStateOf<ScanJoinState?>(null)
        private set
    /** N3 允许 maimai Q 在后台运行, once after reminders were first switched on when asked. */
    var backgroundExplanationVisible by mutableStateOf(false)
    private val mainThread = Handler(Looper.getMainLooper())

    /** What a link read by 扫码 leads to; see design 3.7. Returns false when it is not one of the terminal's. */
    fun handleScannedText(text: String): Boolean {
        val link = QrLinks.parse(text) ?: return false
        if (scanReading || scanSheet != null) return true
        readScan {
            val current = venue
            if (current == null || current.origin != link.serverOrigin) {
                val found = withContext(Dispatchers.IO) { findVenue(link.serverOrigin) }
                when {
                    found == null -> showScanSheet(ScanSheet.Unreachable)
                    // The first venue needs no question: the code names it (S1 扫码).
                    current == null -> {
                        useVenue(found)
                        if (link.onlyPicksVenue) {
                            // Maintainer 2026-11-30: at the start the scan only picks the venue, as
                            // 输入机厅地址 does, and goes on to the next step; it does not lead into
                            // the queue. The player joins by scanning again once inside the app.
                            scanSheet = null
                            linkAfterSignIn = null
                            if (signedIn) {
                                screen = Screen.Main
                                tab = AppTab.QUEUE
                            } else {
                                screen = Screen.Login
                            }
                        } else {
                            // The codes of 绑定玩家账户 and 创建玩家账户 are for that purpose.
                            continueWith(link)
                        }
                    }
                    else -> showScanSheet(ScanSheet.OtherVenue(link, found))
                }
                return@readScan
            }
            continueWith(link)
        }
        return true
    }

    /** Runs [work] on a code that was read, with the loading page until a page or a sheet takes over. */
    private fun readScan(work: suspend () -> Unit) {
        val reading = ++scanReadings
        scanReading = true
        scanJob = scope.launch {
            try {
                work()
            } finally {
                // Only its own: the page may have been left and another code read meanwhile.
                if (reading == scanReadings) scanReading = false
            }
        }
    }

    /** 返回 and the tabs of 扫码: what the code read last leads to does not come up afterwards. */
    fun leaveScan(to: Screen, toTab: AppTab? = null) {
        scanReadings += 1
        scanJob?.cancel()
        scanJob = null
        scanReading = false
        scanSheet = null
        toTab?.let { tab = it }
        screen = to
    }

    /**
     * 切换到这个机厅 of C2. A code for joining only picks the venue and ends on 排队状态 (maintainer
     * 2026-11-30, as at the first use); the codes of 绑定玩家账户 and 创建玩家账户 go on.
     */
    fun switchVenue(sheet: ScanSheet.OtherVenue) {
        scanSheet = null
        useVenue(sheet.venue)
        if (sheet.link.onlyPicksVenue) {
            linkAfterSignIn = null
            screen = Screen.Main
            tab = AppTab.QUEUE
            return
        }
        readScan { continueWith(sheet.link) }
    }

    /** The sheets are drawn over the camera only, so the camera is shown when one is not. */
    private fun showScanSheet(sheet: ScanSheet) {
        if (screen !is Screen.Scan) screen = Screen.Scan(Screen.Main)
        scanSheet = sheet
    }

    /** 重新扫码 and 关闭 of the sheets over the camera. */
    fun closeScanSheet(rescan: Boolean) {
        scanSheet = null
        if (rescan) scanRescan += 1
    }

    // 线上登记 (J4)
    /** The online join on screen or waiting in the background. */
    var onlineJoin by mutableStateOf<OnlineJoinController?>(null)
        private set

    /**
     * 线上登记 of J0: with the own profile when signed in (SELF), otherwise, or with [audience]
     * OTHER, for someone else by QQ number. A join whose result is still open is shown again.
     */
    fun openOnlineJoin(audience: OnlineJoinAudience? = null, qq: String = "") {
        val api = api() ?: return
        val data = repository?.state?.value
        val ownQq = data?.account?.profile?.qqNumber?.takeIf { signedIn && data.sessionExpired != true && it.isNotEmpty() }
        val chosen = audience ?: if (ownQq != null) OnlineJoinAudience.SELF else OnlineJoinAudience.OTHER
        val previous = onlineJoin
        if (audience == null && previous != null && previous.audience == chosen &&
            previous.state.step in listOf(OnlineJoinStep.PENDING, OnlineJoinStep.REJECTED, OnlineJoinStep.UNKNOWN)
        ) {
            previous.inBackground = false
            screen = Screen.OnlineJoin
            return
        }
        val controller = OnlineJoinController(
            audience = chosen,
            scope = scope,
            api = api,
            contextOf = ::onlineJoinContext,
            locationsOf = { QueueSnapshot.registrationLocations(repository?.state?.value?.snapshot?.machines.orEmpty()) },
            current = { it === onlineJoin },
            onBackgroundResult = { banner ->
                ownActions.banner = banner
                onlineJoin = null
            },
            onSuccess = { join ->
                repository?.refreshAfterChange()
                if (join.audience == OnlineJoinAudience.SELF && !join.inBackground && !graph.preferences.reminderAsked) {
                    join.reminderTick = true
                }
            }
        )
        controller.qq = qq
        onlineJoin = controller
        screen = Screen.OnlineJoin
        controller.start(if (chosen == OnlineJoinAudience.SELF) ownQq else null)
    }

    /** The queue page as it is now, for the online join's checks. */
    private fun onlineJoinContext(): OnlineJoinContext? {
        val data = repository?.state?.value ?: return null
        val snapshot = data.snapshot ?: return null
        return OnlineJoinContext(
            queueId = snapshot.fields.queueId,
            machineConfigurationRevision = snapshot.fields.machineConfigurationRevision,
            machines = snapshot.machines,
            groups = snapshot.layout.groups,
            state = QueueSnapshot.pageState(snapshot, System.currentTimeMillis(), loading = false, loadError = data.loadError),
            businessHours = snapshot.fields.businessHours,
            queueOperations = snapshot.fields.capabilities.queueOperations
        )
    }

    /** 返回 of J4 and J4-a: someone else's confirmation goes back to the lookup, the rest to 排队状态. */
    fun backFromOnlineJoin() {
        val join = onlineJoin ?: return
        if (join.audience == OnlineJoinAudience.OTHER && join.state.step == OnlineJoinStep.CONFIRM) {
            openOnlineJoin(OnlineJoinAudience.OTHER, join.qq)
            return
        }
        onlineJoin = null
        screen = Screen.Main
        tab = AppTab.QUEUE
    }

    /** 重新读取本人资料 / 重新查询. */
    fun retryOnlineJoin() {
        val join = onlineJoin ?: return
        openOnlineJoin(join.audience, if (join.audience == OnlineJoinAudience.OTHER) join.qq else "")
    }

    /** 在后台等待 of the online join. */
    fun onlineJoinInBackground() {
        val join = onlineJoin ?: return
        join.inBackground = true
        screen = Screen.Main
        tab = AppTab.QUEUE
    }

    /** 返回 of the sign-in page drops a code waiting for it. */
    fun forgetLinkAfterSignIn() {
        linkAfterSignIn = null
    }

    /** 登录后继续 of C2-c. */
    fun signInFor(sheet: ScanSheet.SignInFirst) {
        scanSheet = null
        linkAfterSignIn = sheet.link
        login.reset()
        screen = Screen.Login
    }

    private suspend fun continueWith(link: QrLink) {
        when (link.kind) {
            // A sign-in the server no longer accepts counts as none (C2-c, not an error later).
            QrLinkKind.MOBILE_REGISTRATION -> if (signedIn && repository?.state?.value?.sessionExpired != true) {
                openScanJoin(link)
            } else {
                showScanSheet(ScanSheet.SignInFirst(link))
            }
            QrLinkKind.ACCOUNT_BINDING -> openBinding(link)
            QrLinkKind.PROFILE_CREATION -> openCreation(link)
            // The on-site code (S7) needs the player's sign-in as the scan code does: C2-c first.
            QrLinkKind.ON_SITE -> if (signedIn && repository?.state?.value?.sessionExpired != true) {
                openOnSite(link)
            } else {
                showScanSheet(ScanSheet.SignInFirst(link))
            }
        }
    }

    /**
     * The terminal's on-site code (design 3.7): the server checks the player's waiting online
     * registration in, or opens a scan session, which goes on as the code of 使用移动设备登记.
     */
    private suspend fun openOnSite(link: QrLink) {
        val api = api() ?: return
        val payload = com.abcccc.maimaiqueue.player.OnSiteCodeRequest.payload(java.util.UUID.randomUUID().toString(), link)
        // Whether the player is already in the queue (U35) is read meanwhile, not afterwards.
        val queue = scope.async { repository?.refresh() }
        val answer = try {
            // Not given up half way: a check-in the server has sent on is followed to its end.
            // (NonCancellable on the outside: a withContext that changes threads drops the result
            // of a cancelled coroutine when it comes back.)
            withContext(kotlinx.coroutines.NonCancellable) {
                withContext(Dispatchers.IO) {
                    // The same request, with the same request_id, while it gets no answer.
                    com.abcccc.maimaiqueue.player.CommandDelivery.retryWhileConnectionLost(ThreadSleepWaiter) { api.openOnSite(payload) }
                }
            }.let(com.abcccc.maimaiqueue.player.OnSiteAnswer::fromJson)
        } catch (error: Exception) {
            kotlinx.coroutines.currentCoroutineContext().ensureActive()
            if ((error as? com.abcccc.maimaiqueue.player.PlayerApiException)?.status == 401) {
                scope.launch { repository?.refresh() }
                showScanSheet(ScanSheet.SignInFirst(link))
            } else {
                // The website's title over the server's sentence (an outdated code, an old terminal, ...).
                showScanSheet(ScanSheet.Failed(ON_SITE_FAILED_TITLE, messageOf(error)))
            }
            return
        }
        if (answer !is com.abcccc.maimaiqueue.player.OnSiteAnswer.CheckIn) kotlinx.coroutines.currentCoroutineContext().ensureActive()
        when (answer) {
            is com.abcccc.maimaiqueue.player.OnSiteAnswer.Join -> openScanJoin(
                QrLink(
                    kind = QrLinkKind.MOBILE_REGISTRATION,
                    token = answer.sessionToken,
                    link = answer.registrationUrl ?: link.link,
                    serverOrigin = link.serverOrigin
                ),
                justOpened = true,
                queue = queue
            )
            is com.abcccc.maimaiqueue.player.OnSiteAnswer.CheckIn -> {
                // Left meanwhile: the result comes as the banner of 排队状态 only.
                val left = !kotlinx.coroutines.currentCoroutineContext().isActive
                if (!left) {
                    screen = Screen.Main
                    tab = AppTab.QUEUE
                }
                ownActions.followCheckIn(api, answer.commandId, background = left)
            }
            null -> showScanSheet(ScanSheet.Failed(ON_SITE_FAILED_TITLE, ScanRegistrationFlow.SESSION_UNREADABLE))
        }
    }

    // S4 扫码绑定玩家账户, S5 扫码创建玩家账户
    var binding by mutableStateOf<BindingState?>(null)
        private set
    var creation by mutableStateOf<CreationState?>(null)
        private set

    /** The nickname of the account signed in now, for the note that completing switches accounts (design 3.7). */
    fun signedInNickname(): String? =
        repository?.state?.value?.account?.profile?.nickname?.takeIf { signedIn && repository?.state?.value?.sessionExpired != true }

    private suspend fun openBinding(link: QrLink) {
        val api = api() ?: return
        try {
            val read = withContext(Dispatchers.IO) { api.readBinding(link.token) }
            binding = BindingState(link.token, read)
            screen = Screen.AccountBinding
        } catch (left: kotlinx.coroutines.CancellationException) {
            throw left
        } catch (error: Exception) {
            // The website's binding dialog shows the server's sentence under its title.
            showScanSheet(ScanSheet.Failed("绑定玩家账户", messageOf(error)))
        }
    }

    /** 确认绑定 of S4. */
    fun submitBinding() {
        val state = binding ?: return
        val api = api() ?: return
        if (state.submitting) return
        if (state.password != state.confirmation) {
            state.error = "两次输入的密码不一致。"
            return
        }
        state.submitting = true
        state.error = ""
        scope.launch {
            try {
                val done = withContext(Dispatchers.IO) { api.completeBinding(state.token, state.password) }
                binding = null
                signedInWith(done.session)
                val checkIn = done.checkInCommandId
                when {
                    // From 扫码签到 on the terminal: the check-in is on its way there.
                    checkIn != null -> api()?.let { ownActions.followCheckIn(it, checkIn) }
                    done.checkInError != null -> ownActions.banner = ResultBanner(
                        BannerKind.FAILURE,
                        com.abcccc.maimaiqueue.player.OnSiteCheckInFollower.AFTER_BINDING_FAILED_TITLE,
                        com.abcccc.maimaiqueue.player.OnSiteCheckInFollower.afterBindingFailed(done.checkInError.orEmpty())
                    )
                    // The website's title once the account is bound.
                    else -> ownActions.banner = ResultBanner(BannerKind.SUCCESS, "玩家账户已绑定", "")
                }
            } catch (error: Exception) {
                state.error = messageOf(error)
            } finally {
                state.submitting = false
            }
        }
    }

    private suspend fun openCreation(link: QrLink) {
        val api = api() ?: return
        try {
            val session = withContext(Dispatchers.IO) { api.readProfileCreation(link.token) }
            if (session.status != "OPEN") {
                showScanSheet(ScanSheet.Failed("无法继续创建玩家账户", CREATION_ALREADY_DONE))
                return
            }
            creation = CreationState(link.token, session.venue.name).also {
                it.draft = it.draft.copy(notifications = it.draft.notifications.copy(fourKinds = session.fourNotificationKinds))
            }
            screen = Screen.ProfileCreation
        } catch (left: kotlinx.coroutines.CancellationException) {
            throw left
        } catch (error: Exception) {
            showScanSheet(ScanSheet.Failed("无法继续创建玩家账户", messageOf(error)))
        }
    }

    /** 重新打开 of S5's end states: the session is read again, the answers kept. */
    fun reopenCreation() {
        val state = creation ?: return
        val api = api() ?: return
        scope.launch {
            try {
                val session = withContext(Dispatchers.IO) { api.readProfileCreation(state.token) }
                if (session.status != "OPEN") {
                    state.outcome = CreationOutcome.REJECTED
                    state.outcomeDetail = CREATION_ALREADY_DONE
                } else {
                    state.outcome = CreationOutcome.FORM
                }
            } catch (error: Exception) {
                state.outcome = if ((error as? PlayerApiException)?.status?.let { it >= 500 } != false) CreationOutcome.SUBMIT_ERROR else CreationOutcome.REJECTED
                state.outcomeDetail = messageOf(error)
            }
        }
    }

    /** 确认创建并绑定 of S5; a refusal about a field goes back to that field's step. */
    fun submitCreation() {
        val state = creation ?: return
        val api = api() ?: return
        if (state.submitting || !state.draft.valid) return
        state.submitting = true
        state.error = ""
        scope.launch {
            try {
                val session = withContext(Dispatchers.IO) { api.completeProfileCreation(state.token, state.draft) }
                val nickname = session.account.profile.nickname.takeIf(String::isNotEmpty)
                creation = null
                signedInWith(session)
                ownActions.banner = ResultBanner(
                    BannerKind.SUCCESS,
                    "玩家账户已创建",
                    nickname?.let { "“$it”的玩家账户已经创建。" } ?: "玩家账户已经创建。"
                )
            } catch (error: Exception) {
                val code = (error as? PlayerApiException)?.code
                if (code in com.abcccc.maimaiqueue.player.ProfileCreationDraft.FORM_ERROR_CODES) {
                    state.error = messageOf(error)
                    state.step = when (code) {
                        "QQ_ALREADY_USED" -> CreationStep.CONTACT
                        "NICKNAME_ALREADY_USED" -> CreationStep.IDENTITY
                        else -> CreationStep.PASSWORD
                    }
                    state.reviewing = true
                } else {
                    val status = (error as? PlayerApiException)?.status
                    state.outcome = if (status == null || status >= 500) CreationOutcome.SUBMIT_ERROR else CreationOutcome.REJECTED
                    state.outcomeDetail = messageOf(error).ifEmpty { "玩家资料创建未能完成。" }
                }
            } finally {
                state.submitting = false
            }
        }
    }

    /** 返回 of S4 and S5 (and 返回排队状态 of S5's end states). */
    fun leaveAccountFlow() {
        binding = null
        creation = null
        screen = if (venue == null) Screen.Welcome else Screen.Main
        tab = AppTab.QUEUE
    }

    /** After S4 or S5: the app keeps the new session, replacing any other, and shows 排队状态. */
    private suspend fun signedInWith(session: com.abcccc.maimaiqueue.player.PlayerSession) {
        val saved = venue ?: return
        graph.tokens.write(saved.origin, session.token, session.expiresAtSeconds)
        signedIn = true
        repository?.forgetAccount()
        screen = Screen.Main
        tab = AppTab.QUEUE
        repository?.refresh()
    }

    /** Opens the code's session; an ended one is said over the camera (C2-a), the rest on J1–J3-a. */
    private suspend fun openScanJoin(
        link: QrLink,
        justOpened: Boolean = false,
        queue: kotlinx.coroutines.Deferred<Unit?> = scope.async { repository?.refresh() }
    ) {
        val api = api() ?: return
        val join = ScanJoinState(link)
        val flow = ScanRegistrationFlow(
            api,
            link.token,
            ThreadSleepWaiter,
            onConfirming = { mainThread.post { join.flow?.let { join.state = it.state } } }
        )
        join.flow = flow
        val opened = withContext(Dispatchers.IO) { flow.open(justOpened) }
        if (opened.signInNeeded) {
            scope.launch { repository?.refresh() }
            showScanSheet(ScanSheet.SignInFirst(link))
            return
        }
        if (opened.step == ScanStep.REJECTED) {
            showScanSheet(ScanSheet.Ended(opened.resultDetail))
            return
        }
        startJoin(join, opened)
        if (opened.step == ScanStep.CONFIRM || opened.step == ScanStep.COMPLETE) {
            // U35 (maintainer 2026-11-29): a player already in the queue is told so at once, with
            // the page of the online join, instead of after 完成并加入排队.
            queue.await()
            val data = repository?.state?.value
            data?.accountQueue?.registrations?.firstOrNull()?.let { own ->
                val existing = org.json.JSONObject()
                    .put("registration_id", own.registrationId)
                    .put("machine_id", own.machineId)
                    .put("position", own.position?.name ?: org.json.JSONObject.NULL)
                    .put("position_index", own.positionIndex ?: org.json.JSONObject.NULL)
                val place = com.abcccc.maimaiqueue.player.OnlineJoinRules.existingRegistrationText(
                    existing,
                    QueueSnapshot.registrationLocations(data.snapshot?.machines.orEmpty())
                )
                join.alreadyQueued = "当前在$place。" +
                    if (own.onlineRegistrationPendingCheckIn) {
                        OnlineCheckInCopy.existingText(own.onlineCheckIn) +
                            OnlineCheckInCopy.turnNotice(own.onlineCheckIn, own.temporaryAwaySkippedTurns)
                    } else {
                        ""
                    }
            }
        }
        scanJoin = join
        screen = Screen.ScanJoin
        scope.launch { followScanJoin(join) }
    }

    private fun startJoin(join: ScanJoinState, opened: com.abcccc.maimaiqueue.player.ScanState) {
        join.state = opened
        val session = opened.data?.session
        val profile = opened.profile
        if (session != null && profile != null) {
            join.choices = ScanRegistrationRules.initialChoices(session, profile)
            join.completion = ScanRegistrationRules.initialCompletion(profile)
            join.completing = opened.step == ScanStep.COMPLETE
        }
    }

    /** 重试 of 无法继续移动设备登记. */
    fun retryScanJoin() {
        val join = scanJoin ?: return
        val flow = join.flow ?: return
        join.state = com.abcccc.maimaiqueue.player.ScanState(ScanStep.LOADING)
        scope.launch {
            startJoin(join, withContext(Dispatchers.IO) { flow.open() })
            followScanJoin(join)
        }
    }

    /** A machine of 排队机台 for a code without one (design J1-p2); the choices follow the machine. */
    fun chooseScanMachine(machineId: String) {
        val join = scanJoin ?: return
        val flow = join.flow ?: return
        val before = join.state.data?.session
        val chosen = flow.chooseMachine(machineId)
        join.state = chosen
        val session = chosen.data?.session ?: return
        val profile = chosen.profile ?: return
        if (before == null || session.machineId == before.machineId) return
        val initial = ScanRegistrationRules.initialChoices(session, profile)
        // A preference chosen on this page stays when the new machine asks for one too.
        val keepsPreference = ScanRegistrationRules.needsCurrentPreference(before, profile) &&
            ScanRegistrationRules.needsCurrentPreference(session, profile)
        join.choices = initial.copy(
            selectedPreference = if (keepsPreference) join.choices.selectedPreference else initial.selectedPreference,
            allowsPassing = join.choices.allowsPassing,
            rememberPreference = join.choices.rememberPreference
        )
        // 可能无法在闭店前游玩 is asked again for the new machine's wait.
        join.closingAcknowledged = false
    }

    /** 继续核对 of 补全资料. */
    fun continueScanCompletion() {
        val join = scanJoin ?: return
        val flow = join.flow ?: return
        join.state = flow.continueCompletion(join.completion)
        join.showingCompletion = false
    }

    /** 返回 of J1 and J1-a: back to 补全资料 when that came first, otherwise to 排队状态. */
    fun backFromScanJoin() {
        val join = scanJoin ?: return
        if (join.state.step == ScanStep.CONFIRM && join.completing && !join.showingCompletion) {
            join.showingCompletion = true
            return
        }
        leaveJoin()
    }

    /** 完成并加入排队; 可能无法在闭店前游玩 is asked first when the wait runs past closing (J5). */
    fun submitScanJoin() {
        val join = scanJoin ?: return
        val flow = join.flow ?: return
        val data = join.state.data ?: return
        val session = data.session ?: return
        if (join.state.step != ScanStep.CONFIRM) return
        if (ScanRegistrationRules.needsClosingWarning(data, session, join.closingAcknowledged, System.currentTimeMillis())) {
            join.closingWarningVisible = true
            return
        }
        join.state = join.state.copy(step = ScanStep.SUBMITTING, errorDetail = "")
        scope.launch {
            join.state = withContext(Dispatchers.IO) { flow.submit(join.choices, if (join.completing) join.completion else null) }
            followScanJoin(join)
        }
    }

    /** 仍然继续 of J5. */
    fun confirmScanClosing() {
        val join = scanJoin ?: return
        join.closingWarningVisible = false
        join.closingAcknowledged = true
        submitScanJoin()
    }

    /** 重新提交: the same request again. */
    fun resendScanJoin() {
        val join = scanJoin ?: return
        val flow = join.flow ?: return
        join.state = join.state.copy(step = ScanStep.SUBMITTING)
        scope.launch {
            join.state = withContext(Dispatchers.IO) { flow.resend() }
            followScanJoin(join)
        }
    }

    /** 重新读取处理结果. */
    fun retryScanResult() {
        val join = scanJoin ?: return
        val flow = join.flow ?: return
        join.state = join.state.copy(step = ScanStep.PENDING)
        scope.launch {
            join.state = withContext(Dispatchers.IO) { flow.retryResult() }
            followScanJoin(join)
        }
    }

    /** Reads the result while it is pending (every 1.5 seconds, as the scan page), then ends the flow's waiting. */
    private suspend fun followScanJoin(join: ScanJoinState) {
        val flow = join.flow ?: return
        while (join.state.step == ScanStep.PENDING && scanJoin === join) {
            kotlinx.coroutines.delay(ScanRegistrationFlow.RESULT_POLL_INTERVAL_MS)
            if (scanJoin !== join) return
            join.state = withContext(Dispatchers.IO) { flow.pollResult() }
        }
        if (scanJoin !== join) return
        val step = join.state.step
        if (step == ScanStep.SUCCESS) {
            repository?.refreshAfterChange()
            if (!join.inBackground && !graph.preferences.reminderAsked) join.reminderTick = true
        }
        if (join.inBackground && step !in listOf(ScanStep.LOADING, ScanStep.SUBMITTING, ScanStep.PENDING)) {
            // 在后台等待 (design 1.5): the result comes as the banner of 排队状态.
            ownActions.banner = when (step) {
                ScanStep.SUCCESS -> ResultBanner(BannerKind.SUCCESS, "已加入排队", join.state.resultDetail)
                ScanStep.REJECTED -> ResultBanner(BannerKind.FAILURE, "这次登记没有执行", join.state.resultDetail)
                ScanStep.SUBMIT_ERROR -> ResultBanner(BannerKind.FAILURE, "暂时无法确认提交结果", join.state.resultDetail)
                ScanStep.RESULT_ERROR -> ResultBanner(BannerKind.FAILURE, "暂时无法读取处理结果", join.state.resultDetail)
                else -> ResultBanner(BannerKind.FAILURE, "无法继续移动设备登记", join.state.errorDetail)
            }
            scanJoin = null
        }
    }

    /** 在后台等待 of J2: 排队状态 is shown and the waiting goes on. */
    fun scanJoinInBackground() {
        val join = scanJoin ?: return
        // As 在后台等待 of one's own operations (design 3.2): nothing until the result's banner.
        join.inBackground = true
        screen = Screen.Main
        tab = AppTab.QUEUE
    }

    /** The join page on screen (J1–J3-a or J4), which may ask the first-time reminder question. */
    private fun currentJoin(): JoinReminderQuestion? = when (screen) {
        Screen.ScanJoin -> scanJoin
        Screen.OnlineJoin -> onlineJoin
        else -> null
    }

    /**
     * 查看排队状态 and the other ways back from a join. On J3 and J4's result the first-time tick
     * is applied here: [canNotify] says whether the system lets the app post notifications;
     * [askPermission] asks for it (Android 13 and later) and comes back through
     * [reminderPermissionAnswered].
     */
    fun leaveJoin(canNotify: Boolean = true, askPermission: (() -> Unit)? = null) {
        val join = currentJoin()
        val tick = join?.reminderTick
        if (join != null && tick != null) {
            if (!tick) {
                graph.preferences.reminderAsked = true
                setReminders(false, canNotify)
            } else if (canNotify) {
                graph.preferences.reminderAsked = true
                turnRemindersOn()
            } else if (askPermission != null) {
                askPermission()
                return
            } else {
                reminderPermissionAnswered(false)
                return
            }
        }
        if (screen == Screen.ScanJoin) scanJoin = null
        if (screen == Screen.OnlineJoin && onlineJoin?.state?.step != OnlineJoinStep.PENDING) onlineJoin = null
        screen = Screen.Main
        tab = AppTab.QUEUE
        scope.launch { repository?.refresh() }
    }

    /** The answer to the notification permission asked when leaving a join's result. */
    fun reminderPermissionAnswered(granted: Boolean) {
        val join = currentJoin() ?: return
        graph.preferences.reminderAsked = true
        if (granted) {
            turnRemindersOn()
            join.reminderTick = null
            leaveJoin()
        } else {
            // Design 3.5: the tick is cleared and the reason written under it; P5 can switch it on later.
            join.reminderTick = false
            join.reminderError = REMINDERS_BLOCKED
            graph.preferences.remindersEnabled = false
            remindersEnabled = false
        }
    }

    /** The system's question of [ReminderPermission.shouldAsk] is on screen (发现新版本 waits for it). */
    var askingToNotify by mutableStateOf(false)
        private set

    /**
     * Asks whether the app may post notifications, once, when it sees a registration that was not
     * made by a join from the app: J3 has asked the others.
     */
    fun askToNotify(allowed: Boolean, canAsk: Boolean, ask: () -> Unit) {
        val hasRegistration = !repository?.state?.value?.accountQueue?.registrations.isNullOrEmpty()
        if (askingToNotify || !ReminderPermission.shouldAsk(hasRegistration, remindersEnabled, allowed, graph.preferences.reminderAsked, canAsk)) return
        askingToNotify = true
        ask()
    }

    fun askToNotifyAnswered(granted: Boolean) {
        askingToNotify = false
        graph.preferences.reminderAsked = true
        // Refused: the switch of 玩家资料 is off, with the reason under it.
        if (granted) turnRemindersOn() else setReminders(true, allowed = false)
    }

    /** Whether the switch is shown on, and the reason under it when the system is in the way. */
    fun remindersShown(allowed: Boolean): Boolean =
        remindersEnabled && !ReminderPermission.isBlocked(remindersEnabled, allowed, graph.preferences.reminderAsked)

    fun remindersErrorShown(allowed: Boolean): String = remindersError.ifEmpty {
        if (ReminderPermission.isBlocked(remindersEnabled, allowed, graph.preferences.reminderAsked)) REMINDERS_BLOCKED else ""
    }

    private fun turnRemindersOn() {
        setReminders(true, allowed = true)
        com.abcccc.maimaiqueue.player.app.reminders.ReminderService.start(context)
        if (!graph.preferences.backgroundExplanationShown) {
            graph.preferences.backgroundExplanationShown = true
            backgroundExplanationVisible = true
        }
    }

    private fun messageOf(error: Exception): String = when (error) {
        is PlayerApiException -> error.message?.takeIf(String::isNotEmpty) ?: ConnectionLostException().message.orEmpty()
        else -> com.abcccc.maimaiqueue.player.CommandDelivery.CONNECTION_LOST_MESSAGE
    }

    companion object {
        const val ADDRESS_UNREACHABLE = "暂时无法连接这个地址。请核对地址后重试。"
        const val REMINDERS_BLOCKED = "系统已关闭 maimai Q 的通知。请在系统设置中允许通知后再开启。"

        /** The website's title when its on-site code cannot be used (ON_SITE_ERROR). */
        const val ON_SITE_FAILED_TITLE = "无法继续移动设备登记"

        /** The website's sentence when the creation code was already used. */
        const val CREATION_ALREADY_DONE = "这次玩家资料创建已经完成，请直接使用 QQ 和密码登录。"

        /** The origin of what the player typed; https:// is assumed when no scheme is given. */
        fun originOf(text: String): String? {
            val trimmed = text.trim()
            if (trimmed.isEmpty()) return null
            val withScheme = if (Regex("^[A-Za-z][A-Za-z0-9+.-]*://").containsMatchIn(trimmed)) trimmed else "https://$trimmed"
            return runCatching { QrLinks.origin(URI(withScheme)) }.getOrNull()
        }
    }
}
