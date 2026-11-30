package com.abcccc.maimaiqueue

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SyncedSettingsTest {
    private val venue = "11111111-1111-4111-8111-111111111111"
    private val groupA = "a".repeat(32)
    private val groupB = "b".repeat(32)
    private val stableIds = listOf("1", "2", "3").map { it.repeat(32) }

    private val settings = normalizeMachineLayoutSettings(
        QueueRuleSettings(
            allowDeferOneRound = false,
            allowTemporaryLeave = true,
            allowOnlineRegistration = false,
            showCommonPlayPreview = false,
            oneBotSyncEnabled = false,
            queueSyncEndpoint = "https://queue.example.test/api/queue-status",
            queueSyncToken = "s".repeat(40),
            configuredMachineCount = 3,
            machineConfigurations = mapOf(
                MachineId.A to MachineConfiguration("左侧", gameVersion = "1.50", showGameVersion = true),
                MachineId.B to MachineConfiguration(
                    "右侧", gameType = MachineGameType.OTHER, customGameType = "测试机", capacity = 2
                ),
                MachineId.C to MachineConfiguration(
                    "单人", capacity = 1, soloRoundMinutes = 9, sharedRoundMinutes = 14
                )
            ),
            machineStableIds = mapOf(
                MachineId.A to stableIds[0], MachineId.B to stableIds[1], MachineId.C to stableIds[2]
            ),
            machineGroupAssignments = mapOf(
                MachineId.A to groupA, MachineId.B to groupA, MachineId.C to groupB
            ),
            machineGroups = listOf(
                MachineGroupConfiguration(groupA, "舞萌"), MachineGroupConfiguration(groupB, "其他")
            ),
            defaultMachineGroupId = groupB,
            pairedMachineQueueEnabled = true,
            pairedMachineStableIds = listOf(stableIds[0] to stableIds[1])
        )
    )
    private val local = settings.toSyncedSettings(sizeLevel = 2)

    private fun kept(
        revision: Long,
        kept: SyncedSettings? = local,
        fromNewerTerminal: Boolean = false
    ) = KeptSettings(revision, 1_700_000_000_000L, "入口终端", kept, fromNewerTerminal)

    private fun base(revision: Long, settings: SyncedSettings = local, venueId: String = venue) =
        SyncedSettingsBase(venueId, revision, settings)

    private fun step(
        base: SyncedSettingsBase?,
        kept: KeptSettings?,
        now: SyncedSettings = local,
        changedHere: Boolean = true
    ) = decideSettingsSync(venue, base, now, kept, changedHere)

    private val factory = QueueRuleSettings().toSyncedSettings(DEFAULT_TERMINAL_SIZE_LEVEL)

    @Test
    fun whatIsKeptOnTheServerIsReadBackUnchanged() {
        assertEquals(local, parseSyncedSettings(JSONObject(local.toJson().toString())))
        val base = base(7)
        assertEquals(base, SyncedSettingsBase.fromJson(JSONObject(base.toJson().toString())))
    }

    @Test
    fun theFactorySettingsAreReadBackUnchanged() {
        assertEquals(factory, parseSyncedSettings(JSONObject(factory.toJson().toString())))
    }

    @Test
    fun neitherTheAddressNorTheTokenLeavesTheTerminal() {
        val text = local.toJson().toString()
        assertFalse(text.contains(settings.queueSyncToken))
        assertFalse(text.contains("queue.example.test"))
    }

    @Test
    fun aNewTerminalKeepsItsOwnConnectionWhenItTakesTheSettingsOver() {
        val fresh = QueueRuleSettings(
            websiteSyncEnabled = true,
            syncMode = QueueSyncMode.TAKEOVER,
            queueSyncEndpoint = "https://other.example.test/api/queue-status",
            queueSyncToken = "t".repeat(40),
            managementPolicyRevision = 4L
        )
        val taken = local.applyTo(fresh)
        assertEquals(local, taken.toSyncedSettings(local.sizeLevel))
        assertEquals(fresh.queueSyncEndpoint, taken.queueSyncEndpoint)
        assertEquals(fresh.queueSyncToken, taken.queueSyncToken)
        assertEquals(fresh.syncMode, taken.syncMode)
        assertEquals(fresh.businessHours, taken.businessHours)
        assertEquals(4L, taken.managementPolicyRevision)
    }

    @Test
    fun settingsThisVersionCannotReadCompletelyAreNotTakenOverHalf() {
        val newer = local.toJson().put("format", 2)
        assertNull(parseSyncedSettings(newer))
        val missing = local.toJson().apply { remove("queue_rules") }
        assertNull(parseSyncedSettings(missing))
        val brokenPair = local.toJson().apply {
            getJSONObject("paired_machine_queue_settings").getJSONArray("pairs").getJSONArray(0)
                .put(1, "9".repeat(32))
        }
        assertNull(parseSyncedSettings(brokenPair))
        val keptNewer = parseKeptSettings(
            JSONObject().put("revision", 3).put("updated_at", 1L).put("terminal_name", JSONObject.NULL)
                .put("settings", newer)
        )!!
        assertTrue(keptNewer.fromNewerTerminal)
        assertNull(keptNewer.terminalName)
        assertEquals(SettingsSyncStep.Unreadable(keptNewer), step(base(2), keptNewer))
    }

    @Test
    fun theFirstTerminalUploadsItsSettings() {
        assertEquals(SettingsSyncStep.Upload(0L), step(null, null))
        // The server lost its copy: nothing is given up by saving again.
        assertEquals(SettingsSyncStep.Upload(0L), step(base(4), null, changedHere = false))
    }

    @Test
    fun aTerminalNobodyHasSetUpSavesNothing() {
        // Otherwise it would be “the server's settings” by the time the real terminal connects.
        assertEquals(SettingsSyncStep.NothingToSave, step(null, null, factory))
        assertEquals(SettingsSyncStep.NothingToSave, step(null, null, factory.copy(sizeLevel = 4)))
        assertTrue(factory.isFactorySettings())
        assertFalse(local.isFactorySettings())
    }

    @Test
    fun settingsTheServerCannotReadAreLeftAlone() {
        val unreadable = kept(5, null)
        assertEquals(SettingsSyncStep.Unreadable(unreadable), step(base(4), unreadable))
        assertEquals(SettingsSyncStep.Unreadable(unreadable), step(null, unreadable))
    }

    @Test
    fun aDifferenceNobodySavedIsNotPassedOn() {
        // The stored settings were lost or damaged, and the app started with others.
        val changed = local.copy(showCommonPlayPreview = true)
        assertEquals(SettingsSyncStep.Ask(kept(3)), step(base(3), kept(3), changed, changedHere = false))
        // Reset to the factory settings, whatever was marked before.
        assertEquals(SettingsSyncStep.Ask(kept(3)), step(base(3), kept(3), factory, changedHere = true))
    }

    @Test
    fun theServersSettingsAreNeverReplacedWithoutASavedChangeOrAnAnswer() {
        // Every situation: a replacement on its own happens only for a change saved on this
        // terminal, made from exactly the settings the server still has.
        val other = local.copy(sizeLevel = 4)
        val third = local.copy(allowOnlineRegistration = !local.allowOnlineRegistration)
        val bases = listOf(null) + listOf(local, other, factory).flatMap { settings ->
            listOf(1L, 2L, 3L).flatMap { revision ->
                listOf(base(revision, settings), base(revision, settings, "22222222-2222-4222-8222-222222222222"))
            }
        }
        val remotes = listOf(local, other, third, factory, null).map { kept(2, it) } +
            kept(2, null, fromNewerTerminal = true)
        for (base in bases) for (remote in remotes) for (now in listOf(local, other, third, factory)) {
            for (changedHere in listOf(false, true)) {
                val step = decideSettingsSync(venue, base, now, remote, changedHere)
                if (step is SettingsSyncStep.Upload) {
                    assertTrue(changedHere)
                    assertFalse(now.isFactorySettings())
                    assertEquals(2L, step.expectedRevision)
                    assertEquals(2L, base!!.revision)
                    assertEquals(venue, base.venueId)
                    assertNotEquals(null, remote.settings)
                }
                if (step is SettingsSyncStep.Adopt) {
                    assertEquals(now, base!!.settings)
                    assertTrue(remote.revision > base.revision)
                }
            }
        }
    }

    @Test
    fun whatDiffersIsNamed() {
        assertEquals(emptyList<SettingsDifference>(), settingsDifferences(local, local))
        val here = local.copy(
            allowDeferOneRound = true,
            sizeLevel = 0,
            machineConfigurations = local.machineConfigurations +
                (MachineId.C to local.machineConfigurations.getValue(MachineId.C).copy(soloRoundMinutes = 12))
        )
        assertEquals(
            listOf(
                SettingsDifference("机台 C 单人一轮计划时间", "9 分钟", "12 分钟"),
                SettingsDifference("允许暂缓一次", "不允许", "允许"),
                SettingsDifference("界面大小", "107%", "100%")
            ),
            settingsDifferences(local, here)
        )
        assertEquals(SettingsDifference("机台数量", "3 台", "2 台"), settingsDifferences(local, factory).first())
        // Other machines behind the same letters still show as a difference.
        val swapped = local.copy(
            machineStableIds = local.machineStableIds + (MachineId.C to "9".repeat(32))
        )
        assertEquals(1, settingsDifferences(local, swapped).size)
    }

    @Test
    fun aNewOrResetTerminalAsksInsteadOfOverwriting() {
        val remote = kept(3)
        assertEquals(SettingsSyncStep.Ask(remote), step(null, remote, factory))
        // What was agreed with another venue says nothing about this one.
        assertEquals(
            SettingsSyncStep.Ask(remote),
            step(base(3, factory, "22222222-2222-4222-8222-222222222222"), remote, factory)
        )
        assertEquals(SettingsSyncStep.Remember(3L), step(null, remote, local))
    }

    @Test
    fun aChangeOnThisTerminalIsUploadedAndOneElsewhereTakenOver() {
        val changed = local.copy(showCommonPlayPreview = true)
        assertNotEquals(local, changed)
        assertEquals(SettingsSyncStep.UpToDate, step(base(3), kept(3)))
        assertEquals(SettingsSyncStep.Upload(3L), step(base(3), kept(3), changed))
        val remote = kept(4, changed)
        assertEquals(SettingsSyncStep.Adopt(remote), step(base(3), remote))
        // Changed alike on both sides.
        assertEquals(SettingsSyncStep.Remember(4L), step(base(3), remote, changed))
    }

    @Test
    fun changesOnBothSidesAreForThePersonAtTheTerminal() {
        val here = local.copy(sizeLevel = 4)
        val there = kept(4, local.copy(showCommonPlayPreview = true))
        assertEquals(SettingsSyncStep.Ask(there), step(base(3), there, here))
    }

    @Test
    fun aServerPutBackToAnOlderBackupAsksRatherThanTakingOverSilently() {
        val older = kept(2, local.copy(sizeLevel = 1))
        assertEquals(SettingsSyncStep.Ask(older), step(base(5), older))
    }

    @Test
    fun theSameSettingsWrittenDifferentlyByTheServerAreNotUploadedForever() {
        // The server kept another spelling of what this terminal sent: same number, so agreed.
        val spelled = kept(3, local.copy(sizeLevel = 9))
        assertEquals(SettingsSyncStep.UpToDate, step(base(3), spelled))
        assertEquals(SettingsSyncStep.UpToDate, step(base(3), spelled, changedHere = false))
    }

    @Test
    fun theServersAnswersAreToldApart() {
        val keptJson = JSONObject().put("revision", 2).put("updated_at", 5L)
            .put("terminal_name", "入口终端").put("settings", local.toJson())
        fun answer(code: Int, payload: JSONObject) = parseSyncedSettingsResponse(code, payload.toString())
        assertEquals(
            SyncedSettingsResult.Success(KeptSettings(2, 5L, "入口终端", local)),
            answer(200, JSONObject().put("ok", true).put("kept", keptJson))
        )
        assertEquals(
            SyncedSettingsResult.Success(null),
            answer(200, JSONObject().put("ok", true).put("kept", JSONObject.NULL))
        )
        assertEquals(
            SyncedSettingsResult.Changed(KeptSettings(2, 5L, "入口终端", local)),
            answer(409, JSONObject().put("code", "SETTINGS_CHANGED").put("kept", keptJson))
        )
        assertEquals(
            SyncedSettingsResult.Changed(KeptSettings(2, 5L, null, null)),
            answer(
                409,
                JSONObject().put("code", "SETTINGS_UNREADABLE").put(
                    "kept",
                    JSONObject().put("revision", 2).put("updated_at", 5L)
                        .put("terminal_name", JSONObject.NULL).put("settings", JSONObject.NULL)
                )
            )
        )
        assertEquals(
            SyncedSettingsResult.NotSyncingTerminal,
            answer(409, JSONObject().put("code", "NOT_SYNCING_TERMINAL").put("kept", keptJson))
        )
        assertEquals(SyncedSettingsResult.UnsupportedServer, answer(404, JSONObject()))
        assertEquals(
            SyncedSettingsResult.UnsupportedServer,
            answer(400, JSONObject().put("code", "UNSUPPORTED_SETTINGS"))
        )
        assertEquals(
            SyncedSettingsResult.Failure("此终端未获准同步。"),
            answer(403, JSONObject().put("error", "此终端未获准同步。"))
        )
        assertEquals(
            SyncedSettingsResult.Failure("机厅不符", venueMismatch = true),
            answer(409, JSONObject().put("error", "机厅不符").put("code", "VENUE_MISMATCH"))
        )
        assertTrue(parseSyncedSettingsResponse(200, "<html>") is SyncedSettingsResult.Failure)
    }
}
