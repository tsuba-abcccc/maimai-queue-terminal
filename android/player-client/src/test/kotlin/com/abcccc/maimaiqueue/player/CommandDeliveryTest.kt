package com.abcccc.maimaiqueue.player

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

class CommandDeliveryTest {
    private class RecordingWaiter(private var offlineAnswers: Int = 0) : DeliveryWaiter {
        val waits = mutableListOf<Long>()

        override fun sleep(milliseconds: Long) {
            waits += milliseconds
        }

        override fun offline(): Boolean = offlineAnswers-- > 0
    }

    @Test
    fun aRequestWithoutAnAnswerIsSentAgainWithLongerWaitsUntilItIsAnswered() {
        val waiter = RecordingWaiter()
        var attempts = 0
        var lostCalls = 0
        val result = CommandDelivery.retryWhileConnectionLost(waiter, onConnectionLost = { lostCalls += 1 }) {
            attempts += 1
            if (attempts <= 3) throw ConnectionLostException()
            "answered"
        }

        assertEquals("answered", result)
        assertEquals(4, attempts)
        assertEquals(3, lostCalls)
        assertEquals(listOf(1_000L, 2_000L, 4_000L), waiter.waits)
    }

    @Test
    fun afterSixNewAttemptsTheConnectionErrorIsGivenUp() {
        val waiter = RecordingWaiter()
        var attempts = 0
        try {
            CommandDelivery.retryWhileConnectionLost<String>(waiter) {
                attempts += 1
                throw ConnectionLostException()
            }
            fail("the connection error is thrown")
        } catch (error: ConnectionLostException) {
            assertEquals(CommandDelivery.CONNECTION_LOST_MESSAGE, error.message)
        }

        assertEquals(7, attempts)
        assertEquals(listOf(1_000L, 2_000L, 4_000L, 8_000L, 15_000L, 30_000L), waiter.waits)
    }

    @Test
    fun aRefusalOfTheServerIsNotSentAgainButAServerErrorIs() {
        val refusal = PlayerApiException("登记状态已经变化，请刷新后重试。", code = "REGISTRATION_CHANGED", status = 409)
        var attempts = 0
        try {
            CommandDelivery.retryWhileConnectionLost<String>(RecordingWaiter()) {
                attempts += 1
                throw refusal
            }
            fail("the refusal is thrown")
        } catch (error: PlayerApiException) {
            assertSame(refusal, error)
        }
        assertEquals(1, attempts)

        assertTrue(CommandDelivery.isConnectionLost(PlayerApiException("", status = 502)))
        assertFalse(CommandDelivery.isConnectionLost(PlayerApiException("", status = 429)))
        assertFalse(CommandDelivery.isConnectionLost(PlayerApiException("")))
        assertFalse(CommandDelivery.isConnectionLost(IllegalStateException()))
    }

    @Test
    fun nobodyFollowingTheRequestEndsTheAttempts() {
        var attempts = 0
        var active = true
        try {
            CommandDelivery.retryWhileConnectionLost<String>(RecordingWaiter(), isActive = { active }) {
                attempts += 1
                if (attempts == 2) active = false
                throw ConnectionLostException()
            }
            fail("the connection error is thrown")
        } catch (_: ConnectionLostException) {
        }
        assertEquals(2, attempts)
    }

    @Test
    fun whileTheDeviceIsOfflineItWaitsForTheNetworkWithoutUsingUpAnAttempt() {
        // Offline at two checks after the first failed attempt; each wait for the network ends
        // after five seconds.
        val waits = mutableListOf<Long>()
        var offlineChecks = 2
        val waiter = object : DeliveryWaiter {
            override fun sleep(milliseconds: Long) = Unit
            override fun offline(): Boolean = offlineChecks-- > 0
            override fun waitForConnection(milliseconds: Long): Long {
                waits += milliseconds
                return minOf(milliseconds, 5_000L)
            }
        }
        var attempts = 0
        val result = CommandDelivery.retryWhileConnectionLost(waiter) {
            attempts += 1
            if (attempts == 1) throw ConnectionLostException()
            "answered"
        }

        assertEquals("answered", result)
        assertEquals(2, attempts)
        // The first retry wait, then what is left of the five minutes each time.
        val limit = CommandDelivery.OFFLINE_WAIT_LIMIT_MS
        assertEquals(listOf(1_000L, limit, limit - 5_000L), waits)
    }
}
