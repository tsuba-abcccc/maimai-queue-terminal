package com.abcccc.maimaiqueue

import org.junit.Assert.assertEquals
import org.junit.Test

/** Kept with the terminal when the spacing rules moved to :ui-common: queueDisplayId is the terminal's. */
class QueueDisplayIdSpacingTest {
    @Test
    fun mixedNicknameTruncationDoesNotLeaveSpaceBeforeEllipsis() {
        assertEquals("Rin 酱", queueDisplayId("Rin酱"))
        assertEquals("AB 酱…", queueDisplayId("AB酱CD"))
    }
}
