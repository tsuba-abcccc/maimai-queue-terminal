package com.abcccc.maimaiqueue

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.addPathNodes
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.unit.TextUnit

// Icons drawn from path data, and the tick boxes, shared by the terminal and the player app.
// Moved from QueueTerminalUi.kt unchanged (plan step 3); only `private` became public.

fun pathIcon(name: String, pathData: String): ImageVector =
    ImageVector.Builder(
        name = name,
        defaultWidth = 24.dp,
        defaultHeight = 24.dp,
        viewportWidth = 24f,
        viewportHeight = 24f
    ).addPath(pathData = addPathNodes(pathData), fill = SolidColor(Color.Black)).build()

// Material Icons, rounded set: the same path data draws the mockup, so the two cannot differ.
val PersonRoundIcon: ImageVector by lazy {
    pathIcon(
        "PersonRound",
        "M12 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm0 2c-2.67 0-8 1.34-8 4v1c0 .55.45 1 1 1h14c.55 0 1-.45 1-1v-1c0-2.66-5.33-4-8-4z"
    )
}

val SmartphoneRoundIcon: ImageVector by lazy {
    pathIcon(
        "SmartphoneRound",
        "M17 1.01L7 1c-1.1 0-2 .9-2 2v18c0 1.1.9 2 2 2h10c1.1 0 2-.9 2-2V3c0-1.1-.9-1.99-2-1.99zM16 18H8c-.55 0-1-.45-1-1V7c0-.55.45-1 1-1h8c.55 0 1 .45 1 1v10c0 .55-.45 1-1 1z"
    )
}

val PeopleRoundIcon: ImageVector by lazy {
    pathIcon(
        "PeopleRound",
        "M16 11c1.66 0 2.99-1.34 2.99-3S17.66 5 16 5s-3 1.34-3 3 1.34 3 3 3zm-8 0c1.66 0 2.99-1.34 2.99-3S9.66 5 8 5 5 6.34 5 8s1.34 3 3 3zm0 2c-2.33 0-7 1.17-7 3.5V18c0 .55.45 1 1 1h12c.55 0 1-.45 1-1v-1.5c0-2.33-4.67-3.5-7-3.5zm8 0c-.29 0-.62.02-.97.05.02.01.03.03.04.04 1.14.83 1.93 1.94 1.93 3.41V18c0 .35-.07.69-.18 1H22c.55 0 1-.45 1-1v-1.5c0-2.33-4.67-3.5-7-3.5z"
    )
}

val MinusIcon: ImageVector by lazy { pathIcon("Minus", "M5 11h14v2H5z") }

val FlowTextDividerInset = 16.dp

@Composable
fun FriendConsentConfirmation(
    checked: Boolean,
    text: String,
    onToggle: () -> Unit,
    fontSize: TextUnit = 12.sp,
    lineHeight: TextUnit = 18.sp
) {
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(PageBackground)
            .clickable(onClick = onToggle).padding(horizontal = 13.dp, vertical = 11.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        TickBox(checked)
        Spacer(Modifier.width(10.dp))
        Text(text, color = PrimaryText, fontSize = fontSize, lineHeight = lineHeight)
    }
}

/** A tick box for one of several independent choices (docs/ui-guide.md). */
@Composable
fun TickBox(checked: Boolean, enabled: Boolean = true) {
    Box(
        Modifier.size(20.dp).clip(RoundedCornerShape(6.dp))
            .background(
                when {
                    !enabled -> PageBackground
                    checked -> SystemBlue
                    else -> CardBackground
                }
            )
            .border(
                1.dp,
                when {
                    !enabled -> Separator.copy(alpha = .6f)
                    checked -> SystemBlue
                    else -> Separator
                },
                RoundedCornerShape(6.dp)
            ),
        contentAlignment = Alignment.Center
    ) {
        if (checked) StraightCheckMark(Modifier.size(12.dp), color = if (enabled) Color.White else TertiaryText)
    }
}
