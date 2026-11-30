package com.abcccc.maimaiqueue.player.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.abcccc.maimaiqueue.OperationIcon
import com.abcccc.maimaiqueue.PrimaryText
import com.abcccc.maimaiqueue.SecondaryText
import com.abcccc.maimaiqueue.SystemBlue
import com.abcccc.maimaiqueue.Text
import com.abcccc.maimaiqueue.player.EstimateState
import com.abcccc.maimaiqueue.player.LogEvent
import com.abcccc.maimaiqueue.player.OnlineCheckInCopy
import com.abcccc.maimaiqueue.player.OnlineCheckInRule
import com.abcccc.maimaiqueue.player.PairedQueueCopy
import com.abcccc.maimaiqueue.player.PlayerApi
import com.abcccc.maimaiqueue.player.QueueActions
import com.abcccc.maimaiqueue.player.QueueMachine
import com.abcccc.maimaiqueue.player.QueueRegistration
import com.abcccc.maimaiqueue.player.QueueSnapshot
import com.abcccc.maimaiqueue.player.RegistrationLocation
import com.abcccc.maimaiqueue.player.RegistrationPlace
import com.abcccc.maimaiqueue.player.WaitEstimateCopy
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

// The details of the queue page (design 4.2, mockup Q2, Q4, A7): a machine, another player's
// registration (details only, no operations) and a registration's log, with the website's rows
// and sentences (QueueStatusPanel.vue, the detail dialog).

/** What the detail sheet shows. */
sealed interface DetailSheet {
    data class Machine(val machineId: String) : DetailSheet
    data class Registration(val registrationId: String) : DetailSheet
    /** Q3: [index] of the waiting positions, null for the playing position. */
    data class Position(val machineId: String, val index: Int?) : DetailSheet
    /** A7 for another player's registration; 返回 goes back to its details. */
    data class Log(val registrationId: String, val displayId: String) : DetailSheet
}

/** The website's sentence under a registration log's title. */
const val REGISTRATION_LOG_INTRO = "这份登记从创建到现在的日志，最新的在前。仅显示与公开排队状态有关的变动。"

/** One registration's log (A7), read 50 at a time, newest first. */
class RegistrationLogState {
    var registrationId by mutableStateOf<String?>(null)
        private set
    var logs by mutableStateOf<List<LogEvent>>(emptyList())
        private set
    var cursor by mutableStateOf<Long?>(null)
        private set
    var loading by mutableStateOf(false)
        private set
    var error by mutableStateOf(false)
        private set

    /** The website's loadRegistrationLogs: a server without the filter lists everything, so this registration's entries are kept. */
    suspend fun load(api: PlayerApi, queueId: String?, id: String, reset: Boolean) {
        if (loading) return
        if (registrationId != id) {
            registrationId = id
            logs = emptyList()
            cursor = null
        }
        loading = true
        error = false
        try {
            val payload = withContext(Dispatchers.IO) { api.readQueueLogs(queueId, 50, if (reset) null else cursor, registrationId = id) }
            val page = payload.optJSONArray("logs")?.let { array ->
                (0 until array.length()).mapNotNull { array.optJSONObject(it) }.map(QueueSnapshot::normalizeLogEvent)
            }.orEmpty().filter { event ->
                id in event.registrationIds && !(event.type == "QUEUE_RESTORED" && event.machineId.isNullOrEmpty())
            }
            if (registrationId != id) return
            logs = if (reset) page else logs + page.filter { event -> logs.none { it.eventId == event.eventId } }
            cursor = QueueSnapshot.toNonNegativeInteger(payload.opt("next_cursor"))
        } catch (_: Exception) {
            error = true
        } finally {
            loading = false
        }
    }
}

/** A7: the title, the website's sentence, the entries, 查看更早的日志 and 返回. */
@Composable
fun RegistrationLogContent(
    state: RegistrationLogState,
    displayId: String,
    machines: List<QueueMachine>,
    onRetry: () -> Unit,
    onMore: () -> Unit,
    onBack: () -> Unit
) {
    SheetTitle(displayId)
    SheetText(REGISTRATION_LOG_INTRO)
    when {
        state.loading && state.logs.isEmpty() -> PageNote("正在读取日志", centred = true, top = 18.dp)
        state.error && state.logs.isEmpty() -> {
            PageNote("暂时无法读取日志", centred = true, top = 18.dp)
            TextLink("重新读取", onClick = onRetry)
        }
        state.logs.isEmpty() -> PageNote("这份登记还没有日志", centred = true, top = 18.dp)
        else -> {
            RowGroup(top = 12.dp) {
                state.logs.forEachIndexed { index, event ->
                    if (index > 0) RowDivider()
                    LogEntry(event, machines, mine = false)
                }
            }
            if (state.cursor != null) TextLink(if (state.loading) "正在读取" else "查看更早的日志", onClick = onMore)
        }
    }
    SheetTextButton("返回", onBack)
}

/** Q2 机台详情. */
@Composable
fun MachineDetailContent(view: QueueView, machine: QueueMachine, onClose: () -> Unit) {
    val configuration = machine.configuration
    val groups = view.snapshot?.layout?.groups.orEmpty()
    SheetTitle(machine.name)
    SheetText("机台 ${machine.id}·${QueueSnapshot.machineGroupName(groups, machine)}")
    PillRow(
        listOf(
            QueueSnapshot.machineGameTypeLabel(configuration) to null,
            (if (machine.operational) "正常使用" else "已停止使用") to if (machine.operational) null else PillTone.ABSENCE
        )
    )
    RowGroup(top = 14.dp) {
        val rows = buildList {
            add("机台编号" to machine.id)
            add("机台备注" to configuration.remark.ifEmpty { "未填写" })
            if (groups.size > 1) add("所属分组" to QueueSnapshot.machineGroupName(groups, machine))
            add("机台类型" to QueueSnapshot.machineGameTypeLabel(configuration))
            QueueSnapshot.machineServerLabel(configuration)?.let { add("服务器" to it) }
            if (configuration.gameVersionVisible && configuration.gameVersion.isNotEmpty()) add("游戏版本" to configuration.gameVersion)
            add("游玩容量" to "${configuration.capacity} 人")
            add("计划游玩时间" to QueueSnapshot.machineRoundTimeLabel(configuration))
            if (!machine.operational) add("停止原因" to QueueSnapshot.stopReasonLabel(machine.stopReason, machine.stopReasonDetail))
        }
        rows.forEachIndexed { index, (label, value) ->
            if (index > 0) RowDivider()
            KeyValueRow(label, value)
        }
    }
    SheetTextButton("关闭", onClose)
}

/** Q4 他人的登记: details only, no operations (design 4.2). */
@Composable
fun RegistrationDetailContent(view: QueueView, location: RegistrationLocation, onLog: () -> Unit, onClose: () -> Unit) {
    val registration = location.registration
    val machine = location.machine
    val now = view.nowMillis
    val playing = location.kind == RegistrationPlace.PLAYING
    val estimateState = EstimateState(view.state?.snapshotStale == true, view.state?.terminalOnline == true)
    val absence = QueueSnapshot.absenceLabel(registration)
    SheetTitle(registration.displayId)
    SheetText(location.label)
    PillRow(buildList {
        if (registration.onlineRegistrationPendingCheckIn) {
            add(OnlineCheckInCopy.stateText(registration.temporaryAwaySkippedTurns) to PillTone.ONLINE)
        } else if (registration.onlineRegistrationCheckedIn) {
            add(QueueActions.ONLINE_REGISTRATION_CHECKED_IN_FACT to PillTone.ONLINE)
        }
        add((absence ?: QueueSnapshot.preferencePillLabel(registration)) to if (absence != null) PillTone.ABSENCE else null)
        add(QueueSnapshot.registrationTypeLabel(registration) to null)
        QueueSnapshot.registrationPartnerText(registration, location.registrations, location.commonPlayPreview, playing)?.let { add(it to null) }
        if (registration.alsoQueuesAtPairedMachine && !registration.skipsPairedMachineThisRound && !machine.pairedMachineId.isNullOrEmpty()) {
            add(PairedQueueCopy.PILL to null)
        }
        if (registration.noShowCount > 0) add("未到场 ${registration.noShowCount} 次" to PillTone.WARNING)
    })
    if (registration.onlineRegistrationPendingCheckIn) {
        val rule = view.snapshot?.fields?.onlineCheckIn ?: OnlineCheckInRule.BEFORE_1_1_0
        val skippedTurns = registration.temporaryAwaySkippedTurns
        SheetText(
            OnlineCheckInCopy.limitText(
                restarted = QueueSnapshot.hasRestartedOnlineCheckInWindow(registration),
                tellsHowToCheckIn = false,
                rule = rule,
                skippedTurns = skippedTurns
            ),
            emphasized = OnlineCheckInCopy.turnNotice(rule, skippedTurns)
        )
    }
    if (!playing && QueueSnapshot.registrationIsAnnounced(registration, machine)) {
        val pairedName = view.machines.firstOrNull { it.id == machine.pairedMachineId }?.name
        if (pairedName != null) {
            SheetText(
                PairedQueueCopy.announcementSentence(
                    pairedName,
                    registration.pairedArrangementNotBefore,
                    now,
                    QueueSnapshot.pairedPreviewPosition(view.machines, registration.registrationId)
                )
            )
        }
    }
    PassingSentence(view, registration, tellsHowToCancel = false)
    val minutes = location.estimate
    RowGroup(top = 14.dp) {
        val rows = buildList {
            add("本次游玩偏好" to QueueSnapshot.preferenceLabel(registration))
            if (absence != null) add("当前状态" to absence)
            if (registration.onlineRegistrationPendingCheckIn) add("当前状态" to "等待现场签到")
            if (!playing && (minutes != null || registration.onlineRegistrationPendingCheckIn)) {
                add("预计游玩" to QueueSnapshot.positionEstimateText(minutes, location.registrations, machine, location.estimateUncertain, estimateState))
            }
            QueueSnapshot.noShowResultLabel(registration)?.let { add("未到场处理" to it) }
            // Only when the player lets the website show it (the server leaves it out otherwise).
            registration.qqNumber?.takeIf(String::isNotEmpty)?.let { add("QQ" to it) }
            if (!machine.operational) add("机台状态" to "停止使用·${QueueSnapshot.stopReasonLabel(machine.stopReason, machine.stopReasonDetail)}")
            add("创建时间" to QueueSnapshot.registrationTimeText(registration.createdAt, "尚无记录", now))
            if (!playing) add("上次游玩" to QueueSnapshot.registrationTimeText(registration.lastPlayedAt, "尚未游玩", now))
        }
        rows.forEachIndexed { index, (label, value) ->
            if (index > 0) RowDivider()
            KeyValueRow(label, value)
        }
    }
    if (!registration.registrationId.isNullOrEmpty()) {
        Row(Modifier.padding(top = 12.dp).clickable(onClick = onLog), verticalAlignment = Alignment.CenterVertically) {
            Icon(OperationIcon.LOG.imageVector, null, tint = SystemBlue, modifier = Modifier.size(14.dp))
            Spacer(Modifier.width(4.dp))
            Text("查看日志", color = SystemBlue, fontSize = 14.sp, fontWeight = FontWeight.Medium)
        }
    }
    // The notes under the times, as on the website.
    if (!playing && QueueSnapshot.positionEstimateUncertain(minutes, location.registrations, machine, location.estimateUncertain, estimateState)) {
        PageNote(QueueSnapshot.uncertainEstimateNote("这份登记", location.estimateUpper))
    }
    earlierThanAheadNote(
        listOfNotNull(registration.registrationId),
        minutes,
        location.registrations,
        location.machine,
        estimateState,
        position = false
    )?.takeIf { !playing }?.let { PageNote(it) }
    if (!playing && QueueSnapshot.positionEstimateUnavailableText(minutes, location.registrations, machine, estimateState) == null) {
        WaitEstimateCopy.onlineMissingWaitNote("这份登记", registration.waitMinutesIfOnlineMissing)?.let { PageNote(it) }
    }
    SheetTextButton("关闭", onClose)
}

/**
 * The website's earlierThanAheadNote: a later position plays earlier than one ahead of it only
 * through moves between the two machines of a pair. [keys] are the registrations of the position,
 * or the one registration; [position] words it for a whole position.
 */
private fun earlierThanAheadNote(
    keys: List<String>,
    minutes: Int?,
    registrations: List<QueueRegistration>,
    machine: QueueMachine,
    state: EstimateState,
    position: Boolean
): String? {
    if (keys.isEmpty() || minutes == null) return null
    if (QueueSnapshot.positionEstimateUnavailableText(minutes, registrations, machine, state) != null) return null
    val positions = machine.waitingPositions
    val index = positions.indexOfFirst { candidate -> candidate.registrations.any { it.registrationId in keys } }
    if (index <= 0) return null
    if (positions.take(index).none { (it.estimatedWaitMinutes ?: -1) > minutes }) return null
    return if (position) {
        "受系统在两台机台之间安排登记的影响，这个位置预计早于前方的部分位置游玩。"
    } else {
        "受系统在两台机台之间安排登记的影响，这份登记预计早于前方的部分登记游玩。"
    }
}

/**
 * The website's 越过 sentence (detailSoloPassParts), with its middle part in blue; only the
 * player of the registration is told how to cancel.
 */
@Composable
fun PassingSentence(view: QueueView, registration: QueueRegistration, tellsHowToCancel: Boolean) {
    val id = registration.registrationId ?: return
    val states = androidx.compose.runtime.remember(view.machines) {
        com.abcccc.maimaiqueue.player.SoloPassCopy.statesByRegistrationId(view.machines.map(QueueSnapshot::passingMachine))
    }
    val parts = com.abcccc.maimaiqueue.player.SoloPassCopy.statusParts(states[id], tellsHowToCancel, registration.fixedPair) ?: return
    Text(
        androidx.compose.ui.text.buildAnnotatedString {
            append(parts.before)
            withStyle(androidx.compose.ui.text.SpanStyle(color = SystemBlue, fontWeight = FontWeight.SemiBold)) { append(parts.highlighted) }
            append(parts.after)
        },
        color = SecondaryText,
        fontSize = 14.sp,
        lineHeight = 20.sp,
        modifier = Modifier.padding(top = 8.dp)
    )
}

/** Q3 位置详情 (the website's position detail; no mockup). */
@Composable
fun PositionDetailContent(
    view: QueueView,
    machine: QueueMachine,
    index: Int?,
    onRegistration: (QueueRegistration) -> Unit,
    onClose: () -> Unit
) {
    val playing = index == null
    val position = index?.let { machine.waitingPositions.getOrNull(it) }
    if (!playing && position == null) {
        SheetTextButton("关闭", onClose)
        return
    }
    val registrations = if (playing) machine.playing else position!!.registrations
    val estimateState = EstimateState(view.state?.snapshotStale == true, view.state?.terminalOnline == true)
    val online = view.state?.terminalOnline == true
    val preview = position?.commonPlayPreview
    SheetTitle(if (playing) "游玩位置 ${machine.id}" else QueueSnapshot.positionLabel(machine, position!!, index!!))
    SheetText(
        if (playing) {
            QueueSnapshot.playingLabel(machine, online, view.nowMillis)
        } else {
            QueueSnapshot.positionEstimateText(position!!.estimatedWaitMinutes, registrations, machine, position.estimatedWaitUncertain, estimateState)
        }
    )
    PillRow(buildList {
        add("${registrations.size} 个登记" to null)
        if (!machine.operational) add("机台已停止使用·${QueueSnapshot.stopReasonLabel(machine.stopReason, machine.stopReasonDetail)}" to null)
        if (registrations.any { it.temporarilyAway }) add("包含暂时离开" to PillTone.ABSENCE)
        if (registrations.any { it.skipsOneTurn }) add("包含将轮空一次" to PillTone.ABSENCE)
        if (registrations.any { it.deferredOnce }) add("包含将暂缓一次" to PillTone.ABSENCE)
        if (registrations.any { it.noShowCount > 0 }) add("包含未到场记录" to PillTone.WARNING)
        if (registrations.any { it.onlineRegistrationPendingCheckIn }) add("包含待签到登记" to PillTone.ONLINE)
        if (preview != null) add("预计与“${preview.displayId}”共同游玩" to null)
    })
    RowGroup(top = 14.dp) {
        registrations.forEachIndexed { rowIndex, registration ->
            if (rowIndex > 0) RowDivider()
            Row(
                Modifier.fillMaxWidth().clickable { onRegistration(registration) }.padding(start = 14.dp, end = 8.dp, top = 10.dp, bottom = 10.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(Modifier.weight(1f)) {
                    Text(registration.displayId, color = PrimaryText, fontSize = 15.sp, fontWeight = FontWeight.Medium)
                    Text(
                        QueueSnapshot.registrationLabel(registration, machine, view.machines, view.namesById),
                        color = SecondaryText,
                        fontSize = 13.sp,
                        lineHeight = 18.sp
                    )
                }
                RowChevron(20.dp)
            }
        }
        if (preview != null) {
            RowDivider()
            Column(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 10.dp)) {
                Text(preview.displayId, color = PrimaryText, fontSize = 15.sp, fontWeight = FontWeight.Medium)
                Text("共同游玩预览", color = SecondaryText, fontSize = 13.sp, lineHeight = 18.sp)
            }
        }
    }
    if (!playing) {
        val minutes = position!!.estimatedWaitMinutes
        if (QueueSnapshot.positionEstimateUncertain(minutes, registrations, machine, position.estimatedWaitUncertain, estimateState)) {
            PageNote(QueueSnapshot.uncertainEstimateNote("这个位置", position.estimatedWaitUpperMinutes))
        }
        earlierThanAheadNote(registrations.mapNotNull { it.registrationId }.takeIf { it.size == registrations.size }.orEmpty(), minutes, registrations, machine, estimateState, position = true)
            ?.let { PageNote(it) }
        // The earlier time when the pending online registrations ahead do not check in, for the
        // whole position: only when every registration of it would play earlier.
        if (QueueSnapshot.positionEstimateUnavailableText(minutes, registrations, machine, estimateState) == null) {
            val earlier = registrations.map { it.waitMinutesIfOnlineMissing }
            if (earlier.isNotEmpty() && earlier.none { it == null }) {
                WaitEstimateCopy.onlineMissingWaitNote("这个位置", earlier.filterNotNull().minOrNull())?.let { PageNote(it) }
            }
        }
    }
    SheetTextButton("关闭", onClose)
}

enum class PillTone { ONLINE, ABSENCE, WARNING }

/** The pills under a detail's title (.pills), wrapping when they do not fit. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PillRow(pills: List<Pair<String, PillTone?>>) {
    FlowRow(
        Modifier.padding(top = 10.dp).fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp)
    ) {
        pills.forEach { (text, tone) ->
            val (background, color) = when (tone) {
                PillTone.ONLINE -> com.abcccc.maimaiqueue.OnlineRegistrationStatusBackground to com.abcccc.maimaiqueue.OnlineRegistrationStatusColor
                PillTone.ABSENCE -> com.abcccc.maimaiqueue.AbsenceStatusBackground to com.abcccc.maimaiqueue.AbsenceStatusColor
                PillTone.WARNING -> com.abcccc.maimaiqueue.NoShowStatusBackground to com.abcccc.maimaiqueue.NoShowStatusColor
                null -> com.abcccc.maimaiqueue.NeutralBadgeBackground to SecondaryText
            }
            Text(
                text,
                color = color,
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
                lineHeight = 16.sp,
                modifier = Modifier.clip(RoundedCornerShape(6.dp)).background(background).padding(horizontal = 9.dp, vertical = 4.dp)
            )
        }
    }
}

/** A row of a detail group (.kv): its name on the left, the value on the right, wrapping there. */
@Composable
internal fun KeyValueRow(label: String, value: String) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 48.dp).padding(horizontal = 14.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(label, color = SecondaryText, fontSize = 14.sp, lineHeight = 19.sp)
        Spacer(Modifier.width(12.dp))
        Text(value, color = PrimaryText, fontSize = 14.sp, lineHeight = 19.sp, textAlign = TextAlign.End, modifier = Modifier.weight(1f))
    }
}

/** The whole detail sheet over 排队状态. */
@Composable
fun DetailSheetView(
    sheet: DetailSheet,
    view: QueueView,
    log: RegistrationLogState,
    onLoadLog: (registrationId: String, reset: Boolean) -> Unit,
    onOpen: (DetailSheet?) -> Unit,
    /** The player's own registration was chosen in Q3: its menu opens instead. */
    onOwn: () -> Unit = {}
) {
    AppSheet(onDismiss = { onOpen(null) }) {
        when (sheet) {
            is DetailSheet.Position -> view.machines.firstOrNull { it.id == sheet.machineId }?.let { machine ->
                PositionDetailContent(view, machine, sheet.index, onRegistration = { registration ->
                    val id = registration.registrationId
                    when {
                        id == null -> Unit
                        id == view.resolution.location?.registration?.registrationId -> onOwn()
                        else -> onOpen(DetailSheet.Registration(id))
                    }
                }, onClose = { onOpen(null) })
            } ?: SheetTextButton("关闭") { onOpen(null) }
            is DetailSheet.Machine -> view.machines.firstOrNull { it.id == sheet.machineId }?.let { machine ->
                MachineDetailContent(view, machine) { onOpen(null) }
            } ?: SheetTextButton("关闭") { onOpen(null) }
            is DetailSheet.Registration -> view.locations.firstOrNull { it.registration.registrationId == sheet.registrationId }?.let { location ->
                RegistrationDetailContent(
                    view,
                    location,
                    onLog = {
                        onOpen(DetailSheet.Log(sheet.registrationId, location.registration.displayId))
                        onLoadLog(sheet.registrationId, true)
                    },
                    onClose = { onOpen(null) }
                )
            } ?: run {
                // The registration has left the queue since the sheet opened.
                SheetText("这份登记已经不在当前队列中。")
                SheetTextButton("关闭") { onOpen(null) }
            }
            is DetailSheet.Log -> RegistrationLogContent(
                log,
                sheet.displayId,
                view.machines,
                onRetry = { onLoadLog(sheet.registrationId, true) },
                onMore = { onLoadLog(sheet.registrationId, false) },
                onBack = { onOpen(DetailSheet.Registration(sheet.registrationId)) }
            )
        }
    }
}
