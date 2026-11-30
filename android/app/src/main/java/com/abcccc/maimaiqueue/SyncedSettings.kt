package com.abcccc.maimaiqueue

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

/**
 * The terminal's settings that the server keeps for the venue, so that a replaced or reset
 * terminal gets them back (docs/plans/settings-sync-plan-2026-11.md).
 *
 * Not here: business hours (their own channel), the server's address and the tokens (a terminal
 * needs them before it can read anything), the switches and the mode of syncing itself, and
 * whether a management app has taken over.
 */
internal data class SyncedSettings(
    val allowDeferOneRound: Boolean,
    val allowTemporaryLeave: Boolean,
    val allowOnlineRegistration: Boolean,
    val showCommonPlayPreview: Boolean,
    val oneBotSyncEnabled: Boolean,
    val machineConfigurations: Map<MachineId, MachineConfiguration>,
    val machineStableIds: Map<MachineId, String>,
    val machineGroupAssignments: Map<MachineId, String>,
    val machineGroups: List<MachineGroupConfiguration>,
    val defaultMachineGroupId: String,
    val pairedMachineQueueEnabled: Boolean,
    val pairedMachineStableIds: List<Pair<String, String>>,
    val sizeLevel: Int
) {
    val machineIds: List<MachineId>
        get() = configuredMachineIds(machineConfigurations.size)
}

internal fun QueueRuleSettings.toSyncedSettings(sizeLevel: Int): SyncedSettings {
    val groups = configuredMachineGroups
    return SyncedSettings(
        allowDeferOneRound = allowDeferOneRound,
        allowTemporaryLeave = allowTemporaryLeave,
        allowOnlineRegistration = allowOnlineRegistration,
        showCommonPlayPreview = showCommonPlayPreview,
        oneBotSyncEnabled = oneBotSyncEnabled,
        machineConfigurations = configuredMachineIds.associateWith(::machineConfiguration),
        machineStableIds = configuredMachineIds.associateWith(::machineStableId),
        machineGroupAssignments = configuredMachineIds.associateWith(::machineGroupId),
        machineGroups = groups,
        defaultMachineGroupId = defaultMachineGroupId.takeIf { id -> groups.any { it.id == id } }
            ?: groups.first().id,
        pairedMachineQueueEnabled = pairedMachineQueueEnabled,
        pairedMachineStableIds = pairedMachineStableIds,
        sizeLevel = sizeLevel
    )
}

/** [current] with these settings; what the server does not keep stays as it is. */
internal fun SyncedSettings.applyTo(current: QueueRuleSettings): QueueRuleSettings =
    normalizeMachineLayoutSettings(
        current.copy(
            allowDeferOneRound = allowDeferOneRound,
            allowTemporaryLeave = allowTemporaryLeave,
            allowOnlineRegistration = allowOnlineRegistration,
            showCommonPlayPreview = showCommonPlayPreview,
            oneBotSyncEnabled = oneBotSyncEnabled,
            configuredMachineCount = machineConfigurations.size,
            machineConfigurations = MachineId.entries.associateWith { machineId ->
                machineConfigurations[machineId] ?: DEFAULT_MACHINE_CONFIGURATIONS.getValue(machineId)
            },
            machineStableIds = MachineId.entries.associateWith { machineId ->
                machineStableIds[machineId] ?: defaultMachineStableId(machineId)
            },
            machineGroupAssignments = MachineId.entries.associateWith { machineId ->
                machineGroupAssignments[machineId] ?: defaultMachineGroupId
            },
            machineGroups = machineGroups,
            defaultMachineGroupId = defaultMachineGroupId,
            pairedMachineQueueEnabled = pairedMachineQueueEnabled,
            pairedMachineStableIds = pairedMachineStableIds
        )
    )

private const val SYNCED_SETTINGS_FORMAT = 1

internal fun SyncedSettings.toJson(): JSONObject = JSONObject().apply {
    put("format", SYNCED_SETTINGS_FORMAT)
    put(
        "queue_rules",
        JSONObject()
            .put("allow_defer_one_round", allowDeferOneRound)
            .put("allow_temporary_leave", allowTemporaryLeave)
            .put("allow_online_registration", allowOnlineRegistration)
    )
    put("show_common_play_preview", showCommonPlayPreview)
    put("onebot_sync_enabled", oneBotSyncEnabled)
    put(
        "machine_groups",
        JSONArray().apply {
            machineGroups.forEach { put(JSONObject().put("id", it.id).put("name", it.name)) }
        }
    )
    put("default_machine_group_id", defaultMachineGroupId)
    put(
        "machines",
        JSONObject().apply {
            machineIds.forEach { machineId ->
                val configuration = machineConfigurations.getValue(machineId)
                put(
                    machineId.name,
                    JSONObject()
                        .put("stable_id", machineStableIds.getValue(machineId))
                        .put("group_id", machineGroupAssignments.getValue(machineId))
                        .put("remark", configuration.remark.trim())
                        .put("configuration", configuration.toTerminalSettingsJson())
                )
            }
        }
    )
    put(
        "paired_machine_queue_settings",
        JSONObject()
            .put("enabled", pairedMachineQueueEnabled)
            .put(
                "pairs",
                JSONArray().apply {
                    pairedMachineStableIds.forEach { (first, second) ->
                        put(JSONArray().put(first).put(second))
                    }
                }
            )
    )
    put("size_level", sizeLevel)
}

/** Null when this version of the terminal cannot read [source] completely. */
internal fun parseSyncedSettings(source: JSONObject): SyncedSettings? = runCatching {
    check(source.getInt("format") == SYNCED_SETTINGS_FORMAT)
    val machines = source.getJSONObject("machines")
    val machineIds = configuredMachineIds(machines.length())
    check(machines.length() in 1..MachineId.entries.size && machineIds.all { machines.has(it.name) })
    val groupsSource = source.getJSONArray("machine_groups")
    val groups = List(groupsSource.length()) { index ->
        val group = groupsSource.getJSONObject(index)
        MachineGroupConfiguration(id = group.getString("id"), name = group.getString("name"))
    }
    val rules = source.getJSONObject("queue_rules")
    val paired = source.getJSONObject("paired_machine_queue_settings")
    val pairsSource = paired.getJSONArray("pairs")
    val parsed = SyncedSettings(
        allowDeferOneRound = rules.getBoolean("allow_defer_one_round"),
        allowTemporaryLeave = rules.getBoolean("allow_temporary_leave"),
        allowOnlineRegistration = rules.getBoolean("allow_online_registration"),
        showCommonPlayPreview = source.getBoolean("show_common_play_preview"),
        oneBotSyncEnabled = source.getBoolean("onebot_sync_enabled"),
        machineConfigurations = machineIds.associateWith { machineId ->
            machines.getJSONObject(machineId.name).toManagedMachineConfiguration(machineId)
        },
        machineStableIds = machineIds.associateWith { machines.getJSONObject(it.name).getString("stable_id") },
        machineGroupAssignments = machineIds.associateWith {
            machines.getJSONObject(it.name).getString("group_id")
        },
        machineGroups = groups,
        defaultMachineGroupId = source.getString("default_machine_group_id"),
        pairedMachineQueueEnabled = paired.getBoolean("enabled"),
        pairedMachineStableIds = List(pairsSource.length()) { index ->
            val pair = pairsSource.getJSONArray(index)
            check(pair.length() == 2)
            pair.getString(0) to pair.getString(1)
        },
        sizeLevel = source.getInt("size_level")
    )
    // As with the management app's settings: what the terminal would have to change on the way
    // in is not what was kept, and is not taken over half.
    check(parsed.applyTo(QueueRuleSettings()).toSyncedSettings(parsed.sizeLevel) == parsed)
    parsed
}.getOrNull()

/** The settings the server keeps for the venue. */
internal data class KeptSettings(
    val revision: Long,
    val updatedAtMillis: Long,
    val terminalName: String?,
    /** Null when there are none, or none that can be read. */
    val settings: SyncedSettings?,
    /** The server has settings that only a newer terminal can read; never to be overwritten. */
    val fromNewerTerminal: Boolean = false
)

internal fun parseKeptSettings(source: JSONObject?): KeptSettings? {
    if (source == null) return null
    val settingsSource = source.optJSONObject("settings")
    val settings = settingsSource?.let(::parseSyncedSettings)
    return KeptSettings(
        revision = source.getLong("revision"),
        updatedAtMillis = source.getLong("updated_at"),
        terminalName = source.optString("terminal_name").trim()
            .takeIf { it.isNotEmpty() && !source.isNull("terminal_name") },
        settings = settings,
        fromNewerTerminal = settingsSource != null && settings == null
    )
}

/** What this terminal and the server last agreed on, kept on the terminal. */
internal data class SyncedSettingsBase(
    val venueId: String,
    val revision: Long,
    val settings: SyncedSettings
) {
    fun toJson(): JSONObject = JSONObject()
        .put("venue_id", venueId)
        .put("revision", revision)
        .put("settings", settings.toJson())

    companion object {
        fun fromJson(source: JSONObject): SyncedSettingsBase? = runCatching {
            SyncedSettingsBase(
                venueId = source.getString("venue_id"),
                revision = source.getLong("revision"),
                settings = checkNotNull(parseSyncedSettings(source.getJSONObject("settings")))
            )
        }.getOrNull()
    }
}

internal sealed interface SettingsSyncStep {
    /** Nothing to do. */
    data object UpToDate : SettingsSyncStep

    /** Both sides hold the same settings; only the number is to be remembered. */
    data class Remember(val revision: Long) : SettingsSyncStep

    /** This terminal's settings replace the ones with [expectedRevision]. */
    data class Upload(val expectedRevision: Long) : SettingsSyncStep

    /** Changed on another terminal while this one was unchanged: taken over. */
    data class Adopt(val kept: KeptSettings) : SettingsSyncStep

    /** Both sides differ and nobody can know which is meant: the person at the terminal decides. */
    data class Ask(val kept: KeptSettings) : SettingsSyncStep

    /** The server's settings are from a newer terminal; this one keeps its own. */
    data object Unreadable : SettingsSyncStep
}

/**
 * [base] is what this terminal and the server last agreed on, null when they never did (a new or
 * reset terminal, or one updated from a version without this).
 */
internal fun decideSettingsSync(
    venueId: String,
    base: SyncedSettingsBase?,
    local: SyncedSettings,
    kept: KeptSettings?
): SettingsSyncStep {
    if (kept == null) return SettingsSyncStep.Upload(expectedRevision = 0L)
    if (kept.fromNewerTerminal) return SettingsSyncStep.Unreadable
    val remote = kept.settings
        ?: return SettingsSyncStep.Upload(expectedRevision = kept.revision)
    val agreed = base?.takeIf { it.venueId == venueId }
    return when {
        remote == local ->
            if (agreed?.revision == kept.revision && agreed.settings == local) {
                SettingsSyncStep.UpToDate
            } else {
                SettingsSyncStep.Remember(kept.revision)
            }
        agreed == null -> SettingsSyncStep.Ask(kept)
        agreed.revision == kept.revision ->
            if (agreed.settings == local) SettingsSyncStep.UpToDate else SettingsSyncStep.Upload(kept.revision)
        // A smaller number means the server was put back to a backup; nobody changed anything there.
        agreed.settings == local && kept.revision > agreed.revision -> SettingsSyncStep.Adopt(kept)
        else -> SettingsSyncStep.Ask(kept)
    }
}

/** [SyncedSettingsBase], on this device. */
internal class LocalSyncedSettingsRepository(context: Context) {
    private val preferences = context.applicationContext.getSharedPreferences(
        "synced_settings",
        Context.MODE_PRIVATE
    )

    fun base(): SyncedSettingsBase? = preferences.getString(KEY_BASE, null)
        ?.let { runCatching { JSONObject(it) }.getOrNull() }
        ?.let(SyncedSettingsBase::fromJson)

    fun save(base: SyncedSettingsBase) {
        preferences.edit().putString(KEY_BASE, base.toJson().toString()).apply()
    }

    private companion object {
        const val KEY_BASE = "base"
    }
}
