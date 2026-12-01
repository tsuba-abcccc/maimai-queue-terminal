package com.abcccc.maimaiqueue.player.app.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.abcccc.maimaiqueue.PrimaryText
import com.abcccc.maimaiqueue.SecondaryText
import com.abcccc.maimaiqueue.TertiaryText
import com.abcccc.maimaiqueue.Text
import com.abcccc.maimaiqueue.player.QueueSnapshot

// The sheets of joining: J0 加入排队 and N3 允许 maimai Q 在后台运行.

/** J0 加入排队: scanning the terminal's code, or 线上登记 (grey with the website's reason when closed). */
@Composable
fun JoinChooserSheet(view: QueueView, onScan: () -> Unit, onOnline: () -> Unit, onClose: () -> Unit) {
    val pageState = view.state
    val onlineOpen = pageState != null && QueueSnapshot.onlineRegistrationAvailable(pageState)
    AppSheet(onDismiss = onClose) {
        SheetTitle("加入排队")
        TestSheetNotice()
        RowGroup(top = 14.dp) {
            JoinChoiceRow("扫描现场终端上的二维码", "扫描现场终端首页的二维码后，在手机上选择机台。提交成功后无需签到。", enabled = true, onClick = onScan)
            RowDivider()
            JoinChoiceRow(
                "线上登记",
                // Under a button title the small text is a whole sentence (copy table J0).
                (pageState?.let(QueueSnapshot::onlineRegistrationSummary) ?: "现场终端离线，暂不能线上加入排队") + "。",
                enabled = onlineOpen,
                onClick = onOnline
            )
        }
        SheetTextButton("取消", onClose)
    }
}

@Composable
private fun JoinChoiceRow(title: String, description: String, enabled: Boolean, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().clickable(enabled = enabled, onClick = onClick).padding(start = 14.dp, end = 8.dp, top = 12.dp, bottom = 12.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(Modifier.weight(1f)) {
            Text(title, color = if (enabled) PrimaryText else TertiaryText, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, lineHeight = 22.sp)
            Text(description, color = if (enabled) SecondaryText else TertiaryText, fontSize = 12.sp, lineHeight = 17.sp, modifier = Modifier.padding(top = 2.dp))
        }
        RowChevron(20.dp)
    }
}

/** N3 允许 maimai Q 在后台运行, once after reminders were first switched on (design 3.5). */
@Composable
fun BackgroundRunningSheet(onSettings: () -> Unit, onClose: () -> Unit) {
    AppSheet(onDismiss = onClose) {
        SheetTitle("允许 maimai Q 在后台运行")
        SheetText("部分手机会在锁屏后结束后台应用，导致排队提醒延迟或丢失。请在系统设置中允许 maimai Q 在后台运行，并关闭对它的省电限制。")
        SheetText("设置项的名称和位置因手机品牌而异。")
        SheetPrimary("前往设置", onClick = onSettings)
        SheetTextButton("暂不设置", onClose)
    }
}
