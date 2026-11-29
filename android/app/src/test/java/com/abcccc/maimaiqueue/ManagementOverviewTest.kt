package com.abcccc.maimaiqueue

import org.junit.Assert.assertEquals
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
}
