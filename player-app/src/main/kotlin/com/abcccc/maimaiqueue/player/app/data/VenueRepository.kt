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
    val sessionExpired: Boolean = false
)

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
        mutableState.update { if (it.snapshot == null) it.copy(snapshot = snapshot) else it }
    }

    /** One reading of the queue and, when signed in, of the player's account and registrations. */
    suspend fun refresh() = mutex.withLock {
        withContext(Dispatchers.IO) {
            val queue = try {
                val raw = api.readQueueStatus()
                val read = withContext(Dispatchers.Default) { QueueSnapshot.read(raw, clock()) }
                runCatching { cacheFile.writeText(raw.toString()) }
                read
            } catch (_: Exception) {
                null
            }
            var account = mutableState.value.account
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
                    sessionExpired = expired
                )
            }
        }
    }

    /** Reads again after a change the player made (a profile saved, a command applied). */
    fun forgetAccount() {
        mutableState.update { it.copy(account = null) }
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
    }
}
