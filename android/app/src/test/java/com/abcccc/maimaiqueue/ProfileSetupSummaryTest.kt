package com.abcccc.maimaiqueue

import org.junit.Assert.assertEquals
import org.junit.Test

class ProfileSetupSummaryTest {
    @Test
    fun notificationSummaryListsTheChosenKindsInSwitchOrder() {
        assertEquals(
            "已开启：轮到游玩；线上登记签到；登记变动；机台和登记排队",
            queueNotificationSummary(QueueNotificationPreferences())
        )
        assertEquals(
            "已开启：轮到游玩；机台和登记排队",
            queueNotificationSummary(
                QueueNotificationPreferences(
                    checkIn = false,
                    registration = false
                )
            )
        )
    }

    @Test
    fun notificationSummarySaysWhenNothingIsSent() {
        assertEquals("已关闭", queueNotificationSummary(QueueNotificationPreferences(enabled = false)))
        assertEquals(
            "已开启，未选择任何通知内容",
            queueNotificationSummary(
                QueueNotificationPreferences(
                    turn = false,
                    checkIn = false,
                    registration = false,
                    venue = false
                )
            )
        )
    }
}
