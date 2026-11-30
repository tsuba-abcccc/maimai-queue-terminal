package com.abcccc.maimaiqueue

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class VersionListTest {
    private fun parse(raw: String) = parseVersionList(raw) { "11/28 16:00" }

    @Test
    fun showsTheFourRowsOfTheApprovedMockup() {
        val list = parse(
            """
            {"published": {"enabled": true, "checked_at": 1795850000000, "failed": false},
             "components": [
              {"key": "terminal", "name": "现场终端", "available": true, "status": "UPDATE_AVAILABLE",
               "notice": "可在现场终端的“应用详情”中点击“检查更新”安装。",
               "current": {"version": "1.0.1", "build": 75, "reported_at": 1795850100000},
               "offered": {"version": "1.0.2", "build": 76},
               "published": {"version": "1.0.2", "build": 76}},
              {"key": "server", "name": "服务端", "available": true, "status": "LATEST",
               "current": {"version": "1.0.2"}, "published": {"version": "1.0.2"}},
              {"key": "website", "name": "网页端", "available": true, "status": "PROJECT_UPDATE",
               "current": {"version": "1.0.1"}, "published": {"version": "1.0.2"}},
              {"key": "bot", "name": "QQ Bot", "available": false, "status": "UNAVAILABLE",
               "notice": "QQ Bot 正在重构，将随新版本恢复。", "current": null, "published": null}
            ]}
            """.trimIndent()
        )

        assertEquals("项目最新版本查询于 11/28 16:00。", list.caption)
        assertEquals(listOf("现场终端", "服务端", "网页端", "QQ Bot"), list.rows.map { it.name })
        val terminal = list.rows[0]
        assertEquals("有新版本" to VersionTone.ATTENTION, terminal.statusLabel to terminal.tone)
        assertEquals(
            listOf(
                VersionLine("当前版本", "1.0.1（构建 75）"),
                VersionLine("可安装版本", "1.0.2（构建 76）"),
                VersionLine("项目最新版本", "1.0.2（构建 76）"),
                VersionLine("最后上报", "11/28 16:00")
            ),
            terminal.lines
        )
        assertEquals("已是最新版本", list.rows[1].statusLabel)
        assertEquals("项目已发布新版本", list.rows[2].statusLabel)
        val bot = list.rows[3]
        assertEquals("暂时不可用", bot.statusLabel)
        assertEquals(emptyList<VersionLine>(), bot.lines)
        assertEquals("QQ Bot 正在重构，将随新版本恢复。", bot.notice)
    }

    @Test
    fun leavesOutTheInstallableVersionWhenItIsWhatRuns() {
        val list = parse(
            """
            {"published": {"enabled": true, "checked_at": null, "failed": true},
             "components": [
              {"key": "terminal", "name": "现场终端", "available": true, "status": "UNKNOWN",
               "current": {"version": "1.0.1", "build": 75},
               "offered": {"version": "1.0.1", "build": 75}, "published": null}
            ]}
            """.trimIndent()
        )

        assertEquals("暂时无法查询项目最新版本，以下只显示机厅当前的版本。", list.caption)
        assertEquals(listOf(VersionLine("当前版本", "1.0.1（构建 75）")), list.rows[0].lines)
        assertEquals("暂时无法确认", list.rows[0].statusLabel)
        assertNull(list.rows[0].notice)
    }

    @Test
    fun saysWhenTheVenueDoesNotAskForTheProjectRelease() {
        val list = parse("""{"published": {"enabled": false}, "components": []}""")

        assertEquals("机厅未开启项目最新版本查询，以下只显示机厅当前的版本。", list.caption)
    }

    @Test
    fun theTerminalShowsOneLinePerPart() {
        val list = parse(
            """
            {"published": {"enabled": true, "checked_at": 1795850000000, "failed": false},
             "components": [
              {"key": "terminal", "name": "现场终端", "available": true, "status": "AHEAD",
               "current": {"version": "1.0.2", "build": 79}, "published": {"version": "1.0.2", "build": 76}},
              {"key": "mobile", "name": "移动端", "available": false, "status": "UNAVAILABLE",
               "notice": "这个机厅尚未提供移动端安装包。", "current": null, "published": null},
              {"key": "server", "name": "服务端", "available": true, "status": "LATEST",
               "current": {"version": "1.1.0"}, "published": {"version": "1.1.0"}},
              {"key": "website", "name": "网页端", "available": true, "status": "PROJECT_UPDATE",
               "current": {"version": "1.0.2"}, "published": {"version": "1.1.0"}}
            ]}
            """.trimIndent()
        )
        assertEquals(
            listOf(
                "现场终端" to "1.0.2（构建 79）·高于公开版本",
                "移动端" to "暂时不可用",
                "服务端" to "1.1.0",
                "网页端" to "1.0.2·项目已发布新版本"
            ),
            list.rows.map { it.name to it.summary() }
        )
    }
}
