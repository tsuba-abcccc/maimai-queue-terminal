package com.abcccc.maimaiqueue.player.app.ui

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.abcccc.maimaiqueue.player.ConnectionLostException
import com.abcccc.maimaiqueue.player.PlayerApi
import com.abcccc.maimaiqueue.player.PlayerApiException
import com.abcccc.maimaiqueue.player.QrLinks
import com.abcccc.maimaiqueue.player.QueueSnapshot
import com.abcccc.maimaiqueue.player.app.AppGraph
import com.abcccc.maimaiqueue.player.app.appGraph
import com.abcccc.maimaiqueue.player.app.data.VenueAddresses
import com.abcccc.maimaiqueue.player.app.data.VenueRepository
import com.abcccc.maimaiqueue.player.app.storage.SavedVenue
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
            remindersError = "系统已关闭 maimai Q 的通知。请在系统设置中允许通知后再开启。"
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
        address = VenueAddresses.normalize(address, keepLocalHttp = com.abcccc.maimaiqueue.player.app.BuildConfig.DEBUG)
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
                val bound = withContext(Dispatchers.IO) { api.loginLookup(qq) }
                login.step = if (bound) LoginStep.PASSWORD else LoginStep.UNBOUND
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
                launch { repository?.refresh() }
            } catch (error: Exception) {
                login.error = messageOf(error)
            } finally {
                login.submitting = false
            }
        }
    }

    /** What a link read by 扫码 leads to; see design 3.7. Returns false when it is not one of the terminal's. */
    fun handleScannedText(text: String): Boolean {
        val link = QrLinks.parse(text) ?: return false
        scope.launch {
            val current = venue
            if (current == null || current.origin != link.serverOrigin) {
                val found = withContext(Dispatchers.IO) { findVenue(link.serverOrigin) } ?: return@launch
                useVenue(found)
            }
            screen = if (signedIn) Screen.Main else Screen.Login
        }
        return true
    }

    private fun messageOf(error: Exception): String = when (error) {
        is PlayerApiException -> error.message?.takeIf(String::isNotEmpty) ?: ConnectionLostException().message.orEmpty()
        else -> com.abcccc.maimaiqueue.player.CommandDelivery.CONNECTION_LOST_MESSAGE
    }

    companion object {
        const val ADDRESS_UNREACHABLE = "暂时无法连接这个地址。请核对地址后重试。"

        /** The origin of what the player typed; https:// is assumed when no scheme is given. */
        fun originOf(text: String): String? {
            val trimmed = text.trim()
            if (trimmed.isEmpty()) return null
            val withScheme = if (Regex("^[A-Za-z][A-Za-z0-9+.-]*://").containsMatchIn(trimmed)) trimmed else "https://$trimmed"
            return runCatching { QrLinks.origin(URI(withScheme)) }.getOrNull()
        }
    }
}
