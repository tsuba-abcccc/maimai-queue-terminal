package com.abcccc.maimaiqueue

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PairedMachineQueueNoticesTest {
    @Test
    fun noRegistrationAffectedMeansNoNotice() {
        assertNull(pairedMachinePlaceGivenUpNotice(emptyList(), "调整", "机台 B"))
    }

    @Test
    fun oneRegistrationIsNamed() {
        assertEquals(
            "“小明”已允许系统在当前机台和 机台 B 之间安排登记。" +
                "调整后，这份登记游玩一轮之前，不会被安排到另一机台。",
            pairedMachinePlaceGivenUpNotice(listOf("小明"), "调整", "机台 B")
        )
    }

    @Test
    fun longListsAreShortenedLikeTheOtherConfirmations() {
        assertEquals(
            "“甲”、“乙”、“丙”等 4 份登记已允许系统在当前机台和 机台 B 之间安排登记。" +
                "撤回后，这些登记游玩一轮之前，不会被安排到另一机台。",
            pairedMachinePlaceGivenUpNotice(listOf("甲", "乙", "丙", "丁"), "撤回", "机台 B")
        )
    }

    @Test
    fun tickBoxAndItsStatusFollowTheApprovedWording() {
        assertEquals(
            "允许系统在当前机台和 机台 B 之间安排登记",
            pairedMachineArrangementLabel("机台 B")
        )
        assertEquals(
            "开启后，这份登记将在符合条件时自动转至能够更早安排游玩的机台。" +
                "这份登记游玩一轮之前，不会被安排到另一机台。",
            PAIRED_MACHINE_ARRANGEMENT_STARTS_LATER_HINT
        )
        assertEquals(
            "已允许系统在当前机台和 机台 B 之间安排登记。" +
                "机台 B 能够更早安排这份登记游玩时，其等待顺序中会显示预览。" +
                "可以在“更改游玩偏好”中取消。",
            pairedMachineArrangementStatus("机台 B", waitsForNextRound = false)
        )
        assertEquals(
            "已允许系统在当前机台和 机台 B 之间安排登记。" +
                "这份登记游玩一轮之前，不会被安排到另一机台。" +
                "可以在“更改游玩偏好”中取消。",
            pairedMachineArrangementStatus("机台 B", waitsForNextRound = true)
        )
        assertEquals("5 秒后可以关闭", pairedMachineArrangementCountdown(5))
    }

    @Test
    fun statusLineSaysWhenTheRegistrationMayBeMoved() {
        val allowed = "已允许系统在当前机台和 机台 B 之间安排登记。"
        val cancel = "可以在“更改游玩偏好”中取消。"
        assertEquals(
            allowed + "机台 B 的等待顺序中已显示这份登记的预览，最早 14:32 之后，" +
                "这份登记可能自动转至 机台 B，请合理安排时间。" + cancel,
            pairedMachineArrangementStatus(
                "机台 B",
                waitsForNextRound = false,
                announcement = PairedMachineArrangementAnnouncement.NotBefore("14:32")
            )
        )
        assertEquals(
            allowed + "机台 B 的等待顺序中已显示这份登记的预览，" +
                "这份登记随时可能自动转至 机台 B，请合理安排时间。" + cancel,
            pairedMachineArrangementStatus(
                "机台 B",
                waitsForNextRound = false,
                announcement = PairedMachineArrangementAnnouncement.AnyMoment
            )
        )
        // While a round runs unusually long nothing is arranged, so no time is promised; the
        // preview stays shown and says why (maintainer, 2026-11-28).
        assertEquals(
            allowed + "机台 B 的等待顺序中已显示这份登记的预览。" +
                "其中一台机台本轮游玩时间较长，系统暂停在两台机台之间安排登记，恢复后继续计时。" + cancel,
            pairedMachineArrangementStatus(
                "机台 B",
                waitsForNextRound = false,
                announcement = PairedMachineArrangementAnnouncement.Held
            )
        )
    }

    @Test
    fun announcedRegistrationSaysSoOnItsOwnEntry() {
        // On the queue screen this line stands in place of the play preference.
        assertEquals("可能转至 机台 B", pairedMachineArrangementTileNotice("机台 B"))

        // In the registration's menu the sentence about the move is the part set in colour.
        val announced = pairedMachineArrangementStatusText(
            "机台 B",
            waitsForNextRound = false,
            announcement = PairedMachineArrangementAnnouncement.NotBefore("14:32")
        )
        assertEquals("已允许系统在当前机台和 机台 B 之间安排登记。", announced.before)
        assertEquals(
            "机台 B 的等待顺序中已显示这份登记的预览，最早 14:32 之后，" +
                "这份登记可能自动转至 机台 B，请合理安排时间。",
            announced.highlighted
        )
        assertEquals("可以在“更改游玩偏好”中取消。", announced.after)
        assertEquals(
            announced.plain,
            pairedMachineArrangementStatus(
                "机台 B",
                waitsForNextRound = false,
                announcement = PairedMachineArrangementAnnouncement.NotBefore("14:32")
            )
        )

        // Where the other machine shows the preview, its position is named (2026-11-25).
        assertEquals("可能转至 B1", pairedMachineArrangementTileNotice("B1"))
        assertEquals(
            "机台 B 的位置 B1 已显示这份登记的预览，最早 14:32 之后，" +
                "这份登记可能自动转至该位置，请合理安排时间。",
            pairedMachineArrangementAnnouncementSentence(
                "机台 B",
                PairedMachineArrangementAnnouncement.NotBefore("14:32"),
                previewPosition = "B1"
            )
        )
        assertEquals(
            "机台 B 的位置 B1 已显示这份登记的预览，这份登记随时可能自动转至该位置，请合理安排时间。",
            pairedMachineArrangementAnnouncementSentence(
                "机台 B",
                PairedMachineArrangementAnnouncement.AnyMoment,
                previewPosition = "B1"
            )
        )

        // Nothing is announced: nothing is set in colour.
        assertNull(pairedMachineArrangementStatusText("机台 B", waitsForNextRound = false).highlighted)
        assertNull(pairedMachineArrangementAnnouncementSentence("机台 B", null))
        // A registration that stays at its machine until it has played is not announced.
        assertNull(
            pairedMachineArrangementStatusText(
                "机台 B",
                waitsForNextRound = true,
                announcement = PairedMachineArrangementAnnouncement.AnyMoment
            ).highlighted
        )
    }

    @Test
    fun explanationNamesTheFeatureAndCoversTheAnnouncementRules() {
        assertEquals("自动在两台机台之间安排登记", PAIRED_MACHINE_ARRANGEMENT_DETAILS_TITLE)
        assertEquals(12L, PAIRED_MACHINE_ARRANGEMENT_LEAD_MINUTES)
        val paragraphs = pairedMachineArrangementDetails("机台 B")
        assertEquals(7, paragraphs.size)
        assertEquals(
            "机台 B 能够更早安排这份登记游玩时，其等待顺序中会显示预览。" +
                "预览持续显示至少 12 分钟后，登记才会自动转至 机台 B 并进入游玩位置。",
            paragraphs[1].text
        )
        assertTrue("提醒玩家合理安排时间", paragraphs[2].text.endsWith("合理安排时间。"))
        assertEquals(
            "自动转至 机台 B 后未到场时，登记会回到当前机台原来的等待顺序，" +
                "未到场记录不会增加，这项选择同时取消。",
            paragraphs[3].text
        )
        assertEquals(3, paragraphs[5].items.size)
        (paragraphs.map { it.text } + paragraphs.flatMap { it.items }).forEach { text ->
            assertTrue(text, text.endsWith("。") || text.endsWith("："))
        }
        // The internal limits of the rules are not named to players.
        val everything = paragraphs.joinToString("") { it.text + it.items.joinToString("") }
        listOf("3 分钟", "1 分钟", "5 分钟", "20 分钟").forEach { limit ->
            assertFalse(limit, everything.contains(limit))
        }
    }

    @Test
    fun previewDialogTellsThisRegistrationsCase() {
        // Approved mockup, 2026-11-28 (arrival-preview-mockup.html, 甲).
        assertEquals(
            "这份登记在 左侧·机台 A 排队。右侧·机台 B 能够更早安排这份登记游玩，因此在此显示预览。",
            pairedPreviewIntro("左侧·机台 A", "右侧·机台 B")
        )
        assertEquals("目前排队", PAIRED_PREVIEW_HOME_LABEL)
        assertEquals("可能转至", PAIRED_PREVIEW_DESTINATION_LABEL)
        assertEquals("自动转至", PAIRED_PREVIEW_MOVE_SECTION)
        assertEquals("查看这份登记", PAIRED_PREVIEW_OPEN_REGISTRATION)
        assertEquals("预计与“幸运的星星”共同游玩", pairedPreviewPartnerLine("幸运的星星"))
        assertEquals(
            "最早 15:19 之后，这份登记可能自动转至位置 B1。",
            pairedPreviewMoveSentence("B1", PairedMachineArrangementAnnouncement.NotBefore("15:19"))
        )
        assertEquals(
            "这份登记随时可能自动转至位置 B1。",
            pairedPreviewMoveSentence("B1", PairedMachineArrangementAnnouncement.AnyMoment)
        )
        // Not timed yet: the rule without a time.
        assertEquals(
            "预览持续显示至少 12 分钟后，这份登记才会自动转至位置 B1。",
            pairedPreviewMoveSentence("B1", null)
        )
        // Paused: why nothing is arranged for now; the bar ends in 已暂停计时.
        assertEquals(
            "其中一台机台本轮游玩时间较长，系统暂停在两台机台之间安排登记；" +
                "恢复后继续计时，满 12 分钟后这份登记才可能自动转至位置 B1。",
            pairedPreviewMoveSentence("B1", PairedMachineArrangementAnnouncement.Held)
        )
        assertEquals("已暂停计时", PAIRED_PREVIEW_PAUSED_END_LABEL)
        assertEquals("15:07 开始显示预览", pairedPreviewStartLabel("15:07"))
        assertEquals("刚刚开始显示预览", pairedPreviewStartLabel(null))
        assertEquals(
            "这份登记不会排到 右侧·机台 B 上比它更早开始等待的登记前面。" +
                "预览不会改变真实的等待顺序；等待顺序变化后，预览可能移至其他位置或消失。",
            pairedPreviewFootnote("右侧·机台 B")
        )
        // The old fixed sentences are gone.
        val everything = pairedPreviewIntro("机台 A", "机台 B") + pairedPreviewFootnote("机台 B")
        assertFalse(everything.contains("预览不会改变真实队列"))
        assertFalse(everything.contains("你") || everything.contains("您"))
    }

    @Test
    fun previewProgressRunsFromTheStartToTheEarliestMove() {
        val minute = 60_000L
        assertEquals(0f, pairedPreviewProgress(0L, 12 * minute, 0L), 0.0001f)
        assertEquals(4f / 12f, pairedPreviewProgress(0L, 12 * minute, 4 * minute), 0.0001f)
        assertEquals(1f, pairedPreviewProgress(0L, 12 * minute, 20 * minute), 0.0001f)
        assertEquals(0f, pairedPreviewProgress(5 * minute, 17 * minute, 0L), 0.0001f)
    }

    @Test
    fun previewCardsShowTheirWaitsOnlyWhenTheyAgreeWithThePreview() {
        assertEquals(
            PairedPreviewWaits("约 28 分钟后可以游玩", "约 8 分钟后可以游玩"),
            pairedPreviewWaits(ShownWait(28L, false), ShownWait(8L, false), pending = false)
        )
        assertEquals(
            PairedPreviewWaits("约 20 分钟后可以游玩", "预计很快可以游玩"),
            pairedPreviewWaits(ShownWait(20L, false), ShownWait(0L, false), pending = false)
        )
        assertEquals(
            PairedPreviewWaits("最快约 25 分钟后可以游玩", "最快约 9 分钟后可以游玩"),
            pairedPreviewWaits(ShownWait(25L, true), ShownWait(9L, true), pending = false)
        )
        // Rounded to the same minutes, the other machine later, or unknown: positions only.
        assertEquals(PairedPreviewWaits(null, null), pairedPreviewWaits(ShownWait(12L, false), ShownWait(12L, false), false))
        assertEquals(PairedPreviewWaits(null, null), pairedPreviewWaits(ShownWait(10L, false), ShownWait(14L, false), false))
        assertEquals(PairedPreviewWaits(null, null), pairedPreviewWaits(null, ShownWait(8L, false), false))
        // Being worked out: 正在估算 on both, never an old value.
        assertEquals(
            PairedPreviewWaits("正在估算", "正在估算"),
            pairedPreviewWaits(ShownWait(28L, false), ShownWait(8L, false), pending = true)
        )
    }

    @Test
    fun transferByHandSaysWhatBecomesOfTheChoice() {
        assertNull(
            pairedMachineTransferNotice(emptyList(), "机台 A", "机台 B", true, "机台 B")
        )
        assertEquals(
            "“小明”已允许系统在 机台 A 和 机台 B 之间安排登记。" +
                "登记留在 机台 A 排队时，也可能被更早安排到 机台 B 游玩；" +
                "转至 机台 B 后，只能加入其队尾。",
            pairedMachineTransferNotice(listOf("小明"), "机台 A", "机台 B", true, "机台 B")
        )
        assertEquals(
            "“小明”已允许系统在 机台 A 和 机台 B 之间安排登记。" +
                "转至 机台 C 后，将取消系统在 机台 A 和 机台 B 之间的安排。",
            pairedMachineTransferNotice(listOf("小明"), "机台 A", "机台 B", false, "机台 C")
        )
    }

    @Test
    fun noShowOfAnArrangedRegistrationHasOneOutcome() {
        assertEquals("确认未到场？", PAIRED_MACHINE_ARRIVAL_NO_SHOW_TITLE)
        assertEquals("确认回到 机台 A", pairedMachineArrivalNoShowConfirmLabel("机台 A"))
        assertEquals(
            "“小明”已自动转至 机台 B。确认后，这份登记将回到 机台 A 原来的等待顺序，" +
                "未到场记录不会增加；系统在 机台 A 和 机台 B 之间的安排同时取消，" +
                "需要时可以在“更改游玩偏好”中重新开启。",
            pairedMachineArrivalNoShowDetail("“小明”", false, "机台 B", "机台 A")
        )
        assertEquals(
            "“小明”已自动转至 机台 B，不按所选方式处理：" +
                "登记会回到 机台 A 原来的等待顺序，未到场记录不会增加，系统在两台机台之间的安排同时取消。",
            pairedMachineArrivalNoShowMixedNotice("“小明”", "机台 B", "机台 A")
        )
    }

    /**
     * Nothing that players or staff read may describe this as queueing at two machines; the
     * maintainer settled the vocabulary in docs/copywriting-guide.md. The check reads the
     * sources, because most of the text lives in screens that unit tests cannot render.
     */
    @Test
    fun noScreenTextSpeaksOfQueueingAtTwoMachines() {
        val sources = File("src/main/java/com/abcccc/maimaiqueue")
        assertTrue("找不到源文件目录：${sources.absolutePath}", sources.isDirectory)
        val banned = listOf(
            Regex("同时在[^\"，。]{0,24}排队"),
            Regex("同时排队"),
            Regex("系统安排[^登这]"),
            Regex("保留(一个)?位置"),
            // After 允许 the sentence names who arranges: 允许系统在……之间安排.
            Regex("允许在(两台|一对)机台之间")
        )
        val literal = Regex("\"((?:[^\"\\\\]|\\\\.)*)\"")
        val offences = sources.listFiles { file -> file.extension == "kt" }.orEmpty()
            .flatMap { file ->
                file.readLines().mapIndexedNotNull { index, line ->
                    val trimmed = line.trimStart()
                    if (trimmed.startsWith("//") || trimmed.startsWith("*") || trimmed.startsWith("/*")) {
                        return@mapIndexedNotNull null
                    }
                    literal.findAll(line)
                        .map { it.groupValues[1] }
                        .firstOrNull { text -> banned.any { it.containsMatchIn(text) } }
                        ?.let { "${file.name}:${index + 1} $it" }
                }
            }
        assertTrue(offences.joinToString("\n"), offences.isEmpty())
        assertFalse(sources.listFiles().isNullOrEmpty())
    }

    @Test
    fun aPausedAnnouncementStaysOnTheTile() {
        val allowed = Registration(
            key = 1,
            displayId = "小明",
            preference = PlayPreference.OPEN_TO_JOIN,
            alsoQueuesAtPairedMachine = true
        )
        assertTrue(announcesPairedArrangement(allowed, PairedArrangementRecord(previewSinceMillis = 1_000L)))
        // The other machine keeps showing the preview while the count is paused, so the tile
        // keeps naming its position (maintainer, 2026-11-28, U4).
        assertTrue(
            announcesPairedArrangement(
                allowed,
                PairedArrangementRecord(previewSinceMillis = 1_000L, previewPausedAtMillis = 2_000L)
            )
        )
        assertEquals("暂停安排", PAIRED_PREVIEW_PAUSED_TILE_STATE)
        assertFalse(announcesPairedArrangement(allowed, PairedArrangementRecord()))
        assertFalse(announcesPairedArrangement(allowed, null))
        assertFalse(
            announcesPairedArrangement(
                allowed.copy(alsoQueuesAtPairedMachine = false),
                PairedArrangementRecord(previewSinceMillis = 1_000L)
            )
        )
    }
}
