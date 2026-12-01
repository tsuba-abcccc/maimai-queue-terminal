package com.abcccc.maimaiqueue

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ManagementOverviewTest {
    @Test
    fun aVenueWithoutANameIsShownAsUnnamed() {
        // The server sends "name": null until the venue name is filled in.
        assertEquals("未命名机厅", parseOverview("""{"venue": {"name": null}}""").venueName)
        assertEquals("未命名机厅", parseOverview("""{"venue": {}}""").venueName)
        assertEquals("未命名机厅", parseOverview("""{"venue": {"name": "  "}}""").venueName)
    }

    @Test
    fun aNamedVenueKeepsItsName() {
        assertEquals("滨海店", parseOverview("""{"venue": {"name": "滨海店"}}""").venueName)
    }

    @Test
    fun aTestSyncIsToldWithWhatItMeansForTheVenuesTerminal() {
        assertNull(parseOverview("""{"venue": {}}""").testSession)
        assertNull(parseOverview("""{"venue": {}, "test_session": null}""").testSession)
        val other = parseOverview("""{"venue": {}, "test_session": {"started_at": 1, "this_terminal": false}}""").testSession
        assertEquals("测试同步中。这里显示正式数据，网页端和移动端正在显示测试数据。", other?.notice)
        val own = parseOverview("""{"venue": {}, "test_session": {"started_at": 1, "this_terminal": true}}""").testSession
        assertEquals(true, own?.notice?.endsWith("现场终端正在测试，测试结束后才能处理这里的操作。"))
    }
}
