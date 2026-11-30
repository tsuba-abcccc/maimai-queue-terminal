package com.abcccc.maimaiqueue

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class OnlineCheckInWayTest {
    private fun way(codes: Boolean = true, server: Boolean = true, bound: Boolean = true, test: Boolean = false) =
        onlineCheckInWay(codes, server, bound, test)

    @Test
    fun aBoundProfileScansAndAnUnboundOneBindsFirst() {
        assertEquals(OnlineCheckInWay.SCAN, way())
        assertEquals(OnlineCheckInWay.BIND_THEN_CHECK_IN, way(bound = false))
        assertEquals("扫码签到", OnlineCheckInCopy.actionLabel(way()))
        assertEquals("扫码签到", OnlineCheckInCopy.actionLabel(way(bound = false)))
    }

    /** Maintainer, 2026-11-30: while the server cannot be reached, 已到场 comes back. */
    @Test
    fun theTerminalChecksInItselfWhileThePhoneCannot() {
        assertEquals(OnlineCheckInWay.ON_TERMINAL, way(server = false))
        assertEquals(OnlineCheckInWay.ON_TERMINAL, way(codes = false))
        assertEquals(OnlineCheckInWay.ON_TERMINAL, way(server = false, bound = false))
        assertEquals("已到场", OnlineCheckInCopy.actionLabel(way(server = false)))
    }

    @Test
    fun withTestDataOnlyABoundProfileCanScan() {
        assertEquals(OnlineCheckInWay.SCAN, way(test = true))
        assertEquals(OnlineCheckInWay.ON_TERMINAL, way(test = true, bound = false))
    }

    @Test
    fun theServerIsReachedWhileUploadsGoThrough() {
        fun reached(phase: QueueCloudSyncPhase, lastSuccess: Long? = 1L, retrySince: Long? = null) =
            QueueCloudSyncStatus(phase, lastSuccessfulAtMillis = lastSuccess, retryStartedAtMillis = retrySince).reachesServer()
        assertTrue(reached(QueueCloudSyncPhase.SYNCED))
        assertTrue(reached(QueueCloudSyncPhase.SYNCING))
        // The next attempt after a failure, and the very first one, show nothing yet.
        assertFalse(reached(QueueCloudSyncPhase.SYNCING, retrySince = 5L))
        assertFalse(reached(QueueCloudSyncPhase.SYNCING, lastSuccess = null))
        listOf(
            QueueCloudSyncPhase.WAITING_TO_RETRY, QueueCloudSyncPhase.DISABLED,
            QueueCloudSyncPhase.NOT_CONFIGURED, QueueCloudSyncPhase.CONFIGURED
        ).forEach { assertFalse(it.name, reached(it)) }
    }
}
