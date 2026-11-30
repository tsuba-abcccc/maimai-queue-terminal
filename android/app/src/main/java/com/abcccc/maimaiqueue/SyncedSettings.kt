package com.abcccc.maimaiqueue

import android.content.Context
import kotlin.math.roundToInt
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
    /** Null when neither the server nor this terminal can read them. */
    val settings: SyncedSettings?,
    /** The server has settings that only a newer terminal can read. */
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

    /** The server has none, and this terminal was never set up: there is nothing worth saving. */
    data object NothingToSave : SettingsSyncStep

    /** Both sides hold the same settings; only the number is to be remembered. */
    data class Remember(val revision: Long) : SettingsSyncStep

    /** Saved over the settings with [expectedRevision], which this terminal's were made from. */
    data class Upload(val expectedRevision: Long) : SettingsSyncStep

    /** Changed on another terminal while this one was unchanged: taken over. */
    data class Adopt(val kept: KeptSettings) : SettingsSyncStep

    /** The two differ; the person at the terminal decides. */
    data class Ask(val kept: KeptSettings) : SettingsSyncStep

    /** The server's settings cannot be read; they are left alone until someone confirms. */
    data class Unreadable(val kept: KeptSettings) : SettingsSyncStep
}

/** The settings of a terminal nobody has set up, whatever its size level. */
internal fun SyncedSettings.isFactorySettings(): Boolean =
    copy(sizeLevel = DEFAULT_TERMINAL_SIZE_LEVEL) ==
        QueueRuleSettings().toSyncedSettings(DEFAULT_TERMINAL_SIZE_LEVEL)

/**
 * The server's settings come first (maintainer, 2026-11-30: “以保服务端设置为主，不要误操作就把
 * 数据丢了。丢弃服务端设置之前必须确认”). They are replaced without asking only by a change that
 * somebody made and saved on settings that were the server's own; whatever else differs is asked.
 *
 * [base] is what this terminal and the server last agreed on, null when they never did (a new or
 * reset terminal, or one updated from a version without this). [changedHere]: somebody saved a
 * change on this terminal since, or the management app did.
 */
internal fun decideSettingsSync(
    venueId: String,
    base: SyncedSettingsBase?,
    local: SyncedSettings,
    kept: KeptSettings?,
    changedHere: Boolean
): SettingsSyncStep {
    if (kept == null) {
        return if (local.isFactorySettings()) {
            SettingsSyncStep.NothingToSave
        } else {
            SettingsSyncStep.Upload(expectedRevision = 0L)
        }
    }
    val remote = kept.settings ?: return SettingsSyncStep.Unreadable(kept)
    val agreed = base?.takeIf { it.venueId == venueId }
    return when {
        remote == local ->
            if (agreed?.revision == kept.revision && agreed.settings == local) {
                SettingsSyncStep.UpToDate
            } else {
                SettingsSyncStep.Remember(kept.revision)
            }
        agreed == null -> SettingsSyncStep.Ask(kept)
        agreed.revision == kept.revision -> when {
            agreed.settings == local -> SettingsSyncStep.UpToDate
            // Different without anyone having saved a change, or suddenly as a terminal nobody
            // has set up: stored settings were lost or reset. That is not a change to pass on.
            !changedHere || local.isFactorySettings() -> SettingsSyncStep.Ask(kept)
            else -> SettingsSyncStep.Upload(kept.revision)
        }
        // A smaller number means the server was put back to a backup; nobody changed anything there.
        agreed.settings == local && kept.revision > agreed.revision -> SettingsSyncStep.Adopt(kept)
        else -> SettingsSyncStep.Ask(kept)
    }
}

/** One line of the comparison shown before one of the two is chosen. */
internal data class SettingsDifference(val label: String, val server: String, val local: String)

internal fun settingsDifferences(server: SyncedSettings, local: SyncedSettings): List<SettingsDifference> {
    if (server == local) return emptyList()
    val differences = mutableListOf<SettingsDifference>()
    fun compare(label: String, text: (SyncedSettings) -> String) {
        val serverText = text(server)
        val localText = text(local)
        if (serverText != localText) differences += SettingsDifference(label, serverText, localText)
    }
    fun allowed(value: Boolean) = if (value) "允许" else "不允许"
    fun on(value: Boolean) = if (value) "开启" else "关闭"
    compare("机台数量") { "${it.machineIds.size} 台" }
    server.machineIds.intersect(local.machineIds.toSet()).forEach { machineId ->
        fun machine(label: String, text: (MachineConfiguration) -> String) =
            compare("机台 ${machineId.name} $label") { text(it.machineConfigurations.getValue(machineId)) }
        machine("备注") { it.remark }
        machine("游戏类型") {
            it.customGameType.takeIf { _ -> it.gameType == MachineGameType.OTHER }
                ?: machineGameTypeLabel(it.gameType)
        }
        machine("服务器") {
            it.customServer.takeIf { _ -> it.server == MachineServer.OTHER } ?: machineServerLabel(it.server)
        }
        machine("游戏版本") {
            it.gameVersion.ifBlank { "未填写" } + if (it.showGameVersion) "（显示）" else "（不显示）"
        }
        machine("游玩容量") { "${it.capacity} 人" }
        machine("单人一轮计划时间") { "${it.soloRoundMinutes} 分钟" }
        machine("共同游玩一轮计划时间") { "${it.sharedRoundMinutes} 分钟" }
        compare("机台 ${machineId.name} 所在分组") { settings ->
            settings.machineGroups.firstOrNull { it.id == settings.machineGroupAssignments.getValue(machineId) }
                ?.name.orEmpty()
        }
    }
    compare("首页分组") { settings -> settings.machineGroups.joinToString("、") { it.name } }
    compare("默认显示的分组") { settings ->
        settings.machineGroups.firstOrNull { it.id == settings.defaultMachineGroupId }?.name.orEmpty()
    }
    compare("允许暂缓一次") { allowed(it.allowDeferOneRound) }
    compare("允许暂时离开") { allowed(it.allowTemporaryLeave) }
    compare("允许线上登记") { allowed(it.allowOnlineRegistration) }
    compare("显示共同游玩预览") { if (it.showCommonPlayPreview) "显示" else "不显示" }
    compare("在一对机台之间安排登记") { on(it.pairedMachineQueueEnabled) }
    compare("一对机台") { settings ->
        val letters = settings.machineStableIds.entries.associate { (id, stableId) -> stableId to id.name }
        settings.pairedMachineStableIds
            .joinToString("、") { (first, second) -> "${letters[first].orEmpty()} 与 ${letters[second].orEmpty()}" }
            .ifEmpty { "未添加" }
    }
    compare("QQ Bot 联动") { on(it.oneBotSyncEnabled) }
    compare("界面大小") { "${(TERMINAL_SIZE_LEVELS.getOrElse(it.sizeLevel) { 1f } * 100).roundToInt()}%" }
    // The same to look at, but other machines behind the letters, or groups behind the names.
    if (differences.isEmpty()) differences += SettingsDifference("机台或分组的内部编号", "不同", "不同")
    return differences
}

/** [SyncedSettingsBase], whether a change made here is still to be saved, and what was replaced here. */
internal class LocalSyncedSettingsRepository(context: Context) {
    private val preferences = context.applicationContext.getSharedPreferences(
        PREFERENCES,
        Context.MODE_PRIVATE
    )

    fun base(): SyncedSettingsBase? = preferences.getString(KEY_BASE, null)
        ?.let { runCatching { JSONObject(it) }.getOrNull() }
        ?.let(SyncedSettingsBase::fromJson)

    /** Somebody saved a change on this terminal that the server does not have yet. */
    val changedHere: Boolean
        get() = preferences.getBoolean(KEY_CHANGED_HERE, false)

    /** Written before the settings themselves, so that a crash in between cannot lose it. */
    fun markChangedHere() {
        preferences.edit().putBoolean(KEY_CHANGED_HERE, true).commit()
    }

    fun agree(base: SyncedSettingsBase, changedHere: Boolean = false) {
        preferences.edit()
            .putString(KEY_BASE, base.toJson().toString())
            .putBoolean(KEY_CHANGED_HERE, changedHere)
            .commit()
    }

    /** Keeps this terminal's settings before the server's take their place; the last five. */
    fun keepReplaced(settings: SyncedSettings, atMillis: Long) {
        val kept = runCatching { JSONArray(preferences.getString(KEY_REPLACED, "[]")) }
            .getOrElse { JSONArray() }
        val entries = (0 until kept.length()).map { kept.get(it) } +
            JSONObject().put("replaced_at", atMillis).put("settings", settings.toJson())
        preferences.edit()
            .putString(KEY_REPLACED, JSONArray(entries.takeLast(MAX_REPLACED)).toString())
            .commit()
    }

    companion object {
        private const val PREFERENCES = "synced_settings"
        private const val KEY_BASE = "base"
        private const val KEY_CHANGED_HERE = "changed_here"
        private const val KEY_REPLACED = "replaced"
        private const val MAX_REPLACED = 5

        /** For a setting that is saved outside the settings page (界面大小). */
        fun markChangedHere(context: Context) = LocalSyncedSettingsRepository(context).markChangedHere()
    }
}
