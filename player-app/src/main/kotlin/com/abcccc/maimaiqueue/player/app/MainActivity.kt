package com.abcccc.maimaiqueue.player.app

import android.os.Bundle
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
import com.abcccc.maimaiqueue.player.app.data.VenueScreenData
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
import kotlinx.coroutines.launch

/** How much smaller the phone's text is than the terminal's sizes (maintainer, 2026-11-29). */
const val PHONE_TEXT_SCALE = 0.92f

/** The app's only activity: the pages of design 二, the four tabs, and the sheets over them. */
class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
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
                    PlayerApp(state)
                }
            }
        }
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
            val leave = { state.screen = if (state.venue == null) Screen.Welcome else Screen.Main }
            BackHandler(onBack = leave)
            LoginScreen(state, onBack = leave, onScan = { state.screen = Screen.Scan(Screen.Login) })
        }
        is Screen.Scan -> {
            BackHandler { state.screen = screen.returnTo }
            ScanScreen(onBack = { state.screen = screen.returnTo }, onText = state::handleScannedText)
        }
        Screen.Main -> MainTabs(state)
    }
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

    // Read every 10 seconds while the app is in front (design 3.1); the clock of the page moves
    // with each minute only, so the page is not drawn again every second (design 10.3).
    LaunchedEffect(repository, lifecycle) {
        repository ?: return@LaunchedEffect
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            launch {
                while (true) {
                    nowMillis = System.currentTimeMillis()
                    delay(60_000L - nowMillis % 60_000L)
                }
            }
            repository.poll(this)
        }
    }
    // Reminders start once the player has a registration and the app is in front (design 3.5).
    val hasRegistration = !data.accountQueue?.registrations.isNullOrEmpty()
    LaunchedEffect(hasRegistration) {
        if (hasRegistration && context.appGraph.preferences.remindersEnabled && ReminderService.canNotify(context)) {
            ReminderService.start(context)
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
                            QueueStatusTab(
                                view = view,
                                onSignIn = { state.screen = Screen.Login },
                                onJoin = { },
                                onVenue = { state.screen = Screen.VenueAddress },
                                onOwnAction = { mode -> own.open(mode, view) },
                                onExplain = { title, reason, icon -> own.explain(title, reason, icon) },
                                onOpenOwn = { own.sheet = OwnSheet.Menu },
                                banner = own.banner,
                                onCloseBanner = { own.banner = null },
                                onRegistration = { _, registration ->
                                    if (registration.registrationId == view.resolution.location?.registration?.registrationId) {
                                        own.sheet = OwnSheet.Menu
                                    }
                                },
                                onMachine = { },
                                selectedGroupId = selectedGroupId,
                                onSelectGroup = { selectedGroupId = it }
                            )
                            OwnActionSheets(own, view, onLog = { })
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
                            remindersEnabled = state.remindersEnabled,
                            remindersError = state.remindersError,
                            privacyError = state.privacyError,
                            updateAvailable = false,
                            callbacks = ProfileCallbacks(
                                onSignIn = { state.screen = Screen.Login },
                                onEditRow = { },
                                onRemindersChange = { enabled ->
                                    if (enabled && !ReminderService.canNotify(context) && android.os.Build.VERSION.SDK_INT >= 33) {
                                        notificationPermission.launch(android.Manifest.permission.POST_NOTIFICATIONS)
                                    } else {
                                        state.setReminders(enabled, ReminderService.canNotify(context))
                                    }
                                },
                                onPrivacyChange = state::setPrivacy,
                                onChangePassword = { },
                                onSignOut = { state.signOutVisible = true },
                                onVenue = { state.screen = Screen.VenueAddress },
                                onAppDetails = { },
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
