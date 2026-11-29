package com.abcccc.maimaiqueue.player.app.ui

import org.junit.Assert.assertEquals
import org.junit.Test

class AvatarAddressTest {
    @Test
    fun thePictureComesFromTheVenueTheAppTalksTo() {
        val reported = "http://localhost:5183/api/player-avatars/abc123.webp"
        assertEquals("http://localhost:8791/api/player-avatars/abc123.webp", avatarAddress(reported, "http://localhost:8791"))
        assertEquals(
            "https://queue.example.com/api/player-avatars/abc123.webp?v=2",
            avatarAddress("https://queue.example.com/api/player-avatars/abc123.webp?v=2", "https://queue.example.com/")
        )
        assertEquals(reported, avatarAddress(reported, null))
    }
}
