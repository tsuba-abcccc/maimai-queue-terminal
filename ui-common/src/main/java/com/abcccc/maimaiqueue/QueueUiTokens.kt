package com.abcccc.maimaiqueue

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

val PageBackground = Color(0xFFF5F5F7)
val CardBackground = Color.White
val PrimaryText = Color(0xFF1D1D1F)
val SecondaryText = Color(0xFF6E6E73)
val TertiaryText = Color(0xFF8E8E93)
val Separator = Color(0xFFD2D2D7)
val SystemBlue = Color(0xFF007AFF)
val SoftBlue = Color(0xFFEAF3FF)
val PlayingRegistrationBackground = Color(0xFFF8FBFF)
val Destructive = Color(0xFFFF3B30)
val AbsenceStatusColor = Color(0xFFB85C00)
/** Reminders: a stopped machine, business hours, an overlong round (docs/ui-guide.md, 颜色). */
val WarningText = Color(0xFF9A5B00)
val WarningBackground = Color(0xFFFFF4E5)
/** The heading mark and reason line of a machine that has stopped. */
val MachineStoppedColor = WarningText
/** Done, or just created. */
val SuccessText = Color(0xFF248A4B)
val SuccessBackground = Color(0xFFEAF8EF)
/** Grey preview tiles (共同游玩预览, a registration of the other machine). */
val PreviewBackground = Color(0xFFEDEDF1)
/** Category marks that only label, such as the machine of a log entry. */
val NeutralBadgeBackground = Color(0xFFEEEEF0)
val InputBorder = Color(0xFFA7A7AC)
/** Small status dots that ask for attention (sync retrying, closing soon). */
val AttentionDot = Color(0xFFFF9500)
val AbsenceStatusBackground = Color(0xFFFFF1DC)
val NoShowStatusColor = Color(0xFFC9342C)
val NoShowStatusBackground = Color(0xFFFFEFEE)
val OnlineRegistrationStatusColor = Color(0xFF087F73)
// A registration that a preview at the other machine of its pair announces a move for.
val PairedArrangementNoticeColor = SystemBlue
val OnlineRegistrationStatusBackground = Color(0xFFE8F7F4)
val DisabledBackground = Color(0xFFE8E8ED)
val PositionBackground = Color(0xFFFAFAFC)

val ControlRadius = 12.dp
val CardRadius = 16.dp
val DialogRadius = 20.dp
val QueueViewportHeight = 154.dp
val QueueRegistrationTileHeight = 96.dp

/** Home queue colours from the redesign mockup (docs/releases/ui-redesign-2026-11.md, 十). */
val PlayingPositionBorderColor = Color(0xFFCFE3FF)
val OvertimeBorderColor = Color(0xFFF0B35B)
val JoinCardBackground = Color(0xFFF4F9FF)
val JoinCardOutlineColor = Color(0xFF9CC3F5)

/** A selected row or the recommended choice: lighter than [SoftBlue] (mockup #F5F9FF). */
val SelectedRowBackground = Color(0xFFF5F9FF)
/** The hairline inside a selected row, above the choice nested in it. */
val SelectedRowDivider = Color(0xFFE1E8F3)

/** Placeholder text inside a field. */
val PlaceholderText = Color(0xFFAEAEB2)

/** The faintest marks: an empty value in a summary, the › at the end of a row. */
val FaintMarkColor = Color(0xFFC7C7CC)

/** Registration tiles let a little of their position's colour through. */
const val RegistrationTileAlpha = .72f

const val SOLO_ROUND_DURATION_MILLIS = 12 * 60_000L
const val SHARED_ROUND_DURATION_MILLIS = 15 * 60_000L
const val REMOTE_COMMAND_POLL_INTERVAL_MILLIS = 3_000L
const val INSTALLATION_PROBE_INITIAL_RETRY_MILLIS = 2_000L
const val INSTALLATION_PROBE_MAX_RETRY_MILLIS = 60_000L
const val INSTALLATION_IDENTITY_REFRESH_INTERVAL_MILLIS = 30_000L
const val LEGACY_INSTALLATION_REPROBE_INTERVAL_MILLIS = 5 * 60_000L
const val CLOUD_PROFILE_REFRESH_INTERVAL_MILLIS = 30_000L
const val INACTIVITY_TIMEOUT_MILLIS = 30_000L
/** While a form is being filled in or a QR code is being scanned (maintainer, 2026-11-26). */
const val INACTIVITY_FORM_TIMEOUT_MILLIS = 90_000L
const val INACTIVITY_WARNING_MILLIS = 5_000L

fun inactivityTimeoutFor(fillingForm: Boolean, scanningQrCode: Boolean): Long =
    if (fillingForm || scanningQrCode) INACTIVITY_FORM_TIMEOUT_MILLIS else INACTIVITY_TIMEOUT_MILLIS

/** The seconds left that a form counts down before the terminal returns home; null before that. */
fun inactivityWarningSecondsLeft(
    elapsedMillis: Long,
    timeoutMillis: Long,
    fillingForm: Boolean
): Int? = if (fillingForm && elapsedMillis >= timeoutMillis - INACTIVITY_WARNING_MILLIS) {
    ((timeoutMillis - elapsedMillis + 999L) / 1_000L)
        .coerceIn(1L, INACTIVITY_WARNING_MILLIS / 1_000L)
        .toInt()
} else {
    null
}
const val NEW_REGISTRATION_FEEDBACK_MILLIS = 8_000L
const val HOME_OPERATION_FEEDBACK_MILLIS = 6_000L
const val HOME_WARNING_FEEDBACK_MILLIS = 10_000L
const val HOME_UNDO_FEEDBACK_MILLIS = 10_000L

/** The only text sizes the terminal uses (docs/ui-guide.md, 字号). */
object QueueTextSize {
    val PageTitle = 30.sp
    val DialogTitle = 22.sp
    val CardTitle = 17.sp
    val Control = 15.sp
    val Body = 14.sp
    val Caption = 12.sp
    val Label = 11.sp
}

/** The only spacings the terminal uses (docs/ui-guide.md, 间距与圆角). */
object QueueSpacing {
    val XS = 4.dp
    val S = 8.dp
    val M = 12.dp
    val L = 16.dp
    val XL = 24.dp
    val XXL = 32.dp
}

/** Every tappable control is at least this tall (docs/ui-guide.md, 屏幕尺寸与放大). */
val MinTouchTarget = 48.dp
val MenuItemMinHeight = 56.dp
