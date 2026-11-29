package com.abcccc.maimaiqueue.player

import org.json.JSONArray
import org.json.JSONObject

// Reading JSON by these helpers only. Android's org.json and the library the unit tests run with
// disagree about the opt* methods for a JSON null (optString gives the text "null" on Android),
// while has, isNull and get behave the same on both.

internal fun JSONObject.value(key: String): Any? = if (has(key) && !isNull(key)) get(key) else null

internal fun JSONObject.string(key: String): String? = value(key) as? String

internal fun JSONObject.int(key: String): Int? = (value(key) as? Number)?.toInt()

internal fun JSONObject.long(key: String): Long? = (value(key) as? Number)?.toLong()

/** True only for a JSON true, as `=== true` in the website's code. */
internal fun JSONObject.flag(key: String): Boolean = value(key) == true

/** False only for a JSON false, as `!== false` in the website's code. */
internal fun JSONObject.notFalse(key: String): Boolean = value(key) != false

internal fun JSONObject.obj(key: String): JSONObject? = value(key) as? JSONObject

internal fun JSONObject.array(key: String): JSONArray? = value(key) as? JSONArray

internal fun JSONArray.objects(): List<JSONObject> =
    (0 until length()).mapNotNull { index -> if (isNull(index)) null else get(index) as? JSONObject }

internal fun JSONArray.strings(): List<String> =
    (0 until length()).mapNotNull { index -> if (isNull(index)) null else get(index) as? String }
