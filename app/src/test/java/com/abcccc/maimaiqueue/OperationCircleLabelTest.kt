package com.abcccc.maimaiqueue

import org.junit.Assert.assertEquals
import org.junit.Test

class OperationCircleLabelTest {
    @Test
    fun aNameWithoutSpacesIsUnchanged() {
        assertEquals("更改游玩偏好", operationCircleLabel("更改游玩偏好"))
    }

    @Test
    fun onlyTheFirstSpaceCanBreak() {
        val label = operationCircleLabel("转至 右侧·机台 B")
        assertEquals("转至 ", label.substringBefore("右"))
        // The rest reads the same once the joiners are taken out, and has no ordinary space left.
        val rest = label.substringAfter("转至 ")
        assertEquals("右侧·机台 B", rest.replace("⁠", ""))
        assertEquals(false, rest.contains(' '))
    }
}
