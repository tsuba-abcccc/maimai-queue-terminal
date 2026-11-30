package com.abcccc.maimaiqueue

/**
 * How an online registration that still has to check in does so at this terminal (maintainer,
 * 2026-11-30: scanning only; a profile without an account binds one by scanning and is then
 * checked in; while the terminal cannot reach the server, 已到场 comes back).
 */
internal enum class OnlineCheckInWay {
    /** The player scans the on-site code with the account of the registration's profile. */
    SCAN,

    /** The profile has no account yet: the binding's code, and the check-in follows by itself. */
    BIND_THEN_CHECK_IN,

    /** 已到场: the phone cannot check in now. */
    ON_TERMINAL
}

internal fun onlineCheckInWay(
    codesAvailable: Boolean,
    reachesServer: Boolean,
    accountBound: Boolean,
    testSync: Boolean
): OnlineCheckInWay = when {
    !codesAvailable || !reachesServer -> OnlineCheckInWay.ON_TERMINAL
    accountBound -> OnlineCheckInWay.SCAN
    // With test data the server binds no accounts.
    testSync -> OnlineCheckInWay.ON_TERMINAL
    else -> OnlineCheckInWay.BIND_THEN_CHECK_IN
}

/** The last upload went through, or one is under way that follows no failure. */
internal fun QueueCloudSyncStatus.reachesServer(): Boolean = when (phase) {
    QueueCloudSyncPhase.SYNCED -> true
    QueueCloudSyncPhase.SYNCING -> lastSuccessfulAtMillis != null && retryStartedAtMillis == null
    else -> false
}

/** 扫码签到 open for one registration; [binding]: it began with binding an account. */
internal data class ScanCheckInTarget(
    val machineId: MachineId,
    val registrationKey: Int,
    val profileId: String,
    val binding: Boolean,
    /** Opened by 立即为线上登记签到 of 结束本轮, which is asked again afterwards. */
    val resumesRoundEnd: Boolean = false
)
