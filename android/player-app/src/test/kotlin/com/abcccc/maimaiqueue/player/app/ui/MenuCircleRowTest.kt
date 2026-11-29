package com.abcccc.maimaiqueue.player.app.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class MenuCircleRowTest {
    private fun centres(lefts: List<Int>, widths: List<Int>) = lefts.zip(widths) { left, width -> left + width / 2 }

    @Test
    fun shortNamesSitInEqualQuarters() {
        val widths = listOf(60, 60, 60, 60)
        val lefts = equallySpacedLefts(widths, 400, 6)!!
        assertEquals(listOf(50, 150, 250, 350), centres(lefts, widths))
    }

    @Test
    fun aLongNameSpreadsTheCirclesEquallyAndKeepsEveryNameInside() {
        // 更改游玩偏好, 转至 右侧·机台 B, 延后这份登记, 退出排队 on a 373 wide row.
        val widths = listOf(83, 106, 80, 54)
        val lefts = equallySpacedLefts(widths, 373, 6)!!
        val c = centres(lefts, widths)
        assertEquals(c[1] - c[0], c[2] - c[1])
        assertEquals(c[2] - c[1], c[3] - c[2])
        assert(lefts.first() >= 0 && lefts.last() + widths.last() <= 373)
        (1 until 4).forEach { assert(lefts[it] - (lefts[it - 1] + widths[it - 1]) >= 6) }
    }

    @Test
    fun namesTooLongForEqualSpacingAreRefused() {
        assertNull(equallySpacedLefts(listOf(120, 130, 120, 100), 373, 6))
    }
}
