package com.abcccc.maimaiqueue.player.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.abcccc.maimaiqueue.AbsenceStatusBackground
import com.abcccc.maimaiqueue.AbsenceStatusColor
import com.abcccc.maimaiqueue.CardBackground
import com.abcccc.maimaiqueue.Destructive
import com.abcccc.maimaiqueue.DisabledBackground
import com.abcccc.maimaiqueue.FaintMarkColor
import com.abcccc.maimaiqueue.NoShowStatusColor
import com.abcccc.maimaiqueue.OnlineRegistrationStatusBackground
import com.abcccc.maimaiqueue.OnlineRegistrationStatusColor
import com.abcccc.maimaiqueue.OperationIcon
import com.abcccc.maimaiqueue.PlayingPositionBorderColor
import com.abcccc.maimaiqueue.PositionBackground
import com.abcccc.maimaiqueue.PrimaryText
import com.abcccc.maimaiqueue.SecondaryText
import com.abcccc.maimaiqueue.Separator
import com.abcccc.maimaiqueue.SoftBlue
import com.abcccc.maimaiqueue.SystemBlue
import com.abcccc.maimaiqueue.TertiaryText
import com.abcccc.maimaiqueue.Text
import com.abcccc.maimaiqueue.WarningText
import com.abcccc.maimaiqueue.player.AccountRegistration
import com.abcccc.maimaiqueue.player.MachineGroup
import com.abcccc.maimaiqueue.player.QueueActionMode
import com.abcccc.maimaiqueue.player.QueueActions
import com.abcccc.maimaiqueue.player.QueueMachine
import com.abcccc.maimaiqueue.player.QueuePageState
import com.abcccc.maimaiqueue.player.QueueRegistration
import com.abcccc.maimaiqueue.player.QueueSnapshot
import com.abcccc.maimaiqueue.player.RegistrationLocation
import com.abcccc.maimaiqueue.player.RegistrationPlace
import com.abcccc.maimaiqueue.player.SelfState
import com.abcccc.maimaiqueue.player.WaitEstimateCopy
import com.abcccc.maimaiqueue.player.app.data.VenueScreenData

// 排队状态 (design 2.2 and 4.1–4.2, mockup Q1–Q1-g). Every word comes from the website's queue page
// through QueueSnapshot (queueSnapshot.js) or QueueActions (queueActionAvailability.js).

private val MineAbsenceBorder = Color(0xFFF2C98F)
private val MineOnlineBorder = Color(0xFF9ED8CF)
private val MinePlayingBackground = Color(0xFFF8FBFF)
private val OvertimeBorder = Color(0xFFF0B35B)
private val RedSoftBackground = Color(0x13FF3B30)

/** What the tab shows, worked out from one reading (off the main thread in the caller). */
class QueueView(
    val data: VenueScreenData,
    val nowMillis: Long,
    val signedIn: Boolean,
    val venueName: String,
    /** 新登记预计等待 of each machine, from the snapshot (new_registration_estimated_wait_minutes). */
    val newRegistrationWaits: Map<String, Int?>
) {
    val snapshot = data.snapshot
    val state: QueuePageState? = snapshot?.let { QueueSnapshot.pageState(it, nowMillis, loading = false, loadError = data.loadError) }
    val machines: List<QueueMachine> = snapshot?.machines.orEmpty()
    val locations: List<RegistrationLocation> = QueueSnapshot.registrationLocations(machines)
    val namesById: Map<String, String> = QueueSnapshot.registrationNamesById(machines)
    private val ownIds = data.accountQueue?.registrations?.map { it.registrationId }.orEmpty()
    val resolution = QueueSnapshot.accountSelfResolution(locations, ownIds)
    val ownRegistration: AccountRegistration? = data.accountQueue?.registrations?.singleOrNull()
    val selfState: SelfState? = state?.let {
        SelfState(
            location = resolution.location,
            identity = null,
            markedSelf = null,
            terminalOnline = it.terminalOnline,
            snapshotStale = it.snapshotStale,
            ambiguous = resolution.ambiguous,
            accountSessionActive = true,
            queueId = snapshot?.fields?.queueId,
            lastEvent = null,
            partnerText = QueueSnapshot.selfPartnerText(resolution.location),
            onlineCheckIn = it.onlineCheckIn
        )
    }
}

@Composable
fun QueueStatusTab(
    view: QueueView,
    onSignIn: () -> Unit,
    onJoin: () -> Unit,
    onVenue: () -> Unit,
    onOwnAction: (QueueActionMode) -> Unit,
    onExplain: (String, String, OperationIcon) -> Unit,
    onOpenOwn: () -> Unit,
    banner: ResultBanner?,
    onCloseBanner: () -> Unit,
    onRegistration: (QueueMachine, QueueRegistration) -> Unit,
    onMachine: (QueueMachine) -> Unit,
    /** Q3: a position of [QueueMachine]; null is its playing position. */
    onPosition: (QueueMachine, Int?) -> Unit = { _, _ -> },
    selectedGroupId: String?,
    onSelectGroup: (String) -> Unit,
    /** 扫码签到 of a registration waiting for check-in (Q1-b): the camera. */
    onScanCheckIn: () -> Unit = {}
) {
    val state = view.state
    val snapshot = view.snapshot
    TabPageHeader("排队登记") {
        HeaderButton(
            "加入排队",
            enabled = state != null && state.terminalOnline && state.registrationOpen,
            icon = Icons.Default.Add,
            // With an own registration both ways in say 已在排队; only 为他人创建线上登记 is left (U49).
            secondary = view.resolution.location != null,
            onClick = onJoin
        )
    }
    Row(Modifier.padding(top = 2.dp).clickable(onClick = onVenue), verticalAlignment = Alignment.CenterVertically) {
        Text(view.venueName.ifEmpty { "当前机厅" }, color = SecondaryText, fontSize = 15.sp, lineHeight = 20.sp)
        Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, contentDescription = null, tint = SecondaryText, modifier = Modifier.size(16.dp))
    }
    if (snapshot == null) {
        PageNote(if (view.data.loading) "正在连接排队终端" else "现场终端暂未接入", top = 24.dp)
        return
    }
    Text(
        "${view.machines.size} 台机台·当前共 ${QueueSnapshot.totalRegistrationCount(view.machines)} 份登记",
        color = SecondaryText,
        fontSize = 13.sp,
        lineHeight = 18.sp,
        modifier = Modifier.padding(top = 1.dp)
    )
    if (banner != null) ResultBannerView(banner, onCloseBanner)
    TestNoticeBox()
    val availability = state?.let(QueueSnapshot::availability)
    if (availability != null && (availability.tone == "offline" || view.data.loadError)) {
        NoticeBox(availability.label, "连接中断，当前显示上次同步结果", NoticeTone.WARNING)
    }
    if (state != null && (state.outsideBusinessHours || !state.registrationOpen)) {
        // As the website: the notice sits above the queue, which stays visible (outside business
        // hours the terminal may have opened registration again, or be finishing the queue). Only
        // a queue that takes no registrations and has none shows the notice alone (mockup Q1-f).
        // Maintainer 2026-11-30: “营业时间外无论终端是否重新开启登记排队，移动端都看不到队列，这是不应该的”.
        if (!state.registrationOpen && QueueSnapshot.totalRegistrationCount(view.machines) == 0) {
            ClosedQueueNotice(state)
            return
        }
        NoticeBox(
            closedQueueTitle(state),
            closedQueueText(state),
            if (state.outsideBusinessHours) NoticeTone.WARNING else NoticeTone.INFO
        )
    }
    MyQueueCard(view, onSignIn, onOwnAction, onExplain, onOpenOwn, onScanCheckIn)
    val groups = snapshot.layout.groups
    val activeGroup = groups.firstOrNull { it.id == selectedGroupId } ?: groups.firstOrNull { group ->
        view.resolution.location?.machine?.groupId == group.id
    } ?: groups.firstOrNull { it.id == snapshot.layout.defaultGroupId } ?: groups.firstOrNull()
    if (groups.size > 1) GroupSwitcher(groups, activeGroup?.id, view, onSelectGroup)
    view.machines.filter { groups.size <= 1 || it.groupId == activeGroup?.id }.forEach { machine ->
        MachineCard(view, machine, onRegistration, onMachine, onPosition)
    }
    Text(
        if (view.data.loadError) "连接中断，当前显示上次同步结果" else "现场数据每 10 秒自动刷新",
        color = TertiaryText,
        fontSize = 11.5.sp,
        textAlign = TextAlign.Center,
        modifier = Modifier.fillMaxWidth().padding(top = 10.dp, bottom = 16.dp)
    )
}

/** The website's notice (.queue-natural-notice): its title… */
private fun closedQueueTitle(state: QueuePageState): String = if (state.outsideBusinessHours) "不在营业时间" else "当前未使用登记排队"

/** …and its sentence. */
private fun closedQueueText(state: QueuePageState): String = when {
    !state.outsideBusinessHours -> "请按照现场顺序排队，并留意其他玩家的安排。"
    state.closingGrace -> "今日营业时间已结束，现场正在完成现有队列；收尾期间不再接收新的排队登记。"
    state.registrationOpen -> "现场已在营业时间外手动开启登记排队。"
    else -> "登记排队已经关闭；现场手动开启后，可以继续使用登记排队。"
}

/** Q1-f: the notice alone, for a queue that takes no registrations and has none. */
@Composable
private fun ClosedQueueNotice(state: QueuePageState) {
    val title = closedQueueTitle(state)
    val text = closedQueueText(state)
    RowGroup(top = 40.dp) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 40.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(title, color = PrimaryText, fontSize = 22.sp, fontWeight = FontWeight.SemiBold, lineHeight = 28.sp, textAlign = TextAlign.Center)
            Text(text, color = SecondaryText, fontSize = 14.sp, lineHeight = 21.sp, textAlign = TextAlign.Center, modifier = Modifier.padding(top = 8.dp))
        }
    }
}

/** 我的排队 (design 4.1): what the website's card says, and the four round buttons. */
@Composable
private fun MyQueueCard(
    view: QueueView,
    onSignIn: () -> Unit,
    onOwnAction: (QueueActionMode) -> Unit,
    onExplain: (String, String, OperationIcon) -> Unit,
    onOpenOwn: () -> Unit,
    onScanCheckIn: () -> Unit
) {
    if (!view.signedIn || view.data.sessionExpired) {
        CardShell(border = Separator, borderWidth = 1.dp, background = CardBackground) {
            Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 14.dp, top = 14.dp, bottom = 14.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("我的排队", color = SecondaryText, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, lineHeight = 16.sp)
                    Text(
                        if (view.data.sessionExpired) "登录已失效，请重新登录。" else "登录后显示本人的登记。",
                        color = PrimaryText,
                        fontSize = 14.sp,
                        lineHeight = 18.sp,
                        modifier = Modifier.padding(top = 4.dp)
                    )
                }
                Box(
                    Modifier.height(40.dp).clip(RoundedCornerShape(12.dp)).background(CardBackground)
                        .border(1.dp, Color(0xFFB8D7FF), RoundedCornerShape(12.dp)).clickable(onClick = onSignIn)
                        .padding(horizontal = 18.dp),
                    contentAlignment = Alignment.Center
                ) { Text("登录", color = SystemBlue, fontSize = 15.sp, fontWeight = FontWeight.SemiBold) }
            }
        }
        return
    }
    val self = view.selfState ?: return
    val location = view.resolution.location
    val registration = location?.registration
    val title = QueueSnapshot.selfStatusTitle(self)
    val tone = QueueSnapshot.selfTone(self)
    val (border, borderWidth, background) = when {
        location == null -> Triple(Separator, 1.dp, CardBackground)
        registration?.onlineRegistrationPendingCheckIn == true -> Triple(MineOnlineBorder, 1.5.dp, CardBackground)
        location.kind == RegistrationPlace.PLAYING && self.terminalOnline -> Triple(PlayingPositionBorderColor, 1.5.dp, MinePlayingBackground)
        tone == "warning" && self.terminalOnline && location.machine.operational -> Triple(MineAbsenceBorder, 1.5.dp, CardBackground)
        else -> Triple(Separator, 1.dp, CardBackground)
    }
    val statusColor = when {
        location == null || !self.terminalOnline -> PrimaryText
        registration?.onlineRegistrationPendingCheckIn == true -> OnlineRegistrationStatusColor
        tone == "warning" || tone == "danger" -> AbsenceStatusColor
        else -> SystemBlue
    }
    val facts = when {
        location == null || !self.terminalOnline -> QueueSnapshot.selfStatusDetail(self)
        location.kind == RegistrationPlace.PLAYING -> self.partnerText
        registration?.onlineRegistrationPendingCheckIn == true -> view.ownRegistration?.let { own ->
            com.abcccc.maimaiqueue.player.Reminders.checkInDeadline(own)?.let { deadline ->
                "须在 ${com.abcccc.maimaiqueue.player.PairedQueueCopy.clockTime(deadline)} 前完成签到·${location.label}"
            }
        } ?: location.label
        else -> "${location.label}·${QueueSnapshot.preferenceLabel(location.registration)}"
    }
    CardShell(border = border, borderWidth = borderWidth, background = background) {
        Row(
            Modifier.fillMaxWidth().clickable(enabled = location != null, onClick = onOpenOwn)
                .padding(start = 16.dp, end = 12.dp, top = 12.dp, bottom = 10.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Column(Modifier.weight(1f)) {
                Text("我的排队", color = SecondaryText, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, lineHeight = 16.sp)
                Text(
                    registration?.displayId ?: view.data.account?.profile?.nickname.orEmpty(),
                    color = PrimaryText,
                    fontSize = 17.sp,
                    fontWeight = FontWeight.SemiBold,
                    lineHeight = 22.sp,
                    modifier = Modifier.padding(top = 3.dp)
                )
                Text(title, color = statusColor, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, lineHeight = 20.sp, modifier = Modifier.padding(top = 2.dp))
                if (!facts.isNullOrEmpty()) {
                    Text(facts, color = SecondaryText, fontSize = 13.sp, lineHeight = 18.sp, modifier = Modifier.padding(top = 2.dp))
                }
            }
            if (location != null) Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, contentDescription = null, tint = FaintMarkColor, modifier = Modifier.size(22.dp))
        }
        if (registration?.onlineRegistrationPendingCheckIn == true && self.terminalOnline) {
            Text(
                emphasize(QueueSnapshot.selfStatusDetail(self).orEmpty(), QueueSnapshot.selfStatusHighlight(self)),
                color = SecondaryText,
                fontSize = 11.5.sp,
                lineHeight = 16.5.sp,
                modifier = Modifier.padding(horizontal = 16.dp)
            )
            // Q1-b (1.1.0, maintainer 2026-11-30): scanning the code on the terminal's home page
            // checks this registration in, as 已到场 on the terminal does. It is what the player
            // came for, so it is the card's main button; 退出排队, the only other operation left,
            // is a text button under it (U45).
            Box(
                Modifier.padding(start = 16.dp, end = 16.dp, top = 12.dp).fillMaxWidth().height(44.dp)
                    .clip(RoundedCornerShape(12.dp)).background(SystemBlue).clickable(onClick = onScanCheckIn),
                contentAlignment = Alignment.Center
            ) { com.abcccc.maimaiqueue.ButtonIconAndText("扫码签到", OperationIcon.CHECK_IN, Color.White, 15.sp) }
            val why = ownActionUnavailableReason(view, QueueActionMode.LEAVE)
            Box(
                Modifier.padding(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 8.dp).fillMaxWidth().height(44.dp)
                    .clip(RoundedCornerShape(12.dp))
                    .clickable { if (why.isEmpty()) onOwnAction(QueueActionMode.LEAVE) else onExplain("退出排队", why, OperationIcon.LEAVE_QUEUE) },
                contentAlignment = Alignment.Center
            ) {
                Text("退出排队", color = if (why.isEmpty()) Destructive else TertiaryText, fontSize = 15.sp, fontWeight = FontWeight.Medium)
            }
        } else if (location != null) {
            OwnActionCircles(view, onOwnAction, onExplain)
        }
    }
}

/** Why [mode] cannot be used on the player's registration now, or "" when it can (the round buttons, the notification's button). */
fun ownActionUnavailableReason(view: QueueView, mode: QueueActionMode): String {
    val state = view.state ?: return ""
    val context = view.data.accountQueue?.queue
    val terminalOnline = state.terminalOnline && (context?.terminalOnline ?: true)
    return if (view.resolution.ambiguous) {
        "当前账户关联到多份登记，网页不会自动选择其中一份。请在现场终端处理。"
    } else {
        QueueActions.unavailableReason(
            terminalOnline,
            context?.remoteActions ?: false,
            view.ownRegistration,
            mode,
            view.snapshot?.fields?.capabilities?.queueOperations
        )
    }
}

/** The four round buttons of 我的排队 (design 2.3), as the registration menu's. */
@Composable
private fun OwnActionCircles(view: QueueView, onOwnAction: (QueueActionMode) -> Unit, onExplain: (String, String, OperationIcon) -> Unit) {
    val registration = view.ownRegistration
    val location = view.resolution.location ?: return
    view.state ?: return
    val context = view.data.accountQueue?.queue
    fun reason(mode: QueueActionMode) = ownActionUnavailableReason(view, mode)
    val playing = location.kind == RegistrationPlace.PLAYING
    val pending = location.registration.onlineRegistrationPendingCheckIn
    val otherMachines = context?.machines.orEmpty().filter { it.id != registration?.machineId }
    // The same rule gives the ongoing notification its second button (design 4.4).
    val third = QueueActions.postponeEntry(
        location.registration.deferredOnce,
        location.registration.skipsOneTurn,
        location.registration.temporarilyAway
    ).let { (mode, label) -> Triple(mode, label, OperationIcon.POSTPONE) }
    val actions = buildList {
        if (!pending) add(Triple(QueueActionMode.PREFERENCE, "更改游玩偏好", OperationIcon.CHANGE_PREFERENCE))
        if (!pending && !playing) add(Triple(QueueActionMode.TRANSFER, QueueActions.transferEntryLabel(otherMachines), OperationIcon.TRANSFER))
        if (!pending && !playing) add(third)
        add(Triple(QueueActionMode.LEAVE, "退出排队", OperationIcon.LEAVE_QUEUE))
    }
    val ctx = LocalContext.current
    HorizontalDivider(thickness = 1.dp, color = Hairline)
    // Each button a quarter of the card wide; fewer than four stay centred at that width (mockup Q1-c).
    androidx.compose.foundation.layout.BoxWithConstraints(Modifier.fillMaxWidth().padding(start = 6.dp, end = 6.dp, top = 12.dp, bottom = 12.dp)) {
        val buttonWidth = maxWidth / 4
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.Center) {
            actions.forEach { (mode, label, icon) ->
                val why = reason(mode).ifEmpty {
                    if (mode == QueueActionMode.TRANSFER) QueueActions.transferEntryUnavailableReason(registration, otherMachines) else ""
                }
                CardCircle(
                    label = label,
                    icon = icon,
                    enabled = why.isEmpty(),
                    red = mode == QueueActionMode.LEAVE,
                    modifier = Modifier.width(buttonWidth)
                ) {
                    if (why.isEmpty()) onOwnAction(mode) else onExplain(label, why, icon)
                }
            }
        }
    }
}

/** A round button of the card: a 48 circle with a 22 icon and its name (design 4.1). */
@Composable
private fun CardCircle(label: String, icon: OperationIcon, enabled: Boolean, red: Boolean, modifier: Modifier, onClick: () -> Unit) {
    val contentColor = when {
        !enabled -> TertiaryText
        red -> Destructive
        else -> SystemBlue
    }
    val circleColor = when {
        !enabled -> DisabledBackground
        red -> RedSoftBackground
        else -> SoftBlue
    }
    // Without a name under the circle (maintainer, 2026-11-29: “我的登记的四个操作按钮……下方可以去掉
    // 文字”): the icons are the chosen ones of each operation; a long press says the name, and the
    // screen reader reads it (design 1.6).
    val context = LocalContext.current
    Box(
        modifier.height(48.dp).clip(RoundedCornerShape(12.dp))
            .combinedClickable(
                onClickLabel = label,
                onClick = onClick,
                onLongClick = { android.widget.Toast.makeText(context, label, android.widget.Toast.LENGTH_SHORT).show() }
            ),
        contentAlignment = Alignment.Center
    ) {
        Box(Modifier.size(48.dp).clip(CircleShape).background(circleColor), contentAlignment = Alignment.Center) {
            Icon(icon.imageVector, contentDescription = label, tint = if (enabled) contentColor else FaintMarkColor, modifier = Modifier.size(22.dp))
        }
    }
}

@Composable
private fun CardShell(border: Color, borderWidth: androidx.compose.ui.unit.Dp, background: Color, content: @Composable () -> Unit) {
    Column(
        Modifier.padding(top = 12.dp).fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(background)
            .border(borderWidth, border, RoundedCornerShape(16.dp))
    ) { content() }
}

/** The machine groups (design 4.2), as the terminal's group bar: white for the selected one. */
@Composable
private fun GroupSwitcher(groups: List<MachineGroup>, selectedId: String?, view: QueueView, onSelect: (String) -> Unit) {
    Row(Modifier.padding(top = 12.dp).fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(DisabledBackground).padding(3.dp)) {
        groups.forEach { group ->
            val selected = group.id == selectedId
            val machines = view.machines.filter { it.groupId == group.id }
            Column(
                Modifier.weight(1f).clip(RoundedCornerShape(11.dp)).background(if (selected) CardBackground else Color.Transparent)
                    .clickable { onSelect(group.id) }.padding(vertical = 6.dp, horizontal = 4.dp),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Text(group.name, color = PrimaryText, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, lineHeight = 20.sp)
                Text(
                    "${machines.size} 台机台·${QueueSnapshot.totalRegistrationCount(machines)} 份登记",
                    color = SecondaryText,
                    fontSize = 11.sp,
                    fontWeight = FontWeight.Medium,
                    lineHeight = 14.sp
                )
            }
        }
    }
}

/** A machine (design 4.2): its name and counts, 新登记预计等待, and one row per position. */
@Composable
private fun MachineCard(
    view: QueueView,
    machine: QueueMachine,
    onRegistration: (QueueMachine, QueueRegistration) -> Unit,
    onMachine: (QueueMachine) -> Unit,
    onPosition: (QueueMachine, Int?) -> Unit = { _, _ -> }
) {
    val state = view.state
    val online = state?.terminalOnline == true
    Column(Modifier.padding(top = 12.dp).fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(CardBackground).padding(12.dp)) {
        MachineHeading(view, machine, online) { onMachine(machine) }
        if (!machine.operational) {
            Column(Modifier.padding(top = 8.dp).fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(com.abcccc.maimaiqueue.WarningBackground).padding(horizontal = 11.dp, vertical = 9.dp)) {
                Text("${machine.name} 已停止使用", color = WarningText, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                Text("停止原因：${QueueSnapshot.stopReasonLabel(machine.stopReason, machine.stopReasonDetail)}", color = WarningText, fontSize = 12.sp, lineHeight = 17.sp)
            }
        }
        val playingLabel = QueueSnapshot.playingLabel(machine, online, view.nowMillis)
        PositionRow(
            label = "游玩位置 ${machine.id}",
            sub = playingLabel.substringAfter("·", "").ifEmpty { null },
            playing = true,
            overtime = QueueSnapshot.playingOvertime(machine, online, view.nowMillis),
            onClick = { onPosition(machine, null) }
        ) {
            if (machine.playing.isEmpty()) {
                Text("暂无登记", color = TertiaryText, fontSize = 13.sp, modifier = Modifier.padding(8.dp))
            } else {
                val alone = machine.playing.size == 1
                machine.playing.forEach { registration ->
                    RegistrationBlock(view, machine, registration, preview = false, alone = alone, modifier = Modifier.weight(1f, fill = alone)) {
                        onRegistration(machine, registration)
                    }
                }
            }
        }
        machine.waitingPositions.forEachIndexed { index, position ->
            PositionRow(
                label = QueueSnapshot.positionLabel(machine, position, index),
                sub = null,
                playing = false,
                overtime = false,
                onClick = { onPosition(machine, index) }
            ) {
                val alone = position.registrations.size + position.pairedPreviews.orEmpty().size == 1
                position.registrations.forEach { registration ->
                    RegistrationBlock(view, machine, registration, preview = false, alone = alone, modifier = Modifier.weight(1f, fill = alone)) {
                        onRegistration(machine, registration)
                    }
                }
                position.pairedPreviews.orEmpty().forEach { preview ->
                    RegistrationBlock(view, machine, preview, preview = true, alone = alone, modifier = Modifier.weight(1f, fill = alone)) {
                        onRegistration(machine, preview)
                    }
                }
            }
        }
    }
}

/** A machine card's heading: name (with “›” when it opens 机台详情), counts and 新登记预计等待. */
@Composable
private fun MachineHeading(view: QueueView, machine: QueueMachine, online: Boolean, onClick: (() -> Unit)?) {
    Row(
        Modifier.fillMaxWidth().then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier).padding(horizontal = 4.dp),
        verticalAlignment = Alignment.Top
    ) {
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(machine.name, color = PrimaryText, fontSize = 20.sp, fontWeight = FontWeight.SemiBold, lineHeight = 26.sp)
                if (onClick != null) Text("›", color = TertiaryText, fontSize = 20.sp, modifier = Modifier.padding(start = 3.dp))
            }
            Text(QueueSnapshot.machineSummary(machine), color = SecondaryText, fontSize = 13.sp, lineHeight = 18.sp, modifier = Modifier.padding(top = 1.dp))
        }
        Column(horizontalAlignment = Alignment.End) {
            Text(WaitEstimateCopy.NEW_REGISTRATION_WAIT_LABEL, color = SecondaryText, fontSize = 12.sp, lineHeight = 16.sp)
            Text(
                if (online && machine.operational) WaitEstimateCopy.newRegistrationWaitText(view.newRegistrationWaits[machine.id]) else "—",
                color = PrimaryText,
                fontSize = 15.sp,
                fontWeight = FontWeight.SemiBold,
                lineHeight = 20.sp
            )
        }
    }
}

/**
 * J3 已加入排队: the machine of the player's registration with only the position it is in
 * (mockup J3); nothing until the terminal's next sync shows the registration.
 */
@Composable
fun JoinedPositionCard(view: QueueView) {
    val location = view.resolution.location ?: return
    val machine = location.machine
    val online = view.state?.terminalOnline == true
    Column(Modifier.padding(top = 20.dp).fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(CardBackground).padding(12.dp)) {
        MachineHeading(view, machine, online, onClick = null)
        val playing = location.kind == com.abcccc.maimaiqueue.player.RegistrationPlace.PLAYING
        val index = machine.waitingPositions.indexOfFirst { position ->
            position.registrations.any { it.registrationId == location.registration.registrationId }
        }
        PositionRow(
            label = if (playing || index < 0) location.label else QueueSnapshot.positionLabel(machine, machine.waitingPositions[index], index),
            sub = null,
            playing = playing,
            overtime = false
        ) {
            val alone = location.registrations.size == 1
            location.registrations.forEach { registration ->
                RegistrationBlock(view, machine, registration, preview = false, alone = alone, modifier = Modifier.weight(1f, fill = alone)) { }
            }
        }
    }
}

/** A position as one compact row (design 4.2): name and time on the left, its registrations on the right. */
@Composable
private fun PositionRow(
    label: String,
    sub: String?,
    playing: Boolean,
    overtime: Boolean,
    onClick: (() -> Unit)? = null,
    tiles: @Composable androidx.compose.foundation.layout.RowScope.() -> Unit
) {
    val shape = RoundedCornerShape(14.dp)
    Row(
        Modifier.padding(top = 8.dp).fillMaxWidth().heightIn(min = 64.dp).clip(shape)
            .background(if (playing) SoftBlue else PositionBackground)
            .border(if (overtime) 2.dp else 1.dp, if (overtime) OvertimeBorder else if (playing) PlayingPositionBorderColor else Separator, shape)
            .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier)
            .padding(4.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(Modifier.width(78.dp).padding(start = 8.dp)) {
            Text(label, color = if (playing) SystemBlue else SecondaryText, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, lineHeight = 16.sp)
            if (sub != null) {
                Text(sub, color = if (overtime) WarningText else SecondaryText, fontSize = 11.sp, fontWeight = FontWeight.Medium, lineHeight = 15.sp, modifier = Modifier.padding(top = 2.dp))
            }
        }
        Spacer(Modifier.width(6.dp))
        Row(Modifier.weight(1f), horizontalArrangement = Arrangement.spacedBy(6.dp), content = tiles)
    }
}

/** A registration's block (design 4.2): nickname 17 and its small line 12, coloured by its state. */
@Composable
private fun RegistrationBlock(
    view: QueueView,
    machine: QueueMachine,
    registration: QueueRegistration,
    preview: Boolean,
    /** The only block of its position: it takes the whole row (U55). */
    alone: Boolean,
    modifier: Modifier,
    onClick: () -> Unit
) {
    val own = !preview && view.resolution.location?.registration?.registrationId?.let { it == registration.registrationId } == true
    val tone = QueueSnapshot.registrationTone(registration)
    val smallLine = if (preview) {
        QueueSnapshot.pairedPreviewTileState(registration)
    } else {
        QueueSnapshot.registrationLabel(registration, machine, view.machines, view.namesById)
    }
    val announced = !preview && QueueSnapshot.registrationIsAnnounced(registration, machine)
    val background = when {
        preview -> DisabledBackground
        own -> CardBackground
        tone == "online" -> OnlineRegistrationStatusBackground
        tone == "absence" -> AbsenceStatusBackground
        else -> Color.White.copy(alpha = .88f)
    }
    val smallColor = when {
        tone == "online" && !preview -> OnlineRegistrationStatusColor
        tone == "absence" && !preview -> AbsenceStatusColor
        tone == "warning" && !preview -> NoShowStatusColor
        announced -> SystemBlue
        else -> SecondaryText
    }
    val shape = RoundedCornerShape(12.dp)
    Column(
        // As wide as its share of the row, at most 200 (mockup .tile); a lone block the whole row.
        modifier.then(if (alone) Modifier else Modifier.widthIn(max = 200.dp)).fillMaxWidth().clip(shape).background(background)
            .then(if (own) Modifier.border(2.dp, SystemBlue, shape) else Modifier)
            .then(if (preview) Modifier.alpha(.85f) else Modifier)
            .clickable(onClick = onClick)
            .padding(8.dp)
    ) {
        Text(registration.displayId, color = PrimaryText, fontSize = 17.sp, fontWeight = FontWeight.Medium, lineHeight = 22.sp, maxLines = 1)
        Text(
            smallLine,
            color = smallColor,
            fontSize = 12.sp,
            fontWeight = if (smallColor == SecondaryText) FontWeight.Normal else FontWeight.Medium,
            lineHeight = 16.sp,
            maxLines = 1,
            modifier = Modifier.padding(top = 2.dp)
        )
    }
}
