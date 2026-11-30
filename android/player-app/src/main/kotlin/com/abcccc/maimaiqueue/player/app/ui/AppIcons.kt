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
     * docs/branding/make_logo.py prints.
     */
    val Logo: ImageVector by lazy {
        val ink = SolidColor(Color(0xFF007AFF))
        ImageVector.Builder("Logo", 88.dp, 88.dp, 720f, 720f)
            .addPath(
                pathData = addPathNodes("M522.77,611.55A321.78,321.78 0 1 1 611.55,522.77L537.97,473.61A233.29,233.29 0 1 0 473.61,537.97Z"),
                fill = ink,
                fillAlpha = 0.30f
            )
            .addPath(
                pathData = addPathNodes(
                    "M659.6,406.78A321.78,321.78 0 0 1 611.55,522.77L537.97,473.61A233.29,233.29 0 0 0 572.81,389.51Z" +
                    "M522.77,611.55A321.78,321.78 0 0 1 406.78,659.6L389.51,572.81A233.29,233.29 0 0 0 473.61,537.97Z" +
                    "M281.22,659.6A321.78,321.78 0 0 1 165.23,611.55L214.39,537.97A233.29,233.29 0 0 0 298.49,572.81Z" +
                    "M76.45,522.77A321.78,321.78 0 0 1 28.4,406.78L115.19,389.51A233.29,233.29 0 0 0 150.03,473.61Z" +
                    "M28.4,281.22A321.78,321.78 0 0 1 76.45,165.23L150.03,214.39A233.29,233.29 0 0 0 115.19,298.49Z" +
                    "M165.23,76.45A321.78,321.78 0 0 1 281.22,28.4L298.49,115.19A233.29,233.29 0 0 0 214.39,150.03Z" +
                    "M406.78,28.4A321.78,321.78 0 0 1 522.77,76.45L473.61,150.03A233.29,233.29 0 0 0 389.51,115.19Z" +
                    "M611.55,165.23A321.78,321.78 0 0 1 659.6,281.22L572.81,298.49A233.29,233.29 0 0 0 537.97,214.39Z" +
                    "M545.31,589.95a44.64,44.64 0 1 1 89.28,0a44.64,44.64 0 1 1 -89.28,0Z" +
                    "M626.99,657.68a30.69,30.69 0 1 1 61.38,0a30.69,30.69 0 1 1 -61.38,0Z"
                ),
                fill = ink
            )
            .addPath(
                pathData = addPathNodes("M307.48,412.46a104.98,104.98 0 1 1 209.96,0a104.98,104.98 0 1 1 -209.96,0Z"),
                fill = SolidColor(Color(0xFFFF9F0A))
            )
            .build()
    }
}
