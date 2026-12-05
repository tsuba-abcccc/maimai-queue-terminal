package com.abcccc.maimaiqueue.player.app.update

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.FileProvider
import com.abcccc.maimaiqueue.player.MobileUpdate
import com.abcccc.maimaiqueue.player.MobileUpdates
import com.abcccc.maimaiqueue.player.PlayerApi
import com.abcccc.maimaiqueue.player.app.BuildConfig
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * 应用详情 → 检查更新 (P8, design 4.8): the terminal's updater (app TerminalUpdate.kt) for the
 * player app, with its steps and sentences. The package comes from the current venue's server,
 * is checked against the manifest's SHA-256, its package name and build number, and is then
 * handed to the system installer. Closing the page does not stop a download.
 */
object AppUpdater {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var origin: String? = null

    var update by mutableStateOf<MobileUpdate?>(null)
        private set
    var apk by mutableStateOf<File?>(null)
        private set
    var busy by mutableStateOf(false)
        private set
    var status by mutableStateOf("")
        private set
    /** The percent downloaded while a download runs. */
    var progress by mutableStateOf<Int?>(null)
        private set

    /** When the last check without words started (see [checkQuietly]). */
    private var quietCheckedAt = 0L

    /**
     * The build whose 下载更新 was tapped in 发现新版本 (P9) since the app was started: not offered
     * again until the app is started anew (MobileUpdatePrompt.shouldOpen).
     */
    var offeredVersionCode by mutableStateOf<Long?>(null)
        private set

    /** Starts afresh for another venue; keeps everything while it stays the same. */
    fun bind(venueOrigin: String) {
        if (origin == venueOrigin || busy) return
        origin = venueOrigin
        update = null
        apk = null
        status = ""
        progress = null
        quietCheckedAt = 0L
    }

    /**
     * On opening the app and on coming back to the front (design 4.8): a check without words, at
     * most once an hour (MobileUpdates.quietCheckDue), so that 应用详情 on P1 shows the blue dot and
     * 发现新版本 (P9) opens; nothing is said when it fails. A newer package shows on P8 as if
     * 检查更新 had found it, and a build newer than the one found earlier replaces it, until a
     * download has started.
     */
    fun checkQuietly(api: PlayerApi) {
        val checkedOrigin = origin ?: return
        if (busy || apk != null) return
        val now = System.currentTimeMillis()
        if (!MobileUpdates.quietCheckDue(quietCheckedAt, now)) return
        quietCheckedAt = now
        scope.launch {
            val found = try {
                withContext(Dispatchers.IO) { api.checkMobileUpdate(BuildConfig.VERSION_CODE.toLong()) }
            } catch (cancel: CancellationException) {
                throw cancel
            } catch (_: Exception) {
                null
            }
            val known = update
            if (found != null && origin == checkedOrigin && !busy && apk == null &&
                (known == null || found.versionCode > known.versionCode)
            ) {
                update = found
                status = "发现新版本 ${found.versionName}。"
            }
        }
    }

    /**
     * 下载更新 in 发现新版本 (P9): the download starts at once, as the same button on P8 starts it,
     * and the sheet is not offered again until the app is started anew.
     */
    fun downloadOffered(context: Context, api: PlayerApi) {
        val offered = update ?: return
        offeredVersionCode = offered.versionCode
        if (apk == null) act(context, api)
    }

    val action: String
        get() = when {
            update == null -> "检查更新"
            apk == null -> "下载更新"
            else -> "安装更新"
        }

    /** What the page shows under the button. */
    val shownStatus: String get() = progress?.let { "正在下载安装包，已完成 $it%。" } ?: status

    fun act(context: Context, api: PlayerApi) {
        if (origin == null || busy) return
        val appContext = context.applicationContext
        val candidate = update
        val ready = apk
        if (candidate != null && ready != null) {
            install(context, ready)
            return
        }
        busy = true
        scope.launch {
            try {
                if (candidate == null) {
                    status = "正在检查更新。"
                    val result = withContext(Dispatchers.IO) { api.checkMobileUpdate(BuildConfig.VERSION_CODE.toLong()) }
                    update = result
                    status = if (result == null) "当前已是最新版本。" else "发现新版本 ${result.versionName}。"
                } else {
                    progress = 0
                    status = "正在下载安装包。"
                    val file = withContext(Dispatchers.IO) {
                        download(appContext, candidate) { percent -> scope.launch { if (busy) progress = percent } }
                    }
                    progress = null
                    apk = file
                    status = "安装包已校验。确认安装后，应用将关闭。"
                }
            } catch (cancel: CancellationException) {
                throw cancel
            } catch (error: Exception) {
                progress = null
                status = if (candidate == null) MobileUpdates.checkFailure(error) else "暂时无法下载或校验安装包，请稍后重试。"
            } finally {
                busy = false
            }
        }
    }

    private fun download(context: Context, update: MobileUpdate, onProgress: (Int) -> Unit): File {
        val dir = File(context.cacheDir, "updates").apply { mkdirs() }
        val temp = File.createTempFile("download-", ".tmp", dir)
        try {
            val hash = MessageDigest.getInstance("SHA-256")
            val connection = URL(update.apkUrl).openConnection() as HttpURLConnection
            connection.connectTimeout = 15_000
            connection.readTimeout = 30_000
            try {
                require(connection.responseCode in 200..299)
                val length = connection.contentLengthLong
                connection.inputStream.use { input ->
                    temp.outputStream().use { output ->
                        val buffer = ByteArray(65536)
                        var total = 0L
                        var reported = -1
                        while (true) {
                            val count = input.read(buffer)
                            if (count < 0) break
                            total += count
                            require(total <= MAX_PACKAGE_BYTES)
                            hash.update(buffer, 0, count)
                            output.write(buffer, 0, count)
                            if (length > 0L) {
                                val percent = MobileUpdates.downloadPercent(total, length)
                                if (percent != reported) {
                                    reported = percent
                                    onProgress(percent)
                                }
                            }
                        }
                    }
                }
            } finally {
                connection.disconnect()
            }
            require(hash.digest().joinToString("") { "%02x".format(it) } == update.sha256)
            val info = context.packageManager.getPackageArchiveInfo(temp.path, 0)
            require(info?.packageName == context.packageName && info.longVersionCode == update.versionCode)
            val apk = File(dir, "${update.sha256}.apk")
            check(temp.renameTo(apk))
            return apk
        } finally {
            temp.delete()
        }
    }

    private fun install(context: Context, ready: File) {
        try {
            if (!context.packageManager.canRequestPackageInstalls()) {
                status = "请在系统设置中允许安装应用。返回后点击“安装更新”。"
                context.startActivity(
                    Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}"))
                )
            } else {
                val uri = FileProvider.getUriForFile(context, "${context.packageName}.files", ready)
                context.startActivity(
                    Intent(Intent.ACTION_VIEW)
                        .setDataAndType(uri, "application/vnd.android.package-archive")
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                )
            }
        } catch (_: Exception) {
            status = "暂时无法打开系统安装界面，请稍后重试。"
        }
    }

    private const val MAX_PACKAGE_BYTES = 256L * 1024 * 1024
}
