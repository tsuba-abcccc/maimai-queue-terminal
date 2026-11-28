package com.abcccc.maimaiqueue

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TerminalUpdateDirectoryTest {
    @Test fun usesVenueOriginWithoutSyncPathOrQuery() {
        assertEquals("https://venue.example:8443/terminal-updates/",
            terminalUpdateDirectory("https://venue.example:8443/api/queue-status?key=test")?.toString())
    }

    @Test fun rejectsMissingInsecureOrCredentialBearingAddress() {
        listOf("", "http://venue.example", "https://user@venue.example", "https:///api").forEach {
            assertNull(terminalUpdateDirectory(it))
        }
    }
}
