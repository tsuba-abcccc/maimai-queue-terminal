package com.abcccc.maimaiqueue.player.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsBottomHeight
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.focusRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.abcccc.maimaiqueue.CardBackground
import com.abcccc.maimaiqueue.Destructive
import com.abcccc.maimaiqueue.FaintMarkColor
import com.abcccc.maimaiqueue.InputBorder
import com.abcccc.maimaiqueue.NoShowStatusBackground
import com.abcccc.maimaiqueue.NoShowStatusColor
import com.abcccc.maimaiqueue.PageBackground
import com.abcccc.maimaiqueue.PlaceholderText
import com.abcccc.maimaiqueue.PrimaryText
import com.abcccc.maimaiqueue.SecondaryText
import com.abcccc.maimaiqueue.Separator
import com.abcccc.maimaiqueue.SystemBlue
import com.abcccc.maimaiqueue.TertiaryText
import com.abcccc.maimaiqueue.Text
import com.abcccc.maimaiqueue.WarningBackground
import com.abcccc.maimaiqueue.WarningText
import com.abcccc.maimaiqueue.player.TestNotice

// The kinds of page of the player app (design 1.2) with the measurements of the approved mockup
// (player-app-mockup-2.html): 16 at the sides, a tab page's 30 title, a full page's 26 title with
// the main button fixed at the bottom, 52 high and full width.

/** The thin lines between rows (#E5E5EA), finer than [Separator]. */
val Hairline = Color(0xFFE5E5EA)

/** The line after a section label (#E1E1E6). */
val SectionLine = Color(0xFFE1E1E6)

val PageGutter = 16.dp

/** The heading of a tab page: its 30 title and, on the right, one button. */
@Composable
fun TabPageHeader(title: String, action: (@Composable () -> Unit)? = null) {
    Row(Modifier.fillMaxWidth().padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(title, color = PrimaryText, fontSize = 30.sp, fontWeight = FontWeight.SemiBold, lineHeight = 38.sp)
        Spacer(Modifier.weight(1f))
        action?.invoke()
    }
}

/** The small button of a tab page's heading (加入排队), 44 high. */
@Composable
fun HeaderButton(
    text: String,
    enabled: Boolean = true,
    /** The operation's icon before the text, as on the terminal's “＋ 加入排队”. */
    icon: androidx.compose.ui.graphics.vector.ImageVector? = null,
    /** White with a blue outline, as [BarButton]'s, where it is not the page's main button. */
    secondary: Boolean = false,
    onClick: () -> Unit
) {
    val color = when {
        !enabled -> TertiaryText
        secondary -> SystemBlue
        else -> Color.White
    }
    val background = when {
        !enabled -> com.abcccc.maimaiqueue.DisabledBackground
        secondary -> CardBackground
        else -> SystemBlue
    }
    Row(
        Modifier.height(44.dp).clip(RoundedCornerShape(12.dp))
            .background(background)
            .then(if (secondary && enabled) Modifier.border(1.dp, Color(0xFFB8D7FF), RoundedCornerShape(12.dp)) else Modifier)
            .clickable(onClick = onClick)
            .padding(start = if (icon != null) 14.dp else 18.dp, end = 18.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        if (icon != null) {
            Icon(icon, contentDescription = null, tint = color, modifier = Modifier.size(18.dp))
            Spacer(Modifier.width(5.dp))
        }
        Text(text, color = color, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
    }
}

/** “← 返回” at the top left of a full page. */
@Composable
fun BackLink(text: String = "返回", onClick: () -> Unit) {
    Row(
        Modifier.height(44.dp).padding(start = 0.dp).clip(RoundedCornerShape(10.dp)).clickable(onClick = onClick)
            .padding(end = 8.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = null, tint = SystemBlue, modifier = Modifier.size(20.dp))
        Spacer(Modifier.width(2.dp))
        Text(text, color = SystemBlue, fontSize = 15.sp, fontWeight = FontWeight.Medium)
    }
}

/**
 * A full page (design 1.2): “← 返回”, the step it is of a flow, the 26 title and the 14 line under
 * it; [content] scrolls; [bottom] stays at the bottom over a fade of the page colour.
 */
@Composable
fun FullPage(
    title: String,
    subtitle: String? = null,
    onBack: (() -> Unit)?,
    stepLabel: String? = null,
    titleCentred: Boolean = false,
    bottom: (@Composable ColumnScope.() -> Unit)? = null,
    content: @Composable ColumnScope.() -> Unit
) {
    Box(Modifier.fillMaxSize().background(PageBackground).statusBarsPadding().imePadding()) {
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = PageGutter)
                .padding(bottom = if (bottom != null) 150.dp else 24.dp)
        ) {
            if (onBack != null) Box(Modifier.padding(start = 0.dp)) { BackLink(onClick = onBack) }
            if (stepLabel != null) {
                Text(stepLabel, color = TertiaryText, fontSize = 12.sp, lineHeight = 16.sp, modifier = Modifier.padding(top = 2.dp))
            }
            if (title.isNotEmpty()) {
                Text(
                    title,
                    color = PrimaryText,
                    fontSize = 26.sp,
                    fontWeight = FontWeight.SemiBold,
                    lineHeight = 34.sp,
                    modifier = Modifier.padding(top = 2.dp).fillMaxWidth(),
                    textAlign = if (titleCentred) androidx.compose.ui.text.style.TextAlign.Center else null
                )
            }
            if (subtitle != null) {
                Text(
                    subtitle,
                    color = SecondaryText,
                    fontSize = 14.sp,
                    lineHeight = 20.sp,
                    modifier = Modifier.padding(top = 6.dp).fillMaxWidth(),
                    textAlign = if (titleCentred) androidx.compose.ui.text.style.TextAlign.Center else null
                )
            }
            // A page with a button at the bottom changes something.
            if (bottom != null && title.isNotEmpty() && LocalTesting.current) {
                NoticeBox(null, TestNotice.LINE, NoticeTone.WARNING)
            }
            content()
        }
        if (bottom != null) {
            Column(
                Modifier.align(Alignment.BottomCenter).fillMaxWidth()
                    .background(Brush.verticalGradient(0f to PageBackground.copy(alpha = 0f), 0.15f to PageBackground))
                    .navigationBarsPadding()
                    .padding(start = PageGutter, end = PageGutter, top = 10.dp, bottom = 12.dp),
                content = bottom
            )
        }
    }
}

/** A full-width button of a page's bottom bar, 52 high. */
@Composable
fun BarButton(
    text: String,
    onClick: () -> Unit,
    enabled: Boolean = true,
    secondary: Boolean = false,
    danger: Boolean = false,
    modifier: Modifier = Modifier
) {
    val background = when {
        secondary -> CardBackground
        !enabled -> com.abcccc.maimaiqueue.DisabledBackground
        danger -> Destructive
        else -> SystemBlue
    }
    val textColor = when {
        secondary && danger -> Destructive
        secondary -> SystemBlue
        !enabled -> TertiaryText
        else -> Color.White
    }
    Box(
        modifier.fillMaxWidth().height(52.dp).clip(RoundedCornerShape(12.dp)).background(background)
            .then(
                if (secondary) {
                    Modifier.border(1.dp, if (danger) Color(0xFFFFC9C5) else Color(0xFFB8D7FF), RoundedCornerShape(12.dp))
                } else {
                    Modifier
                }
            )
            .clickable(enabled = enabled, onClick = onClick),
        contentAlignment = Alignment.Center
    ) {
        Text(text, color = textColor, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
    }
}

/** A text button, 48 high (输入机厅地址, 忘记密码？). */
@Composable
fun TextLink(text: String, centred: Boolean = true, onClick: () -> Unit) {
    Box(
        Modifier.fillMaxWidth().heightIn(min = 48.dp).clickable(onClick = onClick),
        contentAlignment = if (centred) Alignment.Center else Alignment.CenterStart
    ) {
        Text(text, color = SystemBlue, fontSize = 14.sp, fontWeight = FontWeight.Medium)
    }
}

/** The label above a field or a group, with a line after it. */
@Composable
fun SectionLabel(text: String, action: String? = null, onAction: (() -> Unit)? = null) {
    Row(Modifier.fillMaxWidth().padding(top = 18.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(text, color = SecondaryText, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, lineHeight = 16.sp)
        Spacer(Modifier.width(10.dp))
        Box(Modifier.weight(1f).height(1.dp).background(SectionLine))
        if (action != null && onAction != null) {
            Spacer(Modifier.width(10.dp))
            Text(
                action,
                color = SystemBlue,
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
                modifier = Modifier.clickable(onClick = onAction)
            )
        }
    }
}

/** An input field, 56 high; red while [error] is set, blue while focused is drawn by the system cursor. */
@Composable
fun InputField(
    value: String,
    onValueChange: (String) -> Unit,
    placeholder: String,
    error: Boolean = false,
    password: Boolean = false,
    keyboardType: KeyboardType = KeyboardType.Text,
    enabled: Boolean = true,
    /** 显示 / 隐藏 at the end of a password field. */
    showsPasswordOnRequest: Boolean = false,
    /** U33 (maintainer 2026-11-29): a page whose first job is typing selects its field and opens the keyboard. */
    autoFocus: Boolean = false
) {
    val focus = androidx.compose.runtime.remember { androidx.compose.ui.focus.FocusRequester() }
    val intoView = androidx.compose.runtime.remember { androidx.compose.foundation.relocation.BringIntoViewRequester() }
    val reach = with(androidx.compose.ui.platform.LocalDensity.current) { (56 + 84).dp.toPx() }
    var passwordShown by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf(false) }
    val keyboard = androidx.compose.ui.platform.LocalSoftwareKeyboardController.current
    if (autoFocus) {
        androidx.compose.runtime.LaunchedEffect(Unit) {
            // After the page has been laid out, or the request finds no field yet.
            kotlinx.coroutines.delay(150)
            runCatching { focus.requestFocus() }
            keyboard?.show()
            // Above the bottom button, which covers the lowest part of the page, once the keyboard
            // has taken its room (a short phone hid the field behind 登录, 2026-11-30).
            kotlinx.coroutines.delay(500)
            intoView.bringIntoView(androidx.compose.ui.geometry.Rect(0f, 0f, 1f, reach))
        }
    }
    Box(
        Modifier.padding(top = 10.dp).bringIntoViewRequester(intoView).fillMaxWidth().height(56.dp).clip(RoundedCornerShape(12.dp)).background(CardBackground)
            .border(if (error) 2.dp else 1.dp, if (error) Destructive else InputBorder, RoundedCornerShape(12.dp))
            .padding(horizontal = 16.dp),
        contentAlignment = Alignment.CenterStart
    ) {
        if (value.isEmpty()) Text(placeholder, color = PlaceholderText, fontSize = 17.sp)
        // Text the app changes itself (the address tidied by 继续) puts the cursor at the end;
        // what the player types keeps the cursor where it is.
        var field by androidx.compose.runtime.remember {
            androidx.compose.runtime.mutableStateOf(
                androidx.compose.ui.text.input.TextFieldValue(value, androidx.compose.ui.text.TextRange(value.length))
            )
        }
        if (field.text != value) {
            field = androidx.compose.ui.text.input.TextFieldValue(value, androidx.compose.ui.text.TextRange(value.length))
        }
        BasicTextField(
            value = field,
            onValueChange = { changed ->
                field = changed
                if (changed.text != value) onValueChange(changed.text)
            },
            singleLine = true,
            enabled = enabled,
            textStyle = TextStyle(color = PrimaryText, fontSize = 17.sp),
            cursorBrush = SolidColor(SystemBlue),
            visualTransformation = if (password && !passwordShown) PasswordVisualTransformation() else VisualTransformation.None,
            keyboardOptions = KeyboardOptions(keyboardType = if (password) KeyboardType.Password else keyboardType),
            modifier = Modifier.fillMaxWidth().padding(end = if (password && showsPasswordOnRequest) 56.dp else 0.dp)
                .focusRequester(focus)
        )
        if (password && showsPasswordOnRequest && value.isNotEmpty()) {
            Box(
                Modifier.align(Alignment.CenterEnd).size(width = 56.dp, height = 48.dp).clip(RoundedCornerShape(10.dp))
                    .clickable { passwordShown = !passwordShown },
                contentAlignment = Alignment.CenterEnd
            ) {
                Text(if (passwordShown) "隐藏" else "显示", color = SystemBlue, fontSize = 14.sp, fontWeight = FontWeight.Medium)
            }
        }
    }
}

/** The line under a field: grey help, or red when it says what is wrong. */
@Composable
fun FieldHelp(text: String, error: Boolean = false) {
    // A red line that appears is scrolled into view above the page's bottom bar, which covers
    // the lowest 150 of the page (seen with the keyboard open on 绑定玩家账户).
    val requester = androidx.compose.runtime.remember { androidx.compose.foundation.relocation.BringIntoViewRequester() }
    val barHeight = with(androidx.compose.ui.platform.LocalDensity.current) { 150.dp.toPx() }
    if (error) {
        androidx.compose.runtime.LaunchedEffect(text) {
            kotlinx.coroutines.delay(100)
            requester.bringIntoView(androidx.compose.ui.geometry.Rect(0f, 0f, 1f, barHeight))
        }
    }
    Text(
        text,
        color = if (error) NoShowStatusColor else SecondaryText,
        fontSize = 11.5.sp,
        lineHeight = 16.5.sp,
        modifier = Modifier.padding(start = 4.dp, top = 6.dp)
            .bringIntoViewRequester(requester)
    )
}

/** A note of 13 under the content (.fnote). */
@Composable
fun PageNote(text: String, color: Color = SecondaryText, centred: Boolean = false, top: Dp = 12.dp) {
    Text(
        text,
        color = color,
        fontSize = 12.sp,
        lineHeight = 17.sp,
        modifier = Modifier.padding(top = top).fillMaxWidth(),
        textAlign = if (centred) androidx.compose.ui.text.style.TextAlign.Center else null
    )
}

/** ONLINE: the teal of 待签到 (J4); ABSENCE: the orange of 暂缓 and 为他人创建线上登记 (J4-a). */
enum class NoticeTone { WARNING, DANGER, INFO, ONLINE, ABSENCE }

/** Whether the app shows a test sync of the terminal ([TestNotice]). */
val LocalTesting = compositionLocalOf { false }

/** On the tabs, while a test is shown. */
@Composable
fun TestNoticeBox() {
    if (LocalTesting.current) NoticeBox(TestNotice.TITLE, TestNotice.TEXT, NoticeTone.WARNING)
}

/** A notice box (.notice): a bold first line and the explanation. */
@Composable
fun NoticeBox(title: String?, text: String, tone: NoticeTone, top: Dp = 12.dp, emphasized: String = "") {
    val (background, color) = when (tone) {
        NoticeTone.WARNING -> WarningBackground to WarningText
        NoticeTone.DANGER -> NoShowStatusBackground to NoShowStatusColor
        NoticeTone.INFO -> CardBackground to SecondaryText
        NoticeTone.ONLINE -> com.abcccc.maimaiqueue.OnlineRegistrationStatusBackground to com.abcccc.maimaiqueue.OnlineRegistrationStatusColor
        NoticeTone.ABSENCE -> com.abcccc.maimaiqueue.AbsenceStatusBackground to com.abcccc.maimaiqueue.AbsenceStatusColor
    }
    Column(
        Modifier.padding(top = top).fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(background)
            .then(if (tone == NoticeTone.INFO) Modifier.border(1.dp, Separator, RoundedCornerShape(12.dp)) else Modifier)
            .padding(horizontal = 13.dp, vertical = 11.dp)
    ) {
        if (title != null) {
            Text(title, color = if (tone == NoticeTone.INFO) PrimaryText else color, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, lineHeight = 19.sp)
            Spacer(Modifier.height(2.dp))
        }
        Text(emphasize(text, emphasized), color = color, fontSize = 12.sp, lineHeight = 17.sp)
    }
}

/** [text] with [part] of it in bold; all of it plain where it does not contain [part]. */
fun emphasize(text: String, part: String): AnnotatedString {
    val start = if (part.isEmpty()) -1 else text.indexOf(part)
    if (start < 0) return AnnotatedString(text)
    return AnnotatedString(
        text,
        listOf(AnnotatedString.Range(SpanStyle(fontWeight = FontWeight.SemiBold), start, start + part.length))
    )
}

/** A white group of rows with a border (.group). */
@Composable
fun RowGroup(top: Dp = 10.dp, content: @Composable ColumnScope.() -> Unit) {
    Column(
        Modifier.padding(top = top).fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(CardBackground)
            .border(1.dp, Separator, RoundedCornerShape(16.dp)),
        content = content
    )
}

/** A hairline between the rows of a group, from [inset] on. */
@Composable
fun RowDivider(inset: Dp = 14.dp) {
    HorizontalDivider(Modifier.padding(start = inset), thickness = 1.dp, color = Hairline)
}

/** The “›” at the end of a row. */
@Composable
fun RowChevron(size: Dp = 22.dp) {
    Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, contentDescription = null, tint = FaintMarkColor, modifier = Modifier.size(size))
}

enum class AppTab(val label: String) {
    QUEUE("排队状态"),
    SCAN("扫码"),
    LOGS("操作日志"),
    PROFILE("玩家资料")
}

/** The tab bar (design 1.4): four items, icon 26 over text 11, blue when selected. */
@Composable
fun AppTabBar(selected: AppTab, onSelect: (AppTab) -> Unit) {
    Column(Modifier.fillMaxWidth().background(Color.White.copy(alpha = .97f))) {
        HorizontalDivider(thickness = 1.dp, color = Separator)
        Row(
            Modifier.fillMaxWidth().height(56.dp).padding(horizontal = 6.dp),
            horizontalArrangement = Arrangement.SpaceEvenly
        ) {
            AppTab.entries.forEach { tab ->
                val color = if (tab == selected) SystemBlue else TertiaryText
                Column(
                    Modifier.weight(1f).fillMaxWidth().clickable { onSelect(tab) }.padding(top = 7.dp),
                    horizontalAlignment = Alignment.CenterHorizontally
                ) {
                    Icon(tabIcon(tab), contentDescription = tab.label, tint = color, modifier = Modifier.size(26.dp))
                    Spacer(Modifier.height(4.dp))
                    Text(tab.label, color = color, fontSize = 11.sp, fontWeight = FontWeight.Medium, lineHeight = 14.sp)
                }
            }
        }
        Spacer(Modifier.windowInsetsBottomHeight(WindowInsets.navigationBars))
    }
}

private fun tabIcon(tab: AppTab): ImageVector = when (tab) {
    AppTab.QUEUE -> AppIcons.QueueTab
    AppTab.SCAN -> AppIcons.ScanTab
    AppTab.LOGS -> com.abcccc.maimaiqueue.OperationIcon.LOG.imageVector
    AppTab.PROFILE -> AppIcons.ProfileTab
}
