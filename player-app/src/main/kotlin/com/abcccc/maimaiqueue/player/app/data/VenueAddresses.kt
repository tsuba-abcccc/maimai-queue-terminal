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

    /** [keepLocalHttp]: debug builds only, so that the local demo server (plain http) can still be used. */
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

    private fun isLocal(address: String): Boolean =
        runCatching { URI(address).host?.lowercase() in LOCAL_HOSTS }.getOrDefault(false)
}
