package com.abcccc.maimaiqueue.player.app.data

import com.abcccc.maimaiqueue.player.AccountQueue
import com.abcccc.maimaiqueue.player.PlayerAccount
import com.abcccc.maimaiqueue.player.PlayerApi
import com.abcccc.maimaiqueue.player.PlayerApiException
import com.abcccc.maimaiqueue.player.QueueSnapshot
import com.abcccc.maimaiqueue.player.QueueSnapshotData
import com.abcccc.maimaiqueue.player.app.storage.SavedVenue
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File

/** What 排队状态 shows for one venue, as last read. */
data class VenueScreenData(
    val snapshot: QueueSnapshotData? = null,
    /** The last reading failed; what is shown is the reading before (连接暂时中断). */
    val loadError: Boolean = false,
    val loading: Boolean = true,
    val account: PlayerAccount? = null,
    val accountQueue: AccountQueue? = null,
    /** 登录已失效 (design 3.4): the server no longer knows the saved token. */
    val sessionExpired: Boolean = false,
    /** 新登记预计等待 by machine, as the terminal sends it in the snapshot. */
    val newRegistrationWaits: Map<String, Int?> = emptyMap(),
    /** The terminal's name as it reports it (terminal.name), for 机厅与系统; null until reported. */
    val terminalName: String? = null
)

/** terminal.name of a raw snapshot. */
internal fun terminalName(raw: JSONObject): String? {
    val terminal = raw.optJSONObject("terminal") ?: return null
    // optString gives the text “null” for a JSON null.
    if (!terminal.has("name") || terminal.isNull("name")) return null
    return terminal.optString("name").trim().takeIf(String::isNotEmpty)
}

/** new_registration_estimated_wait_minutes of each machine of a raw snapshot. */
internal fun newRegistrationWaits(raw: JSONObject): Map<String, Int?> {
    val machines = raw.opt("machines")
    val entries: List<Pair<String, JSONObject>> = when (machines) {
        is JSONObject -> machines.keys().asSequence().mapNotNull { key ->
            machines.optJSONObject(key)?.let { (it.optString("id").ifEmpty { key }).uppercase() to it }
        }.toList()
        is org.json.JSONArray -> (0 until machines.length()).mapNotNull { index ->
            machines.optJSONObject(index)?.let { it.optString("id").uppercase() to it }
        }
        else -> emptyList()
    }
    return entries.associate { (id, machine) ->
        id to (machine.opt("new_registration_estimated_wait_minutes") as? Number)?.toInt()?.coerceAtLeast(0)
    }
}

/**
 * The public queue and the signed-in player's registrations of one venue (design 3.1): read every
 * 10 seconds while 排队状态 is open, as the website does; read and arranged off the main thread
 * (design 10.3). The last queue read is kept on the phone, so that a cold start shows it at once
 * and replaces it when the first reading arrives.
 */
class VenueRepository(
    val venue: SavedVenue,
    private val api: PlayerApi,
    private val signedIn: () -> Boolean,
    private val cacheFile: File,
    private val clock: () -> Long = System::currentTimeMillis
) {
    private val mutex = Mutex()
    private val mutableState = MutableStateFlow(VenueScreenData())
    val state: StateFlow<VenueScreenData> = mutableState.asStateFlow()

    /** Shows the queue kept from last time, if any. */
    suspend fun restore() = withContext(Dispatchers.IO) {
        val cached = runCatching { JSONObject(cacheFile.readText()) }.getOrNull() ?: return@withContext
        val snapshot = runCatching { QueueSnapshot.read(cached, clock()) }.getOrNull() ?: return@withContext
        val waits = newRegistrationWaits(cached)
        mutableState.update {
            if (it.snapshot == null) it.copy(snapshot = snapshot, newRegistrationWaits = waits, terminalName = terminalName(cached)) else it
        }
    }

    /** One reading of the queue and, when signed in, of the player's account and registrations. */
    suspend fun refresh() = mutex.withLock {
        withContext(Dispatchers.IO) {
            var waits: Map<String, Int?>? = null
            var terminal: String? = null
            val queue = try {
                val raw = api.readQueueStatus()
                val read = withContext(Dispatchers.Default) { QueueSnapshot.read(raw, clock()) }
                waits = newRegistrationWaits(raw)
                terminal = terminalName(raw)
                // A test's queue is not what a later start should begin with.
                if (!read.fields.testData) runCatching { cacheFile.writeText(raw.toString()) }
                read
            } catch (_: Exception) {
                null
            }
            var account = mutableState.value.account
            // A profile changed in a test is another one after it, and the other way round.
            if (queue != null && queue.fields.testData != (mutableState.value.snapshot?.fields?.testData ?: false)) account = null
            var accountQueue = mutableState.value.accountQueue
            var expired = false
            if (signedIn()) {
                try {
                    if (account == null) account = api.readAccount()
                    accountQueue = api.readQueue()
                } catch (error: PlayerApiException) {
                    if (error.status == 401) {
                        expired = true
                        account = null
                        accountQueue = null
                    }
                } catch (_: Exception) {
                    // No answer: what was read before stays.
                }
            } else {
                account = null
                accountQueue = null
            }
            mutableState.update {
                it.copy(
                    snapshot = queue ?: it.snapshot,
                    loadError = queue == null,
                    loading = false,
                    account = account,
                    accountQueue = accountQueue,
                    sessionExpired = expired,
                    newRegistrationWaits = waits ?: it.newRegistrationWaits,
                    terminalName = if (queue != null) terminal else it.terminalName
                )
            }
        }
    }

    /** Reads again after a change the player made (a profile saved, a command applied). */
    fun forgetAccount() {
        mutableState.update { it.copy(account = null) }
    }

    private val followUps = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var followUp: Job? = null

    /**
     * After the player's own operation (maintainer 2026-11-30: “移动端执行任何操作后，应该在稍后立刻
     * 刷新队列，而不是等待玩家手动刷新”): the terminal uploads its new queue a moment after it has
     * done the command, so one reading at once often still gets the old queue. Reads at once and
     * again after [FOLLOW_UP_DELAYS_MS] ([now] false: only the later readings), besides the usual reading every 10 seconds.
     */
    fun refreshAfterChange(now: Boolean = true) {
        followUp?.cancel()
        followUp = followUps.launch {
            if (now) refresh()
            for (wait in FOLLOW_UP_DELAYS_MS) {
                delay(wait)
                refresh()
            }
        }
    }

    /** Reads every [REFRESH_INTERVAL_MS] until [scope] ends (排队状态 is left or the app goes to the background). */
    fun poll(scope: CoroutineScope): Job = scope.launch {
        restore()
        while (isActive) {
            refresh()
            delay(REFRESH_INTERVAL_MS)
        }
    }

    companion object {
        /** As the website (QueueStatusPanel.vue, REFRESH_INTERVAL). */
        const val REFRESH_INTERVAL_MS = 10_000L

        /** The readings after an operation, each this long after the one before (internal rule). */
        val FOLLOW_UP_DELAYS_MS = listOf(1_500L, 2_500L, 4_000L)
    }
}
