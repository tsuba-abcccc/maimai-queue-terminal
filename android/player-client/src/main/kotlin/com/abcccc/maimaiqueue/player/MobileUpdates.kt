package com.abcccc.maimaiqueue.player

import org.json.JSONException
import org.json.JSONObject

/** An installation package of the app that the venue offers. */
data class MobileUpdate(val versionCode: Long, val versionName: String, val apkUrl: String, val sha256: String)

/** One entry of GET /api/versions, shown as the server gives it (机厅与系统). */
data class VersionComponent(
    val key: String,
    val name: String,
    val available: Boolean,
    val status: String,
    val notice: String?,
    val current: ComponentVersion?,
    val offered: ComponentVersion?,
    val published: ComponentVersion?
)

data class ComponentVersion(val version: String, val build: Long?)

data class ServerVersions(val checkedAt: Long?, val components: List<VersionComponent>) {
    val mobile: VersionComponent? get() = components.firstOrNull { it.key == "mobile" }
}

/**
 * Checking for a newer app, as the terminal checks for its own (app TerminalUpdate.kt): the venue
 * publishes a manifest of the same format, `mobile-updates/mobile-update.json` beside
 * `terminal-updates/terminal-update.json` on its server, and the package at `<tag>/<asset>` in the
 * same folder. The sentences are the terminal's.
 */
object MobileUpdates {
    const val DIRECTORY = "mobile-updates/"
    const val MANIFEST = "mobile-update.json"
    private val TAG = Regex("[A-Za-z0-9_-][A-Za-z0-9._-]*")
    private val ASSET = Regex("[A-Za-z0-9_-][A-Za-z0-9._-]*\\.apk")
    private val DIGEST = Regex("[0-9a-f]{64}")

    /** The folder of the venue's packages. */
    fun directory(serverOrigin: String): String = "${serverOrigin.trimEnd('/')}/$DIRECTORY"

    /** Thrown with a sentence for people where the update site is not set up. */
    class UpdateSiteProblem(message: String) : Exception(message)

    /**
     * The package newer than [currentVersionCode] in the manifest [raw] (as read from the
     * directory), or null when the app is up to date. A manifest that is not well formed throws.
     */
    fun parseManifest(raw: String, currentVersionCode: Long, directory: String): MobileUpdate? {
        if (raw.trimStart().startsWith("<")) throw UpdateSiteProblem("更新地址返回了网页，请联系管理员核对更新地址。")
        val manifest = JSONObject(raw)
        val code = manifest.getLong("versionCode")
        require(code > 0)
        val tag = manifest.getString("tag")
        val asset = manifest.getString("asset")
        require(tag.matches(TAG))
        require(asset.matches(ASSET))
        val digest = manifest.getString("sha256").lowercase()
        require(digest.matches(DIGEST))
        val version = manifest.getString("versionName")
        require(version.isNotBlank())
        if (code <= currentVersionCode) return null
        return MobileUpdate(code, version, "${directory.trimEnd('/')}/$tag/$asset", digest)
    }

    /** A manifest that is not there: the venue has not published the app. */
    const val NOT_PUBLISHED = "服务端尚未提供更新清单（HTTP 404），请联系管理员。"

    /** Why a check failed, in the terminal's words. */
    fun checkFailure(error: Exception): String = when (error) {
        is UpdateSiteProblem -> error.message.orEmpty()
        is PlayerApiException -> error.status?.let { if (it == 404) NOT_PUBLISHED else "服务器返回 HTTP $it。" }
            ?: "暂时无法连接服务器，请稍后重试。"
        is JSONException, is IllegalArgumentException -> "更新清单格式有误，请联系管理员。"
        else -> "暂时无法连接服务器，请稍后重试。"
    }

    /**
     * The check without words when the app is opened or comes back to the front (design 4.8):
     * always on the first time since the app was started ([lastCheckedAt] 0), then once an hour
     * at most (internal rule, 6 hours until the prompt of 2026-12-05). A clock set back counts as due.
     */
    const val QUIET_CHECK_INTERVAL_MS = 60 * 60_000L

    fun quietCheckDue(lastCheckedAt: Long, now: Long): Boolean =
        lastCheckedAt == 0L || now < lastCheckedAt || now - lastCheckedAt >= QUIET_CHECK_INTERVAL_MS

    /** The whole percent of [total] bytes out of [length]: at most 99 until the last byte. */
    fun downloadPercent(total: Long, length: Long): Int = when {
        length <= 0L -> 0
        total >= length -> 100
        else -> (total * 100 / length).toInt().coerceIn(0, 99)
    }

    fun readVersions(payload: JSONObject): ServerVersions = ServerVersions(
        checkedAt = payload.long("checked_at"),
        components = payload.array("components")?.objects().orEmpty().map { component ->
            fun version(key: String) = component.obj(key)?.let { entry ->
                entry.string("version")?.let { ComponentVersion(it, entry.long("build")) }
            }
            VersionComponent(
                key = component.string("key").orEmpty(),
                name = component.string("name").orEmpty(),
                available = component.flag("available"),
                status = component.string("status") ?: "UNKNOWN",
                notice = component.string("notice")?.takeIf(String::isNotEmpty),
                current = version("current"),
                offered = version("offered"),
                published = version("published")
            )
        }
    )
}
