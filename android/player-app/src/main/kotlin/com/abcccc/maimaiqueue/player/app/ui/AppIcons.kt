package com.abcccc.maimaiqueue.player.app.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.addPathNodes
import androidx.compose.ui.unit.dp
import com.abcccc.maimaiqueue.OperationIconPath
import com.abcccc.maimaiqueue.circlePath
import com.abcccc.maimaiqueue.roundedRectPath
import com.abcccc.maimaiqueue.strokeIcon

/**
 * The player app's own icons, with the path data of the approved mockup
 * (docs/mockups/player-app-mockup-2.html): the tab icons are candidate 甲 of each
 * (maintainer, 2026-11-28: “就这样做”), 操作日志 keeps its chosen icon (OperationIcon.LOG).
 */
object AppIcons {
    /** 排队状态, candidate 甲: a playing position over two lines of waiting. */
    val QueueTab: ImageVector by lazy {
        strokeIcon(
            "QueueTab",
            OperationIconPath(roundedRectPath(3f, 3.5f, 18f, 7f, 2f)),
            OperationIconPath("M3.5 15h17M3.5 20h11")
        )
    }

    /** The pencil of 修改登记昵称 at the top right of the registration menu (mockup Q5, i-pencil). */
    val Pencil: ImageVector by lazy {
        strokeIcon("Pencil", OperationIconPath("M4 20h4L19 9a2.83 2.83 0 0 0-4-4L4 16v4zM13.5 6.5l4 4"))
    }

    /** 扫码, candidate 甲: four corners and a line. */
    val ScanTab: ImageVector by lazy {
        strokeIcon(
            "ScanTab",
            OperationIconPath(
                "M3 8V5.5A2.5 2.5 0 0 1 5.5 3H8M16 3h2.5A2.5 2.5 0 0 1 21 5.5V8M21 16v2.5a2.5 2.5 0 0 1-2.5 2.5H16M8 21H5.5A2.5 2.5 0 0 1 3 18.5V16M7 12h10"
            )
        )
    }

    /** 玩家资料, candidate 甲: the outline of the chosen avatar icon. */
    val ProfileTab: ImageVector by lazy {
        strokeIcon(
            "ProfileTab",
            OperationIconPath(circlePath(12f, 8f, 3.8f)),
            OperationIconPath("M4.5 20.5v-.8a5.2 5.2 0 0 1 5.2-5.2h4.6a5.2 5.2 0 0 1 5.2 5.2v.8")
        )
    }

    /**
     * The logo on the welcome and sign-in pages, in its own colours. The paths are the ones
     * docs/branding/make_logo.py prints; the ring is in the middle of the box.
     */
    val Logo: ImageVector by lazy {
        val ink = SolidColor(Color(0xFF141C2F))
        ImageVector.Builder("Logo", 88.dp, 88.dp, 720f, 720f)
            .addPath(
                pathData = addPathNodes("M532.04,617.48A309.67,309.67 0 1 1 617.48,532.04L546.67,484.73A224.51,224.51 0 1 0 484.73,546.67Z"),
                fill = ink,
                fillAlpha = 0.28f
            )
            .addPath(
                pathData = addPathNodes(
                    "M663.72,420.41A309.67,309.67 0 0 1 617.48,532.04L546.67,484.73A224.51,224.51 0 0 0 580.2,403.8Z" +
                    "M532.04,617.48A309.67,309.67 0 0 1 420.41,663.72L403.8,580.2A224.51,224.51 0 0 0 484.73,546.67Z" +
                    "M299.59,663.72A309.67,309.67 0 0 1 187.96,617.48L235.27,546.67A224.51,224.51 0 0 0 316.2,580.2Z" +
                    "M102.52,532.04A309.67,309.67 0 0 1 56.28,420.41L139.8,403.8A224.51,224.51 0 0 0 173.33,484.73Z" +
                    "M56.28,299.59A309.67,309.67 0 0 1 102.52,187.96L173.33,235.27A224.51,224.51 0 0 0 139.8,316.2Z" +
                    "M187.96,102.52A309.67,309.67 0 0 1 299.59,56.28L316.2,139.8A224.51,224.51 0 0 0 235.27,173.33Z" +
                    "M420.41,56.28A309.67,309.67 0 0 1 532.04,102.52L484.73,173.33A224.51,224.51 0 0 0 403.8,139.8Z" +
                    "M617.48,187.96A309.67,309.67 0 0 1 663.72,299.59L580.2,316.2A224.51,224.51 0 0 0 546.67,235.27Z" +
                    "M553.73,596.69a42.96,42.96 0 1 1 85.92,0a42.96,42.96 0 1 1 -85.92,0Z" +
                    "M632.34,661.87a29.54,29.54 0 1 1 59.07,0a29.54,29.54 0 1 1 -59.07,0Z"
                ),
                fill = ink
            )
            .addPath(
                pathData = addPathNodes("M324.85,425.88a101.03,101.03 0 1 1 202.06,0a101.03,101.03 0 1 1 -202.06,0Z"),
                fill = SolidColor(Color(0xFF007AFF))
            )
            .build()
    }
}
