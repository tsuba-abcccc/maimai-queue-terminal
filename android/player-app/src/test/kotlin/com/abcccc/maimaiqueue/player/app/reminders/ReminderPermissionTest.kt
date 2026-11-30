package com.abcccc.maimaiqueue.player.app.reminders

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ReminderPermissionTest {
    private fun shouldAsk(
        hasRegistration: Boolean = true,
        enabled: Boolean = true,
        allowed: Boolean = false,
        asked: Boolean = false,
        canAsk: Boolean = true
    ) = ReminderPermission.shouldAsk(hasRegistration, enabled, allowed, asked, canAsk)

    @Test
    fun theFirstRegistrationThatWasNotJoinedInTheAppIsWhatAsks() {
        assertTrue(shouldAsk())
        assertFalse("nothing to remind of", shouldAsk(hasRegistration = false))
        assertFalse("switched off by the player", shouldAsk(enabled = false))
        assertFalse("allowed already", shouldAsk(allowed = true))
        assertFalse("asked before, here or by J3", shouldAsk(asked = true))
        assertFalse("before Android 13 there is nothing to ask for", shouldAsk(canAsk = false))
    }

    @Test
    fun theSwitchIsShownOffOnceTheSystemSaidNo() {
        assertTrue(ReminderPermission.isBlocked(enabled = true, allowed = false, asked = true))
        // Not asked yet: the system has not said no.
        assertFalse(ReminderPermission.isBlocked(enabled = true, allowed = false, asked = false))
        assertFalse(ReminderPermission.isBlocked(enabled = true, allowed = true, asked = true))
        assertFalse(ReminderPermission.isBlocked(enabled = false, allowed = false, asked = true))
    }
}
