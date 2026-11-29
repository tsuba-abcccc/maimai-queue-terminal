package com.abcccc.maimaiqueue.player.app.data

import org.junit.Assert.assertEquals
import org.junit.Test

class VenueAddressesTest {
    @Test
    fun putsHttpsInFrontWhenNoSchemeIsGiven() {
        assertEquals("https://queue.example.com", VenueAddresses.normalize("queue.example.com"))
        assertEquals("https://queue.example.com:8443/q", VenueAddresses.normalize("  queue.example.com:8443/q "))
    }

    @Test
    fun turnsHttpIntoHttps() {
        assertEquals("https://queue.example.com", VenueAddresses.normalize("http://queue.example.com"))
        assertEquals("https://queue.example.com", VenueAddresses.normalize("HTTP://queue.example.com"))
        assertEquals("https://queue.example.com", VenueAddresses.normalize("HTTPS://queue.example.com"))
    }

    @Test
    fun turnsFullWidthColonsIntoHalfWidthOnes() {
        assertEquals("https://queue.example.com", VenueAddresses.normalize("https：//queue.example.com"))
        assertEquals("https://queue.example.com", VenueAddresses.normalize("http：//queue.example.com"))
        assertEquals("https://queue.example.com:8443", VenueAddresses.normalize("queue.example.com：8443"))
    }

    @Test
    fun keepsHttpForThisComputerOnlyInDebugBuilds() {
        assertEquals("http://localhost:8791", VenueAddresses.normalize("http://localhost:8791", keepLocalHttp = true))
        assertEquals("https://localhost:8791", VenueAddresses.normalize("http://localhost:8791"))
        assertEquals("https://queue.example.com", VenueAddresses.normalize("http://queue.example.com", keepLocalHttp = true))
        // A test server on one's own network (测试包).
        assertEquals("http://192.168.1.20:8080", VenueAddresses.normalize("http://192.168.1.20:8080", keepLocalHttp = true))
        assertEquals("http://10.0.0.5", VenueAddresses.normalize("http://10.0.0.5", keepLocalHttp = true))
        assertEquals("http://172.20.3.4", VenueAddresses.normalize("http://172.20.3.4", keepLocalHttp = true))
        assertEquals("https://172.32.3.4", VenueAddresses.normalize("http://172.32.3.4", keepLocalHttp = true))
        assertEquals("https://192.168.1.20:8080", VenueAddresses.normalize("http://192.168.1.20:8080"))
    }

    @Test
    fun leavesEmptyTextAndOtherSchemesAlone() {
        assertEquals("", VenueAddresses.normalize("   "))
        assertEquals("ftp://queue.example.com", VenueAddresses.normalize("ftp://queue.example.com"))
    }
}
