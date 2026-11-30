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
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.abcccc.maimaiqueue.CardBackground
import com.abcccc.maimaiqueue.NoShowStatusBackground
import com.abcccc.maimaiqueue.NoShowStatusColor
import com.abcccc.maimaiqueue.PrimaryText
import com.abcccc.maimaiqueue.SecondaryText
import com.abcccc.maimaiqueue.Separator
import com.abcccc.maimaiqueue.SoftBlue
import com.abcccc.maimaiqueue.SuccessBackground
import com.abcccc.maimaiqueue.SuccessText
import com.abcccc.maimaiqueue.SystemBlue
import com.abcccc.maimaiqueue.TertiaryText
import com.abcccc.maimaiqueue.Text
import com.abcccc.maimaiqueue.WarningBackground
import com.abcccc.maimaiqueue.WarningText
import com.abcccc.maimaiqueue.player.CommandDelivery
import com.abcccc.maimaiqueue.player.DetailBlock
import com.abcccc.maimaiqueue.player.NotificationSettings
import com.abcccc.maimaiqueue.player.PairedQueueCopy
import com.abcccc.maimaiqueue.player.PlayPreference
import com.abcccc.maimaiqueue.player.QrLink
import com.abcccc.maimaiqueue.player.QueueActions
import com.abcccc.maimaiqueue.player.QueueSnapshot
import com.abcccc.maimaiqueue.player.ScanChoices
import com.abcccc.maimaiqueue.player.ScanCompletion
import com.abcccc.maimaiqueue.player.ScanProfile
import com.abcccc.maimaiqueue.player.ScanRegistrationFlow
import com.abcccc.maimaiqueue.player.ScanRegistrationRules
import com.abcccc.maimaiqueue.player.ScanState
import com.abcccc.maimaiqueue.player.ScanStep
import com.abcccc.maimaiqueue.player.SoloPassCopy
import com.abcccc.maimaiqueue.player.WaitEstimateCopy

// 扫码加入排队 (design 四, mockup J1–J3-a): the terminal's QR code of step 2 of its join flow,
// with the player's own profile. The steps, the request and the sentences are the scan page's
// (MobileRegistrationFlow.vue) through ScanRegistrationFlow; where the app words a sentence
// differently, the copy table (docs/plans/player-app-copy.md, 二之三) says why.

/** A join page that may ask 排队期间在这台手机上提醒 the first time (design 3.5). */
interface JoinReminderQuestion {
    /** The tick; null when it is not asked. */
    var reminderTick: Boolean?
    var reminderError: String
}

/** The scan flow of one QR code. It lives in AppState, so that 在后台等待 keeps it going. */
class ScanJoinState(val link: QrLink) : JoinReminderQuestion {
    var flow: ScanRegistrationFlow? = null
    var state by mutableStateOf(ScanState(ScanStep.LOADING))
    var choices by mutableStateOf(ScanChoices(selectedPreference = null))
    var completion by mutableStateOf(ScanCompletion())
    /** Whether 补全资料 came first; its answers are then sent with the registration. */
    var completing by mutableStateOf(false)
    /** 返回 of 确认加入排队 goes back to 补全资料 when that came first. */
    var showingCompletion by mutableStateOf(false)
    var closingAcknowledged = false
    var closingWarningVisible by mutableStateOf(false)
    /** 在后台等待 was pressed: the result comes as a banner on 排队状态. */
    var inBackground by mutableStateOf(false)
    /** J3's tick 排队期间在这台手机上提醒; null when it is not asked (design 3.5: the first join only). */
    override var reminderTick by mutableStateOf<Boolean?>(null)
    override var reminderError by mutableStateOf("")
    var explanation by mutableStateOf<Explanation?>(null)
    /** U35: where the player's registration already is, when they have one (shown instead of J1). */
    var alreadyQueued by mutableStateOf<String?>(null)
    /** The explanations opened by themselves in this flow, so that each opens once. */
    val explained = mutableSetOf<String>()
}

/** What the pages of the flow ask of AppState. */
class ScanJoinCallbacks(
    val onBack: () -> Unit,
    val onSubmit: () -> Unit,
    val onContinueCompletion: () -> Unit,
    val onBackground: () -> Unit,
    val onRetryOpen: () -> Unit,
    val onResend: () -> Unit,
    val onRetryResult: () -> Unit,
    val onConfirmClosing: () -> Unit,
    /** 查看排队状态 / 返回排队状态. */
    val onLeave: () -> Unit,
    /** A machine of 排队机台, for a code without one (design J1-p2). */
    val onChooseMachine: (String) -> Unit = {}
)

/** The terminal's sentence while the result is being confirmed, without 请保持页面打开 (copy table). */
const val CONFIRMING_REGISTRATION_DETAIL_APP = "暂时无法连接服务器，正在确认这次登记的结果。"

@Composable
fun ScanJoinScreen(join: ScanJoinState, view: QueueView?, callbacks: ScanJoinCallbacks) {
    val state = join.state
    val alreadyQueued = join.alreadyQueued
    if (alreadyQueued != null && (state.step == ScanStep.CONFIRM || state.step == ScanStep.COMPLETE)) {
        // U35: the online join's 已在排队 page, before anything is filled in.
        ResultPage(
            mark = ResultMark.INFO,
            top = 150.dp,
            title = "已在排队",
            text = "这名玩家已经有一份有效登记，不能重复加入。",
            note = alreadyQueued,
            primary = "查看我的排队" to callbacks.onLeave
        )
        return
    }
    when (state.step) {
        ScanStep.CONFIRM -> if (join.showingCompletion) CompletionPage(join, callbacks) else ConfirmPage(join, view, callbacks)
        ScanStep.COMPLETE -> CompletionPage(join, callbacks)
        ScanStep.LOADING, ScanStep.SUBMITTING, ScanStep.PENDING -> WaitingPage(state, callbacks)
        ScanStep.SUCCESS -> JoinedPage(join, view, callbacks)
        ScanStep.REJECTED -> ResultPage(
            mark = ResultMark.FAILED,
            top = 150.dp,
            title = "这次登记没有执行",
            text = state.resultDetail,
            note = MOBILE_REGISTRATION_ENDED,
            primary = "返回排队状态" to callbacks.onLeave
        )
        ScanStep.ERROR -> ResultPage(
            mark = ResultMark.WARNING,
            top = 150.dp,
            title = "无法继续移动设备登记",
            text = state.errorDetail,
            primary = "重试" to callbacks.onRetryOpen,
            secondary = "返回排队状态" to callbacks.onLeave
        )
        ScanStep.SUBMIT_ERROR -> ResultPage(
            mark = ResultMark.WARNING,
            top = 150.dp,
            title = "暂时无法确认提交结果",
            text = state.resultDetail,
            note = "重新提交不会创建重复的登记。",
            primary = "重新提交" to callbacks.onResend,
            secondary = "返回排队状态" to callbacks.onLeave
        )
        ScanStep.RESULT_ERROR -> ResultPage(
            mark = ResultMark.WARNING,
            top = 150.dp,
            title = "暂时无法读取处理结果",
            text = state.resultDetail,
            primary = "重新读取处理结果" to callbacks.onRetryResult,
            secondary = "返回排队状态" to callbacks.onLeave
        )
    }
    join.explanation?.let { explanation -> ExplanationSheet(explanation) { join.explanation = null } }
    if (join.closingWarningVisible) ClosingWarningSheet(join, callbacks)
}

/** The scan page's sentence for a session that has ended (J3-a, C2-a). */
const val MOBILE_REGISTRATION_ENDED = "这次移动设备登记已经结束。如需重新登记，请在现场终端重新打开“使用移动设备登记”。"

/** J1 确认加入排队. */
@Composable
private fun ConfirmPage(join: ScanJoinState, view: QueueView?, callbacks: ScanJoinCallbacks) {
    val state = join.state
    val data = state.data ?: return
    val session = data.session ?: return
    val profile = state.profile ?: return
    val choices = join.choices
    val needsCurrent = ScanRegistrationRules.needsCurrentPreference(session, profile)
    val passingForSoloDefault = ScanRegistrationRules.passingForSoloDefault(data, session, profile, choices)
    val machineMissing = session.machineChoice && session.machineId.isNullOrEmpty()
    FullPage(
        title = "确认加入排队",
        subtitle = ScanRegistrationRules.confirmationSubtitle(session),
        onBack = callbacks.onBack,
        bottom = {
            BarButton(
                "完成并加入排队",
                onClick = callbacks.onSubmit,
                enabled = !machineMissing && !(needsCurrent && choices.selectedPreference == null)
            )
        }
    ) {
        ProfileSummaryCard(profile, view.ownAvatarUrl(profile.profileId, profile.publicPlayerId))
        SectionLabel("排队机台")
        RowGroup {
            if (session.machineChoice) {
                // J1-p2: the code on the terminal's home page names no machine; the machines are
                // listed as the website's 选择机台 lists them, chosen as in the online join (J4).
                data.machines.filter { !it.id.isNullOrEmpty() }.forEachIndexed { index, machine ->
                    if (index > 0) RowDivider(48.dp)
                    val chosen = machine.id == session.machineId
                    MachineRadioRow(
                        selected = chosen,
                        name = com.abcccc.maimaiqueue.player.MachineConfigurations.formatMiddleDots(machine.name.ifEmpty { machine.id.orEmpty() }),
                        description = ScanRegistrationRules.machineChoiceDescription(machine),
                        badge = "",
                        wait = if (chosen) {
                            ScanRegistrationRules.newRegistrationWaitSummary(data, session, choices) ?: ScanRegistrationRules.machineChoiceWait(machine)
                        } else {
                            ScanRegistrationRules.machineChoiceWait(machine)
                        },
                        enabled = machine.available
                    ) { machine.id?.let(callbacks.onChooseMachine) }
                }
            } else {
                val machine = view?.machines?.firstOrNull { it.id == session.machineId }
                JoinMachineRow(
                    letter = session.machineId.orEmpty(),
                    name = session.machineName,
                    summary = machine?.let(QueueSnapshot::machineSummary),
                    wait = ScanRegistrationRules.newRegistrationWaitSummary(data, session, choices)
                )
            }
        }
        val passingTick: @Composable () -> Unit = {
            TickRow(
                choices.allowsPassing,
                SoloPassCopy.SOLO_TICK_BOX_LABEL,
                SoloPassCopy.SOLO_TICK_BOX_NOTE,
                onHelp = { join.explanation = passingExplanation(0) }
            ) {
                val turnedOn = !choices.allowsPassing
                join.choices = choices.copy(allowsPassing = turnedOn)
                if (turnedOn && !profile.passingExplanationShown && join.explained.add("passing")) {
                    join.explanation = passingExplanation(5)
                }
            }
        }
        if (needsCurrent) {
            SectionLabel("本次游玩偏好")
            RowGroup {
                RadioRow(
                    choices.selectedPreference == "SOLO",
                    PlayPreference.SOLO.label,
                    QueueActions.preferenceDescription(PlayPreference.SOLO)
                ) { join.choices = choices.copy(selectedPreference = "SOLO") }
                if (ScanRegistrationRules.showsPassingTickBox(data, session, profile, choices)) passingTick()
                RowDivider(48.dp)
                RadioRow(
                    choices.selectedPreference == "OPEN_TO_JOIN",
                    PlayPreference.OPEN_TO_JOIN.label,
                    QueueActions.preferenceDescription(PlayPreference.OPEN_TO_JOIN),
                    badge = QueueActions.PREFERENCE_RECOMMENDED_BADGE
                ) { join.choices = choices.copy(selectedPreference = "OPEN_TO_JOIN") }
            }
        } else if (passingForSoloDefault) {
            SectionLabel("本次游玩偏好")
            RowGroup {
                Text(
                    "本次将使用“单人游玩”。",
                    color = PrimaryText,
                    fontSize = 15.sp,
                    lineHeight = 20.sp,
                    modifier = Modifier.padding(start = 14.dp, end = 14.dp, top = 12.dp, bottom = 2.dp)
                )
                passingTick()
            }
        }
        if (ScanRegistrationRules.rememberOffered(data, session, profile)) {
            RowGroup {
                TickRow(choices.rememberPreference, QueueActions.REMEMBER_PREFERENCE_LABEL, null, plainTitle = true) {
                    join.choices = choices.copy(rememberPreference = !choices.rememberPreference)
                }
            }
        }
        val pairedName = session.pairedMachineName
        if (ScanRegistrationRules.showsPairedTickBox(session) && pairedName != null) {
            RowGroup {
                TickRow(
                    choices.allowsPairedArrangement,
                    PairedQueueCopy.tickBoxLabel(pairedName),
                    PairedQueueCopy.TICK_BOX_NOTE,
                    onHelp = { join.explanation = pairedExplanation(pairedName, 0) }
                ) {
                    val turnedOn = !choices.allowsPairedArrangement
                    join.choices = choices.copy(allowsPairedArrangement = turnedOn)
                    if (turnedOn && !profile.pairedQueueExplanationShown && join.explained.add("paired")) {
                        join.explanation = pairedExplanation(pairedName, 5)
                    }
                }
            }
        }
        if (ScanRegistrationRules.singlePlayerMachine(session)) {
            PageNote("${session.machineName} 仅能容纳一人游玩，本次将使用“单人游玩”。玩家资料中的默认游玩偏好不会改变。")
        }
        PageNote("这份登记在现场扫码创建，提交成功后无需签到。")
        if (state.errorDetail.isNotEmpty()) FieldHelp(state.errorDetail, error = true)
    }
}

private fun pairedExplanation(pairedName: String, countdown: Int) =
    Explanation(PairedQueueCopy.DETAILS_TITLE, PairedQueueCopy.detailsBlocks(pairedName), countdown)

private fun passingExplanation(countdown: Int) =
    Explanation(SoloPassCopy.DETAILS_TITLE, SoloPassCopy.detailsBlocks().map { DetailBlock(it) }, countdown)

/**
 * The avatar picture of the player account signed in, when the profile shown is its own (by id or
 * by player number); null for anyone else's profile, which the server gives without a picture.
 */
fun QueueView?.ownAvatarUrl(profileId: String?, publicPlayerId: String?): String? {
    val own = this?.data?.account?.profile ?: return null
    val matches = own.profileId == profileId || (!publicPlayerId.isNullOrEmpty() && own.publicPlayerId == publicPlayerId)
    return own.avatarUrl?.takeIf { matches }
}

/** The profile card of J1 and J4 (.pcard): avatar 48, nickname with the gender mark, number and QQ. */
@Composable
fun ProfileSummaryCard(
    profileId: String,
    nickname: String,
    gender: String?,
    publicPlayerId: String?,
    qqNumber: String?,
    /** The profile's own picture, where it is known (see [ownAvatarUrl]); else the letter circle. */
    avatarUrl: String? = null
) {
    Row(
        Modifier.padding(top = 16.dp).fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CardBackground)
            .border(1.dp, Separator, RoundedCornerShape(14.dp)).padding(horizontal = 14.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        if (avatarUrl != null) PlayerAvatarPicture(avatarUrl, 48) else PlayerAvatarCircle(profileId, nickname, 48)
        Spacer(Modifier.width(12.dp))
        Column {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(nickname, color = PrimaryText, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, lineHeight = 22.sp)
                genderMark(gender)?.let { (mark, color) ->
                    Text(mark, color = color, fontSize = 17.sp, fontWeight = FontWeight.Medium, modifier = Modifier.padding(start = 3.dp))
                }
            }
            val line = listOfNotNull(publicPlayerId?.let { "玩家编号 $it" }, qqNumber?.takeIf(String::isNotEmpty)?.let { "QQ $it" }).joinToString("·")
            if (line.isNotEmpty()) Text(line, color = SecondaryText, fontSize = 13.sp, lineHeight = 18.sp, modifier = Modifier.padding(top = 2.dp))
        }
    }
}

@Composable
private fun ProfileSummaryCard(profile: ScanProfile, avatarUrl: String?) =
    ProfileSummaryCard(profile.profileId, profile.nickname, profile.gender, profile.publicPlayerId, profile.qqNumber, avatarUrl)

/** The one read-only row of 排队机台 (J1): the machine's letter on a tile, name, counts, 新登记预计等待. */
@Composable
private fun JoinMachineRow(letter: String, name: String, summary: String?, wait: String?) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 58.dp).padding(horizontal = 14.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Box(Modifier.size(36.dp).clip(RoundedCornerShape(12.dp)).background(SoftBlue), contentAlignment = Alignment.Center) {
            Text(letter, color = SystemBlue, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
        }
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(name, color = PrimaryText, fontSize = 15.sp, fontWeight = FontWeight.Medium, lineHeight = 20.sp)
            if (!summary.isNullOrEmpty()) Text(summary, color = SecondaryText, fontSize = 13.sp, lineHeight = 18.sp)
        }
        if (wait != null) {
            Column(horizontalAlignment = Alignment.End, modifier = Modifier.padding(start = 10.dp)) {
                Text(WaitEstimateCopy.NEW_REGISTRATION_WAIT_LABEL, color = TertiaryText, fontSize = 12.sp, lineHeight = 16.sp)
                Text(wait, color = PrimaryText, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, lineHeight = 20.sp)
            }
        }
    }
}

/** J1-a 补全资料: the scan page's step for a profile the terminal created without these settings. */
@Composable
private fun CompletionPage(join: ScanJoinState, callbacks: ScanJoinCallbacks) {
    val state = join.state
    val profile = state.profile ?: return
    val completion = join.completion
    val botQq = state.data?.botQq
    FullPage(
        stepLabel = "补全资料",
        title = profile.nickname,
        subtitle = "确认 QQ 显示范围和排队通知设置后，才能继续使用这份资料。",
        onBack = callbacks.onBack,
        bottom = {
            BarButton(
                "继续核对",
                onClick = callbacks.onContinueCompletion,
                enabled = ScanRegistrationRules.completionValid(profile, completion)
            )
        }
    ) {
        if (!profile.qqPresent) {
            SectionLabel("QQ 号")
            InputField(
                value = completion.qqNumber,
                onValueChange = { typed -> join.completion = completion.copy(qqNumber = typed.filter(Char::isDigit).take(12)) },
                placeholder = "5 至 12 位数字",
                keyboardType = KeyboardType.Number
            )
        } else {
            PageNote("原有 QQ 会继续保留，无需重新填写。")
        }
        SectionLabel("QQ 显示范围")
        RowGroup {
            RadioRow(completion.qqVisibility == "TERMINAL_ONLY", "仅终端显示", null) {
                join.completion = completion.copy(qqVisibility = "TERMINAL_ONLY")
            }
            RowDivider(48.dp)
            RadioRow(completion.qqVisibility == "PUBLIC_WEBSITE", "允许网页端显示", null) {
                join.completion = completion.copy(qqVisibility = "PUBLIC_WEBSITE")
            }
        }
        SectionLabel("排队通知")
        NotificationSettingsGroup(completion.notifications, botQq) { join.completion = completion.copy(notifications = it) }
        if (state.errorDetail.isNotEmpty()) FieldHelp(state.errorDetail, error = true)
    }
}

/** The scan page's 排队通知 (MobileProfileSettings.vue): the main switch, then its five items. */
@Composable
fun NotificationSettingsGroup(settings: NotificationSettings, botQq: String?, onChange: (NotificationSettings) -> Unit) {
    RowGroup {
        SwitchRow(
            "排队通知",
            "需要添加 QQ Bot${botQq?.let { "（$it）" }.orEmpty()}为好友，才能接收主动私信。",
            settings.enabled
        ) { onChange(settings.copy(enabled = it)) }
        listOf(
            "队列状态变化" to settings.queueChanges,
            "线上登记与签到" to settings.onlineCheckIn,
            "暂缓一次、暂时离开和未到场" to settings.absence,
            "游玩位置变化" to settings.playingPosition,
            "机台及营业状态" to settings.machineStatus
        ).forEachIndexed { index, (title, on) ->
            RowDivider()
            PlainSwitchRow(title, on, enabled = settings.enabled) { value ->
                onChange(
                    when (index) {
                        0 -> settings.copy(queueChanges = value)
                        1 -> settings.copy(onlineCheckIn = value)
                        2 -> settings.copy(absence = value)
                        3 -> settings.copy(playingPosition = value)
                        else -> settings.copy(machineStatus = value)
                    }
                )
            }
        }
    }
}

/** A switch row without an explanation, greyed while [enabled] is false. */
@Composable
private fun PlainSwitchRow(title: String, checked: Boolean, enabled: Boolean, onChange: (Boolean) -> Unit) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 48.dp).clickable(enabled = enabled) { onChange(!checked) }
            .padding(horizontal = 14.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(title, color = if (enabled) PrimaryText else TertiaryText, fontSize = 15.sp, modifier = Modifier.weight(1f))
        Spacer(Modifier.width(10.dp))
        AppSwitch(checked, enabled)
    }
}

/** J2: the spinner, what the app is waiting for, and 在后台等待. */
@Composable
private fun WaitingPage(state: ScanState, callbacks: ScanJoinCallbacks) {
    val (title, text) = when {
        // The website's words for reading one's own profile (online join); the app never reads the library.
        state.step == ScanStep.LOADING -> "正在确认玩家资料" to "请稍候。"
        state.confirming -> CommandDelivery.CONFIRMING_RESULT_TITLE to CONFIRMING_REGISTRATION_DETAIL_APP
        state.step == ScanStep.SUBMITTING -> "正在提交登记" to "重复提交不会创建多份登记。"
        else -> "正在等待现场终端确认" to "现场终端会再次检查机台状态、玩家资料和重复登记，完成后会显示最终结果。"
    }
    WaitingLayout(title, text, onBackground = if (state.step == ScanStep.LOADING) null else callbacks.onBackground)
}

/** J2's layout: the spinner 44 at 220, the title, the text, a note, and 在后台等待 when there is one. */
@Composable
internal fun WaitingLayout(title: String, text: String, note: String? = null, onBackground: (() -> Unit)?) {
    FullPage(
        title = "",
        onBack = null,
        bottom = if (onBackground == null) null else ({ BarButton("在后台等待", onClick = onBackground, secondary = true) })
    ) {
        Spacer(Modifier.height(220.dp))
        Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
            CircularProgressIndicator(color = SystemBlue, trackColor = SoftBlue, strokeWidth = 3.dp, modifier = Modifier.size(44.dp))
        }
        CentredTitle(title, top = 20.dp)
        CentredText(text, top = 8.dp, horizontal = 12.dp)
        if (note != null) CentredText(note, top = 8.dp, horizontal = 12.dp)
    }
}

/** J3 已加入排队. */
@Composable
private fun JoinedPage(join: ScanJoinState, view: QueueView?, callbacks: ScanJoinCallbacks) {
    FullPage(title = "", onBack = null, bottom = { BarButton("查看排队状态", onClick = callbacks.onLeave) }) {
        ResultMarkCircle(ResultMark.DONE, top = 96.dp)
        CentredTitle("已加入排队", top = 16.dp)
        CentredText(join.state.resultDetail, top = 6.dp)
        if (view != null) JoinedPositionCard(view)
        PageNote("这份登记在现场扫码创建，无需签到。", centred = true)
        val tick = join.reminderTick
        if (tick != null) {
            RowGroup(top = 16.dp) {
                TickRow(tick, "排队期间在这台手机上提醒", "轮到这份登记前、进入游玩位置时和登记状态变化时，在通知栏提醒。") {
                    join.reminderTick = !tick
                    join.reminderError = ""
                }
            }
            if (join.reminderError.isNotEmpty()) FieldHelp(join.reminderError, error = true)
        }
    }
}

enum class ResultMark { DONE, FAILED, WARNING, INFO }

/** J3-a and the scan page's other end states: the mark, the title, the reason, a note and the buttons. */
@Composable
internal fun ResultPage(
    mark: ResultMark,
    top: Dp,
    title: String,
    text: String,
    note: String? = null,
    primary: Pair<String, () -> Unit>,
    secondary: Pair<String, () -> Unit>? = null,
    extra: @Composable androidx.compose.foundation.layout.ColumnScope.() -> Unit = {}
) {
    FullPage(
        title = "",
        onBack = null,
        bottom = {
            BarButton(primary.first, onClick = primary.second)
            if (secondary != null) {
                Spacer(Modifier.height(8.dp))
                BarButton(secondary.first, onClick = secondary.second, secondary = true)
            }
        }
    ) {
        ResultMarkCircle(mark, top = top)
        CentredTitle(title, top = 16.dp)
        if (text.isNotEmpty()) CentredText(text, top = 6.dp)
        if (note != null) {
            Text(
                note,
                color = SecondaryText,
                fontSize = 12.sp,
                lineHeight = 17.sp,
                textAlign = TextAlign.Center,
                modifier = Modifier.fillMaxWidth().padding(start = 8.dp, end = 8.dp, top = 12.dp)
            )
        }
        extra()
    }
}

@Composable
private fun ResultMarkCircle(mark: ResultMark, top: Dp) {
    val (background, color, icon: ImageVector) = when (mark) {
        ResultMark.DONE -> Triple(SuccessBackground, SuccessText, Icons.Filled.Check)
        ResultMark.FAILED -> Triple(NoShowStatusBackground, NoShowStatusColor, Icons.Filled.Close)
        ResultMark.WARNING -> Triple(WarningBackground, WarningText, Icons.Filled.Warning)
        ResultMark.INFO -> Triple(SoftBlue, SystemBlue, Icons.Filled.Person)
    }
    Box(Modifier.padding(top = top).fillMaxWidth(), contentAlignment = Alignment.Center) {
        Box(Modifier.size(60.dp).clip(CircleShape).background(background), contentAlignment = Alignment.Center) {
            Icon(icon, contentDescription = null, tint = color, modifier = Modifier.size(if (mark == ResultMark.DONE) 32.dp else 28.dp))
        }
    }
}

@Composable
private fun CentredTitle(text: String, top: Dp) {
    Text(
        text,
        color = PrimaryText,
        fontSize = 26.sp,
        fontWeight = FontWeight.SemiBold,
        lineHeight = 34.sp,
        textAlign = TextAlign.Center,
        modifier = Modifier.fillMaxWidth().padding(top = top)
    )
}

@Composable
private fun CentredText(text: String, top: Dp, horizontal: Dp = 0.dp) {
    Text(
        text,
        color = SecondaryText,
        fontSize = 14.sp,
        lineHeight = 20.sp,
        textAlign = TextAlign.Center,
        modifier = Modifier.fillMaxWidth().padding(start = horizontal, end = horizontal, top = top)
    )
}

/** J5 可能无法在闭店前游玩, before the registration is sent. */
@Composable
private fun ClosingWarningSheet(join: ScanJoinState, callbacks: ScanJoinCallbacks) {
    val data = join.state.data ?: return
    val session = data.session ?: return
    AppSheet(onDismiss = { join.closingWarningVisible = false }) {
        SheetTitle(WaitEstimateCopy.CLOSING_WARNING_TITLE)
        SheetText(ScanRegistrationRules.closingWarningSentence(data, session))
        SheetPrimary(WaitEstimateCopy.CLOSING_WARNING_CONFIRM, onClick = callbacks.onConfirmClosing)
        SheetTextButton("取消") { join.closingWarningVisible = false }
    }
}
