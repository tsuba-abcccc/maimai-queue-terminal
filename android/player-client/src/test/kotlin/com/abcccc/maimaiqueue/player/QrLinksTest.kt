package com.abcccc.maimaiqueue.player

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class QrLinksTest {
    private val token = "Ab3_-".repeat(8)

    @Test
    fun readsTheThreeLinksOfTheTerminal() {
        assertEquals(
            QrLink(QrLinkKind.MOBILE_REGISTRATION, token, "https://q.example.com?mobile_registration=$token", "https://q.example.com"),
            QrLinks.parse("https://q.example.com?mobile_registration=$token")
        )
        assertEquals(
            QrLinkKind.PROFILE_CREATION,
            QrLinks.parse("https://q.example.com/queue-status/?player_profile_creation=$token")?.kind
        )
        val binding = QrLinks.parse("  https://Q.Example.com:443/?a=1&account_binding=$token#x \n")
        assertEquals(QrLinkKind.ACCOUNT_BINDING, binding?.kind)
        assertEquals("https://q.example.com", binding?.serverOrigin)
    }

    @Test
    fun readsTheOnSiteCodeWithOrWithoutAMachine() {
        val home = QrLinks.parse("https://q.example.com/queue-status?on_site=29933044.4VNhi1iTzGFXnBk1")
        assertEquals(QrLinkKind.ON_SITE, home?.kind)
        assertEquals("29933044.4VNhi1iTzGFXnBk1", home?.token)
        assertNull(home?.machineId)
        val step2 = QrLinks.parse("https://q.example.com/queue-status?on_site=29933044.cVenOjFP1EeQ-_ml&machine=B")
        assertEquals("B", step2?.machineId)
        assertEquals("https://q.example.com", step2?.serverOrigin)
        // Not the code's form, or a machine that is not a machine's letter: not one of the terminal's.
        assertNull(QrLinks.parse("https://q.example.com/?on_site=$token"))
        assertNull(QrLinks.parse("https://q.example.com/?on_site=29933044.short"))
        assertNull(QrLinks.parse("https://q.example.com/?on_site=29933044.4VNhi1iTzGFXnBk1&machine=A%26B"))
        // The scan page's own link wins, as on the website.
        assertEquals(
            QrLinkKind.MOBILE_REGISTRATION,
            QrLinks.parse("https://q.example.com/?on_site=29933044.4VNhi1iTzGFXnBk1&mobile_registration=$token")?.kind
        )
    }

    @Test
    fun theServerIsTheLinksOriginUnlessTheLinkNamesIt() {
        assertEquals("http://10.0.2.2:5183", QrLinks.parse("http://10.0.2.2:5183/?mobile_registration=$token")?.serverOrigin)
        assertEquals(
            "https://api.example.com:8443",
            QrLinks.parse("https://q.example.com/?mobile_registration=$token&server=https%3A%2F%2Fapi.example.com%3A8443%2Fapi")?.serverOrigin
        )
        // A server parameter that is not a web address is ignored.
        assertEquals(
            "https://q.example.com",
            QrLinks.parse("https://q.example.com/?mobile_registration=$token&server=ftp://x")?.serverOrigin
        )
    }

    @Test
    fun theScanPageWinsAndTheFirstValueCounts() {
        val other = "Z".repeat(40)
        val link = QrLinks.parse("https://q.example.com/?account_binding=$other&mobile_registration=$token&mobile_registration=$other")
        assertEquals(QrLinkKind.MOBILE_REGISTRATION, link?.kind)
        assertEquals(token, link?.token)
    }

    @Test
    fun anythingElseIsNotALinkOfTheTerminal() {
        assertNull(QrLinks.parse("maimai Q"))
        assertNull(QrLinks.parse("https://q.example.com/"))
        assertNull(QrLinks.parse("https://q.example.com/?mobile_registration="))
        assertNull(QrLinks.parse("https://q.example.com/?mobile_registration=short"))
        assertNull(QrLinks.parse("https://q.example.com/?mobile_registration=${"a".repeat(129)}"))
        assertNull(QrLinks.parse("https://q.example.com/?mobile_registration=${"a".repeat(31)}%2F"))
        assertNull(QrLinks.parse("intent://q.example.com/?mobile_registration=$token"))
        assertNull(QrLinks.parse("https:///?mobile_registration=$token"))
    }
}
