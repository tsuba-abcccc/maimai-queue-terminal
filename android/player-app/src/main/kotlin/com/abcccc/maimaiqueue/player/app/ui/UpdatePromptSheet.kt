package com.abcccc.maimaiqueue.player.app.ui

import androidx.compose.runtime.Composable
import com.abcccc.maimaiqueue.player.MobileUpdate
import com.abcccc.maimaiqueue.player.MobileUpdatePrompt

/**
 * P9 发现新版本 (design 4.8): a newer app offered by the current venue. [registrationText] is the
 * line for a player with a registration (MobileUpdatePrompt.registrationText).
 */
@Composable
fun UpdatePromptSheet(
    update: MobileUpdate,
    registrationText: String?,
    onDownload: () -> Unit,
    onLater: () -> Unit
) {
    AppSheet(onDismiss = onLater) {
        SheetTitle(MobileUpdatePrompt.title(update))
        SheetText(MobileUpdatePrompt.TEXT)
        if (registrationText != null) SheetText(registrationText)
        SheetPrimary(MobileUpdatePrompt.DOWNLOAD, onClick = onDownload)
        SheetTextButton(MobileUpdatePrompt.LATER, onLater)
    }
}
