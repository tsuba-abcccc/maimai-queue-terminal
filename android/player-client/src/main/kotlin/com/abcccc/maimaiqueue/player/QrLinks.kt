package com.abcccc.maimaiqueue.player

import java.net.URI
import java.net.URLDecoder
import java.nio.charset.StandardCharsets

/** The kinds of link the terminal shows as a QR code, by the parameter that carries the token. */
enum class QrLinkKind(val parameter: String) {
    /** 使用移动设备登记 (the terminal's join flow, step 2): the scan page. */
    MOBILE_REGISTRATION("mobile_registration"),

    /** 创建玩家账户 (the terminal's 创建玩家资料 dialog). */
    PROFILE_CREATION("player_profile_creation"),

    /** 绑定玩家账户. */
    ACCOUNT_BINDING("account_binding"),

    /**
     * The on-site code (1.1.0, server S7): on the terminal's home page and step 1 without a
     * machine, on step 2 with `machine=`. Its value is `<minute>.<signature>`, which changes
     * every minute; the server checks it (POST /api/queue-mobile/on-site).
     */
    ON_SITE("on_site")
}

/**
 * A link read from a QR code of the terminal. [link] is the link as scanned (opened as it is by
 * “在浏览器中打开”); [serverOrigin] is where the venue's server answers.
 */
data class QrLink(
    val kind: QrLinkKind,
    val token: String,
    val link: String,
    val serverOrigin: String,
    /** The machine an on-site code names (`machine=`, step 2); null on the home page and step 1. */
    val machineId: String? = null
)

/**
 * Reading the links of the terminal's QR codes. The server writes them as the venue's website
 * address with one parameter (cloud-server/app.py: `?mobile_registration=`,
 * `?player_profile_creation=`, `?account_binding=`), and the website reads them the same way
 * (QueueStatusPanel.vue, onMounted).
 *
 * The links name the website, not the server. The documented deployment serves both from one
 * address (docs/public-beta-deployment.md: the website's host forwards /api/ to the server), so
 * the server is taken to answer at the link's own origin. A link may name the server explicitly
 * with a `server` parameter, for a website and a server on different addresses; no server writes
 * one yet.
 */
object QrLinks {
    private val TOKEN = Regex("^[A-Za-z0-9_-]{32,128}$")

    /** `<minute>.<16 characters of base64url>` (the terminal's OnSiteCodes.code). */
    private val ON_SITE_CODE = Regex("^\\d{1,15}\\.[A-Za-z0-9_-]{16}$")
    private val MACHINE_ID = Regex("^[A-Za-z0-9]{1,8}$")

    /** The link in [text], or null when it is not one of the terminal's. */
    fun parse(text: String): QrLink? {
        val trimmed = text.trim()
        val uri = runCatching { URI(trimmed) }.getOrNull() ?: return null
        val origin = origin(uri) ?: return null
        val parameters = parameters(uri.rawQuery)
        // When a link carries more than one, the scan page wins, as on the website.
        val kind = QrLinkKind.entries.firstOrNull { !parameters[it.parameter].isNullOrEmpty() } ?: return null
        val token = parameters.getValue(kind.parameter)
        if (!(if (kind == QrLinkKind.ON_SITE) ON_SITE_CODE else TOKEN).matches(token)) return null
        val machineId = if (kind == QrLinkKind.ON_SITE) {
            parameters["machine"]?.takeIf(String::isNotEmpty)?.let { if (MACHINE_ID.matches(it)) it else return null }
        } else {
            null
        }
        val serverOrigin = parameters["server"]
            ?.let { runCatching { URI(it) }.getOrNull() }
            ?.let(::origin)
            ?: origin
        return QrLink(kind, token, trimmed, serverOrigin, machineId)
    }

    /** `https://host[:port]` of [uri]; null for anything but a web address. */
    fun origin(uri: URI): String? {
        val scheme = uri.scheme?.lowercase() ?: return null
        if (scheme != "https" && scheme != "http") return null
        val host = uri.host?.lowercase()?.takeIf(String::isNotEmpty) ?: return null
        val defaultPort = if (scheme == "https") 443 else 80
        val port = if (uri.port == -1 || uri.port == defaultPort) "" else ":${uri.port}"
        val shownHost = if (host.contains(':') && !host.startsWith("[")) "[$host]" else host
        return "$scheme://$shownHost$port"
    }

    private fun parameters(rawQuery: String?): Map<String, String> {
        if (rawQuery.isNullOrEmpty()) return emptyMap()
        val result = LinkedHashMap<String, String>()
        for (part in rawQuery.split('&')) {
            if (part.isEmpty()) continue
            val name = decode(part.substringBefore('='))
            val value = decode(part.substringAfter('=', ""))
            // URLSearchParams.get gives the first value of a repeated name.
            if (name !in result) result[name] = value
        }
        return result
    }

    private fun decode(text: String): String =
        runCatching { URLDecoder.decode(text, StandardCharsets.UTF_8) }.getOrDefault(text)
}
