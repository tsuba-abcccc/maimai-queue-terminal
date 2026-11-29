package com.abcccc.maimaiqueue.player

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

/** The on-site code in the app (S7): the request, the server's two answers, and the check-in's result. */
class OnSiteCodeTest {
    private val noWait = object : DeliveryWaiter {
        override fun sleep(milliseconds: Long) = Unit
    }

    /** A server whose command readings answer from [readings] in turn. */
    private class Commands(vararg readings: () -> JSONObject) : QueueCommandTransport {
        val left = ArrayDeque(readings.toList())
        var reads = 0
        override fun submitQueueCommand(body: JSONObject, fallbackMessage: String) = error("not sent")
        override fun readCommand(commandId: String, fallbackMessage: String): JSONObject {
            reads += 1
            assertEquals("cmd-1", commandId)
            return (left.removeFirstOrNull() ?: { JSONObject().put("status", "PENDING") })()
        }
        override fun readAccountQueue(fallbackMessage: String) = error("not read")
    }

    @Test
    fun theRequestNamesTheCodeAndItsMachine() {
        val home = QrLinks.parse("https://q.example.com/queue-status?on_site=29933044.4VNhi1iTzGFXnBk1")!!
        val payload = OnSiteCodeRequest.payload("req-1", home)
        assertEquals("req-1", payload.getString("request_id"))
        assertEquals("29933044.4VNhi1iTzGFXnBk1", payload.getString("code"))
        assertFalse(payload.has("machine_id"))
        val step2 = QrLinks.parse("https://q.example.com/queue-status?on_site=29933044.4VNhi1iTzGFXnBk1&machine=A")!!
        assertEquals("A", OnSiteCodeRequest.payload("req-1", step2).getString("machine_id"))
    }

    @Test
    fun readsTheServersTwoAnswers() {
        assertEquals(
            OnSiteAnswer.Join("s".repeat(43), "https://q.example.com/queue-status?mobile_registration=sss"),
            OnSiteAnswer.fromJson(
                JSONObject().put("kind", "JOIN").put("session_token", "s".repeat(43))
                    .put("registration_url", "https://q.example.com/queue-status?mobile_registration=sss")
            )
        )
        assertEquals(
            OnSiteAnswer.CheckIn("cmd-1"),
            OnSiteAnswer.fromJson(JSONObject().put("kind", "CHECK_IN").put("command", JSONObject().put("command_id", "cmd-1")))
        )
        assertNull(OnSiteAnswer.fromJson(JSONObject().put("kind", "CHECK_IN")))
        assertNull(OnSiteAnswer.fromJson(JSONObject().put("ok", true)))
    }

    @Test
    fun theCheckInEndsAsTheTerminalAnswers() {
        val done = OnSiteCheckInFollower(
            Commands({ JSONObject().put("status", "PENDING") }, { JSONObject().put("status", "APPLIED").put("result_detail", "现场签到已完成。") }),
            noWait
        ).follow("cmd-1")
        assertEquals(OnSiteCheckInResult(QueueCommandOutcome.Kind.SUCCESS, "现场签到已完成", "这份线上登记已完成现场签到。"), done)

        val refused = OnSiteCheckInFollower(
            Commands({ JSONObject().put("status", "REJECTED").put("result_detail", "这份登记已经完成签到。") }),
            noWait
        ).follow("cmd-1")
        assertEquals(OnSiteCheckInResult(QueueCommandOutcome.Kind.ERROR, "操作未完成", "这份登记已经完成签到。"), refused)

        // A reading that fails is made again; a sign-in the server no longer accepts ends it.
        val signedOut = OnSiteCheckInFollower(
            Commands(
                { throw PlayerApiException("暂时无法读取。", status = 503) },
                { throw PlayerApiException("请先登录玩家账户。", code = "ACCOUNT_LOGIN_REQUIRED", status = 401) }
            ),
            noWait
        ).follow("cmd-1")
        assertEquals(OnSiteCheckInResult(QueueCommandOutcome.Kind.ERROR, "操作未完成", "登录状态已失效，请重新登录。"), signedOut)
    }

    @Test
    fun aTerminalThatDoesNotAnswerLeavesTheCheckInWaiting() {
        val commands = Commands()
        val result = OnSiteCheckInFollower(commands, noWait).follow("cmd-1")
        assertEquals(OnSiteCheckInFollower.POLL_ATTEMPTS, commands.reads)
        assertEquals(
            OnSiteCheckInResult(QueueCommandOutcome.Kind.PENDING, "等待现场终端处理", "操作仍在等待现场终端处理，请稍后刷新查看。"),
            result
        )
    }
}
