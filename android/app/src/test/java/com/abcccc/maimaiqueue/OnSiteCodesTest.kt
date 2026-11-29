package com.abcccc.maimaiqueue

import org.junit.Assert.assertEquals
import org.junit.Test

class OnSiteCodesTest {
    // The same values as cloud-server/app.py (on_site_code_key, on_site_code_signature) gives.
    private val token = "t".repeat(40)

    @Test
    fun theKeyAndSignatureAreTheServers() {
        val key = OnSiteCodes.key(token)
        assertEquals(
            "1058e279bf7be4f291f962d35fbbc4dcd30d789ff9ca02128f9164016ddb3258",
            key.joinToString("") { "%02x".format(it) }
        )
        assertEquals("5ZtSLLSm169DbrcW", OnSiteCodes.signature(key, "terminal-1", 29_933_333L, null))
        assertEquals("cVenOjFP1EeQxxml", OnSiteCodes.signature(key, "terminal-1", 29_933_333L, "A"))
    }

    @Test
    fun theLinkNamesTheMinuteAndTheMachine() {
        val codes = OnSiteCodes("https://queue.example.test/queue-status", OnSiteCodes.key(token), "terminal-1", 60_000L, 0L)
        assertEquals(
            "https://queue.example.test/queue-status?on_site=29933333.5ZtSLLSm169DbrcW",
            codes.link(29_933_333L, null)
        )
        assertEquals(
            "https://queue.example.test/queue-status?on_site=29933333.cVenOjFP1EeQxxml&machine=A",
            codes.link(29_933_333L, MachineId.A)
        )
    }

    @Test
    fun theMinutesAreTheServers() {
        // The tablet is 90 seconds behind the server.
        val codes = OnSiteCodes("https://x.test/", OnSiteCodes.key(token), "terminal-1", 60_000L, 90_000L)
        assertEquals(2L, codes.step(30_000L))
        assertEquals(60_000L, codes.millisUntilNextStep(30_000L))
        assertEquals(1L, codes.millisUntilNextStep(89_999L))
    }
}
