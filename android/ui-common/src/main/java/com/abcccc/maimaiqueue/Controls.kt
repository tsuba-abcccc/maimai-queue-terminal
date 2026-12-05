package com.abcccc.maimaiqueue

import android.widget.Toast
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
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
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.FirstBaseline
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlin.math.roundToInt
import kotlinx.coroutines.flow.first

// The controls the terminal and the player app share (docs/ui-guide.md): buttons, menu entries,
// the row of round operation buttons and the title of a dialog an operation opens. Moved from
// QueueTerminalUi.kt unchanged (plan step 3); only `private` became public.

fun showDisabledActionReason(
    context: android.content.Context,
    title: String,
    description: String?
) {
    val reason = description?.trim()?.takeIf { it.isNotEmpty() }
        ?: "当前状态下不能使用这项操作。"
    Toast.makeText(context, panguSpacing("$title：$reason"), Toast.LENGTH_LONG).show()
}

/** A full-width menu entry; the same look as [MenuActionButton] (docs/ui-guide.md, 菜单项). */
@Composable
fun ActionRow(
    title: String,
    description: String? = null,
    destructive: Boolean = false,
    enabled: Boolean = true,
    @Suppress("UNUSED_PARAMETER") accented: Boolean = true,
    onClick: () -> Unit
) {
    MenuActionButton(
        MenuAction(
            title = title,
            description = description.orEmpty(),
            onClick = onClick,
            destructive = destructive,
            enabled = enabled,
            explained = true
        ),
        Modifier.fillMaxWidth()
    )
}

/**
 * The one look of every menu entry (docs/ui-guide.md, 菜单项): title on the left, an optional line
 * of explanation, “›” on the right; neutral grey, light red when it removes or ends something.
 * An entry that resolves the state its registration is in (the check-in of an online
 * registration) keeps that state's colour. In a row, give each entry
 * `Modifier.weight(1f).fillMaxHeight()` and the row `height(IntrinsicSize.Min)` so both are as tall.
 */
@Composable
fun MenuActionButton(
    action: MenuAction,
    modifier: Modifier = Modifier,
    enabled: Boolean = action.enabled,
    @Suppress("UNUSED_PARAMETER") accented: Boolean = true
) {
    if (!action.explained) {
        MenuButton(action, modifier, enabled)
        return
    }
    val context = LocalContext.current
    val shape = RoundedCornerShape(ControlRadius)
    val visibleDescription = action.description.takeIf { it.isNotBlank() }
    val stateColor = action.accentColor.takeIf { enabled && !action.destructive }
    Column(
        modifier.heightIn(min = MenuItemMinHeight).clip(shape)
            .background(
                when {
                    !enabled -> DisabledBackground
                    action.destructive -> Destructive.copy(alpha = .075f)
                    stateColor != null -> action.accentBackgroundColor ?: PageBackground
                    else -> PageBackground
                }
            )
            .border(
                1.dp,
                when {
                    !enabled -> Separator.copy(alpha = .65f)
                    action.destructive -> Destructive.copy(alpha = .18f)
                    stateColor != null -> stateColor.copy(alpha = .24f)
                    else -> Separator.copy(alpha = .8f)
                },
                shape
            )
            .clickable {
                if (enabled) action.onClick() else showDisabledActionReason(
                    context,
                    action.title,
                    visibleDescription
                )
            }
            .padding(horizontal = 14.dp, vertical = QueueSpacing.M),
        verticalArrangement = Arrangement.Center
    ) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            val titleColor = when {
                !enabled -> TertiaryText
                action.destructive -> Destructive
                stateColor != null -> stateColor
                else -> PrimaryText
            }
            // A key operation carries its icon left of the title (操作日志 in 更多).
            action.icon?.let { icon ->
                OperationIconImage(icon, titleColor, 18.dp)
                Spacer(Modifier.width(QueueSpacing.S))
            }
            Text(
                action.title,
                color = titleColor,
                fontSize = QueueTextSize.Control,
                fontWeight = FontWeight.Medium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f)
            )
            Spacer(Modifier.width(QueueSpacing.S))
            Text(
                "›",
                color = when {
                    !enabled -> Separator
                    action.destructive -> Destructive.copy(alpha = .6f)
                    stateColor != null -> stateColor.copy(alpha = .72f)
                    else -> TertiaryText
                },
                fontSize = 15.sp
            )
        }
        visibleDescription?.let { description ->
            Spacer(Modifier.height(QueueSpacing.XS))
            Text(
                description,
                color = if (enabled) SecondaryText else TertiaryText,
                fontSize = QueueTextSize.Caption,
                lineHeight = 17.sp
            )
        }
    }
}

/**
 * An entry whose title says enough (docs/ui-guide.md): the secondary button, or the danger
 * secondary button for an entry that removes or ends something. An entry that resolves the state
 * its registration is in keeps that state's colour. When unavailable it is grey, and tapping it
 * gives the reason in [MenuAction.description].
 */
@Composable
fun MenuButton(
    action: MenuAction,
    modifier: Modifier = Modifier,
    enabled: Boolean = action.enabled
) {
    val context = LocalContext.current
    val shape = RoundedCornerShape(ControlRadius)
    val stateColor = action.accentColor.takeIf { enabled && !action.destructive }
    val contentColor = when {
        !enabled -> TertiaryText
        action.destructive -> Destructive
        stateColor != null -> stateColor
        else -> SystemBlue
    }
    Box(
        modifier.heightIn(min = 52.dp).clip(shape)
            .background(
                when {
                    !enabled -> DisabledBackground
                    stateColor != null -> action.accentBackgroundColor ?: CardBackground
                    else -> CardBackground
                }
            )
            .border(
                1.dp,
                when {
                    !enabled -> Separator.copy(alpha = .65f)
                    action.destructive -> Destructive.copy(alpha = .38f)
                    stateColor != null -> stateColor.copy(alpha = .38f)
                    else -> SystemBlue.copy(alpha = .28f)
                },
                shape
            )
            .clickable {
                if (enabled) action.onClick() else showDisabledActionReason(
                    context,
                    action.title,
                    action.description.takeIf { it.isNotBlank() }
                )
            }
            .padding(horizontal = QueueSpacing.L, vertical = QueueSpacing.S),
        contentAlignment = Alignment.Center
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            // A key operation carries its icon left of the words, as 结束本轮 on the home screen.
            action.icon?.let { icon ->
                OperationIconImage(icon, contentColor, 18.dp)
                Spacer(Modifier.width(QueueSpacing.S))
            }
            Text(
                action.title,
                color = contentColor,
                fontSize = QueueTextSize.Control,
                fontWeight = FontWeight.SemiBold,
                textAlign = TextAlign.Center,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis
            )
        }
    }
}

/** An operation's icon in [color] at [size] (OperationIcons.kt). */
@Composable
fun OperationIconImage(icon: OperationIcon, color: Color, size: Dp, modifier: Modifier = Modifier) {
    Icon(
        imageVector = icon.imageVector,
        contentDescription = null,
        tint = color,
        modifier = modifier.size(size)
    )
}

/**
 * The ordinary operations of a menu as a row of round buttons, the icon in the circle and the
 * name under it (approved mockups, 2026-11-28: menu-circles-mockup.html and
 * operation-icons-final.html). Four to a row; removing ones are red; an unavailable one is grey
 * and says why when tapped. A row of fewer than four is centred, each button as wide as in a full
 * row (maintainer, 2026-11-28). An operation without an icon keeps the ordinary button below.
 */
@Composable
fun OperationCircleRow(actions: List<MenuAction>) {
    val withIcons = actions.filter { it.icon != null }
    val withoutIcons = actions.filter { it.icon == null }
    if (withIcons.isNotEmpty()) {
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            val buttonWidth = (maxWidth - QueueSpacing.S * 3) / 4
            Column(Modifier.fillMaxWidth()) {
                withIcons.chunked(4).forEachIndexed { index, rowActions ->
                    if (index > 0) Spacer(Modifier.height(QueueSpacing.S))
                    Row(
                        Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(QueueSpacing.S, Alignment.CenterHorizontally)
                    ) {
                        rowActions.forEach { action -> OperationCircleButton(action, Modifier.width(buttonWidth)) }
                    }
                }
            }
        }
    }
    if (withoutIcons.isNotEmpty()) {
        if (withIcons.isNotEmpty()) Spacer(Modifier.height(QueueSpacing.M))
        CompactActionGrid(withoutIcons)
    }
}

@Composable
fun OperationCircleButton(action: MenuAction, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val enabled = action.enabled
    val contentColor = when {
        !enabled -> TertiaryText
        action.destructive -> Destructive
        else -> SystemBlue
    }
    val circleColor = when {
        !enabled -> DisabledBackground
        action.destructive -> NoShowStatusBackground
        else -> SoftBlue
    }
    Column(
        modifier.heightIn(min = MinTouchTarget).clip(RoundedCornerShape(ControlRadius))
            .clickable {
                if (enabled) action.onClick() else showDisabledActionReason(
                    context,
                    action.title,
                    action.description.takeIf { it.isNotBlank() }
                )
            }
            .padding(vertical = QueueSpacing.XS),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        Box(
            Modifier.size(56.dp).clip(CircleShape).background(circleColor),
            contentAlignment = Alignment.Center
        ) {
            action.icon?.let { OperationIconImage(it, contentColor, 26.dp) }
        }
        Spacer(Modifier.height(QueueSpacing.S))
        Text(
            operationCircleLabel(action.title),
            color = contentColor,
            fontSize = 13.sp,
            fontWeight = FontWeight.SemiBold,
            lineHeight = 18.sp,
            textAlign = TextAlign.Center,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.widthIn(max = 116.dp)
        )
        if (action.subtitle.isNotBlank()) {
            Text(
                action.subtitle,
                color = if (enabled) SecondaryText else TertiaryText,
                fontSize = 12.sp,
                lineHeight = 16.sp,
                textAlign = TextAlign.Center,
                // A phone's button is about 74 wide: 与朋友共同游玩 takes a second line rather
                // than an ellipsis, also with a larger system font.
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.widthIn(max = 116.dp)
            )
        }
    }
}

/**
 * The name under a round button breaks only after its first word: 转至 右侧·机台 B becomes 转至 over
 * 右侧·机台 B with a large system font, never 转至 右侧·机 over 台 B. The rest is held together with
 * word joiners and no-break spaces; the website does the same (OperationCircleButton.vue).
 */
fun operationCircleLabel(label: String): String {
    val firstSpace = label.indexOf(' ')
    if (firstSpace < 0) return label
    val rest = label.substring(firstSpace + 1).replace(' ', '\u00A0')
    return label.substring(0, firstSpace + 1) + rest.toList().joinToString("\u2060")
}

/**
 * The title of a dialog that an operation with an icon opens: the icon left of the title in the
 * title's own colour, as a button carries its icon (maintainer, 2026-11-28, 乙 of
 * dialog-title-icons.html: “标题左边的logo不要再用蓝色圈形式……像按钮在文字左边添加logo一样”).
 */
@Composable
fun OperationDialogTitle(
    title: String,
    icon: OperationIcon,
    modifier: Modifier = Modifier
) {
    // The icon shares the centre line of the Chinese characters (maintainer, 2026-11-28:
    // “logo中心线和文字对齐”). A fixed nudge from the centre of the line fitted the emulator but
    // sat low on the maintainer's device, whose font has other line metrics; so the icon is
    // placed from the baseline instead, which every font shares (operationIconCentreAboveBaseline).
    val baselineToIconTop = with(LocalDensity.current) {
        12.dp.toPx() + QueueTextSize.DialogTitle.toPx() * CJK_CENTRE_ABOVE_BASELINE
    }
    Row(modifier) {
        OperationIconImage(
            icon,
            PrimaryText,
            24.dp,
            Modifier.alignBy { baselineToIconTop.roundToInt() }
        )
        Spacer(Modifier.width(10.dp))
        Text(
            title,
            color = PrimaryText,
            fontSize = QueueTextSize.DialogTitle,
            fontWeight = FontWeight.SemiBold,
            lineHeight = 28.sp,
            modifier = Modifier.alignBy(FirstBaseline)
        )
    }
}

/** Kept for the call sites that used the old centred tile; it is now the ordinary menu entry. */
@Composable
fun CompactActionButton(
    action: MenuAction,
    modifier: Modifier = Modifier,
    enabled: Boolean = action.enabled,
    accented: Boolean = true
) = MenuActionButton(action, modifier, enabled, accented)

/** Menu entries two to a row; the two entries of a row are as tall as each other. */
@Composable
fun CompactActionGrid(actions: List<MenuAction>, accented: Boolean = true) {
    actions.chunked(2).forEachIndexed { index, rowActions ->
        if (index > 0) Spacer(Modifier.height(QueueSpacing.S))
        Row(
            Modifier.fillMaxWidth().height(IntrinsicSize.Min),
            horizontalArrangement = Arrangement.spacedBy(QueueSpacing.S)
        ) {
            rowActions.forEach { action ->
                MenuActionButton(
                    action,
                    Modifier.weight(1f).fillMaxHeight(),
                    accented = action.accented ?: accented
                )
            }
            if (rowActions.size == 1) Spacer(Modifier.weight(1f))
        }
    }
}

@Composable
fun AppBackButton(onClick: () -> Unit, text: String = "返回") {
    Row(
        Modifier.height(48.dp).clip(RoundedCornerShape(ControlRadius))
            .clickable(onClick = onClick).padding(start = 6.dp, end = 12.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Icon(
            imageVector = Icons.AutoMirrored.Filled.ArrowBack,
            contentDescription = null,
            tint = SystemBlue,
            modifier = Modifier.size(26.dp)
        )
        Spacer(Modifier.width(4.dp))
        Text(text, color = SystemBlue, fontSize = 14.sp, fontWeight = FontWeight.Medium)
    }
}

@Composable
fun CancelAction(onClick: () -> Unit) {
    CancelAction("取消", onClick)
}

@Composable
fun CancelAction(text: String, onClick: () -> Unit) {
    Box(
        Modifier.fillMaxWidth().height(48.dp).clip(RoundedCornerShape(ControlRadius))
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center
    ) {
        Text(text, color = SystemBlue, fontSize = QueueTextSize.Body, fontWeight = FontWeight.Medium)
    }
}

@Composable
fun SmallActionButton(
    text: String,
    onClick: () -> Unit,
    primary: Boolean = false,
    enabled: Boolean = true,
    disabledReason: String = "当前状态下不能使用这项操作。",
    /** Drawn left of the text, in the text's colour. */
    leadingIcon: (@Composable (Color) -> Unit)? = null
) {
    val context = LocalContext.current
    Box(
        Modifier.height(52.dp).clip(RoundedCornerShape(ControlRadius))
            .background(if (!enabled) DisabledBackground else if (primary) SystemBlue else SoftBlue)
            .border(
                1.dp,
                if (!enabled) Separator.copy(alpha = .55f) else if (primary) SystemBlue else SystemBlue.copy(alpha = .12f),
                RoundedCornerShape(ControlRadius)
            )
            .clickable {
                if (enabled) onClick() else showDisabledActionReason(context, text, disabledReason)
            }
            .padding(horizontal = 20.dp),
        contentAlignment = Alignment.Center
    ) {
        val contentColor = when {
            !enabled -> TertiaryText
            primary -> Color.White
            else -> SystemBlue
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (leadingIcon != null) {
                leadingIcon(contentColor)
                Spacer(Modifier.width(6.dp))
            }
            Text(
                text,
                color = contentColor,
                fontSize = QueueTextSize.Control,
                fontWeight = if (primary) FontWeight.SemiBold else FontWeight.Medium
            )
        }
    }
}

@Composable
fun PrimaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    disabledReason: String? = null,
    /** The operation's icon (OperationIcons.kt), left of the text. */
    icon: OperationIcon? = null
) {
    val context = LocalContext.current
    Button(
        onClick = {
            if (enabled) onClick()
            else showDisabledActionReason(context, text, disabledReason)
        },
        modifier = modifier.height(52.dp),
        shape = RoundedCornerShape(ControlRadius),
        colors = ButtonDefaults.buttonColors(
            containerColor = if (enabled) SystemBlue else DisabledBackground,
            contentColor = if (enabled) Color.White else TertiaryText
        )
    ) {
        ButtonIconAndText(text, icon, if (enabled) Color.White else TertiaryText, 15.sp)
    }
}

/** A button's text with its operation's icon of 18 left of it, 8 apart (operation-icons-final.html). */
@Composable
fun ButtonIconAndText(
    text: String,
    icon: OperationIcon?,
    color: Color,
    fontSize: TextUnit,
    singleLine: Boolean = false
) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        if (icon != null) {
            OperationIconImage(icon, color, 18.dp)
            Spacer(Modifier.width(QueueSpacing.S))
        }
        Text(
            text,
            color = color,
            fontSize = fontSize,
            fontWeight = FontWeight.SemiBold,
            textAlign = TextAlign.Center,
            maxLines = if (singleLine) 1 else Int.MAX_VALUE,
            overflow = if (singleLine) TextOverflow.Ellipsis else TextOverflow.Clip
        )
    }
}

/** Solid red: only the last confirmation of something that cannot be undone (docs/ui-guide.md). */
@Composable
fun DestructiveButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: OperationIcon? = null
) {
    Button(
        onClick = onClick,
        modifier = modifier.height(52.dp),
        shape = RoundedCornerShape(ControlRadius),
        colors = ButtonDefaults.buttonColors(containerColor = Destructive, contentColor = Color.White)
    ) { ButtonIconAndText(text, icon, Color.White, QueueTextSize.Control) }
}

/**
 * White with red text: the way into something destructive that asks once more before it acts,
 * so the solid red stays for that last step (docs/ui-guide.md).
 */
@Composable
fun DangerSecondaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: OperationIcon? = null
) {
    Box(
        modifier.height(52.dp).clip(RoundedCornerShape(ControlRadius))
            .background(CardBackground)
            .border(1.dp, Destructive.copy(alpha = .38f), RoundedCornerShape(ControlRadius))
            .clickable(onClick = onClick)
            .padding(horizontal = QueueSpacing.L),
        contentAlignment = Alignment.Center
    ) {
        ButtonIconAndText(text, icon, Destructive, QueueTextSize.Control, singleLine = true)
    }
}

@Composable
fun SecondaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    disabledReason: String? = null,
    leadingIcon: ImageVector? = null
) {
    val context = LocalContext.current
    Box(
        modifier.height(52.dp).clip(RoundedCornerShape(ControlRadius))
            .background(if (enabled) CardBackground else DisabledBackground)
            .border(
                1.dp,
                if (enabled) SystemBlue.copy(alpha = .28f) else Separator.copy(alpha = .65f),
                RoundedCornerShape(ControlRadius)
            )
            .clickable {
                if (enabled) onClick()
                else showDisabledActionReason(context, text, disabledReason)
            }.padding(horizontal = 18.dp),
        contentAlignment = Alignment.Center
    ) {
        if (leadingIcon != null) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(
                    imageVector = leadingIcon,
                    contentDescription = null,
                    tint = if (enabled) SystemBlue else TertiaryText,
                    modifier = Modifier.size(18.dp)
                )
                Spacer(Modifier.width(QueueSpacing.S))
                Text(
                    text,
                    color = if (enabled) SystemBlue else TertiaryText,
                    fontSize = QueueTextSize.Control,
                    fontWeight = FontWeight.SemiBold,
                    textAlign = TextAlign.Center,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }
        } else {
            Text(
                text,
                color = if (enabled) SystemBlue else TertiaryText,
                fontSize = QueueTextSize.Control,
                fontWeight = FontWeight.SemiBold,
                textAlign = TextAlign.Center
            )
        }
    }
}

@Composable
fun StraightCheckMark(
    modifier: Modifier = Modifier,
    color: Color = Color.White
) {
    Canvas(modifier) {
        drawLine(
            color = color,
            start = androidx.compose.ui.geometry.Offset(size.width * .12f, size.height * .52f),
            end = androidx.compose.ui.geometry.Offset(size.width * .42f, size.height * .80f),
            strokeWidth = 1.7.dp.toPx(),
            cap = StrokeCap.Butt
        )
        drawLine(
            color = color,
            start = androidx.compose.ui.geometry.Offset(size.width * .42f, size.height * .80f),
            end = androidx.compose.ui.geometry.Offset(size.width * .90f, size.height * .18f),
            strokeWidth = 1.7.dp.toPx(),
            cap = StrokeCap.Butt
        )
    }
}
