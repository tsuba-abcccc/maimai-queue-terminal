package com.abcccc.maimaiqueue.player

import com.sun.net.httpserver.HttpServer
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.net.InetSocketAddress

class PlayerApiTest {
    private class Exchange(val request: PlayerHttpRequest) {
        val body: JSONObject? get() = request.body?.let { JSONObject(String(it, Charsets.UTF_8)) }
    }

    /** An API whose server answers every request with [status] and [answer]. */
    private fun api(
        status: Int,
        answer: JSONObject,
        token: String? = "app-token",
        exchanges: MutableList<Exchange> = mutableListOf()
    ): PlayerApi = PlayerApi("https://venue.example/", { request ->
        exchanges += Exchange(request)
        PlayerHttpResponse(status, answer.toString())
    }) { token }

    private val account = JSONObject()
        .put("account_id", "acc-1")
        .put(
            "profile",
            JSONObject().put("profile_id", "p-1").put("nickname", "北川").put("qq_number", "12345678")
                .put("public_player_id", "384021").put("avatar_url", JSONObject.NULL)
                .put("notification_enabled", true).put("notify_playing_position", true)
                .put("profile_revision", 4).put("terminal_editing_allowed", false)
        )
        .put("venue", JSONObject().put("id", "v-1").put("code", "K7Q2M9TD").put("name", "示例机厅"))

    @Test
    fun loginAsksForAMobileSessionAndKeepsItsToken() {
        val exchanges = mutableListOf<Exchange>()
        val session = api(
            200,
            JSONObject().put("ok", true).put("account", account)
                .put("session_token", "token-1").put("session_expires_at", 1_800_000_000L),
            token = null,
            exchanges = exchanges
        ).login("12345678", "secret-password")

        val sent = exchanges.single()
        assertEquals("POST", sent.request.method)
        assertEquals("https://venue.example/api/player-account/login", sent.request.url)
        assertEquals("MOBILE", sent.body!!.getString("client"))
        assertEquals("12345678", sent.body!!.getString("qq"))
        assertNull("nobody is signed in yet", sent.request.headers["Authorization"])
        assertEquals("application/json", sent.request.headers["Content-Type"])
        assertEquals("token-1", session.token)
        assertEquals(1_800_000_000L, session.expiresAtSeconds)
        assertEquals("北川", session.account.profile.nickname)
        assertNull("a JSON null is no avatar, not the text null", session.account.profile.avatarUrl)
        assertEquals("示例机厅", session.account.venue.name)
        assertEquals(
            setOf(NotificationKind.TURN, NotificationKind.CHECK_IN, NotificationKind.REGISTRATION),
            session.account.profile.notifications.kinds
        )
    }

    @Test
    fun anOlderServerThatOnlySetsCookiesCannotSignTheAppIn() {
        try {
            api(200, JSONObject().put("ok", true).put("account", account).put("csrf_token", "c")).login("12345678", "p")
            fail("a sign-in without a token is refused")
        } catch (error: PlayerApiException) {
            assertEquals("MOBILE_SESSION_UNSUPPORTED", error.code)
            assertEquals(PlayerApi.SERVER_TOO_OLD, error.message)
        }
    }

    @Test
    fun aRefusalCarriesTheServersSentenceCodeAndRetryTime() {
        try {
            api(
                429,
                JSONObject().put("ok", false).put("code", "AUTH_RATE_LIMITED")
                    .put("error", "尝试次数过多，请稍后再试。").put("retry_after", 840)
            ).login("12345678", "wrong")
            fail("the refusal is thrown")
        } catch (error: PlayerApiException) {
            assertEquals("尝试次数过多，请稍后再试。", error.message)
            assertEquals("AUTH_RATE_LIMITED", error.code)
            assertEquals(429, error.status)
            assertEquals(840, error.retryAfterSeconds)
        }
    }

    @Test
    fun anAnswerThatIsNotJsonGivesTheFallbackSentence() {
        val api = PlayerApi("https://venue.example", { PlayerHttpResponse(502, "<html>Bad Gateway</html>") }) { null }
        try {
            api.requestJson("GET", "/player-account", fallbackMessage = "暂时无法读取账户信息。")
            fail("the error is thrown")
        } catch (error: PlayerApiException) {
            assertEquals("暂时无法读取账户信息。", error.message)
            assertEquals(502, error.status)
            assertTrue("a server error may be sent again", CommandDelivery.isConnectionLost(error))
        }
    }

    @Test
    fun signedInRequestsCarryTheTokenAndTheStatusQuerySaysWhatItHasSeen() {
        val exchanges = mutableListOf<Exchange>()
        val registration = JSONObject().put("registration_id", "r-1").put("display_id", "北川")
            .put("machine_id", "A").put("machine_name", "机台 A").put("position", "WAITING")
            .put("next_group", true).put("preference", "OPEN_TO_JOIN").put("estimated_wait_minutes", 4)
        val event = JSONObject().put("cursor", 12).put("event_id", "e-1").put("occurred_at", 1_795_862_520_000L)
            .put("type", "PLAYING_CHANGED").put("title", "机台 A·游玩位置").put("detail", "“北川”已进入游玩位置。")
            .put("notification_categories", JSONArray(listOf("PLAYING_POSITION"))).put("registration_id", "r-1")
        val api = api(
            200,
            JSONObject().put("ok", true).put("version", "q-1:42").put("changed", true).put("terminal_online", true)
                .put("queue", JSONObject().put("queue_id", "q-1").put("revision", 42).put("terminal_online", true))
                .put("registrations", JSONArray(listOf(registration)))
                .put("events", JSONArray(listOf(event))).put("latest_event_cursor", 12),
            exchanges = exchanges
        )

        val first = api.readStatus(since = null, afterEvent = null)
        api.readStatus(since = "q-1:41", afterEvent = 11)

        assertEquals("https://venue.example/api/player-account/status", exchanges[0].request.url)
        assertEquals(
            "https://venue.example/api/player-account/status?since=q-1%3A41&after_event=11",
            exchanges[1].request.url
        )
        assertEquals("Bearer app-token", exchanges[0].request.headers["Authorization"])
        assertNull(exchanges[0].request.headers["Content-Type"])
        assertEquals("q-1:42", first.version)
        assertTrue(first.changed)
        assertTrue(first.registrations!!.single().nextGroup)
        assertEquals(4, first.registrations!!.single().estimatedWaitMinutes)
        assertEquals(12L, first.latestEventCursor)
        assertEquals("PLAYING_CHANGED", first.events.single().type)
        assertEquals(listOf("PLAYING_POSITION"), first.events.single().notificationCategories)
    }

    @Test
    fun anUnchangedStatusLeavesTheRegistrationsOut() {
        val status = api(
            200,
            JSONObject().put("ok", true).put("version", "q-1:42").put("changed", false)
                .put("terminal_online", false).put("events", JSONArray()).put("latest_event_cursor", 12)
        ).readStatus("q-1:42", 12)

        assertFalse(status.changed)
        assertFalse(status.terminalOnline)
        assertNull(status.registrations)
        assertNull(status.queue)
    }

    @Test
    fun theTransportReachesARealServerAndReportsNoAnswerAsALostConnection() {
        val server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        var received: Triple<String, String?, String>? = null
        server.createContext("/api/player-account/queue-commands") { exchange ->
            received = Triple(
                exchange.requestMethod,
                exchange.requestHeaders.getFirst("Authorization"),
                String(exchange.requestBody.readBytes(), Charsets.UTF_8)
            )
            val answer = """{"ok":false,"code":"REGISTRATION_CHANGED","error":"登记状态已经变化，请刷新后重试。"}"""
                .toByteArray(Charsets.UTF_8)
            exchange.responseHeaders.add("Content-Type", "application/json")
            exchange.sendResponseHeaders(409, answer.size.toLong())
            exchange.responseBody.use { it.write(answer) }
        }
        // A refused sign-in: a 401 answer to a request with a body keeps its sentence.
        server.createContext("/api/player-account/login") { exchange ->
            exchange.requestBody.readBytes()
            val answer = """{"ok":false,"code":"ACCOUNT_LOGIN_FAILED","error":"QQ 或密码不正确。"}""".toByteArray(Charsets.UTF_8)
            exchange.sendResponseHeaders(401, answer.size.toLong())
            exchange.responseBody.use { it.write(answer) }
        }
        server.start()
        val origin = "http://127.0.0.1:${server.address.port}"
        try {
            val api = PlayerApi(origin, UrlConnectionPlayerHttp()) { "app-token" }
            try {
                api.login("12345678", "wrong")
                fail("the refusal is thrown")
            } catch (error: PlayerApiException) {
                assertEquals("ACCOUNT_LOGIN_FAILED", error.code)
                assertEquals("QQ 或密码不正确。", error.message)
                assertEquals(401, error.status)
            }
            try {
                api.submitQueueCommand(JSONObject().put("operation", "DEFER_ONE_ROUND").put("note", "中文"), "暂时无法提交这次操作。")
                fail("the refusal is thrown")
            } catch (error: PlayerApiException) {
                assertEquals("登记状态已经变化，请刷新后重试。", error.message)
                assertEquals("REGISTRATION_CHANGED", error.code)
                assertEquals(409, error.status)
            }
            assertEquals("POST", received!!.first)
            assertEquals("Bearer app-token", received!!.second)
            assertEquals("中文", JSONObject(received!!.third).getString("note"))
        } finally {
            server.stop(0)
        }

        // Nothing listens there any more.
        try {
            PlayerApi(origin, UrlConnectionPlayerHttp()) { null }.readAccount()
            fail("no answer is a lost connection")
        } catch (error: ConnectionLostException) {
            assertTrue(CommandDelivery.isConnectionLost(error))
        }
    }
}
