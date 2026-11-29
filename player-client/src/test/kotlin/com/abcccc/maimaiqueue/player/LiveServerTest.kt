package com.abcccc.maimaiqueue.player

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Assume.assumeTrue
import org.junit.Test

/**
 * The client against the project's real server code. Skipped unless MAIMAI_Q_LIVE_ORIGIN names a
 * server started for it with one bound player (QQ 12345678, password live-password) who has one
 * waiting registration and no terminal that answers; player-client/tools/live_server.py starts
 * one and says how to run this test against it.
 */
class LiveServerTest {
    private val origin: String? = System.getenv("MAIMAI_Q_LIVE_ORIGIN")

    @Test
    fun signingInReadingAndSendingACommandWorkAgainstTheServer() {
        assumeTrue("no live server named", !origin.isNullOrEmpty())
        var token: String? = null
        val api = PlayerApi(origin!!, UrlConnectionPlayerHttp()) { token }

        assertTrue(api.loginLookup("12345678"))
        assertFalse(api.loginLookup("99999999"))
        try {
            api.login("12345678", "not-the-password")
            fail("a wrong password is refused")
        } catch (error: PlayerApiException) {
            assertEquals("ACCOUNT_LOGIN_FAILED", error.code)
            assertEquals("QQ 或密码不正确。", error.message)
        }
        try {
            api.readAccount()
            fail("nobody is signed in")
        } catch (error: PlayerApiException) {
            assertEquals("ACCOUNT_LOGIN_REQUIRED", error.code)
        }

        val session = api.login("12345678", "live-password")
        token = session.token
        assertEquals("公开昵称", session.account.profile.nickname)
        assertNotNull(session.expiresAtSeconds)
        assertEquals("公开昵称", api.readAccount().profile.nickname)

        val queue = api.readQueue()
        val registration = queue.registrations.single()
        assertEquals("公开昵称", registration.displayId)
        assertEquals(RegistrationPlace.WAITING, registration.position)
        assertEquals("A", registration.machineId)
        assertTrue(queue.queue!!.terminalOnline)
        assertTrue(queue.queue!!.remoteActions)
        assertEquals(listOf("A", "B"), queue.queue!!.machines.map { it.id })

        val first = api.readStatus(since = null, afterEvent = null)
        assertTrue(first.changed)
        assertEquals(registration.registrationId, first.registrations!!.single().registrationId)
        val second = api.readStatus(first.version, first.latestEventCursor)
        assertFalse(second.changed)
        assertEquals(first.version, second.version)

        // No terminal answers this server, so a command stays where the server put it.
        val runner = QueueCommandRunner(api, object : DeliveryWaiter {
            override fun sleep(milliseconds: Long) = Unit
        })
        val pending = runner.run("live", registration, queue, listOf(QueueCommand(QueueOperation.DEFER_ONE_ROUND)))
        assertEquals(QueueCommandOutcome.Kind.PENDING, pending!!.kind)
        assertEquals("等待现场终端处理", pending.title)
        // One command at a time per player: the server refuses a second one with its own sentence.
        val refused = runner.run("live", registration, queue, listOf(QueueCommand(QueueOperation.LEAVE_QUEUE)))
        assertEquals(QueueCommandOutcome.Kind.ERROR, refused!!.kind)
        assertEquals("操作未完成", refused.title)
        assertTrue(refused.error, refused.error.isNotEmpty() && refused.error.endsWith("。"))

        api.logout()
        try {
            api.readAccount()
            fail("the token no longer signs in")
        } catch (error: PlayerApiException) {
            assertEquals("ACCOUNT_LOGIN_REQUIRED", error.code)
            assertEquals(401, error.status)
        }
    }
}
