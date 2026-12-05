package com.abcccc.maimaiqueue.player.app

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.view.HapticFeedbackConstants
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.unit.Density
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import com.abcccc.maimaiqueue.PageBackground
import com.abcccc.maimaiqueue.player.OnlineJoinAudience
import com.abcccc.maimaiqueue.player.OnlineJoinStep
import com.abcccc.maimaiqueue.player.ScanStep
import com.abcccc.maimaiqueue.player.app.ui.BindingScreen
import com.abcccc.maimaiqueue.player.app.ui.DetailSheet
import com.abcccc.maimaiqueue.player.app.ui.DetailSheetView
import com.abcccc.maimaiqueue.player.app.ui.RegistrationLogState
import com.abcccc.maimaiqueue.player.app.ui.VenueSystemScreen
import com.abcccc.maimaiqueue.player.app.ui.ProfilePage
import com.abcccc.maimaiqueue.player.app.ui.ProfilePageCallbacks
import com.abcccc.maimaiqueue.player.app.ui.ProfilePageScreen
import com.abcccc.maimaiqueue.player.app.ui.ProfileRow
import com.abcccc.maimaiqueue.player.app.update.AppUpdater
import com.abcccc.maimaiqueue.player.app.ui.UpdatePromptSheet
import com.abcccc.maimaiqueue.player.MobileUpdatePrompt
import com.abcccc.maimaiqueue.player.app.ui.CreationCallbacks
import com.abcccc.maimaiqueue.player.app.ui.CreationScreen
import com.abcccc.maimaiqueue.player.app.ui.OnlineJoinCallbacks
import com.abcccc.maimaiqueue.player.app.ui.OnlineJoinScreen
import com.abcccc.maimaiqueue.player.app.ui.BackgroundRunningSheet
import com.abcccc.maimaiqueue.player.app.ui.JoinChooserSheet
import com.abcccc.maimaiqueue.player.app.ui.LocalTesting
import com.abcccc.maimaiqueue.player.app.ui.ScanJoinCallbacks
import com.abcccc.maimaiqueue.player.app.ui.ScanJoinScreen
import com.abcccc.maimaiqueue.player.app.ui.ScanSheetCallbacks
import com.abcccc.maimaiqueue.player.app.ui.ScanSheetView
import com.abcccc.maimaiqueue.player.app.data.VenueScreenData
import com.abcccc.maimaiqueue.OperationIcon
import com.abcccc.maimaiqueue.player.QueueActionMode
import com.abcccc.maimaiqueue.player.app.ui.ownActionUnavailableReason
import com.abcccc.maimaiqueue.player.app.reminders.NotificationTap
import com.abcccc.maimaiqueue.player.app.reminders.NotificationTaps
import com.abcccc.maimaiqueue.player.app.reminders.ReminderService
import com.abcccc.maimaiqueue.player.app.ui.AppState
import com.abcccc.maimaiqueue.player.app.ui.AppTab
import com.abcccc.maimaiqueue.player.app.ui.AppSheet
import com.abcccc.maimaiqueue.player.app.ui.AppTabBar
import com.abcccc.maimaiqueue.player.app.ui.ProfileCallbacks
import com.abcccc.maimaiqueue.player.app.ui.ProfileTab
import com.abcccc.maimaiqueue.player.app.ui.SheetPrimary
import com.abcccc.maimaiqueue.player.app.ui.SheetText
import com.abcccc.maimaiqueue.player.app.ui.SheetTextButton
import com.abcccc.maimaiqueue.player.app.ui.SheetTitle
import com.abcccc.maimaiqueue.player.app.ui.BannerKind
import com.abcccc.maimaiqueue.player.app.ui.OwnActionSheets
import com.abcccc.maimaiqueue.player.app.ui.OwnSheet
import com.abcccc.maimaiqueue.player.app.ui.LoginScreen
import com.abcccc.maimaiqueue.player.app.ui.LogsTab
import com.abcccc.maimaiqueue.player.app.ui.PageGutter
import com.abcccc.maimaiqueue.player.app.ui.QueueStatusTab
import com.abcccc.maimaiqueue.player.app.ui.QueueView
import com.abcccc.maimaiqueue.player.app.ui.ScanScreen
import com.abcccc.maimaiqueue.player.app.ui.Screen
import com.abcccc.maimaiqueue.player.app.ui.TabPageHeader
import com.abcccc.maimaiqueue.player.app.ui.VenueAddressScreen
import com.abcccc.maimaiqueue.player.app.ui.WelcomeScreen
import com.abcccc.maimaiqueue.ui.theme.MaimaiQueueTheme
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

/**
 * How much smaller the phone's text is than the terminal's sizes: 92 % (maintainer 2026-11-29),
 * then 86 % (2026-11-30: “移动端的文字字体小一点……说过了移动端美观为主，默认字号小一点，不要太挤”).
 */
const val PHONE_TEXT_SCALE = 0.86f

/** How long a notification button's sheet waits for the queue to show the player's registration. */
private const val NOTIFICATION_ACTION_WAIT_MS = 15_000L

/** The app's only activity: the pages of design 二, the four tabs, and the sheets over them. */
class MainActivity : ComponentActivity() {
    /**
     * Debug builds only: a link handed over as if the camera had read it
     * (`am start ... --es debug_scanned_text <link>`), for testing on an emulator without a camera picture.
     */
    private val debugScannedText = mutableStateOf<String?>(null)

    /** A tap in the notification bar (design 4.4), handed to [AppState.openFromNotification]. */
    private val notificationTap = mutableStateOf<NotificationTap?>(null)

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (BuildConfig.DEBUG) intent.getStringExtra(DEBUG_SCANNED_TEXT)?.let { debugScannedText.value = it }
        NotificationTaps.read(intent)?.let { notificationTap.value = it }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (BuildConfig.DEBUG) intent?.getStringExtra(DEBUG_SCANNED_TEXT)?.let { debugScannedText.value = it }
        // Not again when the activity is only recreated (a rotation, a return after the system closed it).
        if (savedInstanceState == null) NotificationTaps.read(intent)?.let { notificationTap.value = it }
        enableEdgeToEdge()
        setContent {
            // Always light (design 1.1): colours carry states and have no dark version yet.
            MaimaiQueueTheme(darkTheme = false, dynamicColor = false) {
                // Text a little smaller than the terminal's sizes, for looks on a phone (maintainer,
                // 2026-11-29: “手机端的字体可以稍微小一点点，以美观为主”). The player's own font
                // size setting still applies on top.
                val density = LocalDensity.current
                CompositionLocalProvider(
                    LocalDensity provides Density(density.density, density.fontScale * PHONE_TEXT_SCALE)
                ) {
                    val context = LocalContext.current
                    val state = remember { AppState(context) }
                    val scanned = debugScannedText.value
                    LaunchedEffect(scanned) {
                        if (scanned != null) {
                            debugScannedText.value = null
                            if (state.screen !is Screen.Scan) state.screen = Screen.Scan(state.screen)
                            state.handleScannedText(scanned)
                        }
                    }
                    val tap = notificationTap.value
                    LaunchedEffect(tap) {
                        if (tap != null) {
                            notificationTap.value = null
                            state.openFromNotification(tap.action, tap.scan)
                        }
                    }
                    val testing by remember(state.repository) {
                        (state.repository?.state ?: MutableStateFlow(VenueScreenData()))
                            .map { it.snapshot?.fields?.testData == true }
                            .distinctUntilChanged()
                    }.collectAsState(false)
                    CompositionLocalProvider(LocalTesting provides testing) {
                        PlayerApp(state)
                    }
                }
            }
        }
    }

    private companion object {
        const val DEBUG_SCANNED_TEXT = "debug_scanned_text"
    }
}

@Composable
private fun PlayerApp(state: AppState) {
    when (val screen = state.screen) {
        Screen.Welcome -> WelcomeScreen(
            onScan = { state.screen = Screen.Scan(Screen.Welcome) },
            onEnterAddress = { state.screen = Screen.VenueAddress }
        )
        Screen.VenueAddress -> {
            BackHandler { state.screen = if (state.venue == null) Screen.Welcome else Screen.Main }
            VenueAddressScreen(state, onBack = { state.screen = if (state.venue == null) Screen.Welcome else Screen.Main })
        }
        Screen.Login -> {
            val leave = {
                state.forgetLinkAfterSignIn()
                state.screen = if (state.venue == null) Screen.Welcome else Screen.Main
            }
            BackHandler(onBack = leave)
            LoginScreen(state, onBack = leave, onScan = { state.screen = Screen.Scan(Screen.Login) })
        }
        is Screen.Scan -> {
            val context = LocalContext.current
            val leave = { state.leaveScan(screen.returnTo) }
            BackHandler(onBack = leave)
            ScanScreen(
                onBack = leave,
                onText = state::handleScannedText,
                rescanKey = state.scanRescan,
                reading = state.scanReading,
                // Not before a venue and the app itself are there (S1, S3).
                tabBar = if (screen.returnTo == Screen.Main) {
                    { AppTabBar(AppTab.SCAN) { tab -> if (tab != AppTab.SCAN) state.leaveScan(Screen.Main, tab) } }
                } else {
                    null
                },
                sheet = {
                    state.scanSheet?.let { sheet ->
                        ScanSheetView(
                            sheet,
                            ScanSheetCallbacks(
                                onSwitchVenue = state::switchVenue,
                                onSignIn = state::signInFor,
                                onOpenInBrowser = { signInFirst ->
                                    state.closeScanSheet(rescan = false)
                                    runCatching {
                                        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(signInFirst.link.link)))
                                    }
                                },
                                onClose = state::closeScanSheet
                            )
                        )
                    }
                }
            )
        }
        Screen.ScanJoin -> ScanJoinRoute(state)
        Screen.OnlineJoin -> OnlineJoinRoute(state)
        Screen.AccountBinding -> {
            val binding = state.binding
            if (binding == null) {
                LaunchedEffect(Unit) { state.screen = Screen.Main }
            } else {
                BackHandler(onBack = state::leaveAccountFlow)
                BindingScreen(binding, state.signedInNickname(), onBack = state::leaveAccountFlow, onSubmit = state::submitBinding)
            }
        }
        Screen.Profile -> ProfileRoute(state)
        Screen.VenueSystem -> {
            val repository = state.repository
            val data by (repository?.state ?: remember { kotlinx.coroutines.flow.MutableStateFlow(VenueScreenData()) }).collectAsState()
            val leave = {
                state.screen = Screen.Main
            }
            BackHandler(onBack = leave)
            VenueSystemScreen(
                state.venueSystem,
                data,
                state.savedVenues(),
                state.venue,
                onBack = leave,
                onSwitch = state::switchToVenue,
                onAdd = {
                    state.address = ""
                    state.addressError = ""
                    state.screen = Screen.VenueAddress
                },
                onRetry = state::openVenueSystem
            )
        }
        Screen.ProfileCreation -> {
            val creation = state.creation
            if (creation == null) {
                LaunchedEffect(Unit) { state.screen = Screen.Main }
            } else {
                CreationScreen(
                    creation,
                    state.signedInNickname(),
                    CreationCallbacks(onLeave = state::leaveAccountFlow, onSubmit = state::submitCreation, onReopen = state::reopenCreation)
                )
            }
        }
        Screen.Main -> MainTabs(state)
    }
}

/** P2–P6 and P8 over the current account. */
@Composable
private fun ProfileRoute(state: AppState) {
    val page = state.profilePage
    if (page == null) {
        LaunchedEffect(Unit) { state.screen = Screen.Main }
        return
    }
    val context = LocalContext.current
    val repository = state.repository
    val data by (repository?.state ?: remember { kotlinx.coroutines.flow.MutableStateFlow(VenueScreenData()) }).collectAsState()
    // The permission and the battery setting are read again whenever the page comes back from the settings.
    var resumed by remember { mutableLongStateOf(0L) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) { resumed = System.nanoTime() }
    }
    val notificationsAllowed = remember(resumed) { ReminderService.canNotify(context) }
    val backgroundAllowed = remember(resumed) {
        (context.getSystemService(android.content.Context.POWER_SERVICE) as android.os.PowerManager)
            .isIgnoringBatteryOptimizations(context.packageName)
    }
    state.venue?.origin?.let(AppUpdater::bind)
    BackHandler(onBack = state::leaveProfilePage)
    ProfilePageScreen(
        page,
        data.account?.profile,
        state.venue?.name.orEmpty(),
        state.notificationsError,
        state.remindersShown(notificationsAllowed),
        state.remindersErrorShown(notificationsAllowed),
        notificationsAllowed,
        backgroundAllowed,
        ProfilePageCallbacks(
            onBack = state::leaveProfilePage,
            onSave = state::saveProfilePage,
            onNotification = state::setNotification,
            onReminders = { enabled -> state.setReminders(enabled, ReminderService.canNotify(context)) },
            onSystemSettings = {
                runCatching {
                    context.startActivity(
                        Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
                    )
                }
            },
            onBackgroundExplanation = { state.backgroundExplanationVisible = true },
            onUpdate = { state.api()?.let { AppUpdater.act(context, it) } }
        )
    )
    if (state.backgroundExplanationVisible) {
        BackgroundRunningSheet(
            onSettings = {
                state.backgroundExplanationVisible = false
                runCatching {
                    context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${context.packageName}")))
                }
            },
            onClose = { state.backgroundExplanationVisible = false }
        )
    }
}

/** J4 and J4-a over the current venue's data. */
@Composable
private fun OnlineJoinRoute(state: AppState) {
    val join = state.onlineJoin
    if (join == null) {
        LaunchedEffect(Unit) { state.screen = Screen.Main }
        return
    }
    val context = LocalContext.current
    val repository = state.repository
    val data by (repository?.state ?: remember { kotlinx.coroutines.flow.MutableStateFlow(VenueScreenData()) }).collectAsState()
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    // The machines' counts and waits stay current while the player decides.
    LaunchedEffect(repository) {
        if (repository == null) return@LaunchedEffect
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) { repository.poll(this) }
    }
    val view = remember(data, state.signedIn) {
        QueueView(data, System.currentTimeMillis(), state.signedIn, state.venue?.name.orEmpty(), data.newRegistrationWaits)
    }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        state.reminderPermissionAnswered(granted)
    }
    val leave = {
        state.leaveJoin(
            canNotify = ReminderService.canNotify(context),
            askPermission = if (android.os.Build.VERSION.SDK_INT >= 33) {
                { permission.launch(android.Manifest.permission.POST_NOTIFICATIONS) }
            } else {
                null
            }
        )
    }
    BackHandler {
        when (join.state.step) {
            OnlineJoinStep.PENDING -> state.onlineJoinInBackground()
            OnlineJoinStep.LOOKUP, OnlineJoinStep.CONFIRM -> state.backFromOnlineJoin()
            else -> leave()
        }
    }
    OnlineJoinScreen(
        join,
        view,
        OnlineJoinCallbacks(
            onBack = state::backFromOnlineJoin,
            onOther = { state.openOnlineJoin(OnlineJoinAudience.OTHER) },
            onRetry = state::retryOnlineJoin,
            onBackground = state::onlineJoinInBackground,
            onLeave = leave
        )
    )
}

/** J1–J3-a over the current venue's data (for the machine's counts and the new position). */
@Composable
private fun ScanJoinRoute(state: AppState) {
    val join = state.scanJoin
    if (join == null) {
        LaunchedEffect(Unit) { state.screen = Screen.Main }
        return
    }
    val context = LocalContext.current
    val repository = state.repository
    val data by (repository?.state ?: remember { kotlinx.coroutines.flow.MutableStateFlow(VenueScreenData()) }).collectAsState()
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val step = join.state.step
    // J3 draws the new position once the terminal's next sync shows it.
    LaunchedEffect(repository, step == ScanStep.SUCCESS) {
        if (repository == null || step != ScanStep.SUCCESS) return@LaunchedEffect
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) { repository.poll(this) }
    }
    val view = remember(data, state.signedIn) {
        QueueView(data, System.currentTimeMillis(), state.signedIn, state.venue?.name.orEmpty(), data.newRegistrationWaits)
    }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        state.reminderPermissionAnswered(granted)
    }
    val leave = {
        state.leaveJoin(
            canNotify = ReminderService.canNotify(context),
            askPermission = if (android.os.Build.VERSION.SDK_INT >= 33) {
                { permission.launch(android.Manifest.permission.POST_NOTIFICATIONS) }
            } else {
                null
            }
        )
    }
    BackHandler {
        when (step) {
            ScanStep.SUBMITTING, ScanStep.PENDING -> state.scanJoinInBackground()
            ScanStep.CONFIRM, ScanStep.COMPLETE -> state.backFromScanJoin()
            else -> leave()
        }
    }
    ScanJoinScreen(
        join,
        view,
        ScanJoinCallbacks(
            onBack = state::backFromScanJoin,
            onSubmit = state::submitScanJoin,
            onContinueCompletion = state::continueScanCompletion,
            onBackground = state::scanJoinInBackground,
            onRetryOpen = state::retryScanJoin,
            onResend = state::resendScanJoin,
            onRetryResult = state::retryScanResult,
            onConfirmClosing = state::confirmScanClosing,
            onLeave = leave,
            onChooseMachine = state::chooseScanMachine
        )
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MainTabs(state: AppState) {
    val repository = state.repository
    val data by (repository?.state ?: remember { kotlinx.coroutines.flow.MutableStateFlow(VenueScreenData()) }).collectAsState()
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var refreshing by remember { mutableStateOf(false) }
    var nowMillis by remember { mutableLongStateOf(System.currentTimeMillis()) }
    var selectedGroupId by remember { mutableStateOf<String?>(null) }
    var joinChooserVisible by remember { mutableStateOf(false) }
    var detailSheet by remember { mutableStateOf<DetailSheet?>(null) }
    val detailLog = remember { RegistrationLogState() }

    // Read every 10 seconds while the app is in front (design 3.1); the clock of the page moves
    // with each minute only, so the page is not drawn again every second (design 10.3).
    LaunchedEffect(repository, lifecycle) {
        repository ?: return@LaunchedEffect
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            // A newer app shows as a blue dot on 应用详情 and opens 发现新版本 (design 4.8).
            state.venue?.origin?.let(AppUpdater::bind)
            state.api()?.let(AppUpdater::checkQuietly)
            launch {
                while (true) {
                    nowMillis = System.currentTimeMillis()
                    delay(60_000L - nowMillis % 60_000L)
                }
            }
            repository.poll(this)
        }
    }
    // Reminders start once the player has a registration and the app is in front (design 3.5), and
    // at every return to the app: they stop when a registration ends, and a page that was not read
    // meanwhile goes straight from that registration to the next one.
    val registrationIds = data.accountQueue?.registrations.orEmpty().map { it.registrationId }
    LaunchedEffect(registrationIds, lifecycle) {
        if (registrationIds.isEmpty()) return@LaunchedEffect
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            if (context.appGraph.preferences.remindersEnabled && ReminderService.canNotify(context)) {
                ReminderService.start(context)
            }
        }
    }
    // Read again whenever the app comes back from the system's question or settings.
    var resumed by remember { mutableLongStateOf(0L) }
    LaunchedEffect(lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) { resumed = System.nanoTime() }
    }
    val notificationsAllowed = remember(resumed) { ReminderService.canNotify(context) }
    // 发现新版本 (P9, design 4.8): over the main tabs only, once another sheet or the system's
    // question has closed; a build closed with 暂不更新 is not offered again.
    val foundUpdate = AppUpdater.update
    val updatePromptOpen = state.tab != AppTab.SCAN && MobileUpdatePrompt.shouldOpen(
        update = foundUpdate,
        downloadStarted = AppUpdater.busy || AppUpdater.apk != null,
        declinedVersionCode = state.declinedUpdateVersionCode,
        offeredVersionCode = AppUpdater.offeredVersionCode,
        otherWindowOpen = state.signOutVisible || state.backgroundExplanationVisible || state.askingToNotify ||
            joinChooserVisible || detailSheet != null || state.ownActions.sheet != null ||
            state.ownActions.explanation != null
    )
    val updatePromptShown by rememberUpdatedState(updatePromptOpen)
    // A registration made at the terminal: J3 has not asked whether the app may post notifications.
    // Not over 发现新版本: the question comes at the next return to the app.
    val askToNotify = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
        state::askToNotifyAnswered
    )
    LaunchedEffect(registrationIds.isNotEmpty(), lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            if (!updatePromptShown) state.askToNotify(ReminderService.canNotify(context), canAsk = android.os.Build.VERSION.SDK_INT >= 33) {
                askToNotify.launch(android.Manifest.permission.POST_NOTIFICATIONS)
            }
        }
    }
    // One light vibration when the terminal has done what the player asked (design 1.5).
    val hostView = LocalView.current
    LaunchedEffect(state.ownActions.banner?.id) {
        if (state.ownActions.banner?.kind == BannerKind.SUCCESS) {
            hostView.performHapticFeedback(
                if (android.os.Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.CONFIRM else HapticFeedbackConstants.VIRTUAL_KEY
            )
        }
    }
    val notificationPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        state.setReminders(true, granted)
        // Refused: P5 shows the permission and leads to the system settings.
        if (!granted) state.openProfilePage(ProfilePage.REMINDERS)
    }
    val avatarPicker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        val type = context.contentResolver.getType(uri) ?: "image/jpeg"
        val bytes = runCatching {
            context.contentResolver.openInputStream(uri)?.use { it.readBytes() }
        }.getOrNull()
        if (bytes != null && bytes.size <= 8 * 1024 * 1024) state.uploadAvatar(bytes, type)
    }
    if (state.signOutVisible) {
        AppSheet(onDismiss = { state.signOutVisible = false }) {
            SheetTitle("退出登录？")
            SheetText("退出后，这台手机不再显示本人的登记，排队提醒随之停止；玩家资料和登记不受影响。")
            SheetPrimary("退出登录", danger = true, onClick = state::signOut)
            SheetTextButton("取消") { state.signOutVisible = false }
        }
    }
    if (state.backgroundExplanationVisible) {
        BackgroundRunningSheet(
            onSettings = {
                state.backgroundExplanationVisible = false
                runCatching {
                    context.startActivity(
                        Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${context.packageName}"))
                    )
                }
            },
            onClose = { state.backgroundExplanationVisible = false }
        )
    }
    if (updatePromptOpen && foundUpdate != null) {
        UpdatePromptSheet(
            foundUpdate,
            MobileUpdatePrompt.registrationText(registrationIds.isNotEmpty(), state.remindersShown(notificationsAllowed)),
            onDownload = { state.downloadUpdate(context) },
            onLater = { state.declineUpdate(foundUpdate) }
        )
    }
    if (state.tab == AppTab.SCAN) {
        state.tab = AppTab.QUEUE
        state.screen = Screen.Scan(Screen.Main)
        return
    }
    Column(Modifier.fillMaxSize().background(PageBackground)) {
        Box(Modifier.weight(1f).statusBarsPadding()) {
            PullToRefreshBox(
                isRefreshing = refreshing,
                onRefresh = {
                    scope.launch {
                        refreshing = true
                        repository?.refresh()
                        if (state.tab == AppTab.LOGS) {
                            state.api()?.let { state.logs.load(it, repository?.state?.value?.snapshot?.fields?.queueId, reset = true) }
                        }
                        refreshing = false
                    }
                }
            ) {
                Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = PageGutter)) {
                    when (state.tab) {
                        AppTab.QUEUE -> {
                            val view = remember(data, nowMillis, state.signedIn) {
                                QueueView(data, nowMillis, state.signedIn, state.venue?.name.orEmpty(), data.newRegistrationWaits)
                            }
                            val own = state.ownActions
                            // The notification's second button (design 4.4): 延后游玩 opens its
                            // choices as the round button does; for the cancels, which the round
                            // button sends at once, the registration's menu opens instead, so that
                            // nothing is sent before the player taps it in the app.
                            val ownId = view.resolution.location?.registration?.registrationId
                            LaunchedEffect(state.notificationAction, ownId) {
                                val action = state.notificationAction ?: return@LaunchedEffect
                                if (ownId == null) {
                                    // Not shown yet (the first reading after opening), or ended meanwhile.
                                    delay(NOTIFICATION_ACTION_WAIT_MS)
                                    state.notificationAction = null
                                    return@LaunchedEffect
                                }
                                state.notificationAction = null
                                if (own.running) return@LaunchedEffect
                                detailSheet = null
                                if (action == QueueActionMode.POSTPONE) {
                                    val why = ownActionUnavailableReason(view, action)
                                    if (why.isEmpty()) own.open(action, view) else own.explain("延后游玩", why, OperationIcon.POSTPONE)
                                } else {
                                    own.sheet = OwnSheet.Menu
                                }
                            }
                            QueueStatusTab(
                                view = view,
                                onSignIn = { state.screen = Screen.Login },
                                onJoin = { joinChooserVisible = true },
                                onVenue = state::openVenueSystem,
                                onOwnAction = { mode -> own.open(mode, view) },
                                onExplain = { title, reason, icon -> own.explain(title, reason, icon) },
                                onOpenOwn = { own.sheet = OwnSheet.Menu },
                                banner = own.banner,
                                onCloseBanner = { own.banner = null },
                                onRegistration = { _, registration ->
                                    if (registration.registrationId == view.resolution.location?.registration?.registrationId) {
                                        own.sheet = OwnSheet.Menu
                                    } else {
                                        // Q4: another player's registration, details only.
                                        registration.registrationId?.let { detailSheet = DetailSheet.Registration(it) }
                                    }
                                },
                                onMachine = { machine -> detailSheet = DetailSheet.Machine(machine.id) },
                                onPosition = { machine, index -> detailSheet = DetailSheet.Position(machine.id, index) },
                                selectedGroupId = selectedGroupId,
                                onSelectGroup = { selectedGroupId = it },
                                onScanCheckIn = { state.screen = Screen.Scan(Screen.Main) }
                            )
                            OwnActionSheets(own, view, onLog = { own.openLog(view) })
                            detailSheet?.let { sheet ->
                                DetailSheetView(
                                    sheet,
                                    view,
                                    detailLog,
                                    onLoadLog = { id, reset ->
                                        scope.launch { state.api()?.let { detailLog.load(it, data.snapshot?.fields?.queueId, id, reset) } }
                                    },
                                    onOpen = { detailSheet = it },
                                    onOwn = {
                                        detailSheet = null
                                        own.sheet = OwnSheet.Menu
                                    }
                                )
                            }
                            if (joinChooserVisible) {
                                JoinChooserSheet(
                                    view,
                                    onScan = {
                                        joinChooserVisible = false
                                        state.screen = Screen.Scan(Screen.Main)
                                    },
                                    onOnline = {
                                        joinChooserVisible = false
                                        state.openOnlineJoin()
                                    },
                                    onClose = { joinChooserVisible = false }
                                )
                            }
                        }
                        AppTab.LOGS -> {
                            val queueId = data.snapshot?.fields?.queueId
                            val api = state.api()
                            LaunchedEffect(queueId) { if (api != null) state.logs.load(api, queueId, reset = true) }
                            LogsTab(
                                state = state.logs,
                                machines = data.snapshot?.machines.orEmpty(),
                                ownRegistrationIds = data.accountQueue?.registrations.orEmpty().map { it.registrationId }.toSet(),
                                onRetry = { scope.launch { api?.let { state.logs.load(it, queueId, reset = true) } } },
                                onMore = { scope.launch { api?.let { state.logs.load(it, queueId, reset = false) } } }
                            )
                        }
                        AppTab.PROFILE -> ProfileTab(
                            account = data.account,
                            venueName = state.venue?.name.orEmpty(),
                            remindersEnabled = state.remindersShown(notificationsAllowed),
                            remindersError = state.remindersErrorShown(notificationsAllowed),
                            privacyError = state.privacyError,
                            updateAvailable = AppUpdater.update != null && AppUpdater.apk == null,
                            banner = state.profileBanner,
                            onCloseBanner = { state.profileBanner = null },
                            callbacks = ProfileCallbacks(
                                onSignIn = { state.screen = Screen.Login },
                                onEditRow = { row ->
                                    state.openProfilePage(
                                        when (row) {
                                            ProfileRow.NICKNAME_GENDER -> ProfilePage.NICKNAME_GENDER
                                            ProfileRow.QQ -> ProfilePage.QQ
                                            ProfileRow.DEFAULT_PREFERENCE -> ProfilePage.PREFERENCE
                                            ProfileRow.NOTIFICATIONS -> ProfilePage.NOTIFICATIONS
                                        }
                                    )
                                },
                                onRemindersChange = { enabled ->
                                    if (enabled && !ReminderService.canNotify(context) && android.os.Build.VERSION.SDK_INT >= 33) {
                                        notificationPermission.launch(android.Manifest.permission.POST_NOTIFICATIONS)
                                    } else {
                                        state.setReminders(enabled, ReminderService.canNotify(context))
                                        if (enabled && !ReminderService.canNotify(context)) state.openProfilePage(ProfilePage.REMINDERS)
                                    }
                                },
                                onPrivacyChange = state::setPrivacy,
                                onChangePassword = { state.openProfilePage(ProfilePage.PASSWORD) },
                                onSignOut = { state.signOutVisible = true },
                                onVenue = state::openVenueSystem,
                                onAppDetails = { state.openProfilePage(ProfilePage.APP_DETAILS) },
                                onAvatar = {
                                    avatarPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                                }
                            )
                        )
                        AppTab.SCAN -> Unit
                    }
                }
            }
        }
        AppTabBar(state.tab) { tab -> state.tab = tab }
    }
}
