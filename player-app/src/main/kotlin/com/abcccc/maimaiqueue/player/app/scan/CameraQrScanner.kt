package com.abcccc.maimaiqueue.player.app.scan

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.ImageFormat
import android.graphics.SurfaceTexture
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.media.ImageReader
import android.os.Handler
import android.os.HandlerThread
import android.util.Size
import android.view.Surface
import java.util.concurrent.atomic.AtomicBoolean

/**
 * The camera of 扫码 (C1): the back camera's preview on [preview], and its frames read for QR
 * codes on a thread of their own, so that the screen never waits for the decoder. One frame is
 * read at a time; frames that arrive meanwhile are dropped. Plain Camera2, without extra
 * libraries (the design named CameraX; this needs nothing that is not on the phone already).
 *
 * The caller has the camera permission, calls [start] when the page shows and [stop] when it
 * leaves; [onText] is called on the decoder's thread with every text read, [onError] when the
 * camera cannot be used.
 */
class CameraQrScanner(
    private val context: Context,
    private val onText: (String) -> Unit,
    private val onError: (Exception) -> Unit
) {
    private val decoder = QrFrameDecoder()
    private var thread: HandlerThread? = null
    private var handler: Handler? = null
    private var camera: CameraDevice? = null
    private var session: CameraCaptureSession? = null
    private var reader: ImageReader? = null
    private val decoding = AtomicBoolean(false)
    @Volatile private var torch = false
    private var request: CaptureRequest.Builder? = null

    /** The preview size chosen, for the page to keep the picture's proportions. */
    var previewSize: Size? = null
        private set

    @SuppressLint("MissingPermission")
    fun start(preview: SurfaceTexture) {
        stop()
        val manager = context.getSystemService(CameraManager::class.java) ?: return onError(IllegalStateException("no camera"))
        val cameraId = manager.cameraIdList.firstOrNull { id ->
            manager.getCameraCharacteristics(id).get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_BACK
        } ?: manager.cameraIdList.firstOrNull() ?: return onError(IllegalStateException("no camera"))
        val characteristics = manager.getCameraCharacteristics(cameraId)
        val map = characteristics.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)
            ?: return onError(IllegalStateException("no stream configuration"))
        val size = chooseSize(map.getOutputSizes(ImageFormat.YUV_420_888).orEmpty().toList())
        previewSize = size
        val worker = HandlerThread("qr-scanner").apply { start() }
        thread = worker
        val workerHandler = Handler(worker.looper)
        handler = workerHandler
        val imageReader = ImageReader.newInstance(size.width, size.height, ImageFormat.YUV_420_888, 2)
        reader = imageReader
        imageReader.setOnImageAvailableListener({ source ->
            val image = source.acquireLatestImage() ?: return@setOnImageAvailableListener
            try {
                if (!decoding.compareAndSet(false, true)) return@setOnImageAvailableListener
                val plane = image.planes[0]
                val buffer = plane.buffer
                val bytes = ByteArray(buffer.remaining()).also(buffer::get)
                val text = try {
                    decoder.decode(bytes, image.width, image.height, plane.rowStride)
                } finally {
                    decoding.set(false)
                }
                if (text != null) onText(text)
            } finally {
                image.close()
            }
        }, workerHandler)
        preview.setDefaultBufferSize(size.width, size.height)
        val previewSurface = Surface(preview)
        try {
            manager.openCamera(cameraId, object : CameraDevice.StateCallback() {
                override fun onOpened(device: CameraDevice) {
                    camera = device
                    val builder = device.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW).apply {
                        addTarget(previewSurface)
                        addTarget(imageReader.surface)
                        set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE)
                    }
                    request = builder
                    @Suppress("DEPRECATION")
                    device.createCaptureSession(
                        listOf(previewSurface, imageReader.surface),
                        object : CameraCaptureSession.StateCallback() {
                            override fun onConfigured(captureSession: CameraCaptureSession) {
                                session = captureSession
                                applyRequest()
                            }

                            override fun onConfigureFailed(captureSession: CameraCaptureSession) {
                                onError(IllegalStateException("camera session failed"))
                            }
                        },
                        workerHandler
                    )
                }

                override fun onDisconnected(device: CameraDevice) {
                    device.close()
                    camera = null
                }

                override fun onError(device: CameraDevice, error: Int) {
                    device.close()
                    camera = null
                    this@CameraQrScanner.onError(IllegalStateException("camera error $error"))
                }
            }, workerHandler)
        } catch (error: Exception) {
            onError(error)
        }
    }

    /** 打开手电筒 / 关闭手电筒. */
    fun setTorch(on: Boolean) {
        torch = on
        handler?.post { applyRequest() }
    }

    private fun applyRequest() {
        val builder = request ?: return
        val captureSession = session ?: return
        builder.set(CaptureRequest.FLASH_MODE, if (torch) CaptureRequest.FLASH_MODE_TORCH else CaptureRequest.FLASH_MODE_OFF)
        try {
            captureSession.setRepeatingRequest(builder.build(), null, handler)
        } catch (error: Exception) {
            onError(error)
        }
    }

    fun stop() {
        try {
            session?.close()
            camera?.close()
            reader?.close()
        } catch (_: Exception) {
        }
        session = null
        camera = null
        reader = null
        request = null
        thread?.quitSafely()
        thread = null
        handler = null
    }

    private companion object {
        /** About 1280 × 720 is plenty for a code held in the viewfinder, and light for the decoder. */
        fun chooseSize(sizes: List<Size>): Size =
            sizes.filter { it.width <= 1920 && it.height <= 1080 }
                .minByOrNull { kotlin.math.abs(it.width * it.height - 1280 * 720) }
                ?: sizes.minByOrNull { it.width * it.height }
                ?: Size(1280, 720)
    }
}
