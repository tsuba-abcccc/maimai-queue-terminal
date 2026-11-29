package com.abcccc.maimaiqueue.player

import org.json.JSONArray
import org.json.JSONObject
import java.math.BigDecimal
import java.time.Instant
import java.time.OffsetDateTime
import kotlin.math.truncate

// What the website's code does with a JSON value, where the player app reads the same snapshot
// and has to come to the same answer: JavaScript's truthiness, String(), Number() and trim().
// Only for JSON values as org.json reads them (null, Boolean, Number, String, JSONObject,
// JSONArray). The server validates what it relays, so the rare cases where these differ from
// JavaScript (number formats such as 1e-7, hexadecimal text) never reach the app.

/** `if (value)` in JavaScript. */
internal fun jsTruthy(value: Any?): Boolean = when (value) {
    null, JSONObject.NULL -> false
    is Boolean -> value
    is String -> value.isNotEmpty()
    is Number -> value.toDouble().let { it != 0.0 && !it.isNaN() }
    else -> true
}

/** `String(value)` in JavaScript. */
internal fun jsString(value: Any?): String = when (value) {
    null, JSONObject.NULL -> "null"
    is String -> value
    is Boolean -> value.toString()
    is Int, is Long, is Short, is Byte -> value.toString()
    is Number -> value.toDouble().let { number ->
        when {
            number.isNaN() -> "NaN"
            number.isInfinite() -> if (number > 0) "Infinity" else "-Infinity"
            number == truncate(number) && kotlin.math.abs(number) < 1e21 -> BigDecimal(number).toPlainString()
            else -> number.toString()
        }
    }
    is JSONArray -> (0 until value.length()).joinToString(",") { index ->
        val item = value.opt(index)
        if (item == null || item == JSONObject.NULL) "" else jsString(item)
    }
    is JSONObject -> "[object Object]"
    else -> value.toString()
}

/** `Number(value)` in JavaScript, for the values a snapshot holds. */
internal fun jsNumber(value: Any?): Double = when (value) {
    null, JSONObject.NULL -> 0.0
    is Boolean -> if (value) 1.0 else 0.0
    is Number -> value.toDouble()
    is String -> jsTrim(value).let { text ->
        when {
            text.isEmpty() -> 0.0
            // Java reads 12d and 12f as numbers; JavaScript does not.
            text.last() in "dDfF" && !text.endsWith("Infinity") -> Double.NaN
            else -> text.toDoubleOrNull() ?: Double.NaN
        }
    }
    // An array is read through its text: [] is 0, [5] is 5, [1,2] is not a number.
    is JSONArray -> jsNumber(jsString(value))
    else -> Double.NaN
}

private fun isJsWhitespace(character: Char): Boolean = when (character) {
    '\t', '\n', '\u000B', '\u000C', '\r', ' ', ' ', ' ', ' ', ' ', ' ',
    ' ', '　', '﻿' -> true
    else -> character in ' '..' '
}

/** `text.trim()` in JavaScript, which removes a different set of characters than Kotlin's. */
internal fun jsTrim(text: String): String = text.trim(::isJsWhitespace)

/** The JavaScript whitespace characters that are not line breaks, for regular expressions. */
internal const val JS_SPACE_NOT_LINE_BREAK = "\\t\\u000B\\u000C \\u00A0\\u1680\\u2000-\\u200A\\u202F\\u205F\\u3000\\uFEFF"

/** `source?.[first] ?? source?.[second]`: the first of two keys that holds a value. */
internal fun JSONObject.either(first: String, second: String): Any? = value(first) ?: value(second)

/** `a || b || …` in JavaScript: the first truthy value, or the last one. */
internal fun jsOr(vararg values: Any?): Any? = values.firstOrNull(::jsTruthy) ?: values.last()

/** The items of an array as JSON values, a JSON null as null. */
internal fun JSONArray.items(): List<Any?> =
    (0 until length()).map { index -> opt(index).takeUnless { it == JSONObject.NULL } }

/** `Array.isArray(value) ? value : null`. */
internal fun Any?.asArray(): JSONArray? = this as? JSONArray

/** A time as the snapshot gives it: a number, or (rarely) text in ISO 8601. */
internal fun jsTime(value: Any?): Long? = when (value) {
    null, JSONObject.NULL -> null
    is Number -> value.toLong()
    is String -> runCatching { Instant.parse(value).toEpochMilli() }.getOrNull()
        ?: runCatching { OffsetDateTime.parse(value).toInstant().toEpochMilli() }.getOrNull()
    else -> null
}
