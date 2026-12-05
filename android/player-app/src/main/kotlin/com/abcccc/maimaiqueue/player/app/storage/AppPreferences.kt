package com.abcccc.maimaiqueue.player.app.storage

import android.content.Context
import com.abcccc.maimaiqueue.player.ReminderMemory
import org.json.JSONArray
import org.json.JSONObject

/** A venue the app has been used at (design 3.4: several can be kept; one is current). */
data class SavedVenue(
    /** Where the venue's server answers, as https://queue.example.com. */
    val origin: String,
    val name: String,
    val code: String
) {
    fun toJson(): JSONObject = JSONObject().put("origin", origin).put("name", name).put("code", code)

    companion object {
        fun fromJson(source: JSONObject): SavedVenue? {
            val origin = source.optString("origin").takeIf(String::isNotEmpty) ?: return null
            return SavedVenue(origin, source.optString("name"), source.optString("code"))
        }
    }
}

/** What the app keeps on the phone besides the tokens: venues, reminder state, the switch of 排队提醒. */
class AppPreferences(context: Context) {
    private val prefs = context.getSharedPreferences("player_app", Context.MODE_PRIVATE)

    @Synchronized
    fun venues(): List<SavedVenue> {
        val raw = prefs.getString(VENUES, null) ?: return emptyList()
        return runCatching {
            val array = JSONArray(raw)
            (0 until array.length()).mapNotNull { index -> array.optJSONObject(index)?.let(SavedVenue::fromJson) }
        }.getOrDefault(emptyList())
    }

    @Synchronized
    fun currentVenue(): SavedVenue? {
        val origin = prefs.getString(CURRENT, null)
        val venues = venues()
        return venues.firstOrNull { it.origin == origin } ?: venues.firstOrNull()
    }

    /** Saves [venue] (replacing the one at the same origin) and makes it current. */
    @Synchronized
    fun saveVenue(venue: SavedVenue, makeCurrent: Boolean = true) {
        val venues = venues().filterNot { it.origin == venue.origin } + venue
        prefs.edit()
            .putString(VENUES, JSONArray(venues.map(SavedVenue::toJson)).toString())
            .apply { if (makeCurrent) putString(CURRENT, venue.origin) }
            .apply()
    }

    @Synchronized
    fun removeVenue(origin: String) {
        val venues = venues().filterNot { it.origin == origin }
        prefs.edit()
            .putString(VENUES, JSONArray(venues.map(SavedVenue::toJson)).toString())
            .apply { if (prefs.getString(CURRENT, null) == origin) remove(CURRENT) }
            .remove(memoryKey(origin))
            .remove(statusVersionKey(origin))
            .apply()
    }

    /** 排队期间在这台手机上提醒 (P5). On until the player switches it off. */
    var remindersEnabled: Boolean
        get() = prefs.getBoolean(REMINDERS, true)
        set(value) = prefs.edit().putBoolean(REMINDERS, value).apply()

    /** Whether the explanation of 允许 maimai Q 在后台运行 (N3) was shown once. */
    var backgroundExplanationShown: Boolean
        get() = prefs.getBoolean(BACKGROUND_EXPLAINED, false)
        set(value) = prefs.edit().putBoolean(BACKGROUND_EXPLAINED, value).apply()

    /**
     * Whether the player was asked 排队期间在这台手机上提醒 once (design 3.5): by J3 after the first
     * join from the app, or by the system's question when the app first saw a registration.
     */
    var reminderAsked: Boolean
        get() = prefs.getBoolean(JOIN_REMINDER_ASKED, false)
        set(value) = prefs.edit().putBoolean(JOIN_REMINDER_ASKED, value).apply()

    /**
     * The highest build closed with 暂不更新 in 发现新版本 (P9, design 4.8), or 0: that build and
     * older ones are not offered again; the blue dot on 应用详情 stays.
     */
    var declinedUpdateVersionCode: Long
        get() = prefs.getLong(UPDATE_DECLINED, 0L)
        set(value) = prefs.edit().putLong(UPDATE_DECLINED, value).apply()

    @Synchronized
    fun reminderMemory(origin: String): ReminderMemory =
        ReminderMemory.fromJson(prefs.getString(memoryKey(origin), null)?.let { runCatching { JSONObject(it) }.getOrNull() })

    @Synchronized
    fun saveReminderMemory(origin: String, memory: ReminderMemory) {
        prefs.edit().putString(memoryKey(origin), memory.toJson().toString()).apply()
    }

    /** The version of the account's status last read (GET /api/player-account/status?since=). */
    @Synchronized
    fun statusVersion(origin: String): String? = prefs.getString(statusVersionKey(origin), null)

    @Synchronized
    fun saveStatusVersion(origin: String, version: String?) {
        prefs.edit().putString(statusVersionKey(origin), version).apply()
    }

    private fun memoryKey(origin: String) = "reminder_memory:$origin"
    private fun statusVersionKey(origin: String) = "status_version:$origin"

    private companion object {
        const val VENUES = "venues"
        const val CURRENT = "current_venue"
        const val REMINDERS = "reminders_enabled"
        const val BACKGROUND_EXPLAINED = "background_explained"
        const val JOIN_REMINDER_ASKED = "join_reminder_asked"
        const val UPDATE_DECLINED = "update_declined_version_code"
    }
}
