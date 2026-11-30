package com.abcccc.maimaiqueue.player.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.abcccc.maimaiqueue.DisabledBackground
import com.abcccc.maimaiqueue.SuccessText
import com.abcccc.maimaiqueue.SystemBlue
import com.abcccc.maimaiqueue.player.PlayerProfile
import com.abcccc.maimaiqueue.player.app.BuildConfig
import com.abcccc.maimaiqueue.player.app.update.AppUpdater

// 玩家资料 → the pages of its rows (design 4.6, mockup P2–P8). P2, P3 and 默认游玩偏好 are the
// terminal's profile steps of the same names with 保存玩家资料; the rules of saving are the
// website's (PlayerAccountDialog.vue, saveProfile: only changed fields, the current password
// with a new QQ number). P4's switches save when tapped. P6 is the website's 修改密码, P8 the
// terminal's online update for this app.

enum class ProfilePage { NICKNAME_GENDER, QQ, PREFERENCE, NOTIFICATIONS, REMINDERS, PASSWORD, APP_DETAILS }

/** One page of 玩家资料, with what the player has typed so far. */
class ProfileEditState(val page: ProfilePage, profile: PlayerProfile?) {
    val originalNickname = profile?.nickname.orEmpty()
    val originalGender = profile?.gender ?: "UNDISCLOSED"
    val originalQq = profile?.qqNumber.orEmpty()
    val originalVisibility = profile?.qqVisibility ?: "TERMINAL_ONLY"
    val originalPreference = profile?.defaultPreference ?: "ASK_EVERY_TIME"
    var nickname by mutableStateOf(originalNickname)
    var gender by mutableStateOf(originalGender)
    var qq by mutableStateOf(originalQq)
    var qqVisibility by mutableStateOf(originalVisibility)
    var preference by mutableStateOf(originalPreference)
    var currentPassword by mutableStateOf("")
    var newPassword by mutableStateOf("")
    var confirmation by mutableStateOf("")
    var saving by mutableStateOf(false)
    var error by mutableStateOf("")
    var notice by mutableStateOf("")
}

/** What the pages ask of AppState. */
class ProfilePageCallbacks(
    val onBack: () -> Unit,
    val onSave: () -> Unit,
    val onNotification: (field: String, value: Boolean) -> Unit,
    val onReminders: (Boolean) -> Unit,
    val onSystemSettings: () -> Unit,
    val onBackgroundExplanation: () -> Unit,
    val onUpdate: () -> Unit
)

@Composable
fun ProfilePageScreen(
    state: ProfileEditState,
    profile: PlayerProfile?,
    venueName: String,
    notificationsError: String,
    remindersEnabled: Boolean,
    remindersError: String,
    notificationsAllowed: Boolean,
    backgroundAllowed: Boolean,
    callbacks: ProfilePageCallbacks
) {
    val save: @Composable androidx.compose.foundation.layout.ColumnScope.() -> Unit = {
        BarButton(if (state.saving) "正在保存" else "保存玩家资料", onClick = callbacks.onSave, enabled = !state.saving)
    }
    when (state.page) {
        // P2
        ProfilePage.NICKNAME_GENDER -> FullPage(
            title = "填写昵称和性别",
            subtitle = "昵称应便于现场辨认。性别以符号显示在登记详情中；选择“不愿透露”时不显示符号。",
            onBack = callbacks.onBack,
            bottom = save
        ) {
            SectionLabel("玩家昵称")
            InputField(
                value = state.nickname,
                onValueChange = {
                    state.nickname = it.take(36)
                    state.error = ""
                },
                placeholder = "输入现场容易辨认的昵称",
                error = state.error.isNotEmpty()
            )
            FieldHelp(state.error.ifEmpty { "昵称会显示在排队登记中，最多 18 个字符。" }, error = state.error.isNotEmpty())
            SectionLabel("性别")
            GenderCells(state.gender) { state.gender = it }
        }
        // P3
        ProfilePage.QQ -> FullPage(
            title = "填写 QQ 号",
            subtitle = "QQ 号用于登录玩家账户、QQ Bot 识别玩家和发送排队通知，也会显示在登记菜单中，供现场联系。",
            onBack = callbacks.onBack,
            bottom = save
        ) {
            SectionLabel("QQ 号")
            InputField(
                value = state.qq,
                onValueChange = {
                    state.qq = it.filter(Char::isDigit).take(12)
                    state.error = ""
                },
                placeholder = "输入 QQ 号",
                keyboardType = KeyboardType.Number
            )
            // The website's rule: a new QQ number needs the current password.
            if (state.qq.trim() != state.originalQq) {
                SectionLabel("当前账户密码")
                InputField(
                    value = state.currentPassword,
                    onValueChange = {
                        state.currentPassword = it.take(128)
                        state.error = ""
                    },
                    placeholder = "修改 QQ 时必须填写",
                    password = true
                )
            }
            SectionLabel("QQ 显示范围")
            ChoiceCells(
                listOf("PUBLIC_WEBSITE" to "允许网页端显示", "TERMINAL_ONLY" to "仅终端显示"),
                state.qqVisibility,
                onSelect = { state.qqVisibility = it }
            )
            if (state.error.isNotEmpty()) FieldHelp(state.error, error = true)
        }
        ProfilePage.PREFERENCE -> FullPage(
            title = "选择默认游玩偏好",
            subtitle = "使用这份资料创建登记时，默认采用这里的选择。已经创建的登记不会因此改变游玩偏好。",
            onBack = callbacks.onBack,
            bottom = save
        ) {
            RowGroup(top = 16.dp) {
                RadioRow(state.preference == "SOLO", "单人游玩", "创建的登记将独自占用一个等待位置。") { state.preference = "SOLO" }
                RowDivider(48.dp)
                RadioRow(state.preference == "OPEN_TO_JOIN", "允许他人加入", "创建的登记接受系统分配的共同游玩，以缩短等待时间。") {
                    state.preference = "OPEN_TO_JOIN"
                }
                RowDivider(48.dp)
                RadioRow(state.preference == "ASK_EVERY_TIME", "每次询问", "每次创建登记时，再选择本次游玩偏好。") {
                    state.preference = "ASK_EVERY_TIME"
                }
            }
            if (state.error.isNotEmpty()) FieldHelp(state.error, error = true)
        }
        // P4: each switch saves when tapped and springs back with the reason when it cannot.
        ProfilePage.NOTIFICATIONS -> FullPage(
            title = "设置排队通知",
            subtitle = "排队通知由 QQ Bot 以私信发送，也会显示在开启了提醒的移动端上。",
            onBack = callbacks.onBack
        ) {
            val enabled = profile?.notificationEnabled == true
            RowGroup(top = 14.dp) {
                SwitchRow("接收排队通知", "关闭后，不会向这名玩家发送下列通知。", enabled) { callbacks.onNotification("notification_enabled", it) }
            }
            RowGroup {
                listOf(
                    Triple("队列状态变化", "加入、退出排队、转至其他机台、等待顺序和本次游玩偏好变化。", "notify_queue_changes" to profile?.notifyQueueChanges),
                    Triple("线上登记与签到", "线上登记创建、签到，以及未签到时轮空和自动移除的结果。", "notify_online_check_in" to profile?.notifyOnlineCheckIn),
                    Triple("暂缓一次、暂时离开和未到场", "相关个人状态及系统处理结果。", "notify_absence" to profile?.notifyAbsence),
                    Triple("游玩位置变化", "即将轮到、进入、离开游玩位置及正常轮换。", "notify_playing_position" to profile?.notifyPlayingPosition),
                    Triple("机台及营业状态", "所在机台停止使用、恢复正常使用，以及登记排队开启和关闭。", "notify_machine_status" to profile?.notifyMachineStatus)
                ).forEachIndexed { index, (title, line, field) ->
                    if (index > 0) RowDivider()
                    SwitchRow(title, line, field.second == true, enabled = enabled) { callbacks.onNotification(field.first, it) }
                }
            }
            if (notificationsError.isNotEmpty()) FieldHelp(notificationsError, error = true)
        }
        // P5
        ProfilePage.REMINDERS -> FullPage(
            title = "排队期间在这台手机上提醒",
            subtitle = "有本人的有效登记时，通知栏常驻显示位置和预计时间，并在轮到前、进入游玩位置和登记状态变化时提醒。",
            onBack = callbacks.onBack,
            bottom = if (notificationsAllowed) null else ({ BarButton("前往系统设置", onClick = callbacks.onSystemSettings) })
        ) {
            RowGroup(top = 14.dp) {
                SwitchRow("排队期间在这台手机上提醒", remindersError, remindersEnabled, errorText = remindersError.isNotEmpty()) {
                    callbacks.onReminders(it)
                }
            }
            RowGroup {
                DetailRow("通知权限", if (notificationsAllowed) "已允许" else "未允许", onClick = callbacks.onSystemSettings)
                RowDivider()
                DetailRow("后台运行", if (backgroundAllowed) "已允许" else "未设置", onClick = callbacks.onBackgroundExplanation)
            }
            PageNote("在现场终端创建的登记，打开一次移动端后开始提醒。")
        }
        // P6
        ProfilePage.PASSWORD -> FullPage(
            title = "修改密码",
            subtitle = "修改密码后，其他设备上的网页端和移动端登录会立即退出；这台手机会保持登录。",
            onBack = callbacks.onBack,
            bottom = {
                BarButton(
                    if (state.saving) "正在修改" else "修改密码",
                    onClick = callbacks.onSave,
                    enabled = !state.saving && state.currentPassword.isNotEmpty() && state.newPassword.length >= 8 && state.confirmation.isNotEmpty()
                )
            }
        ) {
            SectionLabel("当前密码")
            InputField(state.currentPassword, { state.currentPassword = it.take(128); state.error = ""; state.notice = "" }, placeholder = "", password = true, autoFocus = true)
            SectionLabel("新密码")
            InputField(state.newPassword, { state.newPassword = it.take(128); state.error = ""; state.notice = "" }, placeholder = "至少 8 个字符", password = true)
            SectionLabel("再次输入新密码")
            InputField(state.confirmation, { state.confirmation = it.take(128); state.error = ""; state.notice = "" }, placeholder = "", password = true)
            if (state.error.isNotEmpty()) FieldHelp(state.error, error = true)
            if (state.notice.isNotEmpty()) PageNote(state.notice, color = SuccessText)
        }
        // P8
        ProfilePage.APP_DETAILS -> FullPage(
            title = "应用详情",
            onBack = callbacks.onBack,
            bottom = {
                BarButton(AppUpdater.action, onClick = callbacks.onUpdate, enabled = !AppUpdater.busy)
            }
        ) {
            RowGroup(top = 16.dp) {
                InfoRow("当前版本", "${BuildConfig.VERSION_NAME}（构建 ${BuildConfig.VERSION_CODE}）")
                RowDivider()
                InfoRow("安装包来源", venueName.ifEmpty { "当前机厅" })
            }
            val status = AppUpdater.shownStatus
            if (status.isNotEmpty()) {
                NoticeBox(null, status, NoticeTone.INFO)
                AppUpdater.progress?.let { percent ->
                    Box(Modifier.padding(top = 8.dp).fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp)).background(DisabledBackground)) {
                        Box(Modifier.fillMaxWidth(percent / 100f).height(6.dp).background(SystemBlue))
                    }
                }
            }
            PageNote("安装包校验通过后才能安装。确认安装后，应用将关闭。")
        }
    }
}

/** A row of a group without an arrow: its name and value (.kv). */
@Composable
private fun InfoRow(label: String, value: String) {
    androidx.compose.foundation.layout.Row(
        Modifier.fillMaxWidth().height(52.dp).padding(horizontal = 14.dp),
        verticalAlignment = androidx.compose.ui.Alignment.CenterVertically
    ) {
        com.abcccc.maimaiqueue.Text(label, color = com.abcccc.maimaiqueue.PrimaryText, fontSize = androidx.compose.ui.unit.TextUnit(15f, androidx.compose.ui.unit.TextUnitType.Sp))
        androidx.compose.foundation.layout.Spacer(Modifier.weight(1f))
        com.abcccc.maimaiqueue.Text(value, color = com.abcccc.maimaiqueue.SecondaryText, fontSize = androidx.compose.ui.unit.TextUnit(15f, androidx.compose.ui.unit.TextUnitType.Sp))
    }
}
