package com.abcccc.maimaiqueue.player.app

import android.app.Application
import android.content.Context
import com.abcccc.maimaiqueue.player.PlayerApi
import com.abcccc.maimaiqueue.player.UrlConnectionPlayerHttp
import com.abcccc.maimaiqueue.player.app.reminders.NotificationChannels
import com.abcccc.maimaiqueue.player.app.storage.AppPreferences
import com.abcccc.maimaiqueue.player.app.storage.SecureTokens

/** What the whole app shares: storage, and one interface client per venue. */
class AppGraph(context: Context) {
    val preferences = AppPreferences(context)
    val tokens = SecureTokens(context)
    val http = UrlConnectionPlayerHttp()

    /** The interfaces of the venue at [origin], signed in with its saved token if there is one. */
    fun api(origin: String): PlayerApi = PlayerApi(origin, http) { tokens.read(origin) }
}

class PlayerApplication : Application() {
    lateinit var graph: AppGraph
        private set

    override fun onCreate() {
        super.onCreate()
        graph = AppGraph(this)
        NotificationChannels.create(this)
    }
}

val Context.appGraph: AppGraph get() = (applicationContext as PlayerApplication).graph
