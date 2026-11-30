package com.abcccc.maimaiqueue.player.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.abcccc.maimaiqueue.CardBackground
import com.abcccc.maimaiqueue.PrimaryText
import com.abcccc.maimaiqueue.SecondaryText
import com.abcccc.maimaiqueue.Separator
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

/** S3 登录玩家账户, in the website's states; laid out anew 2026-11-30. */
@Composable
fun LoginScreen(state: AppState, onBack: () -> Unit, onScan: () -> Unit) {
    val login = state.login
    val venueName = state.venue?.name.orEmpty()
    val keyboard = LocalSoftwareKeyboardController.current
    when (login.step) {
        LoginStep.QQ -> FullPage(
            title = "",
            onBack = onBack,
            bottom = {
                BarButton(if (login.submitting) "正在查询" else "继续", onClick = state::lookUpLogin, enabled = !login.submitting)
            }
        ) {
            LoginHeader(venueName, "先输入 QQ 号，确认是否已经绑定玩家账户。")
            LoginFieldLabel("QQ")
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
        }

        LoginStep.PASSWORD -> FullPage(
            title = "",
            onBack = { login.reset() },
            bottom = {
                BarButton(if (login.submitting) "正在登录" else "登录", onClick = state::signIn, enabled = !login.submitting)
            }
        ) {
            LoginHeader(venueName)
            LoginAccountRow(login.qq, onChange = { login.reset() })
            LoginFieldLabel("账户密码", action = "忘记密码？") {
                login.forgotPasswordVisible = !login.forgotPasswordVisible
                // The answer stands under the field, where the keyboard and the button are.
                if (login.forgotPasswordVisible) keyboard?.hide()
            }
            InputField(
                value = login.password,
                onValueChange = {
                    login.password = it.take(128)
                    login.error = ""
                },
                placeholder = "输入账户密码",
                error = login.error.isNotEmpty(),
                password = true,
                showsPasswordOnRequest = true,
                autoFocus = true
            )
            if (login.error.isNotEmpty()) FieldHelp(login.error, error = true)
            if (login.forgotPasswordVisible) {
                PageNote("忘记密码时，请联系管理员核验身份后重置。网页端暂不支持仅凭 QQ 自行重置密码。")
            }
        }

        LoginStep.UNBOUND -> FullPage(
            title = "",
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
            LoginHeader(venueName)
            LoginAccountRow(login.qq, onChange = null)
            Column(
                Modifier.padding(top = 12.dp).fillMaxWidth().clip(LoginCardShape).background(CardBackground)
                    .border(1.dp, Separator, LoginCardShape).padding(horizontal = 18.dp, vertical = 16.dp)
            ) {
                Text(title, color = PrimaryText, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, lineHeight = 23.sp)
                Text(text, color = SecondaryText, fontSize = 14.sp, lineHeight = 21.sp, modifier = Modifier.padding(top = 6.dp))
            }
        }
    }
}

private val LoginCardShape = RoundedCornerShape(16.dp)

/** The keyboard is open from the start (U33): on a short screen everything moves closer together. */
@Composable
private fun shortLoginScreen(): Boolean = LocalConfiguration.current.screenHeightDp < 700

/** The logo, the title and the venue one signs in to, in the middle; a short screen has no logo. */
@Composable
private fun LoginHeader(venueName: String, text: String? = null) {
    val showsLogo = !shortLoginScreen()
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
        if (showsLogo) {
            Box(
                Modifier.padding(top = 4.dp).size(68.dp).clip(RoundedCornerShape(19.dp)).background(CardBackground)
                    .border(1.dp, Separator.copy(alpha = .7f), RoundedCornerShape(19.dp)),
                contentAlignment = Alignment.Center
            ) {
                Icon(AppIcons.Logo, contentDescription = null, tint = Color(0xFF1B2234), modifier = Modifier.size(44.dp))
            }
        }
        Text(
            "登录玩家账户",
            color = PrimaryText,
            fontSize = if (showsLogo) 26.sp else 22.sp,
            fontWeight = FontWeight.SemiBold,
            lineHeight = if (showsLogo) 34.sp else 28.sp,
            textAlign = TextAlign.Center,
            modifier = Modifier.padding(top = if (showsLogo) 14.dp else 0.dp)
        )
        // On a short screen only where the field leaves room for it.
        if (venueName.isNotEmpty() && (showsLogo || text != null)) {
            Text(venueName, color = SecondaryText, fontSize = 14.sp, lineHeight = 20.sp, textAlign = TextAlign.Center, modifier = Modifier.padding(top = 4.dp))
        }
        if (text != null) {
            Text(
                text,
                color = SecondaryText,
                fontSize = 13.sp,
                lineHeight = 19.sp,
                textAlign = TextAlign.Center,
                modifier = Modifier.padding(top = if (showsLogo) 10.dp else 6.dp)
            )
        }
    }
}

@Composable
private fun LoginFieldLabel(text: String, action: String? = null, onAction: () -> Unit = {}) {
    Row(
        Modifier.fillMaxWidth().padding(top = if (shortLoginScreen()) 0.dp else 6.dp).height(if (shortLoginScreen()) 36.dp else 44.dp),
        verticalAlignment = Alignment.Bottom
    ) {
        Text(
            text,
            color = PrimaryText,
            fontSize = 14.sp,
            fontWeight = FontWeight.SemiBold,
            lineHeight = 19.sp,
            modifier = Modifier.weight(1f).padding(start = 2.dp)
        )
        if (action != null) {
            Text(
                action,
                color = SystemBlue,
                fontSize = 14.sp,
                fontWeight = FontWeight.Medium,
                lineHeight = 19.sp,
                modifier = Modifier.clip(RoundedCornerShape(10.dp)).clickable(onClick = onAction)
                    .padding(start = 12.dp, top = 16.dp, end = 2.dp)
            )
        }
    }
}

/** The QQ one signs in with, and 更换 QQ where the page has no button for it. */
@Composable
private fun LoginAccountRow(qq: String, onChange: (() -> Unit)?) {
    Row(
        Modifier.padding(top = if (shortLoginScreen()) 10.dp else 22.dp).fillMaxWidth()
            .height(if (shortLoginScreen()) 48.dp else 56.dp).clip(RoundedCornerShape(12.dp)).background(CardBackground)
            .border(1.dp, Separator, RoundedCornerShape(12.dp)).padding(start = 16.dp, end = 4.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text("登录 QQ", color = SecondaryText, fontSize = 14.sp)
        Spacer(Modifier.width(12.dp))
        Text(qq, color = PrimaryText, fontSize = 17.sp, fontWeight = FontWeight.Medium, modifier = Modifier.weight(1f))
        if (onChange != null) {
            Text(
                "更换 QQ",
                color = SystemBlue,
                fontSize = 14.sp,
                fontWeight = FontWeight.Medium,
                modifier = Modifier.clip(RoundedCornerShape(10.dp)).clickable(onClick = onChange)
                    .padding(horizontal = 12.dp, vertical = 15.dp)
            )
        }
    }
}
