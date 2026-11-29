package com.abcccc.maimaiqueue.player.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.abcccc.maimaiqueue.Destructive
import com.abcccc.maimaiqueue.DisabledBackground
import com.abcccc.maimaiqueue.MenuAction
import com.abcccc.maimaiqueue.NoShowStatusBackground
import com.abcccc.maimaiqueue.OperationIconImage
import com.abcccc.maimaiqueue.SoftBlue
import com.abcccc.maimaiqueue.SystemBlue
import com.abcccc.maimaiqueue.TertiaryText
import com.abcccc.maimaiqueue.Text

/** The size of a name under a round button of the menu, and the smaller ones a long name may need. */
private val LABEL_SIZES = listOf(12.sp, 11.sp, 10.sp)
private val CIRCLE = 52.dp
private val BUTTON_PADDING = 2.dp
/** The least room between two names. */
private val NAME_GAP = 6.dp

/**
 * Where the buttons go: their circles at equal distances — a quarter of the row each where the
 * names allow, further apart where a long name needs it — and the group centred, every name
 * inside the row. Null when the names do not fit so.
 */
internal fun equallySpacedLefts(widths: List<Int>, rowWidth: Int, gap: Int): List<Int>? {
    val count = widths.size
    if (count == 0) return emptyList()
    if (count == 1) return listOf(((rowWidth - widths[0]) / 2).coerceAtLeast(0))
    val share = rowWidth / count
    val needed = (0 until count - 1).maxOf { (widths[it] + widths[it + 1] + 1) / 2 + gap }
    val step = maxOf(share, needed)
    val lowest = (widths.first() + 1) / 2
    val highest = rowWidth - widths.last() / 2 - (count - 1) * step
    if (lowest > highest) return null
    val firstCentre = ((rowWidth - (count - 1) * step) / 2).coerceIn(lowest, highest)
    return widths.mapIndexed { index, width -> firstCentre + index * step - width / 2 }
}

/**
 * The round buttons of the registration menu on a phone (maintainer 2026-11-30: “四个按钮的文字
 * 说明在一行写开，不要折行”). The terminal's row gives each button a quarter and breaks a long
 * name such as 转至 右侧·机台 B into two lines; here every name stays on one line under its
 * circle (see [equallySpacedLefts]). Names too long for that at 12 are all made smaller, down to
 * 10. A disabled button says why through [onDisabled].
 */
@Composable
fun MenuCircleRow(actions: List<MenuAction>, onDisabled: (MenuAction) -> Unit) {
    if (actions.isEmpty()) return
    val measurer = rememberTextMeasurer()
    val density = LocalDensity.current
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val rowWidth = with(density) { maxWidth.roundToPx() }
        val labelSize: TextUnit = remember(actions.map { it.title }, rowWidth, density) {
            val gap = with(density) { NAME_GAP.roundToPx() }
            val least = with(density) { (CIRCLE + BUTTON_PADDING * 2).roundToPx() }
            LABEL_SIZES.firstOrNull { size ->
                val style = TextStyle(fontSize = size, fontWeight = FontWeight.SemiBold)
                val widths = actions.map { action ->
                    val text = measurer.measure(action.title, style, maxLines = 1, softWrap = false).size.width
                    maxOf(text + with(density) { (BUTTON_PADDING * 2).roundToPx() }, least)
                }
                equallySpacedLefts(widths, rowWidth, gap) != null
            } ?: LABEL_SIZES.last()
        }
        Layout(
            content = { actions.forEach { action -> MenuCircle(action, labelSize, onDisabled) } },
            modifier = Modifier.fillMaxWidth()
        ) { measurables, constraints ->
            val placeables = measurables.map { it.measure(Constraints(maxWidth = constraints.maxWidth)) }
            val width = constraints.maxWidth
            val widths = placeables.map { it.width }
            val lefts = equallySpacedLefts(widths, width, NAME_GAP.roundToPx()) ?: run {
                // Even the smallest names are too long: the buttons share the free space evenly.
                val gap = (width - widths.sum()).coerceAtLeast(0) / (widths.size + 1)
                widths.runningFold(gap) { x, w -> x + w + gap }.dropLast(1)
            }
            layout(width, placeables.maxOf { it.height }) {
                placeables.forEachIndexed { index, placeable -> placeable.placeRelative(lefts[index], 0) }
            }
        }
    }
}

@Composable
private fun MenuCircle(action: MenuAction, labelSize: TextUnit, onDisabled: (MenuAction) -> Unit) {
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
        Modifier.clip(RoundedCornerShape(12.dp))
            .clickable { if (enabled) action.onClick() else onDisabled(action) }
            .padding(horizontal = BUTTON_PADDING, vertical = 4.dp),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        Box(Modifier.size(CIRCLE).clip(CircleShape).background(circleColor), contentAlignment = Alignment.Center) {
            action.icon?.let { OperationIconImage(it, contentColor, 24.dp) }
        }
        Spacer(Modifier.height(8.dp))
        Text(
            action.title,
            color = contentColor,
            fontSize = labelSize,
            fontWeight = FontWeight.SemiBold,
            lineHeight = 16.sp,
            maxLines = 1,
            softWrap = false
        )
    }
}
