package com.abcccc.maimaiqueue.player.app.data

import java.net.URI

/**
 * What 继续 of S2 makes of the typed venue address (the user's rule of 2026-11-29, to be followed by
 * the terminal and the management page in the next version): full-width colons become half-width,
 * https:// is put in front when no scheme is given, and http:// becomes https://. Applied when the
 * button is pressed, never while the player types.
 */
object VenueAddresses {
    private val SCHEME = Regex("^([A-Za-z][A-Za-z0-9+.-]*)://")

    /** Hosts of the developer's own computer, seen from the emulator, that debug builds may reach over http. */
    private val LOCAL_HOSTS = setOf("localhost", "127.0.0.1", "10.0.2.2")

    /**
     * [keepLocalHttp]: debug builds and the 测试包 only, so that a local demo or a test server on
     * one's own network (plain http) can still be used: this computer and the private address
     * ranges 10.x, 172.16–31.x and 192.168.x.
     */
    fun normalize(text: String, keepLocalHttp: Boolean = false): String {
        val typed = text.trim().replace('：', ':')
        if (typed.isEmpty()) return typed
        val scheme = SCHEME.find(typed) ?: return "https://$typed"
        val rest = typed.substring(scheme.range.last + 1)
        return when {
            scheme.groupValues[1].equals("https", ignoreCase = true) -> "https://$rest"
            !scheme.groupValues[1].equals("http", ignoreCase = true) -> typed
            keepLocalHttp && isLocal("http://$rest") -> "http://$rest"
            else -> "https://$rest"
        }
    }

    private fun isLocal(address: String): Boolean {
        val host = runCatching { URI(address).host?.lowercase() }.getOrNull() ?: return false
        if (host in LOCAL_HOSTS) return true
        val parts = host.split('.').map { it.toIntOrNull() ?: return false }
        if (parts.size != 4 || parts.any { it !in 0..255 }) return false
        return parts[0] == 10 || (parts[0] == 172 && parts[1] in 16..31) || (parts[0] == 192 && parts[1] == 168)
    }
}
