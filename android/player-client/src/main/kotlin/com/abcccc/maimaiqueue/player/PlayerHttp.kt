package com.abcccc.maimaiqueue.player

import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

class PlayerHttpRequest(
    val method: String,
    val url: String,
    val headers: Map<String, String> = emptyMap(),
    val body: ByteArray? = null,
    val timeoutMillis: Int = CommandDelivery.REQUEST_TIMEOUT_MS
)

class PlayerHttpResponse(val status: Int, val body: String)

/** One HTTP exchange. Throws [ConnectionLostException] when the server gives no answer. */
fun interface PlayerHttp {
    fun execute(request: PlayerHttpRequest): PlayerHttpResponse
}

/**
 * [PlayerHttp] over HttpURLConnection, as the terminal and the management app talk to the server.
 * Blocks; call it off the main thread.
 */
class UrlConnectionPlayerHttp : PlayerHttp {
    override fun execute(request: PlayerHttpRequest): PlayerHttpResponse {
        var connection: HttpURLConnection? = null
        try {
            connection = (URL(request.url).openConnection() as HttpURLConnection).apply {
                requestMethod = request.method
                connectTimeout = request.timeoutMillis
                readTimeout = request.timeoutMillis
                useCaches = false
                instanceFollowRedirects = false
                request.headers.forEach { (name, value) -> setRequestProperty(name, value) }
                if (request.body != null) {
                    // Not in streaming mode: with it, the JDK drops the body of a 401 answer
                    // ("cannot retry due to server authentication, in streaming mode"), and the
                    // server's sentence for a refused sign-in would be lost. Bodies are small.
                    doOutput = true
                    outputStream.use { it.write(request.body) }
                }
            }
            val status = connection.responseCode
            val stream = if (status in 200..399) connection.inputStream else connection.errorStream
            val body = stream?.use { input ->
                // Answers are small JSON objects; anything larger is not from this server.
                val bytes = input.readNBytes(MAX_RESPONSE_BYTES + 1)
                if (bytes.size > MAX_RESPONSE_BYTES) throw IOException("response too large")
                String(bytes, Charsets.UTF_8)
            }.orEmpty()
            return PlayerHttpResponse(status, body)
        } catch (error: IOException) {
            throw ConnectionLostException(error)
        } finally {
            connection?.disconnect()
        }
    }

    private companion object {
        const val MAX_RESPONSE_BYTES = 4 * 1024 * 1024
    }
}
