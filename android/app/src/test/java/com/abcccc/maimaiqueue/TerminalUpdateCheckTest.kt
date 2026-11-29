package com.abcccc.maimaiqueue

import com.sun.net.httpserver.HttpServer
import java.net.InetSocketAddress
import java.net.URL
import org.junit.Assert.*
import org.junit.Test

class TerminalUpdateCheckTest {
    private val directory = "/terminal-updates/"
    private val published = """{"versionCode":999,"versionName":"2.0","tag":"v2","asset":"terminal.apk","sha256":"${"a".repeat(64)}"}"""

    private fun site(status: Int, content: String, verify: (URL) -> Unit) {
        val server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        val matrix = """{"components":{"terminal":{"latest_version":"1.0.0"}}}"""
        for ((path, response) in mapOf(directory + "terminal-update.json" to (status to content),
                "/api/queue-versions" to (200 to matrix))) {
            server.createContext(path) { exchange ->
                val bytes = response.second.toByteArray()
                exchange.sendResponseHeaders(response.first, bytes.size.toLong())
                exchange.responseBody.use { it.write(bytes) }
            }
        }
        server.start()
        try { verify(URL("http://127.0.0.1:${server.address.port}$directory")) }
        finally { server.stop(0) }
    }

    @Test fun distinguishesMissingManifestFromSpaFallbackAndBrokenManifest() {
        for ((response, expected) in listOf((404 to "missing") to "404",
            (200 to "<html>site</html>") to "网页", (200 to "{}") to "格式",
            (503 to "busy") to "503")) {
            site(response.first, response.second) { url ->
                val error = assertThrows(Exception::class.java) { checkUpdate(url) }
                val message = updateCheckFailure(error)
                assertTrue(message, message.contains(expected))
                if (expected in listOf("网页", "404")) assertTrue(message.contains("1.0.0"))
            }
        }
    }

    @Test fun offersOnlyNewerPublishedBuilds() {
        site(200, published) { assertEquals(URL(it, "v2/terminal.apk"), checkUpdate(it)?.apk) }
        site(200, published.replace("999", "1")) { assertNull(checkUpdate(it)) }
    }
}
