package com.abcccc.maimaiqueue.player

/**
 * A test sync of the terminal (docs/plans/test-sync-plan-2026-12.md): the app shows its data, and
 * nothing done meanwhile is kept. The words of the queue page (testNotice.js).
 */
object TestNotice {
    const val TITLE = "现场正在测试，操作不会保留"
    const val TEXT = "当前显示的是测试数据，测试结束后会回到正式队列。"

    /** On a page or sheet that offers operations. */
    const val LINE = "$TITLE。"

    /** On the notifications of a test. */
    const val NOTIFICATION = "现场正在测试"

    /** The ongoing notification, while a test hides the player's registration. */
    const val REGISTRATION_HIDDEN = "测试结束后会继续提醒本人的登记。"
}
