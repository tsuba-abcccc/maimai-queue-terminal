package com.abcccc.maimaiqueue

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.isActive

/** How the terminal's settings and the server's stand to each other. */
internal sealed interface SettingsSyncState {
    /** No server, not connected, or a server without this. */
    data object Off : SettingsSyncState

    data object TestSync : SettingsSyncState

    data class Saved(val atMillis: Long) : SettingsSyncState

    /** The terminal's settings are not on the server yet. */
    data object Waiting : SettingsSyncState

    /** The two differ; the person at the terminal decides. */
    data class Differs(val kept: KeptSettings) : SettingsSyncState

    /** Nobody can read the server's settings; they stay until someone confirms. */
    data class Unreadable(val kept: KeptSettings) : SettingsSyncState

    /** Changed on another terminal, and cannot be taken over while [reason] holds. */
    data class WaitingToAdopt(val reason: String) : SettingsSyncState
}

/** What waits for the person at the terminal, or null. */
internal val SettingsSyncState.askedAbout: KeptSettings?
    get() = when (this) {
        is SettingsSyncState.Differs -> kept
        is SettingsSyncState.Unreadable -> kept.takeUnless { it.fromNewerTerminal }
        else -> null
    }

internal class SettingsSyncController(
    private val repository: LocalSyncedSettingsRepository,
    private val client: HttpTerminalInstallationClient
) {
    var state by mutableStateOf<SettingsSyncState>(SettingsSyncState.Off)
        private set

    /** Raised to read the server again at once. */
    var refreshKey by mutableIntStateOf(0)
        private set

    /** Someone pressed the line in 应用设置: the question is shown whatever page is open. */
    var opened by mutableStateOf(false)

    fun show(state: SettingsSyncState) {
        this.state = state
    }

    /** The server cannot be reached: what was asked stays, a change made here is waiting. */
    fun showUnreachable() {
        if (state is SettingsSyncState.Differs || state is SettingsSyncState.Unreadable) return
        if (repository.changedHere) state = SettingsSyncState.Waiting
    }

    fun refresh() {
        refreshKey++
    }

    /** One look at the server; the delay before the next. */
    suspend fun look(
        venueId: String,
        local: SyncedSettings,
        localNow: () -> SyncedSettings,
        adoptBlockReason: (SyncedSettings) -> String?,
        onAdopt: (SyncedSettings) -> SyncedSettings?
    ): Long {
        val result = client.fetchSyncedSettings(venueId)
        currentCoroutineContext().ensureActive()
        // A change saved while the server was asked is looked at on its own, right after this.
        if (localNow() != local) return RETRY_MILLIS
        return when (result) {
            is SyncedSettingsResult.Success -> act(venueId, local, localNow, result.kept, adoptBlockReason, onAdopt)
            is SyncedSettingsResult.Changed -> RETRY_MILLIS
            SyncedSettingsResult.NotSyncingTerminal -> {
                state = SettingsSyncState.Waiting
                REFRESH_MILLIS
            }
            SyncedSettingsResult.UnsupportedServer -> {
                state = SettingsSyncState.Off
                UNSUPPORTED_MILLIS
            }
            is SyncedSettingsResult.Failure -> {
                showUnreachable()
                RETRY_MILLIS
            }
        }
    }

    private suspend fun act(
        venueId: String,
        local: SyncedSettings,
        localNow: () -> SyncedSettings,
        kept: KeptSettings?,
        adoptBlockReason: (SyncedSettings) -> String?,
        onAdopt: (SyncedSettings) -> SyncedSettings?
    ): Long {
        when (val step = decideSettingsSync(venueId, repository.base(), local, kept, repository.changedHere)) {
            SettingsSyncStep.UpToDate -> {
                // Changed and changed back: nothing is left to be saved.
                if (repository.changedHere) repository.base()?.let { repository.agree(it) }
                state = SettingsSyncState.Saved(checkNotNull(kept).updatedAtMillis)
            }
            SettingsSyncStep.NothingToSave -> state = SettingsSyncState.Off
            is SettingsSyncStep.Remember -> {
                repository.agree(SyncedSettingsBase(venueId, step.revision, local))
                state = SettingsSyncState.Saved(checkNotNull(kept).updatedAtMillis)
            }
            is SettingsSyncStep.Upload -> {
                state = SettingsSyncState.Waiting
                return when (val saved = client.putSyncedSettings(local, step.expectedRevision, venueId)) {
                    is SyncedSettingsResult.Success -> saved.kept?.let {
                        repository.agree(
                            SyncedSettingsBase(venueId, it.revision, local),
                            changedHere = localNow() != local
                        )
                        state = SettingsSyncState.Saved(it.updatedAtMillis)
                        REFRESH_MILLIS
                    } ?: RETRY_MILLIS
                    // Something else is there now: looked at afresh, never saved over.
                    is SyncedSettingsResult.Changed -> RETRY_MILLIS
                    SyncedSettingsResult.UnsupportedServer -> UNSUPPORTED_MILLIS
                    SyncedSettingsResult.NotSyncingTerminal,
                    is SyncedSettingsResult.Failure -> REFRESH_MILLIS
                }
            }
            is SettingsSyncStep.Adopt -> {
                val settings = checkNotNull(step.kept.settings)
                val reason = adoptBlockReason(settings)
                state = when {
                    reason != null -> SettingsSyncState.WaitingToAdopt(reason)
                    takeOver(venueId, step.kept, local, onAdopt) -> SettingsSyncState.Saved(step.kept.updatedAtMillis)
                    else -> SettingsSyncState.Waiting
                }
            }
            is SettingsSyncStep.Ask -> state = SettingsSyncState.Differs(step.kept)
            is SettingsSyncStep.Unreadable -> state = SettingsSyncState.Unreadable(step.kept)
        }
        return REFRESH_MILLIS
    }

    /** The server's settings take the place of [local], which is kept on this device. */
    fun takeOver(
        venueId: String,
        kept: KeptSettings,
        local: SyncedSettings,
        onAdopt: (SyncedSettings) -> SyncedSettings?
    ): Boolean {
        val settings = kept.settings ?: return false
        repository.keepReplaced(local, System.currentTimeMillis())
        // What the terminal made of them, so that it is not mistaken for a difference afterwards.
        val taken = onAdopt(settings) ?: return false
        repository.agree(SyncedSettingsBase(venueId, kept.revision, taken))
        state = SettingsSyncState.Saved(kept.updatedAtMillis)
        refresh()
        return true
    }

    /** [local] takes the place of the server's [kept], after the person at the terminal confirmed it. */
    suspend fun replaceOnServer(venueId: String, kept: KeptSettings, local: SyncedSettings): SyncedSettingsResult {
        val result = client.putSyncedSettings(local, kept.revision, venueId, confirmed = true)
        if (result is SyncedSettingsResult.Success) {
            result.kept?.let {
                repository.agree(SyncedSettingsBase(venueId, it.revision, local))
                state = SettingsSyncState.Saved(it.updatedAtMillis)
            }
        }
        refresh()
        return result
    }

    private companion object {
        const val REFRESH_MILLIS = 30_000L
        const val RETRY_MILLIS = 5_000L
        const val UNSUPPORTED_MILLIS = 5 * 60_000L
    }
}

/**
 * Keeps looking while the terminal is [connected] to its server and [reachable] (its queue goes
 * through, so it is the official one). [adoptKey] changes with what [adoptBlockReason] depends on,
 * so that a blocked takeover is tried again.
 */
@Composable
internal fun SettingsSyncEffect(
    controller: SettingsSyncController,
    connected: Boolean,
    reachable: Boolean,
    testSync: Boolean,
    venueId: String?,
    local: SyncedSettings,
    /** The settings at this moment, also where the page has not been composed again yet. */
    localNow: () -> SyncedSettings,
    adoptKey: Any?,
    adoptBlockReason: (SyncedSettings) -> String?,
    onAdopt: (SyncedSettings) -> SyncedSettings?
) {
    val blockReason by rememberUpdatedState(adoptBlockReason)
    val adopt by rememberUpdatedState(onAdopt)
    val now by rememberUpdatedState(localNow)
    LaunchedEffect(controller, connected, reachable, testSync, venueId, local, adoptKey, controller.refreshKey) {
        when {
            !connected || venueId == null -> return@LaunchedEffect controller.show(SettingsSyncState.Off)
            testSync -> return@LaunchedEffect controller.show(SettingsSyncState.TestSync)
            !reachable -> return@LaunchedEffect controller.showUnreachable()
        }
        if (venueId == null) return@LaunchedEffect
        // Several changes in a row (界面大小 tapped through) are one save.
        delay(3_000L)
        while (currentCoroutineContext().isActive) {
            delay(controller.look(venueId, local, { now() }, { blockReason(it) }, { adopt(it) }))
        }
    }
}
