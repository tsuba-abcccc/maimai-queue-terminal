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
 * (tmp/claude-work/ui-review/player-app-mockup-2.html): the tab icons are candidate 甲 of each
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

    /** The app's logo on the welcome page, as the launcher icon's foreground. */
    val Logo: ImageVector by lazy {
        ImageVector.Builder("Logo", 88.dp, 88.dp, 1024f, 1024f)
            .addPath(
                pathData = addPathNodes(
                    "M512,96c229.75,0 416,186.25 416,416 0,89.44 -28.24,172.29 -76.28,240.09l92.88,92.88c24.99,24.99 24.99,65.51 0,90.5 -24.99,24.99 -65.51,24.99 -90.5,0l-94.35,-94.35C691.2,895.84 605.11,928 512,928 282.25,928 96,741.75 96,512S282.25,96 512,96ZM512,224c-159.06,0 -288,128.94 -288,288s128.94,288 288,288 288,-128.94 288,-288 -128.94,-288 -288,-288Z"
                ),
                fill = SolidColor(Color.Black)
            )
            .addPath(
                pathData = addPathNodes(
                    "M354,404h88a52,52 0,0 1,52 52v112a52,52 0,0 1,-52 52h-88a52,52 0,0 1,-52 -52v-112a52,52 0,0 1,52 -52ZM582,404h88a52,52 0,0 1,52 52v112a52,52 0,0 1,-52 52h-88a52,52 0,0 1,-52 -52v-112a52,52 0,0 1,52 -52Z"
                ),
                fill = SolidColor(Color.Black)
            )
            .build()
    }
}
