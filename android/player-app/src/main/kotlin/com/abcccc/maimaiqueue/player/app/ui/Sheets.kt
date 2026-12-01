package com.abcccc.maimaiqueue.player.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.SheetValue
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.SecureFlagPolicy
import com.abcccc.maimaiqueue.AbsenceStatusBackground
import com.abcccc.maimaiqueue.AbsenceStatusColor
import com.abcccc.maimaiqueue.CardBackground
import com.abcccc.maimaiqueue.NoShowStatusBackground
import com.abcccc.maimaiqueue.NoShowStatusColor
import com.abcccc.maimaiqueue.OperationDialogTitle
import com.abcccc.maimaiqueue.OperationIcon
import com.abcccc.maimaiqueue.PageBackground
import com.abcccc.maimaiqueue.PrimaryText
import com.abcccc.maimaiqueue.SecondaryText
import com.abcccc.maimaiqueue.Separator
import com.abcccc.maimaiqueue.SoftBlue
import com.abcccc.maimaiqueue.SuccessBackground
import com.abcccc.maimaiqueue.SuccessText
import com.abcccc.maimaiqueue.SystemBlue
import com.abcccc.maimaiqueue.TertiaryText
import com.abcccc.maimaiqueue.Text
import com.abcccc.maimaiqueue.player.TestNotice

// The bottom sheets of the phone (design 1.3): a handle, the 22 title (with the operation's icon
// where it has one), the 14 text, a notice, the content, the buttons, and 取消 or 关闭 at the bottom.

/**
 * A bottom sheet over the page. [dismissible] false while the terminal is being waited for: it
 * cannot be dragged down or closed with the back gesture (design 1.3, 3.2).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AppSheet(onDismiss: () -> Unit, dismissible: Boolean = true, content: @Composable ColumnScope.() -> Unit) {
    val sheetState = rememberModalBottomSheetState(
        skipPartiallyExpanded = true,
        confirmValueChange = { value -> dismissible || value != SheetValue.Hidden }
    )
    ModalBottomSheet(
        onDismissRequest = { if (dismissible) onDismiss() },
        sheetState = sheetState,
        shape = RoundedCornerShape(topStart = 20.dp, topEnd = 20.dp),
        containerColor = CardBackground,
        scrimColor = Color.Black.copy(alpha = .28f),
        dragHandle = {
            Box(Modifier.padding(top = 8.dp, bottom = 14.dp).size(width = 36.dp, height = 5.dp).clip(RoundedCornerShape(3.dp)).background(Separator))
        },
        properties = androidx.compose.material3.ModalBottomSheetProperties(
            securePolicy = SecureFlagPolicy.Inherit,
            shouldDismissOnBackPress = dismissible
        )
    ) {
        Column(
            Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).navigationBarsPadding()
                .padding(bottom = 20.dp),
            content = content
        )
    }
}

/** The 22 title of a sheet; an operation with an icon carries it (OperationDialogTitle). */
@Composable
fun SheetTitle(title: String, icon: OperationIcon? = null, centred: Boolean = false) {
    if (icon != null) {
        OperationDialogTitle(title, icon)
    } else {
        Text(
            title,
            color = PrimaryText,
            fontSize = 22.sp,
            fontWeight = FontWeight.SemiBold,
            lineHeight = 28.sp,
            textAlign = if (centred) TextAlign.Center else null,
            modifier = Modifier.fillMaxWidth()
        )
    }
}

@Composable
fun SheetText(text: String, centred: Boolean = false, emphasized: String = "") {
    Text(
        emphasize(text, emphasized),
        color = SecondaryText,
        fontSize = 14.sp,
        lineHeight = 21.sp,
        textAlign = if (centred) TextAlign.Center else null,
        modifier = Modifier.padding(top = 6.dp).fillMaxWidth()
    )
}

/** In a sheet that offers operations, while a test is shown. */
@Composable
fun TestSheetNotice() {
    if (LocalTesting.current) SheetNotice(TestNotice.LINE)
}

/** A notice in a sheet: orange for a state, red for what cannot be undone (design 1.3). */
@Composable
fun SheetNotice(text: String, danger: Boolean = false, title: String? = null) {
    Column(
        Modifier.padding(top = 12.dp).fillMaxWidth().clip(RoundedCornerShape(12.dp))
            .background(if (danger) NoShowStatusBackground else AbsenceStatusBackground)
            .padding(horizontal = 13.dp, vertical = 11.dp)
    ) {
        val color = if (danger) NoShowStatusColor else AbsenceStatusColor
        if (title != null) Text(title, color = color, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, lineHeight = 19.sp)
        Text(text, color = color, fontSize = 12.sp, lineHeight = 17.sp)
    }
}

/** The main button of a sheet, 52 high, 16 below the content. */
@Composable
fun SheetPrimary(text: String, onClick: () -> Unit, enabled: Boolean = true, danger: Boolean = false, icon: OperationIcon? = null) {
    Spacer(Modifier.height(16.dp))
    if (icon == null) {
        BarButton(text, onClick = onClick, enabled = enabled, danger = danger)
    } else {
        val background = when {
            !enabled -> com.abcccc.maimaiqueue.DisabledBackground
            danger -> com.abcccc.maimaiqueue.Destructive
            else -> SystemBlue
        }
        Row(
            Modifier.fillMaxWidth().height(52.dp).clip(RoundedCornerShape(12.dp)).background(background)
                .clickable(enabled = enabled, onClick = onClick),
            horizontalArrangement = androidx.compose.foundation.layout.Arrangement.Center,
            verticalAlignment = Alignment.CenterVertically
        ) {
            val color = if (enabled) Color.White else TertiaryText
            Icon(icon.imageVector, contentDescription = null, tint = color, modifier = Modifier.size(18.dp))
            Spacer(Modifier.width(8.dp))
            Text(text, color = color, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
        }
    }
}

/** 取消, 关闭 or 返回 at the bottom of a sheet. */
@Composable
fun SheetTextButton(text: String, onClick: () -> Unit) {
    Box(Modifier.padding(top = 2.dp).fillMaxWidth().heightIn(min = 48.dp).clickable(onClick = onClick), contentAlignment = Alignment.Center) {
        Text(text, color = SystemBlue, fontSize = 14.sp, fontWeight = FontWeight.Medium)
    }
}

/** A row with a round mark for one choice among several (.lr .radio). */
@Composable
fun RadioRow(
    selected: Boolean,
    title: String,
    description: String?,
    enabled: Boolean = true,
    badge: String? = null,
    onClick: () -> Unit
) {
    Row(
        Modifier.fillMaxWidth().background(if (selected) com.abcccc.maimaiqueue.SelectedRowBackground else Color.Transparent)
            .clickable(enabled = enabled, onClick = onClick).heightIn(min = 64.dp).padding(horizontal = 14.dp, vertical = 11.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Box(
            Modifier.size(22.dp).clip(CircleShape).background(CardBackground)
                .border(if (selected) 2.dp else 1.5.dp, if (selected) SystemBlue else com.abcccc.maimaiqueue.InputBorder, CircleShape),
            contentAlignment = Alignment.Center
        ) {
            if (selected) Box(Modifier.size(10.dp).clip(CircleShape).background(SystemBlue))
        }
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(title, color = if (enabled) PrimaryText else TertiaryText, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, lineHeight = 22.sp)
                // 推荐 (.rec): only on 本次游玩偏好 of a new registration.
                if (badge != null) {
                    Text(
                        badge,
                        color = SystemBlue,
                        fontSize = 11.sp,
                        fontWeight = FontWeight.SemiBold,
                        lineHeight = 15.sp,
                        modifier = Modifier.padding(start = 6.dp).clip(RoundedCornerShape(50)).background(SoftBlue).padding(horizontal = 7.dp, vertical = 1.dp)
                    )
                }
            }
            if (!description.isNullOrEmpty()) {
                Text(description, color = if (enabled) SecondaryText else TertiaryText, fontSize = 12.sp, lineHeight = 17.sp, modifier = Modifier.padding(top = 2.dp))
            }
        }
    }
}

/** A tick row (.lr with .tick): title, its explanation, and an optional “?” that explains more. */
@Composable
fun TickRow(
    checked: Boolean,
    title: String,
    description: String?,
    enabled: Boolean = true,
    onHelp: (() -> Unit)? = null,
    plainTitle: Boolean = false,
    onToggle: () -> Unit
) {
    Row(
        Modifier.fillMaxWidth().clickable(enabled = enabled, onClick = onToggle).padding(horizontal = 14.dp, vertical = 11.dp),
        verticalAlignment = Alignment.Top
    ) {
        com.abcccc.maimaiqueue.TickBox(checked, enabled)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(
                title,
                color = if (enabled) PrimaryText else TertiaryText,
                fontSize = 15.sp,
                fontWeight = if (plainTitle) FontWeight.Normal else FontWeight.SemiBold,
                lineHeight = 20.sp
            )
            if (!description.isNullOrEmpty()) {
                Text(description, color = SecondaryText, fontSize = 12.sp, lineHeight = 17.sp, modifier = Modifier.padding(top = 2.dp))
            }
        }
        if (onHelp != null) {
            Spacer(Modifier.width(8.dp))
            Box(
                Modifier.size(24.dp).clip(CircleShape).border(1.5.dp, SystemBlue, CircleShape).clickable(onClick = onHelp),
                contentAlignment = Alignment.Center
            ) { Text("?", color = SystemBlue, fontSize = 14.sp, fontWeight = FontWeight.SemiBold) }
        }
    }
}

/** What an explanation sheet shows; [countdownSeconds] 5 when it opened by itself on first use, 0 from “?”. */
data class Explanation(
    val title: String,
    val blocks: List<com.abcccc.maimaiqueue.player.DetailBlock>,
    val countdownSeconds: Int
)

/**
 * The explanation of a tick box (the website's PairedQueueIntroduction): opened by “?” at any
 * time, and by itself the first time the box is ticked, when it can be closed after 5 seconds.
 */
@Composable
fun ExplanationSheet(explanation: Explanation, onClose: () -> Unit) {
    var remaining by androidx.compose.runtime.remember(explanation) { androidx.compose.runtime.mutableIntStateOf(explanation.countdownSeconds) }
    LaunchedEffect(explanation) {
        while (remaining > 0) {
            kotlinx.coroutines.delay(1_000)
            remaining -= 1
        }
    }
    AppSheet(onDismiss = { if (remaining == 0) onClose() }, dismissible = remaining == 0) {
        SheetTitle(explanation.title)
        explanation.blocks.forEach { block ->
            SheetText(block.text)
            block.items.forEach { item ->
                Row(Modifier.padding(start = 6.dp, top = 4.dp)) {
                    Text("·", color = SecondaryText, fontSize = 14.sp, lineHeight = 20.sp)
                    Spacer(Modifier.width(6.dp))
                    Text(item, color = SecondaryText, fontSize = 14.sp, lineHeight = 20.sp)
                }
            }
        }
        SheetPrimary(com.abcccc.maimaiqueue.player.PairedQueueCopy.DETAILS_CLOSE, onClick = onClose, enabled = remaining == 0)
        // As on the website: the button keeps its name and the seconds are written under it.
        if (remaining > 0) PageNote(com.abcccc.maimaiqueue.player.PairedQueueCopy.detailsCountdown(remaining), centred = true, top = 8.dp)
    }
}

/** Waiting for the terminal (A8): the spinner, the website's sentence and 在后台等待. */
@Composable
fun WaitingContent(onBackground: () -> Unit) {
    Box(Modifier.fillMaxWidth().padding(top = 22.dp), contentAlignment = Alignment.Center) {
        CircularProgressIndicator(color = SystemBlue, trackColor = SoftBlue, strokeWidth = 3.dp, modifier = Modifier.size(34.dp))
    }
    PageNote(com.abcccc.maimaiqueue.player.QueueCommandRunner.QUEUE_COMMAND_SUBMITTED_NOTICE, centred = true)
    Spacer(Modifier.height(14.dp))
    BarButton("在后台等待", onClick = onBackground, secondary = true)
}

enum class BannerKind { SUCCESS, RUNNING, FAILURE }

data class ResultBanner(val kind: BannerKind, val title: String, val detail: String, val id: Long = System.nanoTime())

/** The result banner under the title (design 1.5): green, blue or red; gone after 10 seconds. */
@Composable
fun ResultBannerView(banner: ResultBanner, onClose: () -> Unit) {
    LaunchedEffect(banner.id) {
        kotlinx.coroutines.delay(10_000)
        onClose()
    }
    val (iconBackground, color) = when (banner.kind) {
        BannerKind.SUCCESS -> SuccessBackground to SuccessText
        BannerKind.RUNNING -> SoftBlue to SystemBlue
        BannerKind.FAILURE -> NoShowStatusBackground to NoShowStatusColor
    }
    Row(
        Modifier.padding(top = 12.dp).fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CardBackground)
            .border(1.dp, Hairline, RoundedCornerShape(14.dp)).padding(start = 12.dp, end = 10.dp, top = 10.dp, bottom = 10.dp),
        verticalAlignment = Alignment.Top
    ) {
        Box(Modifier.padding(top = 1.dp).size(26.dp).clip(CircleShape).background(iconBackground), contentAlignment = Alignment.Center) {
            when (banner.kind) {
                BannerKind.SUCCESS -> Icon(androidx.compose.material.icons.Icons.Filled.Check, null, tint = color, modifier = Modifier.size(18.dp))
                BannerKind.FAILURE -> Icon(androidx.compose.material.icons.Icons.Filled.Close, null, tint = color, modifier = Modifier.size(16.dp))
                BannerKind.RUNNING -> CircularProgressIndicator(color = color, strokeWidth = 2.dp, modifier = Modifier.size(16.dp))
            }
        }
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f)) {
            Text(banner.title, color = color, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, lineHeight = 20.sp)
            if (banner.detail.isNotEmpty()) {
                Text(banner.detail, color = SecondaryText, fontSize = 11.5.sp, lineHeight = 16.5.sp, modifier = Modifier.padding(top = 1.dp))
            }
        }
        Box(Modifier.size(28.dp).clickable(onClick = onClose), contentAlignment = Alignment.Center) {
            Text("×", color = TertiaryText, fontSize = 18.sp)
        }
    }
}

/** The page colour, for sheets that show a card on a grey ground. */
val SheetGround = PageBackground
