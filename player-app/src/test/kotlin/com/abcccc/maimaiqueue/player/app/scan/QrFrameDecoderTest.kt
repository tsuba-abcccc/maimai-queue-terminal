package com.abcccc.maimaiqueue.player.app.scan

import com.google.zxing.BarcodeFormat
import com.google.zxing.EncodeHintType
import com.google.zxing.qrcode.QRCodeWriter
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class QrFrameDecoderTest {
    private val link = "https://queue.example.com/?mobile_registration=" + "Ab3_-".repeat(8)

    /** A grey camera frame of [width] × [height] with the code drawn at its centre, rows padded to [rowStride]. */
    private fun frame(text: String, width: Int, height: Int, rowStride: Int, codeSide: Int): ByteArray {
        val matrix = QRCodeWriter().encode(text, BarcodeFormat.QR_CODE, codeSide, codeSide, mapOf(EncodeHintType.MARGIN to 2))
        val bytes = ByteArray(rowStride * height) { 0xB0.toByte() }
        val left = (width - codeSide) / 2
        val top = (height - codeSide) / 2
        for (y in 0 until codeSide) {
            for (x in 0 until codeSide) {
                bytes[(top + y) * rowStride + left + x] = if (matrix[x, y]) 0x10 else 0xF0.toByte()
            }
        }
        return bytes
    }

    @Test
    fun readsTheCodeAtTheCentreOfAFrame() {
        val decoder = QrFrameDecoder()
        assertEquals(link, decoder.decode(frame(link, 640, 480, 640, 300), 640, 480))
        assertEquals("padded rows", link, decoder.decode(frame(link, 640, 480, 704, 300), 640, 480, rowStride = 704))
    }

    @Test
    fun aFrameWithoutACodeGivesNothing() {
        assertNull(QrFrameDecoder().decode(ByteArray(640 * 480) { 0x80.toByte() }, 640, 480))
    }
}
