package com.abcccc.maimaiqueue.player

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/** Editing the profile and the account, the version list and the app's own update. */
class AccountAndUpdateTest {
    private val requests = mutableListOf<PlayerHttpRequest>()

    private fun api(vararg answers: Pair<Int, String>): PlayerApi {
        val queue = ArrayDeque(answers.toList())
        return PlayerApi("https://venue.example", { request ->
            requests += request
            val (status, body) = queue.removeFirst()
            PlayerHttpResponse(status, body)
        }) { "app-token" }
    }

    private val account = JSONObject().put("account_id", "acc-1")
        .put("profile", JSONObject().put("profile_id", "p-1").put("nickname", "北川").put("profile_revision", 5))
        .put("venue", JSONObject().put("id", "v-1"))

    @Test
    fun aProfileChangeNamesTheRevisionItWasMadeOn() {
        val saved = api(200 to JSONObject().put("ok", true).put("account", account).toString())
            .updateProfile(JSONObject().put("nickname", "北川二").put("notify_absence", false), expectedRevision = 4)
        val request = requests.single()
        assertEquals("PATCH", request.method)
        assertEquals("https://venue.example/api/player-account/profile", request.url)
        assertEquals("Bearer app-token", request.headers["Authorization"])
        val body = JSONObject(String(request.body!!, Charsets.UTF_8))
        assertEquals(4, body.getInt("expected_profile_revision"))
        assertEquals("北川二", body.getString("nickname"))
        assertEquals(false, body.getBoolean("notify_absence"))
        assertEquals("北川", saved.profile.nickname)
    }

    @Test
    fun aProfileCreationSendsExactlyTheServersFieldsAndSignsIn() {
        val draft = ProfileCreationDraft(
            nickname = " 北川 ",
            gender = "MALE",
            defaultPreference = "OPEN_TO_JOIN",
            qqNumber = "12345678",
            password = "app-password",
            passwordConfirmation = "app-password"
        )
        val session = api(201 to JSONObject().put("ok", true).put("session_token", "new-token").put("account", account).toString())
            .completeProfileCreation("tok_123", draft)
        val request = requests.single()
        assertEquals("POST", request.method)
        assertEquals("https://venue.example/api/player-profile-creation/sessions/tok_123/complete", request.url)
        val body = JSONObject(String(request.body!!, Charsets.UTF_8))
        // The server refuses any field beyond these (complete_player_profile_creation_session).
        assertEquals(
            setOf(
                "nickname", "gender", "default_preference", "qq_number", "password", "password_confirmation",
                "notification_enabled", "notify_queue_changes", "notify_playing_position", "notify_online_check_in",
                "notify_absence", "notify_machine_status", "client"
            ),
            body.keys().asSequence().toSet()
        )
        assertEquals("北川", body.getString("nickname"))
        assertEquals("MOBILE", body.getString("client"))
        assertEquals(true, body.getBoolean("notify_queue_changes"))
        assertEquals(false, body.getBoolean("notify_playing_position"))
        assertEquals("new-token", session.token)
        assertTrue(draft.valid)
        assertTrue(!draft.copy(passwordConfirmation = "other").valid)
        assertTrue(!draft.copy(nickname = "一二三四五六七八九十一二三四五六七八九").valid)
    }

    @Test
    fun theSignInLookupTellsTheThreeCasesApart() {
        val lookups = api(
            200 to JSONObject().put("bound", true).put("state", "ACCOUNT").toString(),
            200 to JSONObject().put("bound", false).put("state", "PROFILE").toString(),
            200 to JSONObject().put("bound", false).put("state", "NONE").toString(),
            // A server before 2026-11-29 sends bound only.
            200 to JSONObject().put("bound", false).toString()
        )
        assertEquals(LoginLookup(true, "ACCOUNT"), lookups.loginLookupResult("12345678"))
        assertEquals(LoginLookup(false, "PROFILE"), lookups.loginLookupResult("22223333"))
        assertEquals(LoginLookup(false, "NONE"), lookups.loginLookupResult("33334444"))
        assertEquals(LoginLookup(false, null), lookups.loginLookupResult("44445555"))
        assertEquals("https://venue.example/api/player-account/login-lookup", requests.first().url)
    }

    @Test
    fun aRefusedChangeCarriesTheServersSentence() {
        try {
            api(409 to JSONObject().put("code", "PROFILE_UPDATED").put("error", "玩家资料已经在其他端更新，请刷新后重试。").toString())
                .updateProfile(JSONObject().put("gender", "FEMALE"), expectedRevision = 4)
            fail("refused")
        } catch (error: PlayerApiException) {
            assertEquals("PROFILE_UPDATED", error.code)
            assertEquals("玩家资料已经在其他端更新，请刷新后重试。", error.message)
        }
    }

    @Test
    fun anAvatarIsSentAsAForm() {
        val image = byteArrayOf(1, 2, 3, 0, -1)
        api(200 to JSONObject().put("ok", true).put("account", account).toString())
            .uploadAvatar(image, "image/png", expectedRevision = 5)
        val request = requests.single()
        assertEquals("https://venue.example/api/player-account/avatar", request.url)
        val contentType = request.headers.getValue("Content-Type")
        assertTrue(contentType.startsWith("multipart/form-data; boundary="))
        val boundary = contentType.substringAfter("boundary=")
        val text = String(request.body!!, Charsets.ISO_8859_1)
        assertTrue(text.startsWith("--$boundary\r\nContent-Disposition: form-data; name=\"expected_profile_revision\"\r\n\r\n5\r\n"))
        assertTrue(text.contains("name=\"avatar\"; filename=\"avatar.png\"\r\nContent-Type: image/png\r\n\r\n"))
        assertTrue(text.endsWith("\r\n--$boundary--\r\n"))
        val start = text.indexOf("image/png\r\n\r\n") + "image/png\r\n\r\n".length
        assertEquals(image.toList(), request.body!!.copyOfRange(start, start + image.size).toList())
    }

    @Test
    fun aPasswordChangeReturnsTheServersSentence() {
        val message = api(200 to JSONObject().put("ok", true).put("message", "密码已修改，其他设备上的网页登录已退出。").toString())
            .changePassword("old-password", "new-password", "new-password")
        assertEquals("密码已修改，其他设备上的网页登录已退出。", message)
        val body = JSONObject(String(requests.single().body!!, Charsets.UTF_8))
        assertEquals(setOf("current_password", "new_password", "new_password_confirmation"), body.keySet())
    }

    @Test
    fun theVersionListIsReadAsGiven() {
        val versions = api(
            200 to JSONObject().put("checked_at", 1L).put(
                "components",
                JSONArray()
                    .put(JSONObject().put("key", "terminal").put("name", "现场终端").put("available", true).put("status", "LATEST")
                        .put("current", JSONObject().put("version", "1.1.0").put("build", 80)))
                    .put(JSONObject().put("key", "mobile").put("name", "移动端").put("available", false).put("status", "UNAVAILABLE")
                        .put("notice", "这个机厅尚未提供移动端安装包。").put("current", JSONObject.NULL))
            ).toString()
        ).readVersions()
        assertEquals("https://venue.example/api/versions", requests.single().url)
        assertEquals(listOf("现场终端", "移动端"), versions.components.map { it.name })
        assertEquals(ComponentVersion("1.1.0", 80), versions.components[0].current)
        assertEquals("这个机厅尚未提供移动端安装包。", versions.mobile?.notice)
        assertNull(versions.mobile?.current)
    }

    private fun manifest(code: Long, fields: JSONObject.() -> Unit = {}) = JSONObject()
        .put("versionCode", code).put("versionName", "1.1.1").put("tag", "v1.1.1")
        .put("asset", "maimai-q-mobile-1.1.1.apk").put("sha256", "A".repeat(64)).apply(fields).toString()

    @Test
    fun aNewerPackageIsOfferedFromTheVenuesFolder() {
        val update = api(200 to manifest(12)).checkMobileUpdate(currentVersionCode = 11)
        assertEquals("https://venue.example/mobile-updates/mobile-update.json", requests.single().url)
        assertEquals(
            MobileUpdate(12, "1.1.1", "https://venue.example/mobile-updates/v1.1.1/maimai-q-mobile-1.1.1.apk", "a".repeat(64)),
            update
        )
        assertNull(api(200 to manifest(11)).checkMobileUpdate(currentVersionCode = 11))
    }

    @Test
    fun checkFailuresUseTheTerminalsSentences() {
        fun failure(status: Int, body: String) = try {
            api(status to body).checkMobileUpdate(1)
            fail("should fail")
            ""
        } catch (error: Exception) {
            MobileUpdates.checkFailure(error)
        }
        assertEquals("服务端尚未提供更新清单（HTTP 404），请联系管理员。", failure(404, ""))
        assertEquals("服务器返回 HTTP 502。", failure(502, ""))
        assertEquals("更新地址返回了网页，请联系管理员核对更新地址。", failure(200, "<html></html>"))
        assertEquals("更新清单格式有误，请联系管理员。", failure(200, manifest(12) { put("asset", "../x.apk") }))
        assertEquals("更新清单格式有误，请联系管理员。", failure(200, "{}"))
        assertEquals("暂时无法连接服务器，请稍后重试。", MobileUpdates.checkFailure(ConnectionLostException()))
        assertEquals(99, MobileUpdates.downloadPercent(999, 1000))
        assertEquals(100, MobileUpdates.downloadPercent(1000, 1000))
        assertEquals(0, MobileUpdates.downloadPercent(5, 0))
    }
}
