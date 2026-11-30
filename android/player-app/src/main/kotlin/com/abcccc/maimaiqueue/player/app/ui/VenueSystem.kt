package com.abcccc.maimaiqueue.player.app.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.abcccc.maimaiqueue.PrimaryText
import com.abcccc.maimaiqueue.SecondaryText
import com.abcccc.maimaiqueue.SystemBlue
import com.abcccc.maimaiqueue.Text
import com.abcccc.maimaiqueue.player.ComponentVersion
import com.abcccc.maimaiqueue.player.QueueSnapshot
import com.abcccc.maimaiqueue.player.ServerVersions
import com.abcccc.maimaiqueue.player.VersionComponent
import com.abcccc.maimaiqueue.player.app.BuildConfig
import com.abcccc.maimaiqueue.player.app.data.VenueScreenData
import com.abcccc.maimaiqueue.player.app.storage.SavedVenue

// 机厅与系统 (design Q6, mockup Q6): the current venue as the website's dialog lists it, the saved
// venues (switching, adding), and 版本信息 with the website's labels and lines (QueueStatusPanel.vue,
// clientVersionRows), plus the app's own version on the 移动端 row.

/** What the page has read. */
class VenueSystemState {
    var versions by mutableStateOf<ServerVersions?>(null)
    var loading by mutableStateOf(false)
    var error by mutableStateOf(false)
    /** The version row opened to its lines. */
    var expanded by mutableStateOf<String?>(null)
}

/** The website's VERSION_STATUS_LABELS. */
private fun versionStatusLabel(status: String): String = when (status) {
    "LATEST" -> "已是最新版本"
    "UPDATE_AVAILABLE" -> "有新版本"
    "PROJECT_UPDATE" -> "项目已发布新版本"
    "AHEAD" -> "高于公开版本"
    "UNAVAILABLE" -> "暂时不可用"
    else -> "暂时无法确认"
}

/** The website's versionText: “1.1.0（构建 3）”. */
private fun versionText(version: ComponentVersion?): String? {
    val text = version?.version?.trim()?.takeIf(String::isNotEmpty) ?: return null
    return version.build?.takeIf { it > 0 }?.let { "$text（构建 $it）" } ?: text
}

/**
 * The row's value, as the terminal's 各端版本: the current version, followed by its status where
 * that is not 已是最新版本; the status alone for a part that is not available.
 */
private fun versionSummary(component: VersionComponent): String {
    val status = versionStatusLabel(component.status)
    if (!component.available) return status
    val current = versionText(component.current) ?: if (component.key == "terminal") "尚未上报" else "未知"
    return if (component.status == "LATEST") current else "$current·$status"
}

@Composable
fun VenueSystemScreen(
    state: VenueSystemState,
    data: VenueScreenData,
    venues: List<SavedVenue>,
    current: SavedVenue?,
    onBack: () -> Unit,
    onSwitch: (SavedVenue) -> Unit,
    onAdd: () -> Unit,
    onRetry: () -> Unit
) {
    FullPage(title = "机厅与系统", subtitle = "当前机厅、现场终端和版本信息", onBack = onBack) {
        val snapshot = data.snapshot
        val fields = snapshot?.fields
        SectionLabel("当前机厅")
        RowGroup {
            KeyValueRow("机厅名称", fields?.venue?.name?.takeIf(String::isNotEmpty) ?: current?.name?.takeIf(String::isNotEmpty) ?: "尚未提供")
            RowDivider()
            KeyValueRow("机厅 ID", fields?.venue?.code?.takeIf(String::isNotEmpty) ?: "尚未分配")
            RowDivider()
            KeyValueRow("现场终端", data.terminalName ?: "尚未上报")
            RowDivider()
            val pageState = snapshot?.let { QueueSnapshot.pageState(it, System.currentTimeMillis(), loading = false, loadError = data.loadError) }
            KeyValueRow(
                "终端状态",
                QueueSnapshot.terminalStatusLabel(snapshot != null, pageState?.snapshotStale == true, fields?.terminalReportsOffline == true)
            )
        }
        SectionLabel("已保存的机厅")
        RowGroup {
            venues.forEach { venue ->
                val here = venue.origin == current?.origin
                Row(
                    Modifier.fillMaxWidth().heightIn(min = 52.dp).clickable(enabled = !here) { onSwitch(venue) }.padding(start = 14.dp, end = 10.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(Modifier.weight(1f).padding(vertical = 8.dp)) {
                        Text(venue.name.ifEmpty { venue.origin.substringAfter("://") }, color = PrimaryText, fontSize = 15.sp)
                        if (venue.name.isNotEmpty()) Text(venue.origin.substringAfter("://"), color = SecondaryText, fontSize = 12.sp, lineHeight = 16.sp)
                    }
                    if (here) Icon(Icons.Filled.Check, null, tint = SystemBlue, modifier = Modifier.size(20.dp)) else RowChevron(18.dp)
                }
                RowDivider()
            }
            Row(Modifier.fillMaxWidth().heightIn(min = 52.dp).clickable(onClick = onAdd).padding(horizontal = 14.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("添加机厅", color = SystemBlue, fontSize = 15.sp)
            }
        }
        SectionLabel("版本信息")
        val versions = state.versions
        when {
            state.loading && versions == null -> PageNote("正在读取版本信息", centred = true)
            versions == null -> {
                PageNote("暂时无法读取版本信息，请稍后重试。", centred = true)
                TextLink("重新读取", onClick = onRetry)
            }
            else -> {
                if (state.error) PageNote("更新失败，以下为上次读取的结果。")
                RowGroup {
                    versions.components.filter { it.name.isNotEmpty() }.forEachIndexed { index, component ->
                        if (index > 0) RowDivider()
                        val open = state.expanded == component.key
                        Row(
                            Modifier.fillMaxWidth().heightIn(min = 52.dp).clickable { state.expanded = if (open) null else component.key }
                                .padding(start = 14.dp, end = 10.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(component.name, color = PrimaryText, fontSize = 15.sp, modifier = Modifier.weight(1f))
                            Text(versionSummary(component), color = SecondaryText, fontSize = 14.sp)
                            Spacer(Modifier.size(4.dp))
                            RowChevron(18.dp)
                        }
                        if (open) {
                            // The website's lines; the 移动端 row also says which app is installed here.
                            val lines = buildList {
                                if (component.key == "mobile") add("这台手机" to "${BuildConfig.VERSION_NAME}（构建 ${BuildConfig.VERSION_CODE}）")
                                if (component.available) {
                                    val currentText = versionText(component.current)
                                    add("当前版本" to (currentText ?: if (component.key == "terminal") "尚未上报" else "未知"))
                                    val offered = if (component.key == "terminal") versionText(component.offered) else null
                                    if (offered != null && offered != currentText) add("可安装版本" to offered)
                                    versionText(component.published)?.let { add("项目最新版本" to it) }
                                }
                            }
                            lines.forEach { (label, value) -> KeyValueRow(label, value) }
                            component.notice?.let {
                                Text(it, color = SecondaryText, fontSize = 11.5.sp, lineHeight = 16.5.sp, modifier = Modifier.padding(start = 14.dp, end = 14.dp, bottom = 10.dp))
                            }
                        }
                    }
                }
            }
        }
        Spacer(Modifier.size(12.dp))
    }
}
