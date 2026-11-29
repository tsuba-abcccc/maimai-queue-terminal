package com.abcccc.maimaiqueue.player

import java.io.IOException

/** A request that got no answer from the server: no response, or none in time. */
class ConnectionLostException(cause: Throwable? = null) :
    IOException(CommandDelivery.CONNECTION_LOST_MESSAGE, cause)

/**
 * An answer of the server that refuses a request. [message] is the server's sentence for
 * people (`error`), or the caller's fallback where the server sent none.
 */
class PlayerApiException(
    message: String,
    val code: String? = null,
    val status: Int? = null,
    /** Seconds until the next attempt may be made, where the server limits attempts. */
    val retryAfterSeconds: Int? = null,
    /** The field of a form the refusal is about. */
    val field: String? = null
) : Exception(message)

/** How a run waits: between attempts, and for the network while the device is offline. */
interface DeliveryWaiter {
    fun sleep(milliseconds: Long)

    /** Whether the device reports no network at all. */
    fun offline(): Boolean = false

    /** Waits up to [milliseconds], or shorter when the network returns; the time waited. */
    fun waitForConnection(milliseconds: Long): Long {
        sleep(milliseconds)
        return milliseconds
    }
}

object ThreadSleepWaiter : DeliveryWaiter {
    override fun sleep(milliseconds: Long) {
        if (milliseconds > 0) Thread.sleep(milliseconds)
    }
}

/**
 * Sending a command when the connection fails, as the website does it (public-site/src/queue/
 * commandDelivery.js). The server keeps one command per request_id: the same request sent again
 * returns the command it already holds. A request whose answer was lost may still have reached
 * the server, so it is never reported as failed; it is sent again, unchanged, until the server
 * answers. Only when the server stays out of reach is the result reported as unknown.
 */
object CommandDelivery {
    const val CONFIRMING_OPERATION_NOTICE = "暂时无法连接服务器，正在确认这次操作的结果；确认前暂不能提交其他操作。"
    const val CONFIRMING_RESULT_TITLE = "正在确认提交结果"
    const val UNKNOWN_OPERATION_TITLE = "暂时无法确认操作结果"
    const val CONNECTION_LOST_MESSAGE = "暂时无法连接服务器，请稍后重试。"

    /** A request without an answer after this long counts as lost. */
    const val REQUEST_TIMEOUT_MS = 15_000

    /** The waits before each new attempt, about a minute in all. */
    val RETRY_DELAYS_MS: List<Long> = listOf(1_000, 2_000, 4_000, 8_000, 15_000, 30_000)

    /** While the device is offline it waits for the network instead, up to this long in all. */
    const val OFFLINE_WAIT_LIMIT_MS = 5 * 60 * 1000L

    /**
     * Whether a request failed without a usable answer: no response, or an answer from a server
     * that could not handle it (5xx). Either way it may have arrived, and sending it again is safe.
     */
    fun isConnectionLost(error: Throwable?): Boolean = when (error) {
        is ConnectionLostException -> true
        is PlayerApiException -> error.status != null && error.status >= 500
        else -> false
    }

    /**
     * Runs [attempt] again while it fails for want of a connection, waiting a little longer each
     * time. [onConnectionLost] is called before each new attempt; [isActive] is asked before each
     * one, and when nobody follows the request any more it is not sent again.
     */
    fun <T> retryWhileConnectionLost(
        waiter: DeliveryWaiter,
        onConnectionLost: (Throwable) -> Unit = {},
        isActive: () -> Boolean = { true },
        delays: List<Long> = RETRY_DELAYS_MS,
        attempt: () -> T
    ): T {
        var retries = 0
        var offlineBudget = OFFLINE_WAIT_LIMIT_MS
        while (true) {
            try {
                return attempt()
            } catch (error: Exception) {
                if (!isConnectionLost(error) || retries >= delays.size || !isActive()) throw error
                onConnectionLost(error)
                waiter.waitForConnection(delays[retries])
                retries += 1
                while (waiter.offline() && offlineBudget > 0) {
                    offlineBudget -= waiter.waitForConnection(offlineBudget).coerceAtLeast(1)
                }
                if (!isActive()) throw error
            }
        }
    }

    /** The wait before reading a command's state again after [failures] readings in a row failed. */
    fun retryDelay(failures: Int): Long =
        RETRY_DELAYS_MS[(failures - 1).coerceIn(0, RETRY_DELAYS_MS.size - 1)]
}
