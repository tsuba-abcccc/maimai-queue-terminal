package com.abcccc.maimaiqueue

import org.junit.Assert.assertEquals
import org.junit.Test

class DownloadPercentTest {
    @Test
    fun countsWholePercentsAndStopsShortOfOneHundredUntilTheLastByte() {
        assertEquals(0, downloadPercent(0, 27_131_203))
        assertEquals(44, downloadPercent(12_209_041, 27_131_203))
        assertEquals(45, downloadPercent(12_209_042, 27_131_203))
        assertEquals(99, downloadPercent(27_131_202, 27_131_203))
        assertEquals(100, downloadPercent(27_131_203, 27_131_203))
    }

    @Test
    fun saysNothingWithoutALength() {
        assertEquals(0, downloadPercent(1_000, 0))
        assertEquals(0, downloadPercent(1_000, -1))
    }
}
