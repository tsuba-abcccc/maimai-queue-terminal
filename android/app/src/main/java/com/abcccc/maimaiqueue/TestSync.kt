package com.abcccc.maimaiqueue

import android.app.Application
import android.content.Context
import android.content.ContextWrapper
import android.content.Intent
import android.content.SharedPreferences
import android.util.Log
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject

// A test sync (docs/plans/test-sync-plan-2026-12.md): the whole terminal runs on preferences of its
// own, and the server serves it and the players from a copy of its database. Nothing of it is kept.
// Both sides are chosen once, by the context everything is built on: TestSyncContext. A request or
// a write that is still under way when the test ends cannot reach the venue's data, because the
// client and the store it belongs to were built for the test.

internal const val TEST_SYNC_HEADER = "X-Queue-Test-Session"
private const val TEST_PREFERENCES_PREFIX = "test_sync."

/** The server a test runs on, and the venue it must be. */
internal data class TestSyncServer(val endpoint: String, val token: String, val venueId: String)

internal data class TestSyncSession(
    val id: String,
    val server: TestSyncServer,
    val startedAtMillis: Long
)

/** The context of a test: preferences of its own, everything else as in [base]. */
internal class TestSyncContext(base: Context, val sessionId: String) : ContextWrapper(base) {
    /** The stores take the application's context; it belongs to the test as well. */
    override fun getApplicationContext(): Context =
        if (baseContext is Application) this else TestSyncContext(baseContext.applicationContext, sessionId)

    override fun getSharedPreferences(name: String, mode: Int): SharedPreferences =
        baseContext.getSharedPreferences(testPreferencesName(sessionId, name), mode)
}

internal fun testPreferencesName(sessionId: String, name: String): String =
    "$TEST_PREFERENCES_PREFIX$sessionId.$name"

/** The names of the preference files of tests, out of those in the directory [fileNames]. */
internal fun testPreferenceNames(fileNames: List<String>): List<String> = fileNames
    .filter { it.startsWith(TEST_PREFERENCES_PREFIX) }
    .map { it.removeSuffix(".bak").removeSuffix(".xml") }
    .distinct()

/** The test this context belongs to, also through what wraps it; null outside of one. */
internal tailrec fun Context.testSyncSessionId(): String? = when (this) {
    is TestSyncContext -> sessionId
    is Application -> null
    is ContextWrapper -> baseContext?.testSyncSessionId()
    else -> null
}

internal tailrec fun Context.findMainActivity(): MainActivity? = when (this) {
    is MainActivity -> this
    is ContextWrapper -> baseContext?.findMainActivity()
    else -> null
}

/** Uploads of the queue under way, also those whose caller no longer waits for them. */
internal object QueueUploads {
    private val underWay = AtomicInteger()

    fun <T> track(upload: () -> T): T {
        underWay.incrementAndGet()
        try {
            return upload()
        } finally {
            underWay.decrementAndGet()
        }
    }

    suspend fun awaitNone() {
        withTimeoutOrNull(UPLOAD_WAIT_MILLIS) {
            while (underWay.get() > 0) delay(50L)
        }
    }

    private const val UPLOAD_WAIT_MILLIS = 30_000L
}

/** The official queue on the server, before a test hides it from the players. */
internal data class TestSyncOfficialQueue(
    val online: Boolean,
    val thisTerminal: Boolean,
    val registrationCount: Int
)

internal data class TestSyncStatus(
    /** The id of this terminal's own test, null when it has none. */
    val sessionId: String?,
    val otherTerminalTesting: Boolean,
    val official: TestSyncOfficialQueue?
)

internal fun parseTestSyncStatus(payload: JSONObject): TestSyncStatus {
    val active = payload.optJSONObject("active")
    val thisTerminal = active?.optBoolean("this_terminal") == true
    return TestSyncStatus(
        sessionId = active?.takeIf { thisTerminal && !it.isNull("session_id") }
            ?.optString("session_id")?.takeIf(String::isNotBlank),
        otherTerminalTesting = active != null && !thisTerminal,
        official = payload.optJSONObject("official")?.let {
            TestSyncOfficialQueue(
                online = it.optBoolean("online"),
                thisTerminal = it.optBoolean("this_terminal"),
                registrationCount = it.optInt("registration_count").coerceAtLeast(0)
            )
        }
    )
}

internal sealed interface TestSyncResult<out T> {
    data class Success<T>(val value: T) : TestSyncResult<T>
    data class Failure(val detail: String) : TestSyncResult<Nothing>
}

internal class TestSyncClient(
    private val identity: TerminalRuntimeIdentity,
    private val server: TestSyncServer
) {
    private val url = server.endpoint.trim().trimEnd('/').substringBeforeLast('/') + "/queue-terminal/test-session"

    suspend fun status(sessionId: String? = null): TestSyncResult<TestSyncStatus> =
        request("GET", sessionId) { parseTestSyncStatus(it) }

    /** The id of the test. */
    suspend fun start(): TestSyncResult<String> = request("POST", sessionId = null) {
        checkNotNull(parseTestSyncStatus(it).sessionId)
    }

    suspend fun end(sessionId: String): TestSyncResult<Unit> = request("DELETE", sessionId) { }

    /** [end] without waiting for the answer anywhere: the app is being left. */
    fun endInBackground(sessionId: String, then: () -> Unit) {
        thread(name = "test-sync-end") {
            runCatching { exchange("DELETE", sessionId) { } }
            then()
        }
    }

    private suspend fun <T> request(
        method: String,
        sessionId: String?,
        read: (JSONObject) -> T
    ): TestSyncResult<T> = withContext(Dispatchers.IO) {
        runCatching { exchange(method, sessionId, read) }.getOrElse { error ->
            if (error is CancellationException) throw error
            Log.w(LOG_TAG, "Test sync request failed", error)
            TestSyncResult.Failure(queuePublishFailureDetail(error))
        }
    }

    private fun <T> exchange(
        method: String,
        sessionId: String?,
        read: (JSONObject) -> T
    ): TestSyncResult<T> {
        val connection = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = TIMEOUT_MILLIS
            readTimeout = TIMEOUT_MILLIS
            useCaches = false
            setRequestProperty("Accept", "application/json")
            setRequestProperty("Authorization", "Bearer ${server.token.trim()}")
            setTerminalIdentityHeaders(identity.copy(testSessionId = sessionId))
            setQueueSchemaHeaders(CURRENT_SCHEMA_VERSION, server.venueId)
        }
        try {
            val responseCode = connection.responseCode
            if (responseCode == 404 || responseCode == 405) {
                return TestSyncResult.Failure(SERVER_TOO_OLD)
            }
            if (responseCode !in 200..299) {
                val body = connection.errorStream?.bufferedReader(Charsets.UTF_8)
                    ?.use { it.readText().take(4_096) }.orEmpty()
                return TestSyncResult.Failure(
                    queueServerErrorMessage(body) ?: "服务器返回 HTTP $responseCode。"
                )
            }
            return TestSyncResult.Success(
                read(
                    JSONObject(
                        connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
                    )
                )
            )
        } finally {
            connection.disconnect()
        }
    }

    internal companion object {
        const val SERVER_TOO_OLD = "服务端尚未更新，不能开始测试同步。"
        private const val LOG_TAG = "TestSync"
        private const val TIMEOUT_MILLIS = 8_000
    }
}

internal sealed interface TestSyncPhase {
    data object Off : TestSyncPhase

    /** The terminal is stopped; its test is being prepared. */
    data class Starting(val server: TestSyncServer) : TestSyncPhase

    data class Running(val session: TestSyncSession) : TestSyncPhase

    /** The test is stopped; [notice] is shown once the terminal is back on the venue's data. */
    data class Ending(val session: TestSyncSession, val notice: TestSyncNotice) : TestSyncPhase
}

internal enum class TestSyncNotice(val title: String, val detail: String, val warning: Boolean) {
    ENDED("测试同步已结束", "已回到正式数据，测试期间的操作没有保留。", warning = false),
    ENDED_BY_SERVER("测试同步已结束", "与服务端中断过久，或已在别处结束。测试期间的操作没有保留。", warning = true),
    START_FAILED("测试同步未开始", "", warning = true)
}

/** Which data the terminal runs on. Only in memory: a terminal that starts again never tests. */
internal object TestSync {
    var phase by mutableStateOf<TestSyncPhase>(TestSyncPhase.Off)
        private set

    /** What the home page still has to say, with the detail of a start that failed. */
    var notice by mutableStateOf<Pair<TestSyncNotice, String>?>(null)

    /** The terminal comes back from a test: its queue goes on without 继续使用上次的队列. */
    var returning by mutableStateOf(false)

    val session: TestSyncSession?
        get() = (phase as? TestSyncPhase.Running)?.session

    val running: Boolean
        get() = session != null

    /**
     * Leaves the terminal's screen for a test. Waits for the remote operations under way and keeps
     * the next from starting, so that none is cut off half-way; [start] lets go when the screen,
     * and with it what applied them, is gone.
     */
    suspend fun requestStart(server: TestSyncServer) {
        if (phase != TestSyncPhase.Off || remoteTerminalCommandPollMutex.holdsLock(this)) return
        remoteTerminalCommandPollMutex.lock(this)
        phase = TestSyncPhase.Starting(server)
    }

    private fun releaseRemoteOperations() {
        if (remoteTerminalCommandPollMutex.holdsLock(this)) remoteTerminalCommandPollMutex.unlock(this)
    }

    fun requestEnd(notice: TestSyncNotice = TestSyncNotice.ENDED) {
        val session = session ?: return
        phase = TestSyncPhase.Ending(session, notice)
    }

    /** Asks for the test and prepares its data; the terminal's own sync is already stopped. */
    suspend fun start(context: Context, request: TestSyncPhase.Starting) {
        releaseRemoteOperations()
        // An upload of the venue's queue that arrives after the start would end the test at once.
        QueueUploads.awaitNone()
        val client = TestSyncClient(runtimeIdentity(context), request.server)
        when (val result = client.start()) {
            is TestSyncResult.Success -> {
                val session = TestSyncSession(
                    id = result.value,
                    server = request.server,
                    startedAtMillis = System.currentTimeMillis()
                )
                withContext(Dispatchers.IO) { deleteTestPreferences(context) }
                prepareTestData(context, session)
                phase = TestSyncPhase.Running(session)
                runCatching { context.startService(Intent(context, TestSyncService::class.java)) }
            }
            is TestSyncResult.Failure -> comeBack(TestSyncNotice.START_FAILED, result.detail)
        }
    }

    /** The test's data is dropped here, and by the server: told now, or on its own within minutes. */
    suspend fun end(context: Context, request: TestSyncPhase.Ending) {
        TestSyncClient(runtimeIdentity(context), request.session.server).end(request.session.id)
        stopService(context)
        withContext(Dispatchers.IO) { deleteTestPreferences(context) }
        TerminalSizePreference.load(context)
        comeBack(request.notice, request.notice.detail)
    }

    /** The app is being left: the test ends with it. */
    fun endWithApp(context: Context) {
        val session = when (val current = phase) {
            is TestSyncPhase.Running -> current.session
            is TestSyncPhase.Ending -> current.session
            else -> null
        }
        releaseRemoteOperations()
        phase = TestSyncPhase.Off
        notice = null
        returning = false
        if (session == null) return
        val application = context.applicationContext
        TestSyncClient(runtimeIdentity(context), session.server).endInBackground(session.id) {
            stopService(application)
        }
        deleteTestPreferences(application)
        TerminalSizePreference.load(application)
    }

    /** What a test left behind that ended with the process. */
    fun deleteLeftovers(context: Context) {
        if (phase == TestSyncPhase.Off) deleteTestPreferences(context)
    }

    private fun stopService(context: Context) {
        runCatching { context.stopService(Intent(context, TestSyncService::class.java)) }
    }

    private fun comeBack(notice: TestSyncNotice, detail: String) {
        returning = true
        this.notice = notice to detail
        phase = TestSyncPhase.Off
    }

    private fun runtimeIdentity(context: Context): TerminalRuntimeIdentity =
        LocalTerminalIdentity(context.applicationContext).getOrCreateRuntimeIdentity()

    private fun deleteTestPreferences(context: Context) {
        val application = context.applicationContext
        val directory = File(application.applicationInfo.dataDir, "shared_prefs")
        testPreferenceNames(directory.list().orEmpty().toList())
            .forEach { application.deleteSharedPreferences(it) }
    }

    /**
     * The terminal's settings and its place at the venue. Profiles, business hours and the settings
     * of the venue come from the server's copy, as to a terminal that was just connected; the queue
     * and the records start empty.
     */
    private fun prepareTestData(context: Context, session: TestSyncSession) {
        fun settingsRepository(context: Context) = LocalQueueRuleSettingsRepository(
            context = context,
            defaultQueueSyncEndpoint = BuildConfig.QUEUE_SYNC_URL,
            defaultQueueSyncToken = BuildConfig.QUEUE_SYNC_TOKEN
        )
        val testContext = TestSyncContext(context, session.id)
        val officialRepository = settingsRepository(context)
        val official = officialRepository.getSettings()
        val settings = testSyncSettings(official)
        settingsRepository(testContext).run {
            saveSettings(settings)
            officialRepository.getLastHandledClosingOccurrenceId()?.let(::markClosingOccurrenceHandled)
        }
        val installation = LocalTerminalInstallationRepository(context).getIdentity().let {
            if (official.websiteSyncEnabled) {
                it
            } else {
                prepareTerminalInstallationForSyncEnable(it, settings.queueSyncEndpoint)
            }
        }
        LocalTerminalInstallationRepository(testContext).save(installation)
        val sizeLevel = TerminalSizePreference.level.intValue
        TerminalSizePreference.moveTo(testContext)
        installation.venueId?.let { venueId ->
            // Agreed on as of old, so that what the server has takes their place without a question.
            LocalSyncedSettingsRepository(testContext).agree(
                SyncedSettingsBase(venueId, revision = 0L, settings = settings.toSyncedSettings(sizeLevel))
            )
        }
    }
}

/** The terminal's settings as a test starts with them: connected, whatever the venue's sync does. */
internal fun testSyncSettings(official: QueueRuleSettings): QueueRuleSettings =
    normalizeQueueRuleSettingsForRuntime(
        settings = official.copy(websiteSyncEnabled = true, syncMode = QueueSyncMode.UNSPECIFIED),
        cloudSyncAvailable = true
    )

/** The message of the first confirmation; [ownRegistrations]: in this terminal's own queue. */
internal fun testSyncStartMessage(ownRegistrations: Int): String = buildString {
    append("终端、网页端和移动端会改为使用一份临时数据，从空队列开始。")
    append("测试期间可以登记、签到和扫码，也可以修改玩家资料和设置；结束测试或退出应用后，这些都不会保留。")
    if (ownRegistrations > 0) {
        append("本机现有的 $ownRegistrations 份登记不受影响，结束测试后继续。")
    }
}

/** What the second confirmation says, null when nobody else is affected and it is not asked. */
internal fun testSyncOfficialWarning(official: TestSyncOfficialQueue?): String? {
    if (official == null || !official.online) return null
    val count = official.registrationCount
    return when {
        official.thisTerminal && count == 0 -> null
        official.thisTerminal ->
            "本机正在作为正式终端同步，队列中有 $count 份登记。测试期间，玩家在网页端和移动端看不到这些登记，也不能操作，本机也不会处理它们。"
        count == 0 ->
            "另一台终端正在作为正式终端同步，目前没有登记。测试期间，玩家在网页端和移动端看不到它的队列，也不能为它线上登记。"
        else ->
            "另一台终端正在作为正式终端同步，队列中有 $count 份登记。测试期间，玩家在网页端和移动端看不到这些登记，也不能操作。"
    }
}

private const val TEST_SYNC_CHECK_MILLIS = 10_000L

/** The terminal, on the venue's data or on a test's; starts anew whenever that changes. */
@Composable
internal fun TerminalRoot() {
    val context = LocalContext.current
    when (val phase = TestSync.phase) {
        TestSyncPhase.Off -> key("official") { RegistrationApp() }

        is TestSyncPhase.Starting -> {
            LoadingOverlay("正在开始测试同步", "正在准备临时数据，请稍候。")
            LaunchedEffect(phase) { TestSync.start(context, phase) }
        }

        is TestSyncPhase.Running -> {
            val testContext = remember(context, phase.session.id) {
                TestSyncContext(context, phase.session.id)
            }
            key(phase.session.id) {
                CompositionLocalProvider(LocalContext provides testContext) { RegistrationApp() }
            }
            TestSyncWatch(phase.session)
        }

        is TestSyncPhase.Ending -> {
            LoadingOverlay("正在结束测试同步", "正在回到正式数据，请稍候。")
            LaunchedEffect(phase) { TestSync.end(context, phase) }
        }
    }
}

/** Keeps the test open while the app runs, and ends it here when the server has ended it. */
@Composable
private fun TestSyncWatch(session: TestSyncSession) {
    val context = LocalContext.current
    val resumed = context.findMainActivity()?.foregroundRefreshGeneration ?: 0L
    LaunchedEffect(session, resumed) {
        val client = TestSyncClient(
            LocalTerminalIdentity(context.applicationContext).getOrCreateRuntimeIdentity(),
            session.server
        )
        while (true) {
            val status = (client.status(session.id) as? TestSyncResult.Success)?.value
            // No answer says nothing about the test; a later one does.
            if (status != null && status.sessionId != session.id) {
                TestSync.requestEnd(TestSyncNotice.ENDED_BY_SERVER)
                return@LaunchedEffect
            }
            delay(TEST_SYNC_CHECK_MILLIS)
        }
    }
}
