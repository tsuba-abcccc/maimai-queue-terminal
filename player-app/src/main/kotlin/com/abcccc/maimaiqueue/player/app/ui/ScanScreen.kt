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
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.platform.LocalContext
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
private const val SCAN_HINT = "加入排队、签到、绑定网页账户和创建玩家资料时，现场终端会显示二维码。"
private const val SCAN_UNREADABLE = "无法识别这张二维码。请扫描现场终端上显示的二维码。"

/**
 * [onText] gets every text read and says whether it was one of the terminal's codes; a code that
 * is not shows 无法识别 for 3 seconds without a dialog (C1-b), and scanning goes on.
 */
@Composable
fun ScanScreen(onBack: () -> Unit, onText: (String) -> Boolean) {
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
            CameraPage(onText)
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
            Text("返回", color = Color.White, fontSize = 15.sp, fontWeight = FontWeight.Medium)
        }
    }
}

@Composable
private fun CameraPage(onText: (String) -> Boolean) {
    val context = LocalContext.current
    var unreadable by remember { mutableStateOf(false) }
    var lastText by remember { mutableStateOf<String?>(null) }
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
    Box(Modifier.fillMaxSize()) {
        AndroidView(
            factory = { viewContext ->
                TextureView(viewContext).apply {
                    surfaceTextureListener = object : TextureView.SurfaceTextureListener {
                        override fun onSurfaceTextureAvailable(surface: SurfaceTexture, width: Int, height: Int) = scanner.start(surface)
                        override fun onSurfaceTextureSizeChanged(surface: SurfaceTexture, width: Int, height: Int) = Unit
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
        Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally) {
            Spacer(Modifier.height(210.dp))
            Viewfinder()
            Spacer(Modifier.height(28.dp))
            Text(SCAN_TITLE, color = Color.White, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, lineHeight = 22.sp, textAlign = TextAlign.Center)
            Text(
                if (unreadable) SCAN_UNREADABLE else SCAN_HINT,
                color = if (unreadable) Color(0xFFFF8A80) else Color.White.copy(alpha = .75f),
                fontSize = 13.sp,
                lineHeight = 19.sp,
                fontWeight = if (unreadable) FontWeight.SemiBold else FontWeight.Normal,
                textAlign = TextAlign.Center,
                modifier = Modifier.padding(start = 24.dp, end = 24.dp, top = 8.dp)
            )
        }
        Box(Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 46.dp)) {
            Text(
                if (torch) "关闭手电筒" else "打开手电筒",
                color = Color.White,
                fontSize = 14.sp,
                fontWeight = FontWeight.Medium,
                modifier = Modifier.clip(RoundedCornerShape(10.dp)).clickable {
                    torch = !torch
                    scanner.setTorch(torch)
                }.padding(horizontal = 16.dp, vertical = 14.dp)
            )
        }
    }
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
