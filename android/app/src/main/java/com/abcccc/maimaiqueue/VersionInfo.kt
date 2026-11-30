package com.abcccc.maimaiqueue

import org.json.JSONObject

/*
 * The version list of /api/versions as clients show it (docs/plans/version-api-plan.md,
 * mockup docs/mockups/versions-mockup.html, approved 2026-11-28). The website
 * (QueueStatusPanel.vue) uses the same labels, lines and caption.
 */

internal enum class VersionTone { GOOD, ATTENTION, NEUTRAL }

internal data class VersionLine(val label: String, val value: String)

internal data class VersionRow(
    val key: String,
    val name: String,
    val statusLabel: String,
    val tone: VersionTone,
    val lines: List<VersionLine>,
    val notice: String?
)

internal data class VersionList(val caption: String, val rows: List<VersionRow>)

/**
 * One line for the terminal's 应用详情 (各端版本): the current version, with its status where it is
 * not 已是最新版本, or the status alone where no version is known (an unavailable part).
 */
internal fun VersionRow.summary(): String {
    val current = lines.firstOrNull { it.label == "当前版本" }?.value ?: return statusLabel
    return if (tone == VersionTone.GOOD) current else "$current·$statusLabel"
}

private val versionValue = Regex("[0-9][A-Za-z0-9.+-]{0,39}")

private fun versionText(source: JSONObject?): String? {
    val version = source?.optString("version")?.takeIf { it.matches(versionValue) } ?: return null
    val build = source.optLong("build", 0L)
    return if (build > 0L) "$version（构建 $build）" else version
}

private fun sameVersion(left: JSONObject?, right: JSONObject?): Boolean =
    left != null && right != null &&
        left.optString("version") == right.optString("version") &&
        left.optLong("build", 0L) == right.optLong("build", 0L)

internal fun versionStatusLabel(status: String): Pair<String, VersionTone> = when (status) {
    "LATEST" -> "已是最新版本" to VersionTone.GOOD
    "UPDATE_AVAILABLE" -> "有新版本" to VersionTone.ATTENTION
    "PROJECT_UPDATE" -> "项目已发布新版本" to VersionTone.ATTENTION
    "AHEAD" -> "高于公开版本" to VersionTone.NEUTRAL
    "UNAVAILABLE" -> "暂时不可用" to VersionTone.NEUTRAL
    else -> "暂时无法确认" to VersionTone.NEUTRAL
}

/** [formatTime] turns epoch milliseconds into the short time the lists show, such as 11/28 16:02. */
internal fun parseVersionList(raw: String, formatTime: (Long) -> String): VersionList {
    val source = JSONObject(raw)
    val published = source.optJSONObject("published")
    val checkedAt = published?.optLong("checked_at", 0L)?.takeIf { it > 0L }
    val caption = when {
        published?.optBoolean("enabled", false) != true ->
            "机厅未开启项目最新版本查询，以下只显示机厅当前的版本。"
        checkedAt != null -> "项目最新版本查询于 ${formatTime(checkedAt)}。"
        else -> "暂时无法查询项目最新版本，以下只显示机厅当前的版本。"
    }
    val components = source.getJSONArray("components")
    val rows = (0 until components.length()).mapNotNull { index ->
        val component = components.optJSONObject(index) ?: return@mapNotNull null
        val key = component.optString("key")
        val name = component.optString("name").takeIf { it.isNotBlank() } ?: return@mapNotNull null
        val (label, tone) = versionStatusLabel(component.optString("status"))
        val current = component.optJSONObject("current")
        val offered = component.optJSONObject("offered")
        val latest = component.optJSONObject("published")
        val lines = buildList {
            if (component.optBoolean("available", true)) {
                add(VersionLine("当前版本", versionText(current) ?: if (key == "terminal") "尚未上报" else "未知"))
                // Only where the venue offers something other than what the terminal runs.
                if (key == "terminal" && offered != null && !sameVersion(offered, current)) {
                    versionText(offered)?.let { add(VersionLine("可安装版本", it)) }
                }
                versionText(latest)?.let { add(VersionLine("项目最新版本", it)) }
                if (key == "terminal") {
                    current?.optLong("reported_at", 0L)?.takeIf { it > 0L }?.let {
                        add(VersionLine("最后上报", formatTime(it)))
                    }
                }
            }
        }
        VersionRow(
            key = key,
            name = name,
            statusLabel = label,
            tone = tone,
            lines = lines,
            notice = component.optString("notice").takeIf { it.isNotBlank() }
        )
    }
    return VersionList(caption, rows)
}
