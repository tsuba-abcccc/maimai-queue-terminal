package com.abcccc.maimaiqueue

import androidx.compose.ui.graphics.Color

// One entry of a menu or a round operation button, shared by the terminal and the player app.
// Moved from QueueUiState.kt unchanged (plan step 3).

data class MenuAction(
    val title: String,
    val description: String,
    val onClick: () -> Unit,
    val destructive: Boolean = false,
    val enabled: Boolean = true,
    val accented: Boolean? = null,
    val accentColor: Color? = null,
    val accentBackgroundColor: Color? = null,
    /**
     * Shown as a menu entry with its line of explanation, for the few entries whose explanation
     * must be read before choosing (docs/ui-guide.md). Otherwise the title says enough, and the
     * entry is an ordinary button; [description] then only explains why it is unavailable.
     */
    val explained: Boolean = false,
    /** The operation's icon, for the few key operations that have one (OperationIcons.kt). */
    val icon: OperationIcon? = null,
    /**
     * A grey line under the name of a round button: what the operation changes as it stands now,
     * such as the current preference under 更改游玩偏好 (maintainer, 2026-12-05). Round buttons
     * without names (the player app's card) leave it out.
     */
    val subtitle: String = ""
)
