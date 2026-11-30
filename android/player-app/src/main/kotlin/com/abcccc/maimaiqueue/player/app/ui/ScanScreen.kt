package com.abcccc.maimaiqueue.player.app.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.SurfaceTexture
import android.net.Uri
import android.provider.Settings
import android.view.TextureView
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalTextStyle
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shadow
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import com.abcccc.maimaiqueue.SystemBlue
import com.abcccc.maimaiqueue.Text
import com.abcccc.maimaiqueue.player.app.scan.CameraQrScanner
import kotlinx.coroutines.delay

// 扫码 (design 2.5 and 3.7, mockup C1, C1-a, C1-b): the camera full screen, the viewfinder, two lines
// under it and 打开手电筒. What a code leads to is decided by [onText].

private const val SCAN_TITLE = "扫描现场终端上的二维码"
private const val SCAN_HINT = "加入排队、签到、绑定玩家账户和创建玩家账户时，现场终端会显示二维码。"
private const val SCAN_READING_TITLE = "已识别二维码"
private const val SCAN_READING_TEXT = "正在读取，请稍候。"
private const val SCAN_UNREADABLE = "无法识别这张二维码。请扫描现场终端上显示的二维码。"

/**
 * [onText] gets every text read and says whether it was one of the terminal's codes; a code that
 * is not shows 无法识别 for 3 seconds without a dialog (C1-b), and scanning goes on.
 */
@Composable
fun ScanScreen(
    onBack: () -> Unit,
    onText: (String) -> Boolean,
    rescanKey: Int = 0,
    /** A code has been read and what it leads to is on its way: a loading page, not the camera. */
    reading: Boolean = false,
    /** The app's tabs, where the page was opened inside the app. */
    tabBar: (@Composable () -> Unit)? = null,
    sheet: @Composable () -> Unit = {}
) {
    Column(Modifier.fillMaxSize()) {
        Box(Modifier.weight(1f)) {
            if (reading) {
                WaitingLayout(SCAN_READING_TITLE, SCAN_READING_TEXT, onBack = onBack, onBackground = null)
            } else {
                ScanCamera(onBack, onText, rescanKey, aboveTabBar = tabBar != null)
            }
        }
        tabBar?.invoke()
    }
    sheet()
}

@Composable
private fun ScanCamera(onBack: () -> Unit, onText: (String) -> Boolean, rescanKey: Int, aboveTabBar: Boolean) {
    val context = LocalContext.current
    var granted by remember {
        mutableStateOf(ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED)
    }
    var asked by remember { mutableStateOf(false) }
    val request = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { result ->
        granted = result
        asked = true
    }
    LaunchedEffect(Unit) { if (!granted) request.launch(Manifest.permission.CAMERA) }
    Box(Modifier.fillMaxSize().background(Color(0xFF1C1C1E))) {
        if (granted) {
            CameraPage(onText, rescanKey, aboveTabBar)
        } else if (asked) {
            // C1-a
            Column(Modifier.fillMaxSize().padding(horizontal = 24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Spacer(Modifier.height(330.dp))
                Text("需要使用相机扫码", color = Color.White, fontSize = 20.sp, fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center)
                Text(
                    "请在系统设置中允许 maimai Q 使用相机。",
                    color = Color.White.copy(alpha = .75f),
                    fontSize = 13.sp,
                    lineHeight = 19.sp,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.padding(top = 12.dp)
                )
                Box(Modifier.padding(top = 36.dp, start = 66.dp, end = 66.dp)) {
                    BarButton("前往系统设置", onClick = {
                        context.startActivity(
                            Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${context.packageName}"))
                        )
                    })
                }
            }
        }
        Row(
            Modifier.statusBarsPadding().padding(start = 16.dp, top = 3.dp).height(44.dp).clip(RoundedCornerShape(10.dp))
                .clickable(onClick = onBack).padding(end = 8.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = null, tint = Color.White, modifier = Modifier.size(20.dp))
            Spacer(Modifier.width(2.dp))
            Text("返回", color = Color.White, fontSize = 15.sp, fontWeight = FontWeight.Medium, style = overCamera())
        }
    }
}

/** What the sheets over the camera do. */
class ScanSheetCallbacks(
    val onSwitchVenue: (ScanSheet.OtherVenue) -> Unit,
    val onSignIn: (ScanSheet.SignInFirst) -> Unit,
    val onOpenInBrowser: (ScanSheet.SignInFirst) -> Unit,
    val onClose: (rescan: Boolean) -> Unit
)

/** C2, C2-a and C2-c (mockup 五), and the sheet for a venue that does not answer. */
@Composable
fun ScanSheetView(sheet: ScanSheet, callbacks: ScanSheetCallbacks) {
    AppSheet(onDismiss = { callbacks.onClose(false) }) {
        when (sheet) {
            is ScanSheet.OtherVenue -> {
                SheetTitle("这张二维码来自另一机厅")
                val venue = sheet.venue.name.takeIf(String::isNotEmpty)?.let { "“$it”" } ?: "这个机厅"
                SheetText("${venue}的现场终端显示了这张二维码。切换后，移动端将显示这个机厅的排队状态。")
                SheetPrimary("切换到这个机厅", onClick = { callbacks.onSwitchVenue(sheet) })
                SheetTextButton("取消") { callbacks.onClose(false) }
            }
            is ScanSheet.Ended -> {
                SheetTitle("无法继续移动设备登记")
                SheetText(MOBILE_REGISTRATION_ENDED)
                SheetPrimary("重新扫码", onClick = { callbacks.onClose(true) })
                SheetTextButton("关闭") { callbacks.onClose(false) }
            }
            is ScanSheet.SignInFirst -> {
                SheetTitle("使用移动设备登记")
                SheetText("登录后，移动端会直接使用本人的玩家资料。也可以在浏览器中打开，从玩家资料库中选择。")
                SheetPrimary("登录后继续", onClick = { callbacks.onSignIn(sheet) })
                Spacer(Modifier.height(8.dp))
                BarButton("在浏览器中打开", onClick = { callbacks.onOpenInBrowser(sheet) }, secondary = true)
                SheetTextButton("取消") { callbacks.onClose(false) }
            }
            ScanSheet.Unreachable -> {
                SheetTitle("暂时无法连接这个机厅")
                SheetText("请稍后重新扫码。")
                SheetPrimary("重新扫码", onClick = { callbacks.onClose(true) })
                SheetTextButton("关闭") { callbacks.onClose(false) }
            }
            // C2-a for the codes of 绑定玩家账户 and 创建玩家账户 (mockup note: their own sentences).
            is ScanSheet.Failed -> {
                SheetTitle(sheet.title)
                SheetText(sheet.text)
                SheetPrimary("重新扫码", onClick = { callbacks.onClose(true) })
                SheetTextButton("关闭") { callbacks.onClose(false) }
            }
        }
    }
}

@Composable
private fun CameraPage(onText: (String) -> Boolean, rescanKey: Int, aboveTabBar: Boolean) {
    val context = LocalContext.current
    var unreadable by remember { mutableStateOf(false) }
    var lastText by remember { mutableStateOf<String?>(null) }
    // 重新扫码: the code last read may be read again.
    LaunchedEffect(rescanKey) { lastText = null }
    var torch by remember { mutableStateOf(false) }
    val scanner = remember {
        CameraQrScanner(
            context,
            onText = { text -> if (text != lastText) lastText = text },
            onError = { }
        )
    }
    LaunchedEffect(lastText) {
        val text = lastText ?: return@LaunchedEffect
        if (!onText(text)) {
            unreadable = true
            delay(3_000)
            unreadable = false
            lastText = null
        }
    }
    DisposableEffect(Unit) { onDispose { scanner.stop() } }
    val bottomInset = if (aboveTabBar) Modifier else Modifier.navigationBarsPadding()
    BoxWithConstraints(Modifier.fillMaxSize()) {
        // The viewfinder as in the mockup (210 from the top), higher where the page is short.
        val viewfinderTop = ((maxHeight - 250.dp - 190.dp) / 2).coerceIn(76.dp, 210.dp)
        AndroidView(
            factory = { viewContext ->
                TextureView(viewContext).apply {
                    surfaceTextureListener = object : TextureView.SurfaceTextureListener {
                        override fun onSurfaceTextureAvailable(surface: SurfaceTexture, width: Int, height: Int) {
                            scanner.start(surface)
                            fillKeepingProportions(scanner.previewSize)
                        }
                        override fun onSurfaceTextureSizeChanged(surface: SurfaceTexture, width: Int, height: Int) =
                            fillKeepingProportions(scanner.previewSize)
                        override fun onSurfaceTextureDestroyed(surface: SurfaceTexture): Boolean {
                            scanner.stop()
                            return true
                        }
                        override fun onSurfaceTextureUpdated(surface: SurfaceTexture) = Unit
                    }
                }
            },
            modifier = Modifier.fillMaxSize()
        )
        // U37: the camera image may be bright (a white wall, a lamp). Dark fades behind 返回 (with the
        // status bar) and 打开手电筒, and a soft shadow on every text over the image.
        Box(
            Modifier.fillMaxWidth().background(Brush.verticalGradient(listOf(Color.Black.copy(alpha = .45f), Color.Transparent)))
                .statusBarsPadding().height(88.dp)
        )
        Box(
            Modifier.align(Alignment.BottomCenter).fillMaxWidth()
                .background(Brush.verticalGradient(listOf(Color.Transparent, Color.Black.copy(alpha = .45f))))
                .then(bottomInset).height(150.dp)
        )
        Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally) {
            Spacer(Modifier.height(viewfinderTop))
            Viewfinder()
            Spacer(Modifier.height(20.dp))
            // The two lines on a translucent dark backing: a shadow alone is not enough over white or green.
            Column(
                Modifier.padding(horizontal = 20.dp).clip(RoundedCornerShape(14.dp))
                    .background(Color.Black.copy(alpha = .45f)).padding(horizontal = 16.dp, vertical = 10.dp),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Text(
                    SCAN_TITLE,
                    color = Color.White,
                    fontSize = 17.sp,
                    fontWeight = FontWeight.SemiBold,
                    lineHeight = 22.sp,
                    textAlign = TextAlign.Center,
                    style = overCamera()
                )
                Text(
                    if (unreadable) SCAN_UNREADABLE else SCAN_HINT,
                    color = if (unreadable) Color(0xFFFF8A80) else Color.White.copy(alpha = .85f),
                    fontSize = 13.sp,
                    lineHeight = 19.sp,
                    fontWeight = if (unreadable) FontWeight.SemiBold else FontWeight.Normal,
                    textAlign = TextAlign.Center,
                    style = overCamera(),
                    modifier = Modifier.padding(top = 6.dp)
                )
            }
        }
        Box(Modifier.align(Alignment.BottomCenter).then(bottomInset).padding(bottom = if (aboveTabBar) 16.dp else 46.dp)) {
            Text(
                if (torch) "关闭手电筒" else "打开手电筒",
                color = Color.White,
                fontSize = 14.sp,
                fontWeight = FontWeight.Medium,
                style = overCamera(),
                modifier = Modifier.clip(RoundedCornerShape(10.dp)).clickable {
                    torch = !torch
                    scanner.setTorch(torch)
                }.padding(horizontal = 16.dp, vertical = 14.dp)
            )
        }
    }
}

/**
 * The camera's picture filling the view without being stretched (the view is taller than the
 * picture on most phones). Held upright, the picture is [size] turned: its height across.
 */
private fun TextureView.fillKeepingProportions(size: android.util.Size?) {
    if (size == null || width == 0 || height <= width) return
    val picture = size.height.toFloat() / size.width
    val view = width.toFloat() / height
    val matrix = android.graphics.Matrix()
    if (view < picture) {
        matrix.setScale(picture / view, 1f, width / 2f, height / 2f)
    } else {
        matrix.setScale(1f, view / picture, width / 2f, height / 2f)
    }
    setTransform(matrix)
}

/** Text over the camera image: a soft dark shadow, so that it can be read over a bright image (U37). */
@Composable
private fun overCamera(): TextStyle {
    val density = LocalDensity.current
    return LocalTextStyle.current.merge(
        TextStyle(
            shadow = Shadow(
                color = Color.Black.copy(alpha = .6f),
                offset = Offset(0f, with(density) { 1.dp.toPx() }),
                blurRadius = with(density) { 4.dp.toPx() }
            )
        )
    )
}

/** The viewfinder of the mockup: four white corners 36 long, 4 wide, and a blue line across. */
@Composable
private fun Viewfinder() {
    Canvas(Modifier.size(250.dp)) {
        val stroke = 4.dp.toPx()
        val arm = 36.dp.toPx()
        val radius = 14.dp.toPx()
        val half = stroke / 2
        val corners = listOf(Offset(half, half) to 0f, Offset(size.width - half, half) to 90f, Offset(size.width - half, size.height - half) to 180f, Offset(half, size.height - half) to 270f)
        corners.forEach { (corner, angle) ->
            val path = androidx.compose.ui.graphics.Path().apply {
                moveTo(0f, arm)
                lineTo(0f, radius)
                quadraticTo(0f, 0f, radius, 0f)
                lineTo(arm, 0f)
            }
            rotate(angle, pivot = corner) {
                translate(corner.x, corner.y) {
                    // A faint dark edge, so that the corners show over a white image (U37).
                    drawPath(path, Color.Black.copy(alpha = .28f), style = Stroke(stroke + 3.dp.toPx(), cap = StrokeCap.Butt))
                    drawPath(path, Color.White, style = Stroke(stroke, cap = StrokeCap.Butt))
                }
            }
        }
        val lineY = size.height * .46f
        drawRoundRect(
            brush = Brush.horizontalGradient(listOf(SystemBlue.copy(alpha = 0f), Color(0xFF4DA3FF), SystemBlue.copy(alpha = 0f))),
            topLeft = Offset(18.dp.toPx(), lineY),
            size = Size(size.width - 36.dp.toPx(), 2.dp.toPx()),
            cornerRadius = CornerRadius(1.dp.toPx())
        )
    }
}
