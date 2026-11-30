package com.abcccc.maimaiqueue.player

import org.json.JSONObject

// The terminal's on-site code read by the app (1.1.0, server S7; design 3.7). The server decides
// what the code does: a signed-in player whose online registration waits for check-in is checked
// in at once (maintainer 2026-11-30: “如果他已经有线上登记，就签到”); anyone else gets a scan
// session, as from the terminal's own 使用移动设备登记 code. The website does the same
// (MobileRegistrationFlow.vue, openOnSiteCode and followCheckIn), with the same sentences.

/** What POST /api/queue-mobile/on-site answered. */
sealed interface OnSiteAnswer {
    /**
     * A scan session, opened as the terminal's 使用移动设备登记 code opens one; [registrationUrl]
     * is its page on the website, for 在浏览器中打开.
     */
    data class Join(val sessionToken: String, val registrationUrl: String?) : OnSiteAnswer

    /** The check-in sent to the terminal; its result is read as a command's. */
    data class CheckIn(val commandId: String) : OnSiteAnswer

    companion object {
        fun fromJson(payload: JSONObject): OnSiteAnswer? = when (payload.string("kind")) {
            "CHECK_IN" -> payload.obj("command")?.string("command_id")?.takeIf(String::isNotEmpty)?.let(::CheckIn)
            "JOIN" -> payload.string("session_token")?.takeIf(String::isNotEmpty)?.let { token ->
                Join(token, payload.string("registration_url")?.takeIf(String::isNotEmpty))
            }
            else -> null
        }
    }
}

/** The request the app sends for a code it read; [requestId] makes a resend harmless. */
object OnSiteCodeRequest {
    fun payload(requestId: String, link: QrLink): JSONObject = JSONObject()
        .put("request_id", requestId)
        .put("code", link.token)
        .apply { link.machineId?.let { put("machine_id", it) } }
}

/** How a scan check-in ended, for the banner of 排队状态 or the sheet. */
data class OnSiteCheckInResult(val kind: QueueCommandOutcome.Kind, val title: String, val detail: String)

/**
 * Waits for the terminal to carry out a scan check-in, as the website's followCheckIn: a reading
 * every [POLL_INTERVAL_MS], [POLL_ATTEMPTS] at most. The calls block; run them off the main thread.
 */
class OnSiteCheckInFollower(
    private val transport: QueueCommandTransport,
    private val waiter: DeliveryWaiter = ThreadSleepWaiter
) {
    fun follow(commandId: String): OnSiteCheckInResult {
        for (attempt in 0 until POLL_ATTEMPTS) {
            waiter.sleep(POLL_INTERVAL_MS)
            val command = try {
                CommandDelivery.retryWhileConnectionLost(waiter) { transport.readCommand(commandId, RESULT_UNREADABLE) }
            } catch (error: PlayerApiException) {
                if (error.code == "ACCOUNT_LOGIN_REQUIRED") {
                    return OnSiteCheckInResult(QueueCommandOutcome.Kind.ERROR, NOT_DONE_TITLE, LOGIN_EXPIRED)
                }
                // Read again a little later, as the website does.
                continue
            } catch (_: Exception) {
                continue
            }
            when (command.string("status")) {
                "PENDING" -> continue
                "APPLIED" -> return OnSiteCheckInResult(QueueCommandOutcome.Kind.SUCCESS, DONE_TITLE, DONE_DETAIL)
                else -> return OnSiteCheckInResult(
                    QueueCommandOutcome.Kind.ERROR,
                    NOT_DONE_TITLE,
                    command.string("result_detail")?.takeIf(String::isNotEmpty) ?: "现场终端没有执行这次操作。"
                )
            }
        }
        return OnSiteCheckInResult(QueueCommandOutcome.Kind.PENDING, STILL_PENDING_TITLE, STILL_PENDING_DETAIL)
    }

    companion object {
        const val POLL_INTERVAL_MS = 1_500L
        const val POLL_ATTEMPTS = 40

        /** The sheet's title while the terminal carries out the check-in. */
        const val TITLE = "现场签到"
        const val DONE_TITLE = "现场签到已完成"
        const val DONE_DETAIL = "这份线上登记已完成现场签到。"
        const val NOT_DONE_TITLE = "操作未完成"
        const val STILL_PENDING_TITLE = "等待现场终端处理"
        const val STILL_PENDING_DETAIL = "操作仍在等待现场终端处理，请稍后刷新查看。"

        /** An account bound from 扫码签到 of the terminal, the check-in not sent on. */
        const val AFTER_BINDING_FAILED_TITLE = "签到没有完成"
        fun afterBindingFailed(detail: String): String = "玩家账户已绑定。${detail}请扫描现场终端首页的二维码完成签到。"
        private const val RESULT_UNREADABLE = "暂时无法读取现场处理结果。"
        private const val LOGIN_EXPIRED = "登录状态已失效，请重新登录。"
    }
}
