package com.abcccc.maimaiqueue.player.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.abcccc.maimaiqueue.CardBackground
import com.abcccc.maimaiqueue.FaintMarkColor
import com.abcccc.maimaiqueue.MenuAction
import com.abcccc.maimaiqueue.NeutralBadgeBackground
import androidx.compose.material3.HorizontalDivider
import com.abcccc.maimaiqueue.OperationIcon
import com.abcccc.maimaiqueue.PageBackground
import com.abcccc.maimaiqueue.PrimaryText
import com.abcccc.maimaiqueue.SecondaryText
import com.abcccc.maimaiqueue.Separator
import com.abcccc.maimaiqueue.SystemBlue
import com.abcccc.maimaiqueue.TertiaryText
import com.abcccc.maimaiqueue.Text
import com.abcccc.maimaiqueue.player.AccountRegistration
import com.abcccc.maimaiqueue.player.PairedQueueCopy
import com.abcccc.maimaiqueue.player.PlayPreference
import com.abcccc.maimaiqueue.player.PlayerApi
import com.abcccc.maimaiqueue.player.QueueActionMode
import com.abcccc.maimaiqueue.player.QueueActions
import com.abcccc.maimaiqueue.player.QueueCommand
import com.abcccc.maimaiqueue.player.OnSiteCheckInFollower
import com.abcccc.maimaiqueue.player.QueueCommandOutcome
import com.abcccc.maimaiqueue.player.QueueCommandRunner
import com.abcccc.maimaiqueue.player.QueueOperation
import com.abcccc.maimaiqueue.player.QueueSnapshot
import com.abcccc.maimaiqueue.player.RemoteMachine
import com.abcccc.maimaiqueue.player.SoloPassCopy
import com.abcccc.maimaiqueue.player.app.data.VenueRepository
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// 本人的登记 (design 2.3, mockup Q5, A1, A3–A5, A8, A8-b, A9): the menu and the sheets of its
// operations, with the website's rules and sentences (QueueActions), sending the commands as the
// website does (QueueCommandRunner).

sealed interface OwnSheet {
    data object Menu : OwnSheet
    data object Preference : OwnSheet
    /** [targetId] null: 选择要转至的机台 first. */
    data class Transfer(val targetId: String?) : OwnSheet
    data object PostponeChoices : OwnSheet
    data class PostponeConfirm(val mode: QueueActionMode) : OwnSheet
    data object Leave : OwnSheet
    data class Explain(val title: String, val reason: String, val icon: OperationIcon?) : OwnSheet
    data class Waiting(val title: String, val detail: String) : OwnSheet
    data class Failed(val title: String, val heading: String, val text: String) : OwnSheet
    /** A7: this registration's log, in place of the menu. */
    data object Log : OwnSheet
    /** A6 修改登记昵称. */
    data object Rename : OwnSheet
    /** A2 与朋友共同游玩: [selectedId] null while choosing the friend's registration. */
    data class FriendPair(val selectedId: String?) : OwnSheet
}

/** The open sheet of one's own registration, the result banner, and the commands in flight. */
class OwnActions(private val apiOf: () -> PlayerApi?, private val repositoryOf: () -> VenueRepository?) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    var sheet by mutableStateOf<OwnSheet?>(null)
    var banner by mutableStateOf<ResultBanner?>(null)
    /** The sheet the waiting replaced, for 返回 after a refusal. */
    private var runner: QueueCommandRunner? = null
    private var runnerApi: PlayerApi? = null

    // 更改游玩偏好
    var preference by mutableStateOf<PlayPreference?>(null)
    var passing by mutableStateOf(false)
    var pairedTick by mutableStateOf(false)
    /** The fixed pair's own 允许后方的登记越过 (the website's SoloPassTickBox fixed-pair). */
    var pairPassing by mutableStateOf(false)

    // 修改登记昵称
    var renameText by mutableStateOf("")
    var renameError by mutableStateOf("")

    // 与朋友共同游玩
    var friendConsent by mutableStateOf(false)
    var friendReason by mutableStateOf("")
    var friendPairPassing by mutableStateOf(false)

    /** 查看日志 of the menu (A7). */
    val log = RegistrationLogState()

    fun openLog(view: QueueView) {
        if (view.resolution.location?.registration?.registrationId == null) return
        sheet = OwnSheet.Log
        loadLog(view, reset = true)
    }

    fun loadLog(view: QueueView, reset: Boolean) {
        val api = apiOf() ?: return
        val id = view.resolution.location?.registration?.registrationId ?: return
        scope.launch { log.load(api, view.snapshot?.fields?.queueId, id, reset) }
    }

    fun openRename(view: QueueView) {
        renameText = view.resolution.location?.registration?.displayId.orEmpty()
        renameError = ""
        sheet = OwnSheet.Rename
    }

    fun openFriendPair(selectedId: String?) {
        friendConsent = false
        friendReason = ""
        sheet = OwnSheet.FriendPair(selectedId)
    }
    /** The explanation of a tick box over 更改游玩偏好; [explained] keeps each first-time opening to once. */
    var explanation by mutableStateOf<Explanation?>(null)
    val explained = mutableSetOf<String>()

    val running: Boolean get() = runner?.isRunning == true

    /** Opens what [mode] leads to; the cancels are sent at once, without a confirmation (design 2.3). */
    fun open(mode: QueueActionMode, view: QueueView) {
        val registration = view.ownRegistration ?: return
        when (mode) {
            QueueActionMode.POSTPONE -> sheet = OwnSheet.PostponeChoices
            QueueActionMode.LEAVE -> sheet = OwnSheet.Leave
            QueueActionMode.TRANSFER -> {
                val others = otherMachines(view)
                sheet = OwnSheet.Transfer(if (others.size == 1) others[0].id else null)
            }
            QueueActionMode.PREFERENCE -> {
                preference = QueueActions.initialPreferenceChoice(registration)
                passing = QueueActions.initialPassingChoices(registration).passing
                pairPassing = QueueActions.initialPassingChoices(registration).pairPassing
                pairedTick = registration.alsoQueuesAtPairedMachine
                sheet = OwnSheet.Preference
            }
            QueueActionMode.CANCEL_DEFER -> submit(view, listOf(QueueCommand(QueueOperation.CANCEL_DEFER_ONE_ROUND)), "取消暂缓一次", "")
            QueueActionMode.CANCEL_SKIP_ONE_TURN -> submit(view, listOf(QueueCommand(QueueOperation.CANCEL_SKIP_ONE_TURN)), "取消轮空一次", "")
            QueueActionMode.CANCEL_TEMPORARY_LEAVE -> submit(view, listOf(QueueCommand(QueueOperation.CANCEL_TEMPORARY_LEAVE)), "取消暂时离开", "")
            else -> Unit
        }
    }

    fun explain(title: String, reason: String, icon: OperationIcon?) {
        sheet = OwnSheet.Explain(title, reason, icon)
    }

    fun otherMachines(view: QueueView): List<RemoteMachine> {
        val registration = view.ownRegistration
        return view.data.accountQueue?.queue?.machines.orEmpty().filter { it.id != registration?.machineId }
    }

    /** Sends [commands] and waits for the terminal (A8); the result closes the sheet with a banner or says why not. */
    fun submit(view: QueueView, commands: List<QueueCommand>, title: String, detail: String) {
        val api = apiOf() ?: return
        val registration = view.ownRegistration ?: return
        if (commands.isEmpty() || running) return
        if (runnerApi !== api) {
            runner = QueueCommandRunner(api)
            runnerApi = api
        }
        val commandRunner = runner ?: return
        sheet = OwnSheet.Waiting(title, detail)
        val pairedName = view.data.accountQueue?.queue?.machines?.firstOrNull { it.id == registration.pairedMachineId }?.name
        scope.launch {
            val outcome = withContext(Dispatchers.IO) {
                commandRunner.run(
                    source = "own",
                    registration = registration,
                    state = view.data.accountQueue,
                    commands = commands,
                    pairedMachineName = pairedName,
                    queueOperations = view.snapshot?.fields?.capabilities?.queueOperations
                )
            }
            repositoryOf()?.refresh()
            show(outcome, title)
            // The terminal's new queue may arrive a moment later (maintainer 2026-11-30).
            repositoryOf()?.refreshAfterChange(now = false)
        }
    }

    /**
     * 现场签到 by the terminal's on-site code (design 3.7, T2): the server has sent the check-in;
     * this waits for the terminal's answer as the other operations do, with 在后台等待.
     */
    fun followCheckIn(api: PlayerApi, commandId: String, background: Boolean = false) {
        val title = OnSiteCheckInFollower.TITLE
        if (!background) sheet = OwnSheet.Waiting(title, "")
        scope.launch {
            val result = withContext(Dispatchers.IO) { OnSiteCheckInFollower(api).follow(commandId) }
            repositoryOf()?.refresh()
            when (result.kind) {
                QueueCommandOutcome.Kind.SUCCESS -> {
                    if (sheet is OwnSheet.Waiting) sheet = null
                    banner = ResultBanner(BannerKind.SUCCESS, result.title, result.detail)
                }
                QueueCommandOutcome.Kind.PENDING -> {
                    if (sheet is OwnSheet.Waiting) sheet = null
                    banner = ResultBanner(BannerKind.RUNNING, result.title, result.detail)
                }
                else -> if (sheet is OwnSheet.Waiting) {
                    sheet = OwnSheet.Failed(title, result.title, result.detail)
                } else {
                    banner = ResultBanner(BannerKind.FAILURE, result.title, result.detail)
                }
            }
            repositoryOf()?.refreshAfterChange(now = false)
        }
    }

    private fun show(outcome: QueueCommandOutcome?, title: String) {
        if (outcome == null) {
            sheet = null
            return
        }
        when (outcome.kind) {
            QueueCommandOutcome.Kind.SUCCESS -> {
                if (sheet is OwnSheet.Waiting) sheet = null
                banner = ResultBanner(BannerKind.SUCCESS, outcome.title, outcome.notice.ifEmpty { "现场终端已完成这次操作。" })
            }
            QueueCommandOutcome.Kind.PENDING -> {
                if (sheet is OwnSheet.Waiting) sheet = null
                banner = ResultBanner(BannerKind.RUNNING, outcome.title, outcome.error.ifEmpty { outcome.notice })
            }
            else -> {
                val failed = OwnSheet.Failed(title, outcome.title, outcome.error)
                if (sheet is OwnSheet.Waiting) sheet = failed else banner = ResultBanner(BannerKind.FAILURE, outcome.title, outcome.error)
            }
        }
    }
}

/** Every sheet of one's own registration, over 排队状态. */
@Composable
fun OwnActionSheets(actions: OwnActions, view: QueueView, onLog: () -> Unit) {
    val sheet = actions.sheet ?: return
    val registration = view.ownRegistration
    val close = { actions.sheet = null }
    val waiting = sheet is OwnSheet.Waiting
    AppSheet(onDismiss = close, dismissible = !waiting) {
        when (sheet) {
            OwnSheet.Log, is OwnSheet.Explain, is OwnSheet.Waiting, is OwnSheet.Failed -> Unit
            else -> if (LocalTesting.current) {
                TestSheetNotice()
                Spacer(Modifier.height(12.dp))
            }
        }
        when (sheet) {
            OwnSheet.Menu -> MenuContent(actions, view, onLog, close)
            OwnSheet.Preference -> PreferenceContent(actions, view, registration, close)
            is OwnSheet.Transfer -> TransferContent(actions, view, registration, sheet.targetId, close)
            OwnSheet.PostponeChoices -> PostponeChoicesContent(actions, view, registration, close)
            is OwnSheet.PostponeConfirm -> PostponeConfirmContent(actions, view, registration, sheet.mode)
            OwnSheet.Leave -> LeaveContent(actions, view, registration, close)
            is OwnSheet.Explain -> {
                SheetTitle(sheet.title, sheet.icon)
                SheetText(sheet.reason)
                SheetPrimary("我知道了", onClick = close)
            }
            is OwnSheet.Waiting -> {
                SheetTitle(sheet.title)
                if (sheet.detail.isNotEmpty()) SheetText(sheet.detail)
                WaitingContent(onBackground = close)
            }
            OwnSheet.Log -> RegistrationLogContent(
                actions.log,
                view.resolution.location?.registration?.displayId.orEmpty(),
                view.machines,
                onRetry = { actions.loadLog(view, reset = true) },
                onMore = { actions.loadLog(view, reset = false) },
                onBack = { actions.sheet = OwnSheet.Menu }
            )
            OwnSheet.Rename -> RenameContent(actions, view, registration)
            is OwnSheet.FriendPair -> FriendPairContent(actions, view, registration, sheet.selectedId)
            is OwnSheet.Failed -> {
                SheetTitle(sheet.title)
                SheetNotice(sheet.text, danger = true, title = sheet.heading)
                SheetPrimary("返回", onClick = { actions.sheet = OwnSheet.Menu })
            }
        }
    }
    actions.explanation?.let { explanation -> ExplanationSheet(explanation) { actions.explanation = null } }
}

/** Q5: the registration as the terminal's menu shows it, and its round buttons with names. */
@Composable
private fun MenuContent(actions: OwnActions, view: QueueView, onLog: () -> Unit, close: () -> Unit) {
    val location = view.resolution.location ?: return
    val registration = location.registration
    val name = registration.displayId
    // As the terminal's registration menu (maintainer 2026-11-30: “和终端一样，如果没有设置头像，不显示
    // 这个首个字的大头像。如果有头像，头像和昵称和终端一样排布（居中）”): with an avatar picture, the
    // picture and the nickname in the middle and the pencil of 修改登记昵称 at the top right; without
    // one, no letter avatar — the nickname on the left with the pencil beside it.
    val avatarUrl = view.data.account?.profile?.avatarUrl
    val renameOffered = QueueActions.registrationRenameOffered(view.ownRegistration, view.snapshot?.fields?.capabilities?.queueOperations)
    val pencil: @Composable () -> Unit = {
        Box(
            Modifier.size(44.dp).clip(CircleShape).clickable { actions.openRename(view) },
            contentAlignment = Alignment.Center
        ) {
            Icon(AppIcons.Pencil, contentDescription = QueueActions.RENAME_ENTRY_LABEL, tint = SystemBlue, modifier = Modifier.size(21.dp))
        }
    }
    if (avatarUrl != null) {
        Box(Modifier.fillMaxWidth()) {
            Column(Modifier.fillMaxWidth().padding(horizontal = 44.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                PlayerAvatarPicture(avatarUrl, 60)
                Text(
                    name,
                    color = PrimaryText,
                    fontSize = 22.sp,
                    fontWeight = FontWeight.SemiBold,
                    lineHeight = 28.sp,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.padding(top = 10.dp)
                )
            }
            if (renameOffered) Box(Modifier.align(Alignment.TopEnd)) { pencil() }
        }
    } else {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(name, color = PrimaryText, fontSize = 22.sp, fontWeight = FontWeight.SemiBold, lineHeight = 28.sp, modifier = Modifier.weight(1f))
            if (renameOffered) pencil()
        }
    }
    Row(
        Modifier.fillMaxWidth().padding(top = 8.dp),
        horizontalArrangement = if (avatarUrl != null) Arrangement.Center else Arrangement.Start
    ) {
        Pill(QueueSnapshot.preferencePillLabel(registration))
        Spacer(Modifier.width(6.dp))
        Pill(QueueSnapshot.registrationTypeLabel(registration))
    }
    val facts = listOf(
        QueueSnapshot.registrationTimeText(registration.createdAt, "尚无记录", view.nowMillis).let { "${it}创建" },
        QueueSnapshot.registrationTimeText(registration.lastPlayedAt, "", view.nowMillis).let { if (it.isEmpty()) "尚未游玩" else "${it}游玩过" },
        view.selfState?.let { QueueSnapshot.selfStatusTitle(it) }
    ).filterNotNull().joinToString("·")
    Row(Modifier.padding(top = 14.dp).fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(facts, color = SecondaryText, fontSize = 13.sp, lineHeight = 18.sp, modifier = Modifier.weight(1f))
        Spacer(Modifier.width(12.dp))
        Row(Modifier.clip(RoundedCornerShape(8.dp)).clickable(onClick = onLog).padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(OperationIcon.LOG.imageVector, null, tint = SystemBlue, modifier = Modifier.size(14.dp))
            Spacer(Modifier.width(4.dp))
            Text("查看日志", color = SystemBlue, fontSize = 13.sp, fontWeight = FontWeight.Medium)
        }
    }
    PassingSentence(view, registration, tellsHowToCancel = true)
    HorizontalDivider(Modifier.padding(top = 16.dp, bottom = 16.dp), thickness = 1.dp, color = Hairline)
    MenuCircleRow(ownMenuActions(actions, view)) { action ->
        action.icon?.let { actions.explain(action.title, action.description, it) }
    }
    Spacer(Modifier.height(4.dp))
    SheetTextButton("关闭", close)
}

/** The round buttons of the menu, with the same rules as the card's (design 2.3). */
fun ownMenuActions(actions: OwnActions, view: QueueView): List<MenuAction> {
    val location = view.resolution.location ?: return emptyList()
    val registration = view.ownRegistration
    val state = view.state ?: return emptyList()
    val context = view.data.accountQueue?.queue
    val terminalOnline = state.terminalOnline && (context?.terminalOnline ?: true)
    val operations = view.snapshot?.fields?.capabilities?.queueOperations
    val others = actions.otherMachines(view)
    fun reason(mode: QueueActionMode): String = when {
        view.resolution.ambiguous -> "当前账户关联到多份登记，网页不会自动选择其中一份。请在现场终端处理。"
        else -> QueueActions.unavailableReason(terminalOnline, context?.remoteActions ?: false, registration, mode, operations)
            .ifEmpty { if (mode == QueueActionMode.TRANSFER) QueueActions.transferEntryUnavailableReason(registration, others) else "" }
    }
    val playing = location.kind == com.abcccc.maimaiqueue.player.RegistrationPlace.PLAYING
    val pending = location.registration.onlineRegistrationPendingCheckIn
    val third = QueueActions.postponeEntry(
        location.registration.deferredOnce,
        location.registration.skipsOneTurn,
        location.registration.temporarilyAway
    )
    val entries = buildList {
        if (!pending) add(Triple(QueueActionMode.PREFERENCE, "更改游玩偏好", OperationIcon.CHANGE_PREFERENCE))
        if (!pending && !playing) add(Triple(QueueActionMode.TRANSFER, QueueActions.transferEntryLabel(others), OperationIcon.TRANSFER))
        if (!pending && !playing) add(Triple(third.first, third.second, OperationIcon.POSTPONE))
        add(Triple(QueueActionMode.LEAVE, "退出排队", OperationIcon.LEAVE_QUEUE))
    }
    return entries.map { (mode, title, icon) ->
        val why = reason(mode)
        MenuAction(
            title = title,
            description = why,
            onClick = { if (why.isEmpty()) actions.open(mode, view) },
            destructive = mode == QueueActionMode.LEAVE,
            enabled = why.isEmpty(),
            icon = icon,
            // The current preference under 更改游玩偏好, as on the terminal and the website
            // (maintainer, 2026-12-05); the card's round buttons without names have none.
            subtitle = if (mode == QueueActionMode.PREFERENCE) QueueSnapshot.preferenceLabel(location.registration) else ""
        )
    }
}

@Composable
internal fun Pill(text: String) {
    Text(
        text,
        color = SecondaryText,
        fontSize = 12.sp,
        fontWeight = FontWeight.Medium,
        lineHeight = 16.sp,
        modifier = Modifier.clip(RoundedCornerShape(6.dp)).background(NeutralBadgeBackground).padding(horizontal = 9.dp, vertical = 4.dp)
    )
}

/** A player's avatar as the terminal draws it without a picture: the first character on one of six colours. */
@Composable
fun PlayerAvatarCircle(seed: String, nickname: String, size: Int) {
    val colors = listOf(
        Color(0xFF2F6B9A), Color(0xFF3B7D5C), Color(0xFF8B5E83),
        Color(0xFFA05A4A), Color(0xFF58677C), Color(0xFF8A6A24)
    )
    val color = colors[(seed.hashCode() and Int.MAX_VALUE) % colors.size]
    val initial = nickname.codePoints().findFirst().let { if (it.isPresent) String(Character.toChars(it.asInt)) else "" }
    Box(Modifier.size(size.dp).clip(CircleShape).background(color), contentAlignment = Alignment.Center) {
        Text(initial, color = Color.White, fontSize = (size * .4f).sp, fontWeight = FontWeight.SemiBold)
    }
}

/** A1 更改游玩偏好. */
@Composable
private fun PreferenceContent(actions: OwnActions, view: QueueView, registration: AccountRegistration?, close: () -> Unit) {
    registration ?: return
    val text = QueueActions.preferenceChooserText(registration)
    SheetTitle(text.title, OperationIcon.CHANGE_PREFERENCE)
    SheetText(text.intro)
    if (text.fixedPairNote.isNotEmpty()) SheetNotice(text.fixedPairNote)
    if (text.singleMachineNote.isNotEmpty()) SheetNotice(text.singleMachineNote)
    val operations = view.snapshot?.fields?.capabilities?.queueOperations
    val passingSupported = SoloPassCopy.terminalSupportsQueueOperation(operations, "SET_ALLOWS_PASSING")
    val passingOffered = passingSupported && !registration.fixedPair
    // A fixed pair's own box, while the pair is kept (no preference chosen), where the terminal
    // lets a fixed pair allow passing (the website's detailPairPassingOffered).
    val pairPassingOffered = registration.fixedPair && passingSupported && view.data.accountQueue?.queue?.fixedPairPassingSupported == true
    if (pairPassingOffered && actions.preference == null) {
        val pairExplanation = { countdown: Int ->
            Explanation(SoloPassCopy.DETAILS_TITLE, SoloPassCopy.detailsBlocks(fixedPair = true).map { com.abcccc.maimaiqueue.player.DetailBlock(it) }, countdown)
        }
        RowGroup(top = 14.dp) {
            TickRow(
                actions.pairPassing,
                SoloPassCopy.FIXED_PAIR_TICK_BOX_LABEL,
                SoloPassCopy.FIXED_PAIR_TICK_BOX_NOTE,
                onHelp = { actions.explanation = pairExplanation(0) }
            ) {
                actions.pairPassing = !actions.pairPassing
                if (actions.pairPassing && view.data.account?.profile?.passingIntroduced != true && actions.explained.add("pair-passing")) {
                    actions.explanation = pairExplanation(5)
                }
            }
        }
    }
    if (registration.machineCapacity > 1) {
        RowGroup(top = 14.dp) {
            RadioRow(actions.preference == PlayPreference.SOLO, PlayPreference.SOLO.label, QueueActions.preferenceDescription(PlayPreference.SOLO)) {
                actions.preference = PlayPreference.SOLO
            }
            if (actions.preference == PlayPreference.SOLO && passingOffered) {
                val passingExplanation = { countdown: Int ->
                    Explanation(SoloPassCopy.DETAILS_TITLE, SoloPassCopy.detailsBlocks().map { com.abcccc.maimaiqueue.player.DetailBlock(it) }, countdown)
                }
                TickRow(
                    actions.passing,
                    SoloPassCopy.SOLO_TICK_BOX_LABEL,
                    SoloPassCopy.SOLO_TICK_BOX_NOTE,
                    onHelp = { actions.explanation = passingExplanation(0) }
                ) {
                    actions.passing = !actions.passing
                    // As the website's SoloPassTickBox: the first time it is ticked, the explanation opens by itself.
                    if (actions.passing && view.data.account?.profile?.passingIntroduced != true && actions.explained.add("passing")) {
                        actions.explanation = passingExplanation(5)
                    }
                }
            }
            RowDivider(48.dp)
            RadioRow(actions.preference == PlayPreference.OPEN_TO_JOIN, PlayPreference.OPEN_TO_JOIN.label, QueueActions.preferenceDescription(PlayPreference.OPEN_TO_JOIN)) {
                actions.preference = PlayPreference.OPEN_TO_JOIN
            }
        }
    }
    val pairedName = view.data.accountQueue?.queue?.machines?.firstOrNull { it.id == registration.pairedMachineId }?.name
    val pairedOffered = pairedName != null && SoloPassCopy.terminalSupportsQueueOperation(operations, "SET_PAIRED_MACHINE_QUEUEING")
    if (pairedOffered) {
        RowGroup {
            // The website's PairedQueueTickBox: a fixed pair cannot turn it on (the note says why);
            // turned on while the registration already waits, it counts after a round.
            val blockedByFixedPair = registration.fixedPair && !actions.pairedTick
            val note = when {
                blockedByFixedPair -> PairedQueueCopy.FIXED_PAIR_REASON
                !registration.alsoQueuesAtPairedMachine && registration.position != com.abcccc.maimaiqueue.player.RegistrationPlace.PLAYING ->
                    PairedQueueCopy.LATER_NOTE
                else -> PairedQueueCopy.TICK_BOX_NOTE
            }
            val pairedExplanation = { countdown: Int ->
                Explanation(PairedQueueCopy.DETAILS_TITLE, PairedQueueCopy.detailsBlocks(pairedName!!), countdown)
            }
            TickRow(
                actions.pairedTick,
                PairedQueueCopy.tickBoxLabel(pairedName!!),
                note,
                enabled = !blockedByFixedPair,
                onHelp = { actions.explanation = pairedExplanation(0) }
            ) {
                actions.pairedTick = !actions.pairedTick
                if (actions.pairedTick && view.data.account?.profile?.pairedMachineQueueingIntroduced != true && actions.explained.add("paired")) {
                    actions.explanation = pairedExplanation(5)
                }
            }
        }
    }
    // 也可以 → 与朋友共同游玩, apart from the choices above (as on the terminal).
    if (QueueActions.friendPairOffered(registration, operations)) {
        val entry = QueueActions.friendPairEntry(registration, QueueSnapshot.pageRegistrationsOf(view.locations))
        SectionLabel(QueueActions.FRIEND_PAIR_SECTION_LABEL)
        RowGroup {
            Row(
                Modifier.fillMaxWidth().clickable(enabled = entry.reason.isEmpty()) { actions.openFriendPair(null) }
                    .padding(horizontal = 14.dp, vertical = 12.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Icon(
                    OperationIcon.FORM_PAIR.imageVector,
                    null,
                    tint = if (entry.reason.isEmpty()) SystemBlue else TertiaryText,
                    modifier = Modifier.size(22.dp)
                )
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text(entry.title, color = if (entry.reason.isEmpty()) PrimaryText else TertiaryText, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                    Text(entry.description, color = if (entry.reason.isEmpty()) SecondaryText else TertiaryText, fontSize = 12.sp, lineHeight = 17.sp)
                }
                if (entry.reason.isEmpty()) RowChevron(20.dp)
            }
        }
    }
    val commands = QueueActions.preferenceChangeCommands(
        registration,
        actions.preference,
        pairedTick = if (pairedOffered) actions.pairedTick else null,
        passing = if (passingOffered && actions.preference == PlayPreference.SOLO) actions.passing else null,
        pairPassing = if (pairPassingOffered && actions.preference == null) actions.pairPassing else null
    )
    SheetPrimary("确认更改游玩偏好", enabled = commands.isNotEmpty(), onClick = {
        actions.submit(view, commands, text.title, "")
    })
    SheetTextButton("取消", close)
}

/** A3 转至: 选择要转至的机台, then 转至 机台 B？ */
@Composable
private fun TransferContent(actions: OwnActions, view: QueueView, registration: AccountRegistration?, targetId: String?, close: () -> Unit) {
    registration ?: return
    val others = actions.otherMachines(view)
    if (targetId == null) {
        SheetTitle("选择要转至的机台", OperationIcon.TRANSFER)
        RowGroup(top = 14.dp) {
            QueueActions.transferChooserRows(registration, others, QueueSnapshot.waitingPositionCounts(view.machines)).forEachIndexed { index, row ->
                if (index > 0) RowDivider()
                MachineChoiceRow(row.name, row.reason.ifEmpty { row.description }, row.wait, enabled = row.reason.isEmpty()) {
                    actions.sheet = OwnSheet.Transfer(row.id)
                }
            }
        }
        SheetTextButton("取消", close)
        return
    }
    val target = others.firstOrNull { it.id == targetId } ?: return
    val confirmation = QueueActions.transferConfirmation(registration, target) ?: return
    SheetTitle(confirmation.title, OperationIcon.TRANSFER)
    confirmation.details.forEach { SheetText(it) }
    SheetNotice(confirmation.warning, danger = true)
    RowGroup(top = 12.dp) {
        MachineChoiceRow(
            target.name,
            com.abcccc.maimaiqueue.player.WaitEstimateCopy.machineQueueSummary(
                target.registrationCount,
                QueueSnapshot.waitingPositionCounts(view.machines)[target.id],
                "当前没有登记，可以直接开始。"
            ),
            com.abcccc.maimaiqueue.player.WaitEstimateCopy.newRegistrationWaitText(target.estimatedWaitMinutes),
            enabled = true,
            waitLabel = "转入后预计等待",
            onClick = null
        )
    }
    SheetPrimary(confirmation.confirm, icon = OperationIcon.TRANSFER, onClick = {
        actions.submit(view, listOf(QueueCommand(QueueOperation.TRANSFER_MACHINE, mapOf("target_machine_id" to target.id))), confirmation.title, "")
    })
    SheetTextButton("取消", close)
}

@Composable
private fun MachineChoiceRow(name: String, description: String, wait: String, enabled: Boolean, waitLabel: String = "新登记预计等待", onClick: (() -> Unit)?) {
    Row(
        Modifier.fillMaxWidth().then(if (onClick != null) Modifier.clickable(enabled = enabled, onClick = onClick) else Modifier)
            .heightIn(min = 56.dp).padding(horizontal = 14.dp, vertical = 11.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(Modifier.weight(1f)) {
            Text(name, color = if (enabled) PrimaryText else TertiaryText, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, lineHeight = 20.sp)
            Text(description, color = if (enabled) SecondaryText else TertiaryText, fontSize = 12.sp, lineHeight = 17.sp, modifier = Modifier.padding(top = 2.dp))
        }
        if (enabled && wait.isNotEmpty()) {
            Column(horizontalAlignment = Alignment.End) {
                Text(waitLabel, color = TertiaryText, fontSize = 12.sp, lineHeight = 16.sp)
                Text(wait, color = PrimaryText, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, lineHeight = 20.sp)
            }
        }
        if (onClick != null) RowChevron(20.dp)
    }
}

/** A4 延后游玩: the three cards one above the other (design 2.3). */
@Composable
private fun PostponeChoicesContent(actions: OwnActions, view: QueueView, registration: AccountRegistration?, close: () -> Unit) {
    registration ?: return
    val heading = QueueActions.postponeChooserHeading(registration)
    SheetTitle(heading.title, OperationIcon.POSTPONE)
    SheetText(heading.intro)
    val context = view.data.accountQueue?.queue
    val operations = view.snapshot?.fields?.capabilities?.queueOperations
    val terminalOnline = view.state?.terminalOnline == true && (context?.terminalOnline ?: true)
    QueueActions.postponeChoiceCards(context?.rules) { mode ->
        QueueActions.unavailableReason(terminalOnline, context?.remoteActions ?: false, registration, mode, operations)
    }.forEach { card ->
        val enabled = card.reason.isEmpty()
        Column(
            Modifier.padding(top = 10.dp).fillMaxWidth().clip(RoundedCornerShape(14.dp))
                .background(if (enabled) CardBackground else PageBackground)
                .border(1.dp, Separator, RoundedCornerShape(14.dp))
                .clickable(enabled = enabled) { actions.sheet = OwnSheet.PostponeConfirm(card.mode) }
                .padding(horizontal = 14.dp, vertical = 11.dp)
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(card.title, color = if (enabled) PrimaryText else TertiaryText, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, lineHeight = 22.sp, modifier = Modifier.weight(1f))
                if (enabled) Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = FaintMarkColor, modifier = Modifier.size(20.dp))
            }
            Text(
                if (enabled) card.summary else card.reason,
                color = if (enabled) com.abcccc.maimaiqueue.AbsenceStatusColor else TertiaryText,
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
                lineHeight = 18.sp,
                modifier = Modifier.padding(top = 2.dp)
            )
            card.facts.forEach { (label, fact) ->
                Row(Modifier.padding(top = 3.dp)) {
                    Text(label, color = TertiaryText, fontSize = 11.5.sp, lineHeight = 16.5.sp, modifier = Modifier.width(48.dp))
                    Spacer(Modifier.width(6.dp))
                    Text(fact, color = SecondaryText, fontSize = 11.5.sp, lineHeight = 16.5.sp, modifier = Modifier.weight(1f))
                }
            }
        }
    }
    SheetTextButton("取消", close)
}

/** A4-b: 确认暂缓一次？ and the like; 返回 goes back to the cards. */
@Composable
private fun PostponeConfirmContent(actions: OwnActions, view: QueueView, registration: AccountRegistration?, mode: QueueActionMode) {
    val confirmation = QueueActions.postponeConfirmation(registration, mode) ?: return
    SheetTitle(confirmation.title)
    SheetText(confirmation.detail)
    if (confirmation.limitNotice.isNotEmpty()) SheetNotice(confirmation.limitNotice, danger = true)
    SheetNotice(confirmation.note)
    SheetPrimary(confirmation.confirm, onClick = {
        actions.submit(view, listOf(QueueCommand(confirmation.operation)), confirmation.title, confirmation.detail)
    })
    SheetTextButton("返回") { actions.sheet = OwnSheet.PostponeChoices }
}

/** A5 退出排队？ */
@Composable
private fun LeaveContent(actions: OwnActions, view: QueueView, registration: AccountRegistration?, close: () -> Unit) {
    val confirmation = QueueActions.leaveConfirmation(registration) ?: return
    SheetTitle(confirmation.title, OperationIcon.LEAVE_QUEUE)
    SheetText(confirmation.detail)
    if (confirmation.note.isNotEmpty()) SheetNotice(confirmation.note)
    SheetPrimary(confirmation.confirm, danger = true, icon = OperationIcon.LEAVE_QUEUE, onClick = {
        actions.submit(view, listOf(QueueCommand(confirmation.operation)), confirmation.title, "")
    })
    SheetTextButton("取消", close)
}

/** A6 修改登记昵称 (the website's RegistrationRenameForm). */
@Composable
private fun RenameContent(actions: OwnActions, view: QueueView, registration: AccountRegistration?) {
    registration ?: return
    val pageRegistrations = QueueSnapshot.pageRegistrationsOf(view.locations)
    val taken = QueueActions.registrationNameTaken(actions.renameText, registration, pageRegistrations)
    SheetTitle(QueueActions.RENAME_TITLE)
    SheetText(QueueActions.RENAME_INTRO)
    SectionLabel(QueueActions.RENAME_LABEL)
    InputField(
        value = actions.renameText,
        onValueChange = {
            actions.renameText = QueueActions.limitRegistrationName(it)
            actions.renameError = ""
        },
        placeholder = QueueActions.RENAME_PLACEHOLDER,
        error = actions.renameError.isNotEmpty() || taken,
        autoFocus = true
    )
    FieldHelp(
        actions.renameError.ifEmpty { if (taken) QueueActions.RENAME_TAKEN_HINT else QueueActions.RENAME_HINT },
        error = actions.renameError.isNotEmpty() || taken
    )
    SheetPrimary(QueueActions.RENAME_SAVE, onClick = {
        val name = actions.renameText.trim()
        when {
            name.isEmpty() -> actions.renameError = QueueActions.RENAME_MISSING
            taken -> actions.renameError = QueueActions.RENAME_TAKEN
            name == registration.displayId -> actions.sheet = OwnSheet.Menu
            else -> actions.submit(
                view,
                listOf(QueueCommand(QueueOperation.RENAME_REGISTRATION, extra = mapOf("display_id" to name))),
                QueueActions.RENAME_TITLE,
                ""
            )
        }
    })
    SheetTextButton("取消") { actions.sheet = OwnSheet.Menu }
}

/** A2 与朋友共同游玩: 选择朋友的登记, then the confirmation (the website's FriendPairFlow.vue). */
@Composable
private fun FriendPairContent(actions: OwnActions, view: QueueView, registration: AccountRegistration?, selectedId: String?) {
    registration ?: return
    val rows = QueueActions.friendPairCandidateRows(registration, QueueSnapshot.pageRegistrationsOf(view.locations))
    if (selectedId == null) {
        SheetTitle(QueueActions.FRIEND_PAIR_SELECT_TITLE, OperationIcon.FORM_PAIR)
        SheetText(QueueActions.FRIEND_PAIR_SELECT_INTRO)
        RowGroup(top = 12.dp) {
            rows.forEachIndexed { index, row ->
                if (index > 0) RowDivider(74.dp)
                FriendRegistrationRow(row.id, row.name, row.description, enabled = row.reason.isEmpty()) { actions.openFriendPair(row.id) }
            }
        }
        SheetTextButton("返回") { actions.sheet = OwnSheet.Preference }
        return
    }
    val row = rows.firstOrNull { it.id == selectedId }
    val changed = row == null || row.reason.isNotEmpty()
    val operations = view.snapshot?.fields?.capabilities?.queueOperations
    // A new pair is asked whether it lets others pass, where the terminal lets a fixed pair allow it.
    val passingOffered = SoloPassCopy.terminalSupportsQueueOperation(operations, "SET_ALLOWS_PASSING") &&
        view.data.accountQueue?.queue?.fixedPairPassingSupported == true
    SheetTitle(QueueActions.FRIEND_PAIR_ENTRY_TITLE, OperationIcon.FORM_PAIR)
    if (changed) {
        SheetNotice(QueueActions.FRIEND_PAIR_CHANGED, danger = true)
        SheetTextButton("返回") { actions.openFriendPair(null) }
        return
    }
    SheetText(QueueActions.FRIEND_PAIR_RULE)
    RowGroup(top = 12.dp) { FriendRegistrationRow(row!!.id, row.name, row.description, enabled = true, onClick = null) }
    PageNote(QueueActions.FRIEND_PAIR_NOTE)
    if (passingOffered) {
        RowGroup {
            TickRow(actions.friendPairPassing, SoloPassCopy.FIXED_PAIR_TICK_BOX_LABEL, SoloPassCopy.FIXED_PAIR_TICK_BOX_NOTE) {
                actions.friendPairPassing = !actions.friendPairPassing
            }
        }
    }
    RowGroup {
        TickRow(actions.friendConsent, QueueActions.FRIEND_PAIR_CONSENT, null, plainTitle = true) {
            actions.friendConsent = !actions.friendConsent
            actions.friendReason = ""
        }
    }
    if (actions.friendReason.isNotEmpty()) FieldHelp(actions.friendReason, error = true)
    // Grey until both have agreed; a tap then says why (mockup A2).
    Box(Modifier.fillMaxWidth()) {
        SheetPrimary(QueueActions.FRIEND_PAIR_CONFIRM, enabled = actions.friendConsent, icon = OperationIcon.FORM_PAIR, onClick = {
            val extra = buildMap<String, Any?> {
                put("partner_registration_id", row!!.id)
                // Sent, ticked or not, wherever the box was offered.
                if (passingOffered) put("allows_passing", actions.friendPairPassing)
            }
            actions.submit(view, listOf(QueueCommand(QueueOperation.CREATE_FIXED_PAIR, extra = extra)), QueueActions.FRIEND_PAIR_ENTRY_TITLE, "")
        })
        // While grey, a layer over the button takes the tap and says why (the disabled button would swallow it).
        if (!actions.friendConsent) {
            Box(Modifier.matchParentSize().clickable { actions.friendReason = QueueActions.FRIEND_PAIR_CONSENT_MISSING })
        }
    }
    SheetTextButton("返回") { actions.openFriendPair(null) }
}

/** A friend's registration: avatar, name and its line (mockup A2). */
@Composable
private fun FriendRegistrationRow(id: String, name: String, description: String, enabled: Boolean, onClick: (() -> Unit)?) {
    Row(
        Modifier.fillMaxWidth().then(if (onClick != null) Modifier.clickable(enabled = enabled, onClick = onClick) else Modifier)
            .padding(horizontal = 14.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        PlayerAvatarCircle(id, name, 48)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(name, color = if (enabled) PrimaryText else TertiaryText, fontSize = 15.sp, fontWeight = FontWeight.Medium)
            Text(description, color = if (enabled) SecondaryText else TertiaryText, fontSize = 12.sp, lineHeight = 17.sp)
        }
        if (onClick != null && enabled) RowChevron(20.dp)
    }
}
