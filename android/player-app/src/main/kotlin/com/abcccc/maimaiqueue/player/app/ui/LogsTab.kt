package com.abcccc.maimaiqueue.player.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.abcccc.maimaiqueue.CardBackground
import com.abcccc.maimaiqueue.PrimaryText
import com.abcccc.maimaiqueue.SecondaryText
import com.abcccc.maimaiqueue.Separator
import com.abcccc.maimaiqueue.SoftBlue
import com.abcccc.maimaiqueue.SystemBlue
import com.abcccc.maimaiqueue.TertiaryText
import com.abcccc.maimaiqueue.Text
import com.abcccc.maimaiqueue.player.LogEvent
import com.abcccc.maimaiqueue.player.PlayerApi
import com.abcccc.maimaiqueue.player.QueueMachine
import com.abcccc.maimaiqueue.player.QueueSnapshot
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.time.Instant
import java.time.ZoneId

// 操作日志 (design 2.6, mockup L1): the website's log, its two groups of filters and its sentences
// (QueueStatusPanel.vue, the logs section). Read when the tab opens and on pull to refresh only, so
// that the list being read does not move.

/** The website's source filters (logSourceDefinitions), in its order. */
private val LOG_SOURCES = listOf(
    "ALL" to "全部来源",
    "ON_SITE_TERMINAL" to "现场终端",
    "QQ_BOT" to "QQ Bot",
    "SYSTEM_AUTOMATIC" to "系统自动",
    "MOBILE_APP" to "移动端",
    "WEBSITE_REMOTE" to "网页端",
    "MOBILE_DEVICE" to "移动设备",
    "MANAGEMENT_APP" to "管理端"
)

class LogsState {
    var logs by mutableStateOf<List<LogEvent>>(emptyList())
    var nextCursor by mutableStateOf<Long?>(null)
    var loading by mutableStateOf(false)
    var loadingMore by mutableStateOf(false)
    var error by mutableStateOf(false)
    var queueId by mutableStateOf<String?>(null)
    var machineFilter by mutableStateOf("ALL")
    var sourceFilter by mutableStateOf("ALL")

    /** loadCurrentLogs of the website: [reset] reads the newest page, otherwise the one before. */
    suspend fun load(api: PlayerApi, currentQueueId: String?, reset: Boolean) {
        if (currentQueueId == null || loading || loadingMore) return
        if (reset) loading = true else loadingMore = true
        error = false
        try {
            val payload = withContext(Dispatchers.IO) {
                api.readQueueLogs(currentQueueId, 50, if (reset) null else nextCursor)
            }
            val page = payload.optJSONArray("logs")?.let { array ->
                (0 until array.length()).mapNotNull { array.optJSONObject(it) }.map(QueueSnapshot::normalizeLogEvent)
            }.orEmpty()
            logs = if (reset || queueId != currentQueueId) page else logs + page.filter { event -> logs.none { it.eventId == event.eventId } }
            queueId = currentQueueId
            nextCursor = QueueSnapshot.toNonNegativeInteger(payload.opt("next_cursor"))
        } catch (_: Exception) {
            error = true
        } finally {
            loading = false
            loadingMore = false
        }
    }

    fun filtered(machines: List<QueueMachine>): List<LogEvent> {
        val byMachine = when (machineFilter) {
            "ALL" -> logs
            "SYSTEM" -> logs.filter { it.machineId.isNullOrEmpty() }
            else -> logs.filter { event ->
                if (event.machineStableId != null) {
                    event.machineStableId == machineFilter
                } else {
                    event.machineId == machines.firstOrNull { it.stableId == machineFilter }?.id
                }
            }
        }
        return if (sourceFilter == "ALL") byMachine else byMachine.filter { it.operationSource == sourceFilter }
    }
}

/** The website's fullTimeText: month/day and the time, 24 hours. */
fun logTimeText(millis: Long?, zone: ZoneId = ZoneId.systemDefault()): String {
    val date = QueueSnapshot.parseDate(millis) ?: return "尚无记录"
    val time = Instant.ofEpochMilli(date).atZone(zone)
    return "${time.monthValue}/${time.dayOfMonth} %02d:%02d".format(time.hour, time.minute)
}

@Composable
fun LogsTab(state: LogsState, machines: List<QueueMachine>, ownRegistrationIds: Set<String>, onRetry: () -> Unit, onMore: () -> Unit) {
    TabPageHeader("操作日志")
    Text(
        "仅显示与公开排队状态有关的变动，不包含联系方式或玩家资料。",
        color = SecondaryText,
        fontSize = 12.sp,
        lineHeight = 17.sp,
        modifier = Modifier.padding(top = 4.dp)
    )
    ChipLabel("范围")
    Chips(listOf("ALL" to "全部") + machines.map { (it.stableId ?: it.id) to "机台 ${it.id}" } + ("SYSTEM" to "机厅"), state.machineFilter) {
        state.machineFilter = it
    }
    ChipLabel("来源")
    Chips(LOG_SOURCES, state.sourceFilter) { state.sourceFilter = it }
    val shown = state.filtered(machines)
    when {
        state.loading && state.logs.isEmpty() -> EmptyLog(null, "正在读取操作日志")
        state.error && state.logs.isEmpty() -> {
            EmptyLog("暂时无法读取操作日志", "队列状态仍可正常查看。请稍后重新读取操作日志。")
            TextLink("重新读取", onClick = onRetry)
        }
        shown.isEmpty() -> EmptyLog(
            if (state.logs.isNotEmpty()) "这个筛选范围内没有操作日志" else "还没有可显示的操作日志",
            "现场终端同步后发生的队列变动会显示在这里。"
        )
        else -> {
            Column(Modifier.padding(top = 12.dp).fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(CardBackground)) {
                shown.forEachIndexed { index, event ->
                    if (index > 0) RowDivider()
                    LogEntry(event, machines, event.registrationIds.any { it in ownRegistrationIds })
                }
            }
            if (state.nextCursor != null && !state.error) {
                TextLink(if (state.loadingMore) "正在读取" else "查看更早的操作日志", onClick = onMore)
            }
        }
    }
    Spacer(Modifier.height(16.dp))
}

@Composable
private fun ChipLabel(text: String) {
    Text(text, color = TertiaryText, fontSize = 11.sp, fontWeight = FontWeight.Medium, modifier = Modifier.padding(top = 10.dp))
}

@Composable
private fun Chips(options: List<Pair<String, String>>, selected: String, onSelect: (String) -> Unit) {
    Row(
        Modifier.padding(top = 8.dp).fillMaxWidth().horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(6.dp)
    ) {
        options.forEach { (value, label) ->
            val on = value == selected
            Box(
                Modifier.height(32.dp).clip(RoundedCornerShape(16.dp)).background(if (on) SoftBlue else CardBackground)
                    .then(if (on) Modifier else Modifier.border(1.dp, Separator, RoundedCornerShape(16.dp)))
                    .clickable { onSelect(value) }.padding(horizontal = 12.dp),
                contentAlignment = Alignment.Center
            ) {
                Text(label, color = if (on) SystemBlue else SecondaryText, fontSize = 13.sp, fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal)
            }
        }
    }
}

@Composable
internal fun LogEntry(event: LogEvent, machines: List<QueueMachine>, mine: Boolean) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 11.dp)) {
        Row(verticalAlignment = Alignment.Top) {
            Text(event.title, color = PrimaryText, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, lineHeight = 20.sp, modifier = Modifier.weight(1f))
            Spacer(Modifier.width(8.dp))
            Text(logTimeText(event.occurredAt), color = TertiaryText, fontSize = 11.sp, fontWeight = FontWeight.Medium, modifier = Modifier.padding(top = 3.dp))
        }
        if (event.detail.isNotEmpty()) {
            Text(event.detail, color = SecondaryText, fontSize = 12.sp, lineHeight = 17.sp, modifier = Modifier.padding(top = 2.dp))
        }
        Row(Modifier.padding(top = 3.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(
                listOf(
                    QueueSnapshot.logMachineLabel(machines, event),
                    QueueSnapshot.eventTypeLabel(event.type),
                    QueueSnapshot.operationSourceLabel(event.operationSource)
                ).joinToString("·"),
                color = TertiaryText,
                fontSize = 11.sp,
                lineHeight = 15.sp
            )
            if (mine) {
                Spacer(Modifier.width(6.dp))
                Text(
                    "与我有关",
                    color = SystemBlue,
                    fontSize = 11.sp,
                    fontWeight = FontWeight.SemiBold,
                    lineHeight = 16.sp,
                    modifier = Modifier.clip(RoundedCornerShape(5.dp)).background(SoftBlue).padding(horizontal = 5.dp)
                )
            }
        }
    }
}

@Composable
private fun EmptyLog(title: String?, text: String) {
    Column(Modifier.fillMaxWidth().padding(vertical = 60.dp, horizontal = 24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        if (title != null) Text(title, color = PrimaryText, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center)
        Text(text, color = SecondaryText, fontSize = 11.5.sp, lineHeight = 16.5.sp, textAlign = TextAlign.Center, modifier = Modifier.padding(top = 6.dp))
    }
}

