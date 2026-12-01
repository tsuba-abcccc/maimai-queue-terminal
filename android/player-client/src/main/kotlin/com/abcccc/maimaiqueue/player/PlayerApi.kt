package com.abcccc.maimaiqueue.player

import org.json.JSONException
import org.json.JSONObject
import java.net.URLEncoder
import java.util.UUID

data class Venue(val id: String?, val code: String?, val name: String?) {
    companion object {
        fun fromJson(source: JSONObject?): Venue =
            Venue(source?.string("id"), source?.string("code"), source?.string("name"))
    }
}

/** The player profile behind a web account, as the account interfaces report it. */
data class PlayerProfile(
    val profileId: String,
    val publicPlayerId: String?,
    val avatarUrl: String?,
    val nickname: String,
    val qqNumber: String?,
    val gender: String?,
    val defaultPreference: String?,
    val qqVisibility: String?,
    val notifications: NotificationSettings,
    val setupComplete: Boolean,
    val profileRevision: Int,
    val terminalEditingAllowed: Boolean,
    val visitedVenuesPublic: Boolean,
    val pairedMachineQueueingIntroduced: Boolean,
    val lastAllowsPassing: Boolean,
    val passingIntroduced: Boolean
) {
    companion object {
        fun fromJson(source: JSONObject): PlayerProfile = PlayerProfile(
            profileId = source.string("profile_id").orEmpty(),
            publicPlayerId = source.string("public_player_id"),
            avatarUrl = source.string("avatar_url"),
            nickname = source.string("nickname").orEmpty(),
            qqNumber = source.string("qq_number"),
            gender = source.string("gender"),
            defaultPreference = source.string("default_preference"),
            qqVisibility = source.string("qq_visibility"),
            notifications = NotificationSettings.fromJson(source),
            setupComplete = source.flag("setup_complete"),
            profileRevision = source.int("profile_revision") ?: 0,
            terminalEditingAllowed = source.flag("terminal_editing_allowed"),
            visitedVenuesPublic = source.flag("visited_venues_public"),
            pairedMachineQueueingIntroduced = source.flag("paired_machine_queueing_introduced"),
            lastAllowsPassing = source.flag("last_allows_passing"),
            passingIntroduced = source.flag("passing_introduced")
        )
    }
}

data class PlayerAccount(val accountId: String, val profile: PlayerProfile, val venue: Venue) {
    companion object {
        fun fromJson(source: JSONObject): PlayerAccount = PlayerAccount(
            accountId = source.string("account_id").orEmpty(),
            profile = PlayerProfile.fromJson(source.obj("profile") ?: JSONObject()),
            venue = Venue.fromJson(source.obj("venue"))
        )
    }
}

/** A sign-in of the app: the account, and the token every later request carries. */
data class PlayerSession(val account: PlayerAccount, val token: String, val expiresAtSeconds: Long?)

/** An event of the queue that concerns the signed-in player; the app may remind of it. */
data class AccountEvent(
    val cursor: Long,
    val eventId: String,
    val occurredAtMillis: Long,
    val machineId: String?,
    val machineName: String?,
    val type: String,
    val title: String,
    val detail: String,
    val operationSource: String?,
    val notificationCategories: List<String>,
    val registrationId: String?
) {
    companion object {
        fun fromJson(source: JSONObject): AccountEvent = AccountEvent(
            cursor = source.long("cursor") ?: 0L,
            eventId = source.string("event_id").orEmpty(),
            occurredAtMillis = source.long("occurred_at") ?: 0L,
            machineId = source.string("machine_id"),
            machineName = source.string("machine_name"),
            type = source.string("type").orEmpty(),
            title = source.string("title").orEmpty(),
            detail = source.string("detail").orEmpty(),
            operationSource = source.string("operation_source"),
            notificationCategories = source.array("notification_categories")?.strings().orEmpty(),
            registrationId = source.string("registration_id")
        )
    }
}

/**
 * What the player is told about one registration, in the terminal's words. A later one of the same
 * [topic] about the same registration takes the place of the earlier one.
 */
data class AccountNotice(
    val cursor: Long,
    val noticeId: String,
    val registrationId: String?,
    val kind: String,
    val category: NotificationKind?,
    val topic: String,
    val title: String,
    val text: String,
    /** Shown without a sound. */
    val quiet: Boolean
) {
    companion object {
        fun fromJson(source: JSONObject): AccountNotice = AccountNotice(
            cursor = source.long("cursor") ?: 0L,
            noticeId = source.string("notice_id").orEmpty(),
            registrationId = source.string("registration_id"),
            kind = source.string("kind").orEmpty(),
            category = NotificationKind.fromWire(source.string("category")),
            topic = source.string("topic").orEmpty(),
            title = source.string("title").orEmpty(),
            text = source.string("text").orEmpty(),
            quiet = source.flag("quiet")
        )
    }
}

/**
 * GET /api/player-account/status: what the app asks every few seconds while its player has a
 * registration. While [changed] is false, [queue] and [registrations] are absent and what the
 * app holds stays as it is.
 */
data class AccountStatus(
    val version: String,
    val changed: Boolean,
    val terminalOnline: Boolean,
    val queue: AccountQueueContext?,
    val registrations: List<AccountRegistration>?,
    val events: List<AccountEvent>,
    val latestEventCursor: Long,
    /** What the terminal tells this player; empty from servers up to 1.1.0. */
    val notices: List<AccountNotice> = emptyList(),
    /** The terminal tells its players itself; null in the short answer, where nothing changed. */
    val noticesSupported: Boolean? = null,
    /** Of a test sync of the terminal; never from servers up to 1.1.2. */
    val testData: Boolean = false
) {
    companion object {
        fun fromJson(source: JSONObject): AccountStatus = AccountStatus(
            version = source.string("version").orEmpty(),
            changed = source.flag("changed"),
            terminalOnline = source.flag("terminal_online"),
            queue = source.obj("queue")?.let(AccountQueueContext::fromJson),
            registrations = source.array("registrations")?.objects()?.map(AccountRegistration::fromJson),
            events = source.array("events")?.objects().orEmpty().map(AccountEvent::fromJson),
            latestEventCursor = source.long("latest_event_cursor") ?: 0L,
            notices = source.array("notices")?.objects().orEmpty().map(AccountNotice::fromJson),
            noticesSupported = if (source.flag("changed")) source.flag("notices_supported") else null,
            testData = source.flag("test_data")
        )
    }
}

/** What the terminal shows when it opens 绑定玩家账户 for a profile. */
data class AccountBinding(
    val nickname: String,
    val publicPlayerId: String?,
    val qqNumber: String?,
    val venue: Venue,
    /** Opened by 扫码签到 of an online registration: completing it also checks that registration in. */
    val checkIn: Boolean = false
)

/** A binding done: the app's session and, from 扫码签到, the check-in that was sent on. */
data class CompletedBinding(val session: PlayerSession, val checkInCommandId: String?, val checkInError: String?)

/** The answer of the sign-in's first step. */
data class LoginLookup(val bound: Boolean, val state: String?)

/** A 创建玩家账户 session; only OPEN can be filled in. */
data class ProfileCreationSession(
    val status: String,
    val venue: Venue,
    /** The server takes the four kinds of 排队通知 (after 1.1.0). */
    val fourNotificationKinds: Boolean = true
)

/** What the player fills in on 创建玩家账户 (S5), with the website's starting values. */
data class ProfileCreationDraft(
    val nickname: String = "",
    /** MALE, FEMALE or UNDISCLOSED. */
    val gender: String = "UNDISCLOSED",
    /** SOLO, OPEN_TO_JOIN or ASK_EVERY_TIME. */
    val defaultPreference: String = "ASK_EVERY_TIME",
    val qqNumber: String = "",
    val password: String = "",
    val passwordConfirmation: String = "",
    val notifications: NotificationSettings = NotificationSettings()
) {
    /** The website's checks (formValid) before 确认创建并绑定. */
    val nicknameValid: Boolean get() = nickname.trim().codePointCount(0, nickname.trim().length) in 1..18
    val qqValid: Boolean get() = Regex("^\\d{5,12}$").matches(qqNumber.trim())
    val passwordValid: Boolean get() = password.length in 8..128
    val valid: Boolean get() = nicknameValid && qqValid && passwordValid && password == passwordConfirmation

    companion object {
        /** Refusals that send the player back to a field rather than ending the creation. */
        val FORM_ERROR_CODES = setOf("QQ_ALREADY_USED", "NICKNAME_ALREADY_USED", "PASSWORD_MISMATCH", "PASSWORD_TOO_SHORT", "PASSWORD_TOO_LONG")
    }
}

/**
 * The server's interfaces for a player (docs/cloud-queue-sync.md, 玩家账户接口 and 移动端（玩家应用）
 * 接口). [origin] is the venue's address, as https://queue.example.com; the interfaces are under
 * its /api. [sessionToken] gives the app's token, or null while nobody is signed in.
 *
 * The calls block; run them off the main thread. A refusal of the server throws
 * [PlayerApiException] with its sentence for people; no answer throws [ConnectionLostException].
 */
class PlayerApi(
    origin: String,
    private val http: PlayerHttp,
    private val sessionToken: () -> String?
) : QueueCommandTransport, ScanTransport, OnlineJoinTransport {
    private val originBase = origin.trimEnd('/')
    private val apiBase = "$originBase/api"

    /** One request and its JSON object; [fallbackMessage] stands where the server sent no sentence. */
    fun requestJson(
        method: String,
        path: String,
        body: JSONObject? = null,
        fallbackMessage: String = CommandDelivery.CONNECTION_LOST_MESSAGE
    ): JSONObject = requestJson(method, path, body) { fallbackMessage }

    /** As above, with the sentence for an answer without one worked out from its status. */
    fun requestJson(
        method: String,
        path: String,
        body: JSONObject?,
        fallbackForStatus: (Int) -> String
    ): JSONObject = exchange(
        method,
        path,
        if (body != null) "application/json" else null,
        body?.toString()?.toByteArray(Charsets.UTF_8),
        fallbackForStatus
    )

    private fun exchange(
        method: String,
        path: String,
        contentType: String?,
        body: ByteArray?,
        fallbackForStatus: (Int) -> String
    ): JSONObject {
        val headers = buildMap {
            put("Accept", "application/json")
            if (contentType != null) put("Content-Type", contentType)
            sessionToken()?.takeIf { it.isNotEmpty() }?.let { put("Authorization", "Bearer $it") }
        }
        val response = http.execute(PlayerHttpRequest(method, apiBase + path, headers, body))
        val payload = try {
            JSONObject(response.body)
        } catch (_: JSONException) {
            JSONObject()
        }
        if (response.status !in 200..299) {
            throw PlayerApiException(
                message = payload.string("error")?.takeIf { it.isNotEmpty() } ?: fallbackForStatus(response.status),
                code = payload.string("code"),
                status = response.status,
                retryAfterSeconds = payload.int("retry_after"),
                field = payload.string("field")
            )
        }
        return payload
    }

    // QueueCommandTransport

    override fun submitQueueCommand(body: JSONObject, fallbackMessage: String): JSONObject =
        requestJson("POST", "/player-account/queue-commands", body, fallbackMessage)

    override fun readCommand(commandId: String, fallbackMessage: String): JSONObject =
        requestJson("GET", "/queue-online/commands/${encode(commandId)}", fallbackMessage = fallbackMessage)

    override fun readAccountQueue(fallbackMessage: String): JSONObject =
        requestJson("GET", "/player-account/queue", fallbackMessage = fallbackMessage)

    // ScanTransport: 使用移动设备登记. Signed in, the server answers with the own profile only.

    override fun readScanResult(token: String): JSONObject =
        requestJson("GET", "/queue-mobile/sessions/${encode(token)}/result", fallbackMessage = ScanRegistrationFlow.REQUEST_FALLBACK)

    override fun readScanSession(token: String): JSONObject =
        requestJson("GET", "/queue-mobile/sessions/${encode(token)}", fallbackMessage = ScanRegistrationFlow.REQUEST_FALLBACK)

    override fun submitScan(token: String, payload: JSONObject): JSONObject =
        requestJson("POST", "/queue-mobile/sessions/${encode(token)}/submit", payload, ScanRegistrationFlow.REQUEST_FALLBACK)

    /** POST /api/queue-mobile/on-site: the terminal's on-site code (S7); see [OnSiteAnswer]. */
    fun openOnSite(payload: JSONObject): JSONObject =
        requestJson("POST", "/queue-mobile/on-site", payload, ScanRegistrationFlow.REQUEST_FALLBACK)

    // OnlineJoinTransport: 线上登记, with the website's sentence for an answer without one.

    private val onlineFallback = { status: Int -> "服务器暂时无法处理请求（HTTP $status），请稍后重试。" }

    override fun lookupOnlineProfile(qqNumber: String): JSONObject =
        requestJson("POST", "/queue-online/profile", JSONObject().put("qq", qqNumber), onlineFallback)

    override fun submitOnlineJoin(payload: JSONObject): JSONObject =
        requestJson("POST", "/queue-online/join", payload, onlineFallback)

    override fun readOnlineCommand(commandId: String): JSONObject =
        requestJson("GET", "/queue-online/commands/${encode(commandId)}", null, onlineFallback)

    // Signing in

    /** Whether a web account is bound to this QQ number. */
    fun loginLookup(qqNumber: String): Boolean = loginLookupResult(qqNumber).bound

    /**
     * Whether [qqNumber] has a 玩家账户, and when not, which of the other two cases it is
     * (state: ACCOUNT, PROFILE — bound to a local 玩家资料 only — or NONE). Servers before
     * 2026-11-29 send `bound` only; [state] is then null.
     */
    fun loginLookupResult(qqNumber: String): LoginLookup {
        val payload = requestJson("POST", "/player-account/login-lookup", JSONObject().put("qq", qqNumber))
        return LoginLookup(payload.flag("bound"), payload.string("state")?.takeIf { it in setOf("ACCOUNT", "PROFILE", "NONE") })
    }

    fun login(qqNumber: String, password: String): PlayerSession = session(
        requestJson(
            "POST",
            "/player-account/login",
            JSONObject().put("qq", qqNumber).put("password", password).put("client", MOBILE_CLIENT)
        )
    )

    /** The profile a 绑定玩家账户 code of the terminal is for. */
    fun readBinding(bindingToken: String): AccountBinding {
        val payload = requestJson("GET", "/player-account/bindings/${encode(bindingToken)}")
        val profile = payload.obj("profile") ?: payload
        return AccountBinding(
            nickname = profile.string("nickname").orEmpty(),
            publicPlayerId = profile.string("public_player_id"),
            qqNumber = profile.string("qq_number"),
            venue = Venue.fromJson(payload.obj("venue")),
            checkIn = payload.flag("check_in")
        )
    }

    /** Sets the password of the account being bound and signs the app in. */
    fun completeBinding(bindingToken: String, password: String): CompletedBinding {
        val payload = requestJson(
            "POST",
            "/player-account/bindings/${encode(bindingToken)}/complete",
            JSONObject().put("password", password).put("client", MOBILE_CLIENT)
        )
        val checkIn = payload.obj("check_in")
        return CompletedBinding(
            session = session(payload),
            checkInCommandId = checkIn?.obj("command")?.string("command_id"),
            checkInError = checkIn?.string("error")
        )
    }

    /** The session of a 创建玩家账户 code of the terminal (MobileProfileCreationFlow.vue). */
    fun readProfileCreation(token: String): ProfileCreationSession {
        val payload = requestJson("GET", "/player-profile-creation/sessions/${encode(token)}")
        return ProfileCreationSession(
            status = payload.string("status").orEmpty(),
            venue = Venue.fromJson(payload.obj("venue")),
            fourNotificationKinds = payload.flag("four_notification_kinds")
        )
    }

    /** Creates the profile with its web account and signs the app in (the website's 确认创建并绑定). */
    fun completeProfileCreation(token: String, draft: ProfileCreationDraft): PlayerSession = session(
        requestJson(
            "POST",
            "/player-profile-creation/sessions/${encode(token)}/complete",
            draft.notifications.putInto(
                JSONObject()
                    .put("nickname", draft.nickname.trim())
                    .put("gender", draft.gender)
                    .put("default_preference", draft.defaultPreference)
                    .put("qq_number", draft.qqNumber.trim())
                    .put("password", draft.password)
                    .put("password_confirmation", draft.passwordConfirmation)
            ).put("client", MOBILE_CLIENT)
        )
    )

    fun logout() {
        requestJson("POST", "/player-account/logout", JSONObject())
    }

    // The signed-in player

    fun readAccount(): PlayerAccount =
        PlayerAccount.fromJson(requestJson("GET", "/player-account").obj("account") ?: JSONObject())

    fun readQueue(): AccountQueue = AccountQueue.fromJson(readAccountQueue(CommandDelivery.CONNECTION_LOST_MESSAGE))

    /**
     * [since] is the version last seen, [afterEvent] the cursor of the last event handled; null
     * for either on a fresh start.
     */
    fun readStatus(since: String?, afterEvent: Long?): AccountStatus {
        val query = buildList {
            if (!since.isNullOrEmpty()) add("since=${encode(since)}")
            if (afterEvent != null) add("after_event=$afterEvent")
        }
        val path = "/player-account/status" + if (query.isEmpty()) "" else "?${query.joinToString("&")}"
        return AccountStatus.fromJson(requestJson("GET", path))
    }

    // Editing the profile and the account (玩家资料, P2–P6)

    /**
     * Saves [changes] (fields of PATCH /api/player-account/profile: nickname, gender,
     * default_preference, qq_number with current_password, qq_visibility, the notification
     * settings, terminal_editing_allowed, visited_venues_public) on the profile at [expectedRevision].
     */
    fun updateProfile(changes: JSONObject, expectedRevision: Int): PlayerAccount {
        val body = JSONObject(changes.toString()).put("expected_profile_revision", expectedRevision)
        return PlayerAccount.fromJson(requestJson("PATCH", "/player-account/profile", body).obj("account") ?: JSONObject())
    }

    /** Uploads a new avatar (at most 8 MB; the server crops it to the centre). */
    fun uploadAvatar(image: ByteArray, contentType: String, expectedRevision: Int): PlayerAccount {
        val boundary = "maimaiq-${UUID.randomUUID()}"
        val extension = when (contentType) {
            "image/png" -> "png"
            "image/webp" -> "webp"
            else -> "jpg"
        }
        val body = java.io.ByteArrayOutputStream().apply {
            fun text(value: String) = write(value.toByteArray(Charsets.UTF_8))
            text("--$boundary\r\nContent-Disposition: form-data; name=\"expected_profile_revision\"\r\n\r\n$expectedRevision\r\n")
            text("--$boundary\r\nContent-Disposition: form-data; name=\"avatar\"; filename=\"avatar.$extension\"\r\n")
            text("Content-Type: $contentType\r\n\r\n")
            write(image)
            text("\r\n--$boundary--\r\n")
        }.toByteArray()
        val payload = exchange("POST", "/player-account/avatar", "multipart/form-data; boundary=$boundary", body) {
            CommandDelivery.CONNECTION_LOST_MESSAGE
        }
        return PlayerAccount.fromJson(payload.obj("account") ?: JSONObject())
    }

    /** Changes the password; this session stays signed in, others are signed out. Returns the server's sentence. */
    fun changePassword(currentPassword: String, newPassword: String, confirmation: String): String =
        requestJson(
            "POST",
            "/player-account/password",
            JSONObject().put("current_password", currentPassword).put("new_password", newPassword)
                .put("new_password_confirmation", confirmation)
        ).string("message").orEmpty()

    // The public queue and its log (排队状态, 操作日志)

    /** GET /api/queue-status as it came; read it with QueueSnapshot.read, off the main thread. */
    fun readQueueStatus(): JSONObject = requestJson("GET", "/queue-status", null) { status ->
        "服务器暂时无法处理请求（HTTP $status），请稍后重试。"
    }

    /**
     * A page of the venue's log, newest first. [source] is one of the website's source filters
     * (ON_SITE_TERMINAL …) or null for all; [before] the cursor to read from, or null for the newest.
     */
    fun readQueueLogs(
        queueId: String?,
        limit: Int,
        before: Long? = null,
        source: String? = null,
        /** One registration's log only (the website's fetchLogs). */
        registrationId: String? = null
    ): JSONObject {
        val query = buildList {
            if (!queueId.isNullOrEmpty()) add("queue_id=${encode(queueId)}")
            add("limit=$limit")
            if (before != null) add("before=$before")
            if (!source.isNullOrEmpty()) add("source=${encode(source)}")
            if (!registrationId.isNullOrEmpty()) add("registration_id=${encode(registrationId)}")
        }
        return requestJson("GET", "/queue-logs?${query.joinToString("&")}", null) { status ->
            "服务器暂时无法处理请求（HTTP $status），请稍后重试。"
        }
    }

    // Versions and updates (机厅与系统, 应用详情)

    fun readVersions(): ServerVersions = MobileUpdates.readVersions(requestJson("GET", "/versions"))

    /** The package newer than [currentVersionCode] the venue offers, or null; failures read with MobileUpdates.checkFailure. */
    fun checkMobileUpdate(currentVersionCode: Long): MobileUpdate? {
        val directory = MobileUpdates.directory(originBase)
        val response = http.execute(PlayerHttpRequest("GET", directory + MobileUpdates.MANIFEST, mapOf("Accept" to "application/json")))
        if (response.status == 404) throw MobileUpdates.UpdateSiteProblem(MobileUpdates.NOT_PUBLISHED)
        if (response.status !in 200..299) throw PlayerApiException("服务器返回 HTTP ${response.status}。", status = response.status)
        return MobileUpdates.parseManifest(response.body, currentVersionCode, directory)
    }

    private fun session(payload: JSONObject): PlayerSession {
        val token = payload.string("session_token")
        if (token.isNullOrEmpty()) {
            // An older server answers a sign-in with cookies only, which the app cannot use.
            throw PlayerApiException(SERVER_TOO_OLD, code = "MOBILE_SESSION_UNSUPPORTED")
        }
        return PlayerSession(
            account = PlayerAccount.fromJson(payload.obj("account") ?: JSONObject()),
            token = token,
            expiresAtSeconds = payload.long("session_expires_at")
        )
    }

    companion object {
        const val MOBILE_CLIENT = "MOBILE"
        const val SERVER_TOO_OLD = "这个机厅的服务端尚未更新，暂不能使用移动端登录。"

        private fun encode(value: String): String = URLEncoder.encode(value, "UTF-8").replace("+", "%20")
    }
}
