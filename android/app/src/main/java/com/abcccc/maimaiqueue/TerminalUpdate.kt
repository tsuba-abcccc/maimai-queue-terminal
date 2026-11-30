package com.abcccc.maimaiqueue

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.withContext
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

internal fun terminalUpdateDirectory(endpoint: String): URL? = runCatching {
    val uri = java.net.URI(endpoint.trim())
    require(uri.scheme.equals("https", ignoreCase = true) && !uri.host.isNullOrBlank() && uri.userInfo == null)
    uri.resolve("/terminal-updates/").toURL()
}.getOrNull()
internal data class Update(val code: Long, val version: String, val apk: URL, val digest: String)

private class HttpStatus(val code: Int) : java.io.IOException()
private class UpdateSiteProblem(message: String) : java.io.IOException(message)

/** [read] also gets the length the server announces, or -1 when it does not say. */
private fun <T> readUrl(url: URL, read: (java.io.InputStream, Long) -> T): T {
    val connection = url.openConnection() as HttpURLConnection
    connection.instanceFollowRedirects = false
    connection.connectTimeout = 15000
    connection.readTimeout = 30000
    try {
        val code = connection.responseCode
        if (code != HttpURLConnection.HTTP_OK) throw HttpStatus(code)
        val length = connection.contentLengthLong
        return connection.inputStream.use { read(it, length) }
    } finally {
        connection.disconnect()
    }
}

private fun readMetadata(url: URL): String = readUrl(url) { stream, _ ->
    val bytes = ByteArray(8193)
    var used = 0
    while (used < bytes.size) {
        val count = stream.read(bytes, used, bytes.size - used)
        if (count < 0) break
        used += count
    }
    require(used < bytes.size)
    String(bytes, 0, used, Charsets.UTF_8).trim().removePrefix("\uFEFF")
}

/** What the terminal uses from /api/versions (docs/plans/version-api-plan.md). */
internal data class ServerVersions(
    /** The version of the project server code this venue runs. */
    val serverVersion: String?,
    /** The terminal of the project's latest release, such as 1.0.2（构建 76）. */
    val publishedTerminal: String?
)

private val versionText = Regex("[0-9][A-Za-z0-9.+-]{0,39}")

internal fun parseServerVersions(raw: String): ServerVersions {
    val components = JSONObject(raw).getJSONArray("components")
    var server: String? = null
    var published: String? = null
    for (index in 0 until components.length()) {
        val component = components.optJSONObject(index) ?: continue
        when (component.optString("key")) {
            "server" -> server = component.optJSONObject("current")?.optString("version")
                ?.takeIf { it.matches(versionText) }
            "terminal" -> published = component.optJSONObject("published")?.let { release ->
                release.optString("version").takeIf { it.matches(versionText) }?.let { version ->
                    val build = release.optLong("build", 0L)
                    if (build > 0L) "$version（构建 $build）" else version
                }
            }
        }
    }
    return ServerVersions(server, published)
}

/**
 * Every part's version as the venue server reports it (/api/versions), for the 各端版本 list of
 * 应用详情; null when it cannot be read (an older server). The formatting of times is not used.
 */
internal fun readVersionList(directory: URL): VersionList? = try {
    parseVersionList(readMetadata(URL(directory, "/api/versions"))) { "" }
} catch (_: Exception) {
    null
}

/** The versions the venue server reports, or null when it cannot be read (an older server). */
internal fun readServerVersions(directory: URL): ServerVersions? = try {
    parseServerVersions(readMetadata(URL(directory, "/api/versions")))
} catch (_: Exception) {
    null
}

// Says which terminal the project has released, so that a missing manifest is plain. Older
// servers only have the version matrix; either is for information, an install always requires
// a complete OTA manifest.
private fun unpublishedNotice(directory: URL, reason: String): String {
    val published = readServerVersions(directory)?.publishedTerminal
    val reported = if (published != null) {
        "项目最新发布的现场终端版本为 $published。"
    } else {
        try {
            val matrix = JSONObject(readMetadata(URL(directory, "/api/queue-versions")))
            matrix.getJSONObject("components").getJSONObject("terminal").getString("latest_version")
                .takeIf { it.matches(versionText) }
                ?.let { "服务端记录的最新终端版本为 $it。" }
        } catch (_: Exception) {
            null
        }
    }
    return listOfNotNull(reason, reported).joinToString("")
}

internal fun checkUpdate(directory: URL): Update? {
    val raw = try {
        readMetadata(URL(directory, "terminal-update.json"))
    } catch (failure: HttpStatus) {
        if (failure.code != 404) throw failure
        throw UpdateSiteProblem(unpublishedNotice(directory, "服务端尚未提供更新清单（HTTP 404），请联系管理员。"))
    }
    if (raw.startsWith("<")) {
        throw UpdateSiteProblem(unpublishedNotice(directory, "更新地址返回了网页，请联系管理员核对更新地址。"))
    }
    val manifest = JSONObject(raw)
    val code = manifest.getLong("versionCode")
    require(code > 0)
    val tag = manifest.getString("tag")
    val asset = manifest.getString("asset")
    require(tag.matches(Regex("[A-Za-z0-9_-][A-Za-z0-9._-]*")))
    require(asset.matches(Regex("[A-Za-z0-9_-][A-Za-z0-9._-]*\\.apk")))
    val digest = manifest.getString("sha256").lowercase()
    require(digest.matches(Regex("[0-9a-f]{64}")))
    val version = manifest.getString("versionName")
    require(version.isNotBlank())
    if (code <= BuildConfig.VERSION_CODE) return null
    return Update(code, version, URL(directory, "$tag/$asset"), digest)
}

/** [onProgress] gets the whole percent downloaded each time it rises, when the length is known. */
private fun prepareApk(context: Context, update: Update, onProgress: (Int) -> Unit = {}): File {
    val dir = File(context.cacheDir, "updates").apply { mkdirs() }
    val temp = File.createTempFile("download-", ".tmp", dir)
    try {
        val hash = MessageDigest.getInstance("SHA-256")
        readUrl(update.apk) { input, length ->
            temp.outputStream().use { output ->
                val buffer = ByteArray(65536)
                var total = 0L
                var reported = -1
                while (true) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    total += count
                    require(total <= 256L * 1024 * 1024)
                    hash.update(buffer, 0, count)
                    output.write(buffer, 0, count)
                    if (length > 0L) {
                        val percent = downloadPercent(total, length)
                        if (percent != reported) {
                            reported = percent
                            onProgress(percent)
                        }
                    }
                }
            }
        }
        require(hash.digest().joinToString("") { "%02x".format(it) } == update.digest)
        val info = context.packageManager.getPackageArchiveInfo(temp.path, 0)
        require(info?.packageName == context.packageName && info.longVersionCode == update.code)
        val apk = File(dir, "${update.digest}.apk")
        check(temp.renameTo(apk))
        return apk
    } finally {
        temp.delete()
    }
}

internal fun updateCheckFailure(error: Exception): String = when (error) {
    is UpdateSiteProblem -> error.message.orEmpty()
    is HttpStatus -> "服务器返回 HTTP ${error.code}。"
    is java.net.UnknownHostException -> "无法解析服务器地址。"
    is java.net.SocketTimeoutException -> "连接服务器超时。"
    is javax.net.ssl.SSLException -> "无法建立安全连接，请检查设备时间或服务器证书。"
    is org.json.JSONException, is IllegalArgumentException -> "更新清单格式有误，请联系管理员。"
    else -> "暂时无法连接服务器，请稍后重试。"
}

/**
 * The whole percent of [total] bytes out of [length], at most 99 until the last byte (100 would
 * read as done while the package is still being checked).
 */
internal fun downloadPercent(total: Long, length: Long): Int = when {
    length <= 0L -> 0
    total >= length -> 100
    else -> (total * 100 / length).toInt().coerceIn(0, 99)
}

/**
 * Checking, downloading and installing an update, for the whole app rather than the 应用详情
 * dialog: closing the dialog no longer stops a download, and reopening it shows where it is
 * (maintainer, 2026-11-28: “下载更新时不应该因为关闭弹窗暂停下载”). The download shows the
 * percent done (“不要进度条了，百分比就行”).
 */
internal object TerminalUpdater {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var directory: URL? = null

    var update by mutableStateOf<Update?>(null)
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

    /** Starts afresh when the sync server changes; keeps everything while it stays the same. */
    fun bind(target: URL) {
        if (directory == target) return
        if (busy) return
        directory = target
        update = null
        apk = null
        status = ""
        progress = null
    }

    val action: String
        get() = when {
            update == null -> "检查更新"
            apk == null -> "下载更新"
            else -> "安装更新"
        }

    fun act(context: Context) {
        val target = directory ?: return
        if (busy) return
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
                    val result = withContext(Dispatchers.IO) { checkUpdate(target) }
                    update = result
                    status = if (result == null) "当前已是最新版本。" else "发现新版本 ${result.version}。"
                } else {
                    progress = 0
                    status = "正在下载安装包。"
                    val file = withContext(Dispatchers.IO) {
                        prepareApk(appContext, candidate) { percent ->
                            scope.launch { if (busy) progress = percent }
                        }
                    }
                    progress = null
                    apk = file
                    status = "安装包已校验。确认安装后，应用将关闭。"
                }
            } catch (cancel: CancellationException) {
                throw cancel
            } catch (error: Exception) {
                progress = null
                status = if (candidate == null) {
                    updateCheckFailure(error)
                } else {
                    "暂时无法下载或校验安装包，请稍后重试。"
                }
            } finally {
                busy = false
            }
        }
    }

    private fun install(context: Context, ready: File) {
        try {
            if (!context.packageManager.canRequestPackageInstalls()) {
                status = "请在系统设置中允许安装应用。返回后点击“安装更新”。"
                context.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:${context.packageName}")))
            } else {
                val uri = FileProvider.getUriForFile(context, "${context.packageName}.updates", ready)
                context.startActivity(Intent(Intent.ACTION_VIEW)
                    .setDataAndType(uri, "application/vnd.android.package-archive")
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
            }
        } catch (error: Exception) {
            status = "暂时无法打开系统安装界面，请稍后重试。"
        }
    }
}

@Composable
internal fun TerminalUpdateRow(
    endpoint: String,
    /** The button of the dialog it stands in: what it says, whether it can be used, what it does. */
    button: @Composable (text: String, enabled: Boolean, onClick: () -> Unit) -> Unit
) {
    val directory = remember(endpoint) { terminalUpdateDirectory(endpoint) }
    if (directory == null) {
        Text(
            "请先在设置中填写有效的 HTTPS 服务器地址。",
            color = SecondaryText,
            fontSize = QueueTextSize.Body,
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp)
        )
        return
    }
    val context = LocalContext.current
    LaunchedEffect(directory) { TerminalUpdater.bind(directory) }
    val updater = TerminalUpdater
    val shownStatus = updater.progress?.let { "正在下载安装包，已完成 $it%。" } ?: updater.status
    Row(
        Modifier.fillMaxWidth().padding(start = 16.dp, end = 12.dp, top = 8.dp, bottom = 8.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(
            shownStatus.ifEmpty { "在线更新" },
            color = SecondaryText,
            fontSize = QueueTextSize.Body,
            lineHeight = 19.sp,
            modifier = Modifier.weight(1f).padding(end = 12.dp)
        )
        button(updater.action, !updater.busy) { updater.act(context) }
    }
}
