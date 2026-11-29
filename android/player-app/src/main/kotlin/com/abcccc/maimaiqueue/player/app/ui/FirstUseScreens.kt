package com.abcccc.maimaiqueue.player.app.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.abcccc.maimaiqueue.PrimaryText
import com.abcccc.maimaiqueue.SecondaryText
import com.abcccc.maimaiqueue.SystemBlue
import com.abcccc.maimaiqueue.Text

// 第一次使用 (design 2.1, mockup S1–S3-c), with the website's sentences for signing in
// (PlayerAccountDialog.vue) and the copy table's for what is new.

/** S1 欢迎. */
@Composable
fun WelcomeScreen(onScan: () -> Unit, onEnterAddress: () -> Unit) {
    FullPage(
        title = "",
        onBack = null,
        bottom = {
            BarButton("扫描现场终端上的二维码", onClick = onScan)
            PageNote("现场终端显示的任意一张二维码都可以用来识别机厅。", centred = true, top = 10.dp)
            TextLink("输入机厅地址", onClick = onEnterAddress)
        }
    ) {
        Box(Modifier.fillMaxWidth().padding(top = 150.dp), contentAlignment = Alignment.Center) {
            Icon(AppIcons.Logo, contentDescription = null, tint = Color(0xFF1B2234), modifier = Modifier.size(88.dp))
        }
        Text(
            "maimai Q",
            color = PrimaryText,
            fontSize = 30.sp,
            fontWeight = FontWeight.SemiBold,
            lineHeight = 34.sp,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth().padding(top = 22.dp)
        )
        Text(
            "查看机厅排队，在手机上管理本人的登记，并在排队期间接收提醒。",
            color = SecondaryText,
            fontSize = 14.sp,
            lineHeight = 20.sp,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth().padding(start = 20.dp, end = 20.dp, top = 10.dp)
        )
    }
}

/** S2 输入机厅地址. */
@Composable
fun VenueAddressScreen(state: AppState, onBack: () -> Unit) {
    FullPage(
        title = "输入机厅地址",
        subtitle = "填写机厅排队网页端的地址。",
        onBack = onBack,
        bottom = {
            BarButton(if (state.addressChecking) "正在连接" else "继续", onClick = state::checkAddress, enabled = !state.addressChecking)
        }
    ) {
        SectionLabel("机厅地址")
        InputField(
            value = state.address,
            onValueChange = {
                state.address = it
                state.addressError = ""
            },
            placeholder = "https://",
            error = state.addressError.isNotEmpty(),
            keyboardType = KeyboardType.Uri,
            autoFocus = true
        )
        if (state.addressError.isNotEmpty()) FieldHelp(state.addressError, error = true)
    }
}

/** S3 登录玩家账户, in the website's states. */
@Composable
fun LoginScreen(state: AppState, onBack: () -> Unit, onScan: () -> Unit) {
    val login = state.login
    when (login.step) {
        LoginStep.QQ -> FullPage(
            title = "登录玩家账户",
            subtitle = "先输入 QQ 号，确认是否已经绑定玩家账户。",
            onBack = onBack,
            bottom = {
                BarButton(if (login.submitting) "正在查询" else "继续", onClick = state::lookUpLogin, enabled = !login.submitting)
            }
        ) {
            SectionLabel("QQ")
            InputField(
                value = login.qq,
                onValueChange = { value ->
                    login.qq = value.filter(Char::isDigit).take(12)
                    login.error = ""
                },
                placeholder = "输入 QQ 号",
                error = login.error.isNotEmpty(),
                keyboardType = KeyboardType.Number,
                autoFocus = true
            )
            if (login.error.isNotEmpty()) FieldHelp(login.error, error = true)
            state.venue?.name?.takeIf(String::isNotEmpty)?.let { PageNote("机厅：$it") }
        }

        LoginStep.PASSWORD -> FullPage(
            title = "登录玩家账户",
            onBack = { login.reset() },
            bottom = {
                BarButton(if (login.submitting) "正在登录" else "登录", onClick = state::signIn, enabled = !login.submitting)
            }
        ) {
            RowGroup(top = 16.dp) {
                Row(
                    Modifier.fillMaxWidth().height(52.dp).padding(horizontal = 14.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text("登录 QQ", color = SecondaryText, fontSize = 13.sp, modifier = Modifier.padding(end = 12.dp))
                    Text(login.qq, color = PrimaryText, fontSize = 15.sp)
                    Spacer(Modifier.weight(1f))
                    Text(
                        "更换 QQ",
                        color = SystemBlue,
                        fontSize = 15.sp,
                        modifier = Modifier.padding(start = 12.dp).clickable { login.reset() }
                    )
                }
            }
            SectionLabel("账户密码")
            InputField(
                value = login.password,
                onValueChange = {
                    login.password = it.take(128)
                    login.error = ""
                },
                placeholder = "输入账户密码",
                error = login.error.isNotEmpty(),
                password = true,
                autoFocus = true
            )
            if (login.error.isNotEmpty()) FieldHelp(login.error, error = true)
            Box(Modifier.padding(top = 4.dp)) {
                TextLink("忘记密码？", centred = false) { login.forgotPasswordVisible = !login.forgotPasswordVisible }
            }
            if (login.forgotPasswordVisible) {
                PageNote("忘记密码时，请联系管理员核验身份后重置。网页端暂不支持仅凭 QQ 自行重置密码。", top = 0.dp)
            }
        }

        LoginStep.UNBOUND -> FullPage(
            title = "登录玩家账户",
            onBack = { login.reset() },
            bottom = {
                BarButton("扫描现场终端上的二维码", onClick = onScan)
                Spacer(Modifier.height(10.dp))
                BarButton("更换 QQ", onClick = { login.reset() }, secondary = true)
            }
        ) {
            // The website's three cases (PlayerAccountDialog.vue, 2026-11-29), with 用移动端扫描 as on S3-c.
            val (title, text) = when (login.lookupState) {
                "PROFILE" -> "这个 QQ 仅绑定了本地玩家资料" to
                    "请在现场终端的玩家资料库中打开这份资料，选择“绑定玩家账户”，再用移动端扫描显示的二维码设置密码。完成后，再使用 QQ 和密码登录。"
                "NONE" -> "这个 QQ 尚未绑定玩家资料" to
                    "请在现场终端创建玩家资料时，用移动端扫描二维码创建玩家账户。完成后，再使用 QQ 和密码登录。"
                else -> "这个 QQ 尚未绑定玩家账户" to
                    "请先在现场终端打开对应的玩家资料，选择“绑定玩家账户”，再用移动端扫描显示的二维码设置密码。完成绑定后，再使用 QQ 和密码登录。"
            }
            NoticeBox(title, text, NoticeTone.INFO, top = 16.dp)
        }
    }
}
