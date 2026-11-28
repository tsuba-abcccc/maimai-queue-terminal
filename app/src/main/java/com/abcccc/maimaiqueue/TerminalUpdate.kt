package com.abcccc.maimaiqueue

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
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

private fun <T> readUrl(url: URL, read: (java.io.InputStream) -> T): T {
    val connection = url.openConnection() as HttpURLConnection
    connection.instanceFollowRedirects = false
    connection.connectTimeout = 15000
    connection.readTimeout = 30000
    try {
        val code = connection.responseCode
        if (code != HttpURLConnection.HTTP_OK) throw HttpStatus(code)
        return connection.inputStream.use(read)
    } finally {
        connection.disconnect()
    }
}

private fun readMetadata(url: URL): String = readUrl(url) { stream ->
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

// Older deployments already expose the component version matrix. Use it only
// for information; an install always requires a complete OTA manifest.
private fun unpublishedNotice(directory: URL, reason: String): String {
    val reported = try {
        val matrix = JSONObject(readMetadata(URL(directory, "/api/queue-versions")))
        matrix.getJSONObject("components").getJSONObject("terminal").getString("latest_version")
            .takeIf { it.matches(Regex("[0-9][A-Za-z0-9.+-]{0,39}")) }
    } catch (_: Exception) {
        null
    }
    return listOfNotNull(reason, reported?.let { "服务端记录的最新终端版本为 $it。" })
        .joinToString("")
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

private fun prepareApk(context: Context, update: Update): File {
    val dir = File(context.cacheDir, "updates").apply { mkdirs() }
    val temp = File.createTempFile("download-", ".tmp", dir)
    try {
        val hash = MessageDigest.getInstance("SHA-256")
        readUrl(update.apk) { input ->
            temp.outputStream().use { output ->
                val buffer = ByteArray(65536)
                var total = 0L
                while (true) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    total += count
                    require(total <= 256L * 1024 * 1024)
                    hash.update(buffer, 0, count)
                    output.write(buffer, 0, count)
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

@Composable
internal fun TerminalUpdateRow(endpoint: String) {
    val directory = remember(endpoint) { terminalUpdateDirectory(endpoint) }
    if (directory == null) {
        Text("请先在设置中填写有效的 HTTPS 服务器地址。", color = SecondaryText, fontSize = 12.sp)
        return
    }
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var update by remember { mutableStateOf<Update?>(null) }
    var apk by remember { mutableStateOf<File?>(null) }
    var busy by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("") }
    val candidate = update
    val action = when {
        candidate == null -> "检查更新"
        apk == null -> "下载更新"
        else -> "安装更新"
    }
    val onClick: () -> Unit = {
        busy = true
        scope.launch {
            try {
                val ready = apk
                if (candidate == null) {
                    status = "正在检查更新。"
                    val result = withContext(Dispatchers.IO) { checkUpdate(directory) }
                    update = result
                    status = if (result == null) "当前已是最新版本。" else "发现新版本 ${result.version}。"
                } else if (ready == null) {
                    status = "正在下载并校验安装包。"
                    apk = withContext(Dispatchers.IO) { prepareApk(context, candidate) }
                    status = "安装包已校验。确认安装后，应用将关闭。"
                } else if (!context.packageManager.canRequestPackageInstalls()) {
                    status = "请在系统设置中允许安装应用。返回后点击“安装更新”。"
                    context.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:${context.packageName}")))
                } else {
                    val uri = FileProvider.getUriForFile(context, "${context.packageName}.updates", ready)
                    context.startActivity(Intent(Intent.ACTION_VIEW)
                        .setDataAndType(uri, "application/vnd.android.package-archive")
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
                }
            } catch (cancel: CancellationException) {
                throw cancel
            } catch (error: Exception) {
                status = when {
                    candidate == null -> updateCheckFailure(error)
                    apk == null -> "暂时无法下载或校验安装包，请稍后重试。"
                    else -> "暂时无法打开系统安装界面，请稍后重试。"
                }
            } finally {
                busy = false
            }
        }
    }
    Column(Modifier.fillMaxWidth()) {
        TextButton(enabled = !busy, onClick = onClick) {
            Text(action)
        }
        if (status.isNotEmpty()) {
            Text(status, color = SecondaryText, fontSize = 12.sp)
        }
    }
}
