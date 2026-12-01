package com.abcccc.maimaiqueue

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlinx.coroutines.launch

/** What 应用设置 needs of the terminal to start a test. */
internal class TestSyncControls(
    /** Registrations in this terminal's own queue. */
    val ownRegistrations: () -> Int,
    /** Why a test cannot start now; null when it can. */
    val blockReason: () -> String?,
    val status: suspend () -> TestSyncResult<TestSyncStatus>,
    val start: () -> Unit
) {
    /** What is asked at the moment, over the whole page ([TestSyncDialogs]). */
    var confirming by mutableStateOf<TestSyncStatus?>(null)
    var confirmingOfficial by mutableStateOf<String?>(null)
    var ending by mutableStateOf(false)

    val asking: Boolean
        get() = confirming != null || confirmingOfficial != null || ending

    fun dismiss() {
        confirming = null
        confirmingOfficial = null
        ending = false
    }
}

/** 测试同步 under 同步方式: not a setting, it starts and ends at once. */
@Composable
internal fun TestSyncSetting(controls: TestSyncControls, unsavedChanges: Boolean) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var checking by remember { mutableStateOf(false) }
    val session = TestSync.session
    Column(Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 14.dp)) {
        Text(
            "测试同步",
            color = PrimaryText,
            fontSize = QueueTextSize.Control,
            fontWeight = FontWeight.Medium
        )
        Spacer(Modifier.height(4.dp))
        Text(
            if (session != null) {
                "开始于 ${formatTestSyncTime(session.startedAtMillis)}。终端、网页端和移动端正在使用临时数据，结束测试或退出应用后不会保留。"
            } else {
                "在临时数据上试用终端、网页端和移动端，不影响正式数据。结束测试或退出应用后，测试期间的操作不会保留。"
            },
            color = SecondaryText,
            fontSize = QueueTextSize.Caption,
            lineHeight = 17.sp
        )
        Spacer(Modifier.height(10.dp))
        if (session != null) {
            SecondaryButton("结束测试同步", { controls.ending = true }, Modifier.fillMaxWidth())
        } else {
            val reason = if (unsavedChanges) {
                "请先保存或放弃当前页面中的其他修改。"
            } else {
                controls.blockReason()
            }
            SecondaryButton(
                text = if (checking) "正在连接服务端…" else "开始测试同步",
                onClick = {
                    checking = true
                    scope.launch {
                        val result = controls.status()
                        checking = false
                        when {
                            result is TestSyncResult.Failure ->
                                showDisabledActionReason(context, "开始测试同步", result.detail)
                            result is TestSyncResult.Success && result.value.otherTerminalTesting ->
                                showDisabledActionReason(
                                    context,
                                    "开始测试同步",
                                    "另一台终端正在测试同步，结束后才能开始。"
                                )
                            result is TestSyncResult.Success -> controls.confirming = result.value
                        }
                    }
                },
                modifier = Modifier.fillMaxWidth(),
                enabled = reason == null && !checking,
                disabledReason = reason ?: "正在连接服务端。"
            )
        }
    }
}

@Composable
internal fun TestSyncDialogs(controls: TestSyncControls) {
    val context = LocalContext.current
    fun start() {
        val reason = controls.blockReason()
        if (reason == null) controls.start() else showDisabledActionReason(context, "开始测试同步", reason)
    }
    controls.confirming?.let { status ->
        TestSyncConfirmation(
            title = "开始测试同步？",
            message = testSyncStartMessage(controls.ownRegistrations()),
            confirmText = "开始测试同步",
            dismissText = "取消",
            onDismiss = { controls.confirming = null },
            onConfirm = {
                controls.confirming = null
                val warning = testSyncOfficialWarning(status.official)
                if (warning == null) start() else controls.confirmingOfficial = warning
            }
        )
    }
    controls.confirmingOfficial?.let { warning ->
        TestSyncConfirmation(
            title = "现场正在使用，仍然开始？",
            message = warning,
            confirmText = "仍然开始测试同步",
            dismissText = "取消",
            onDismiss = { controls.confirmingOfficial = null },
            onConfirm = {
                controls.confirmingOfficial = null
                start()
            }
        )
    }
    if (controls.ending) TestSyncEndDialog { controls.ending = false }
}

/** On the home page for as long as a test runs; opens the dialog that ends it. */
@Composable
internal fun TestSyncBadge(onClick: () -> Unit, modifier: Modifier = Modifier) {
    Box(
        modifier.heightIn(min = 48.dp).clip(RoundedCornerShape(12.dp)).clickable(onClick = onClick),
        contentAlignment = Alignment.Center
    ) {
        Row(
            Modifier.clip(RoundedCornerShape(10.dp)).background(WarningBackground)
                .padding(horizontal = 12.dp, vertical = 7.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Box(Modifier.size(7.dp).clip(CircleShape).background(WarningText))
            Spacer(Modifier.width(7.dp))
            Text(
                "测试同步中",
                color = WarningText,
                fontSize = QueueTextSize.Body,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1
            )
        }
    }
}

@Composable
internal fun TestSyncEndDialog(onDismiss: () -> Unit) {
    val session = TestSync.session ?: return
    TestSyncConfirmation(
        title = "测试同步中",
        message = "测试开始于 ${formatTestSyncTime(session.startedAtMillis)}。结束后，终端、网页端和移动端会回到正式数据，测试期间的操作不会保留。",
        confirmText = "结束测试同步",
        dismissText = "继续测试",
        onDismiss = onDismiss,
        onConfirm = { TestSync.requestEnd() }
    )
}

@Composable
private fun TestSyncConfirmation(
    title: String,
    message: String,
    confirmText: String,
    dismissText: String,
    onDismiss: () -> Unit,
    onConfirm: () -> Unit
) {
    ModalSurface(onDismiss, width = 430.dp) {
        Text(
            title,
            color = PrimaryText,
            fontSize = QueueTextSize.DialogTitle,
            fontWeight = FontWeight.SemiBold
        )
        Spacer(Modifier.height(8.dp))
        Text(message, color = SecondaryText, fontSize = QueueTextSize.Body, lineHeight = 20.sp)
        Spacer(Modifier.height(18.dp))
        PrimaryButton(confirmText, onConfirm, Modifier.fillMaxWidth())
        Spacer(Modifier.height(4.dp))
        CancelAction(dismissText, onDismiss)
    }
}

private fun formatTestSyncTime(millis: Long): String =
    SimpleDateFormat("HH:mm", Locale.CHINA).format(Date(millis))
