package com.abcccc.maimaiqueue.player.app.ui

import android.graphics.BitmapFactory
import android.util.LruCache
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import com.abcccc.maimaiqueue.NeutralBadgeBackground
import com.abcccc.maimaiqueue.player.app.appGraph
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.net.HttpURLConnection
import java.net.URL

/**
 * Players' avatar pictures (avatar_url, a public 512 × 512 WebP of the venue's server), read off
 * the main thread and decoded at the size they are shown (design 10.3, item 5), kept in memory
 * while the app runs.
 */
object AvatarPictures {
    private const val MAX_BYTES = 4 * 1024 * 1024
    private val cache = LruCache<String, ImageBitmap>(24)

    fun cached(url: String, sizePx: Int): ImageBitmap? = cache.get("$sizePx|$url")

    suspend fun load(url: String, sizePx: Int): ImageBitmap? {
        cached(url, sizePx)?.let { return it }
        return withContext(Dispatchers.IO) {
            try {
                val connection = URL(url).openConnection() as HttpURLConnection
                connection.connectTimeout = 10_000
                connection.readTimeout = 15_000
                val bytes = try {
                    if (connection.responseCode !in 200..299) return@withContext null
                    connection.inputStream.use { input ->
                        val data = input.readNBytes(MAX_BYTES + 1)
                        if (data.size > MAX_BYTES) return@withContext null
                        data
                    }
                } finally {
                    connection.disconnect()
                }
                val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
                var sample = 1
                while (bounds.outWidth / (sample * 2) >= sizePx && bounds.outHeight / (sample * 2) >= sizePx) sample *= 2
                val bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample })
                    ?: return@withContext null
                bitmap.asImageBitmap().also { cache.put("$sizePx|$url", it) }
            } catch (cancel: CancellationException) {
                throw cancel
            } catch (_: Exception) {
                null
            }
        }
    }
}

/**
 * The picture's address at the venue the app is connected to: avatar_url names the website's
 * origin (the server's CORS_ORIGIN), which is the same server at a venue but may differ in a
 * test setup, while the picture is always served by the server the app talks to.
 */
internal fun avatarAddress(url: String, venueOrigin: String?): String {
    if (venueOrigin.isNullOrBlank()) return url
    val uri = runCatching { java.net.URI(url) }.getOrNull() ?: return url
    val path = uri.rawPath?.takeIf { it.startsWith("/") } ?: return url
    return venueOrigin.trimEnd('/') + path + (uri.rawQuery?.let { "?$it" } ?: "")
}

/** A player's avatar picture in a circle of [size]; a plain grey circle until it has been read. */
@Composable
fun PlayerAvatarPicture(avatarUrl: String, size: Int) {
    val context = LocalContext.current
    val url = remember(avatarUrl) { avatarAddress(avatarUrl, context.appGraph.preferences.currentVenue()?.origin) }
    val sizePx = with(LocalDensity.current) { size.dp.roundToPx() }
    var picture by remember(url, sizePx) { mutableStateOf(AvatarPictures.cached(url, sizePx)) }
    LaunchedEffect(url, sizePx) { if (picture == null) picture = AvatarPictures.load(url, sizePx) }
    Box(Modifier.size(size.dp).clip(CircleShape).background(NeutralBadgeBackground)) {
        picture?.let { Image(it, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize()) }
    }
}
