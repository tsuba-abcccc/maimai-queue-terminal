package com.abcccc.maimaiqueue.player.app.scan

import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.NotFoundException
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.ReaderException
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader

/**
 * Reads a QR code from the brightness of one camera frame (the Y plane of a YUV_420_888 image).
 * Plain Kotlin and ZXing, without Google services, so it works on every phone the app supports.
 * Only the centre square is read, where the viewfinder of 扫码 (C1) is.
 */
class QrFrameDecoder {
    private val reader = QRCodeReader()
    private val hints = mapOf(
        DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE),
        DecodeHintType.CHARACTER_SET to "UTF-8",
        DecodeHintType.TRY_HARDER to true
    )

    /**
     * [luminance] holds [rowStride] bytes per row for [height] rows of a [width]-wide frame.
     * Returns the text of the code, or null when the frame holds none that can be read.
     */
    fun decode(luminance: ByteArray, width: Int, height: Int, rowStride: Int = width): String? {
        val side = (minOf(width, height) * CROP).toInt().coerceAtLeast(1)
        val left = (width - side) / 2
        val top = (height - side) / 2
        return try {
            val source = PlanarYUVLuminanceSource(luminance, rowStride, height, left, top, side, side, false)
            reader.decode(BinaryBitmap(HybridBinarizer(source)), hints).text
        } catch (_: NotFoundException) {
            null
        } catch (_: ReaderException) {
            null
        } finally {
            reader.reset()
        }
    }

    private companion object {
        /** The share of the shorter side read: the viewfinder and a margin around it. */
        const val CROP = 0.8
    }
}
