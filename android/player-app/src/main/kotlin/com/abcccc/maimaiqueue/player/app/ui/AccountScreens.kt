package com.abcccc.maimaiqueue.player.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.abcccc.maimaiqueue.CardBackground
import com.abcccc.maimaiqueue.InputBorder
import com.abcccc.maimaiqueue.PrimaryText
import com.abcccc.maimaiqueue.SelectedRowBackground
import com.abcccc.maimaiqueue.Separator
import com.abcccc.maimaiqueue.SystemBlue
import com.abcccc.maimaiqueue.Text
import com.abcccc.maimaiqueue.player.AccountBinding
import com.abcccc.maimaiqueue.player.NotificationSettings
import com.abcccc.maimaiqueue.player.ProfileCreationDraft

// 扫码绑定玩家账户 (S4) and 扫码创建玩家账户 (S5), design 二 and 3.7. S4 is the website's
// binding (PlayerAccountDialog.vue) on a page; S5 the website's creation (MobileProfileCreationFlow.vue)
// in the terminal's steps (QueueTerminalUi.kt, ProfileSetupStep) plus 账户密码 and the summary.
// Both sign the app in when done.

/** S4: one 绑定玩家账户 code. */
class BindingState(val token: String, val binding: AccountBinding) {
    var password by mutableStateOf("")
    var confirmation by mutableStateOf("")
    var error by mutableStateOf("")
    var submitting by mutableStateOf(false)
}

/** The account the app is signed in to when a code of another one is scanned (design 3.7). */
private fun switchingNotice(signedInNickname: String?): String? =
    signedInNickname?.let { "当前已登录“$it”。完成后，移动端将改为登录这份资料的玩家账户。" }

@Composable
fun BindingScreen(state: BindingState, signedInNickname: String?, onBack: () -> Unit, onSubmit: () -> Unit) {
    val binding = state.binding
    FullPage(
        title = "绑定玩家账户",
        subtitle = "请核对这是本人的现场玩家资料。设置密码后，这份资料将绑定玩家账户；之后使用 QQ 和密码登录。" +
            if (binding.checkIn) "绑定后自动完成现场签到。" else "",
        onBack = onBack,
        bottom = {
            BarButton(
                if (state.submitting) "正在绑定" else "确认绑定",
                onClick = onSubmit,
                enabled = !state.submitting && state.password.length >= 8 && state.confirmation.isNotEmpty()
            )
        }
    ) {
        // The website writes 等待分配 while the profile has no number yet.
        ProfileSummaryCard(binding.qqNumber ?: binding.nickname, binding.nickname, null, binding.publicPlayerId ?: "等待分配", binding.qqNumber)
        switchingNotice(signedInNickname)?.let { NoticeBox(null, it, NoticeTone.INFO) }
        SectionLabel("设置密码")
        InputField(
            value = state.password,
            onValueChange = {
                state.password = it.take(128)
                state.error = ""
            },
            placeholder = "至少 8 个字符",
            password = true,
            autoFocus = true
        )
        SectionLabel("再次输入密码")
        InputField(
            value = state.confirmation,
            onValueChange = {
                state.confirmation = it.take(128)
                state.error = ""
            },
            placeholder = "再次输入密码",
            error = state.error.isNotEmpty(),
            password = true
        )
        if (state.error.isNotEmpty()) FieldHelp(state.error, error = true)
    }
}

enum class CreationStep { IDENTITY, CONTACT, PREFERENCE, NOTIFICATIONS, PASSWORD, SUMMARY }

enum class CreationOutcome { FORM, SUBMIT_ERROR, REJECTED }

/** S5: one 创建玩家账户 code. */
class CreationState(val token: String, val venueName: String?) {
    var draft by mutableStateOf(ProfileCreationDraft())
    var step by mutableStateOf(CreationStep.IDENTITY)
    var error by mutableStateOf("")
    var submitting by mutableStateOf(false)
    var outcome by mutableStateOf(CreationOutcome.FORM)
    var outcomeDetail by mutableStateOf("")
    /** The summary's 修改 goes back to the summary after the step (the terminal's 完成修改). */
    var reviewing by mutableStateOf(false)
    var furthest by mutableIntStateOf(0)
}

/** 排队通知 on a summary row, as P1 writes it (design 4.6): “已开启：全部 5 项”, “已开启：N 项”, or “已关闭”. */
fun creationNotificationSummary(settings: NotificationSettings): String {
    if (!settings.enabled) return "已关闭"
    val on = listOf(settings.queueChanges, settings.playingPosition, settings.onlineCheckIn, settings.absence, settings.machineStatus).count { it }
    return if (on == 5) "已开启：全部 5 项" else "已开启：$on 项"
}

/** What the S5 pages ask of AppState. */
class CreationCallbacks(
    val onLeave: () -> Unit,
    val onSubmit: () -> Unit,
    val onReopen: () -> Unit
)

@Composable
fun CreationScreen(state: CreationState, signedInNickname: String?, callbacks: CreationCallbacks) {
    when (state.outcome) {
        CreationOutcome.SUBMIT_ERROR -> {
            ResultPage(
                mark = ResultMark.WARNING,
                top = 150.dp,
                title = "暂时无法确认创建结果",
                text = state.outcomeDetail,
                primary = "重新打开" to callbacks.onReopen,
                secondary = "返回排队状态" to callbacks.onLeave
            )
            return
        }
        CreationOutcome.REJECTED -> {
            ResultPage(
                mark = ResultMark.WARNING,
                top = 150.dp,
                title = "无法继续创建玩家账户",
                text = state.outcomeDetail,
                primary = "重新打开" to callbacks.onReopen,
                secondary = "返回排队状态" to callbacks.onLeave
            )
            return
        }
        CreationOutcome.FORM -> Unit
    }
    val draft = state.draft
    val index = state.step.ordinal
    fun goBack() {
        state.error = ""
        if (state.reviewing) {
            state.reviewing = false
            state.step = CreationStep.SUMMARY
        } else if (index == 0) {
            callbacks.onLeave()
        } else {
            state.step = CreationStep.entries[index - 1]
        }
    }
    fun goForward() {
        state.error = ""
        if (state.step == CreationStep.PASSWORD && draft.password != draft.passwordConfirmation) {
            state.error = "两次输入的密码不一致。"
            return
        }
        state.step = if (state.reviewing) CreationStep.SUMMARY else CreationStep.entries[index + 1]
        state.reviewing = false
        state.furthest = maxOf(state.furthest, state.step.ordinal)
    }
    androidx.activity.compose.BackHandler { goBack() }
    val (title, subtitle) = when (state.step) {
        CreationStep.IDENTITY -> "填写昵称和性别" to "昵称应便于现场辨认。性别以符号显示在登记详情中；选择“不愿透露”时不显示符号。"
        CreationStep.CONTACT -> "填写 QQ 号" to "QQ 号会与玩家资料绑定，用于 QQ Bot 识别玩家和发送排队通知，也会显示在登记菜单中，供现场联系。"
        CreationStep.PREFERENCE -> "选择默认游玩偏好" to "使用这份资料创建登记时，默认采用这里的选择。"
        CreationStep.NOTIFICATIONS -> "设置排队通知" to "排队通知由 QQ Bot 以私信发送。需要添加现场 QQ Bot 为好友，才能接收主动私信通知。"
        CreationStep.PASSWORD -> "设置账户密码" to "请设置本人能够记住的密码；忘记密码时，需要联系管理员重置。"
        CreationStep.SUMMARY -> "确认玩家资料" to "玩家账户包含玩家资料和登录密码。创建后，玩家资料会保存到当前机厅的玩家资料库；之后可以使用 QQ 和密码登录账户，自行修改资料。"
    }
    val canGoOn = when (state.step) {
        CreationStep.IDENTITY -> draft.nicknameValid
        CreationStep.CONTACT -> draft.qqValid
        CreationStep.PASSWORD -> draft.passwordValid && draft.passwordConfirmation.isNotEmpty()
        else -> true
    }
    FullPage(
        title = title,
        subtitle = subtitle,
        stepLabel = "第 ${index + 1} 步，共 ${CreationStep.entries.size} 步",
        onBack = ::goBack,
        bottom = {
            if (state.step == CreationStep.SUMMARY) {
                BarButton(
                    if (state.submitting) "正在创建" else "确认创建并绑定",
                    onClick = callbacks.onSubmit,
                    enabled = !state.submitting && draft.valid
                )
            } else {
                BarButton(if (state.reviewing) "完成修改" else "下一步", onClick = ::goForward, enabled = canGoOn)
            }
        }
    ) {
        when (state.step) {
            CreationStep.IDENTITY -> {
                switchingNotice(signedInNickname)?.let { NoticeBox(null, it, NoticeTone.INFO) }
                SectionLabel("玩家昵称")
                InputField(
                    value = draft.nickname,
                    onValueChange = {
                        state.draft = draft.copy(nickname = it.take(36))
                        state.error = ""
                    },
                    placeholder = "输入现场容易辨认的昵称",
                    error = state.error.isNotEmpty(),
                    autoFocus = true
                )
                FieldHelp(state.error.ifEmpty { "昵称会显示在排队登记中，最多 18 个字符。" }, error = state.error.isNotEmpty())
                SectionLabel("性别")
                GenderCells(draft.gender) { state.draft = draft.copy(gender = it) }
            }
            CreationStep.CONTACT -> {
                SectionLabel("QQ 号")
                InputField(
                    value = draft.qqNumber,
                    onValueChange = {
                        state.draft = draft.copy(qqNumber = it.filter(Char::isDigit).take(12))
                        state.error = ""
                    },
                    placeholder = "输入 QQ 号",
                    error = state.error.isNotEmpty(),
                    keyboardType = KeyboardType.Number,
                    autoFocus = true
                )
                FieldHelp(state.error.ifEmpty { "QQ 号为 5 至 12 位数字。" }, error = state.error.isNotEmpty())
            }
            CreationStep.PREFERENCE -> RowGroup(top = 16.dp) {
                RadioRow(draft.defaultPreference == "SOLO", "单人游玩", "创建的登记将独自占用一个等待位置。") {
                    state.draft = draft.copy(defaultPreference = "SOLO")
                }
                RowDivider(48.dp)
                RadioRow(draft.defaultPreference == "OPEN_TO_JOIN", "允许他人加入", "创建的登记接受系统分配的共同游玩，以缩短等待时间。") {
                    state.draft = draft.copy(defaultPreference = "OPEN_TO_JOIN")
                }
                RowDivider(48.dp)
                RadioRow(draft.defaultPreference == "ASK_EVERY_TIME", "每次询问", "每次创建登记时，再选择本次游玩偏好。") {
                    state.draft = draft.copy(defaultPreference = "ASK_EVERY_TIME")
                }
            }
            CreationStep.NOTIFICATIONS -> {
                CreationNotifications(draft.notifications) { state.draft = draft.copy(notifications = it) }
                // The terminal's 恢复推荐设置; the recommended settings are the website's starting ones.
                if (draft.notifications != NotificationSettings()) {
                    TextLink("恢复推荐设置") { state.draft = draft.copy(notifications = NotificationSettings()) }
                }
            }
            CreationStep.PASSWORD -> {
                SectionLabel("账户密码")
                InputField(
                    value = draft.password,
                    onValueChange = {
                        state.draft = draft.copy(password = it.take(128))
                        state.error = ""
                    },
                    placeholder = "至少 8 个字符",
                    password = true,
                    autoFocus = true
                )
                SectionLabel("再次输入密码")
                InputField(
                    value = draft.passwordConfirmation,
                    onValueChange = {
                        state.draft = draft.copy(passwordConfirmation = it.take(128))
                        state.error = ""
                    },
                    placeholder = "再次输入账户密码",
                    error = state.error.isNotEmpty(),
                    password = true
                )
                if (state.error.isNotEmpty()) FieldHelp(state.error, error = true)
            }
            CreationStep.SUMMARY -> {
                fun edit(step: CreationStep) {
                    state.reviewing = true
                    state.step = step
                }
                RowGroup(top = 16.dp) {
                    DetailRow("昵称", draft.nickname.trim()) { edit(CreationStep.IDENTITY) }
                    RowDivider()
                    DetailRow("性别", genderWord(draft.gender)) { edit(CreationStep.IDENTITY) }
                    RowDivider()
                    DetailRow("QQ 号", draft.qqNumber.trim()) { edit(CreationStep.CONTACT) }
                    RowDivider()
                    DetailRow("默认游玩偏好", preferenceWord(draft.defaultPreference)) { edit(CreationStep.PREFERENCE) }
                    RowDivider()
                    DetailRow("排队通知", creationNotificationSummary(draft.notifications)) { edit(CreationStep.NOTIFICATIONS) }
                }
                PageNote("创建玩家账户后，QQ 号会显示在网页端的登记详情中，现场终端默认不能编辑这份玩家资料；之后可以登录账户更改这两项设置。")
                if (state.error.isNotEmpty()) FieldHelp(state.error, error = true)
            }
        }
    }
}

/** The gender of the mockup's S5: three cells side by side, with the round mark and the symbol. */
@Composable
internal fun GenderCells(selected: String, onSelect: (String) -> Unit) =
    ChoiceCells(listOf("MALE" to "男", "FEMALE" to "女", "UNDISCLOSED" to "不愿透露"), selected, onSelect, marks = true)

/** Choices side by side (.cells): the round mark, the name, and for genders the symbol. */
@Composable
internal fun ChoiceCells(options: List<Pair<String, String>>, selected: String, onSelect: (String) -> Unit, marks: Boolean = false) {
    Row(Modifier.padding(top = 10.dp).fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        options.forEach { (value, label) ->
            val on = value == selected
            val shape = RoundedCornerShape(12.dp)
            Row(
                Modifier.weight(1f).height(52.dp).clip(shape).background(if (on) SelectedRowBackground else CardBackground)
                    .border(if (on) 2.dp else 1.dp, if (on) SystemBlue else Separator, shape)
                    .clickable { onSelect(value) }.padding(horizontal = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.Center
            ) {
                Box(
                    Modifier.size(20.dp).clip(CircleShape).background(CardBackground)
                        .border(if (on) 2.dp else 1.5.dp, if (on) SystemBlue else InputBorder, CircleShape),
                    contentAlignment = Alignment.Center
                ) {
                    if (on) Box(Modifier.size(9.dp).clip(CircleShape).background(SystemBlue))
                }
                Spacer(Modifier.width(8.dp))
                Text(label, color = PrimaryText, fontSize = 15.sp, maxLines = 1)
                (if (marks) genderMark(value) else null)?.let { (mark, color) ->
                    Text(mark, color = color, fontSize = 15.sp, fontWeight = FontWeight.Medium, modifier = Modifier.padding(start = 3.dp))
                }
            }
        }
    }
}

/** The terminal's 设置排队通知 (ProfileNotificationSettings): the main switch and five kinds with their lines. */
@Composable
private fun CreationNotifications(settings: NotificationSettings, onChange: (NotificationSettings) -> Unit) {
    RowGroup(top = 16.dp) {
        SwitchRow("接收排队通知", "关闭后，QQ Bot 不会向这名玩家发送下列通知。", settings.enabled) { onChange(settings.copy(enabled = it)) }
        val rows = listOf(
            Triple("队列状态变化", "加入、退出排队、转至其他机台、等待顺序和本次游玩偏好变化。", settings.queueChanges),
            Triple("线上登记与签到", "线上登记创建、签到，以及未签到时轮空和自动移除的结果。", settings.onlineCheckIn),
            Triple("暂缓一次、暂时离开和未到场", "相关个人状态及系统处理结果。", settings.absence),
            Triple("游玩位置变化", "进入、离开游玩位置及正常轮换。", settings.playingPosition),
            Triple("机台及营业状态", "所在机台停止使用、恢复正常使用，以及登记排队开启和关闭。", settings.machineStatus)
        )
        rows.forEachIndexed { index, (title, line, on) ->
            RowDivider()
            SwitchRow(title, line, on, enabled = settings.enabled) { value ->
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
