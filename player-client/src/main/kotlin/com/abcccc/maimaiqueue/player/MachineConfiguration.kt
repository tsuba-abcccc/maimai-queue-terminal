package com.abcccc.maimaiqueue.player

import org.json.JSONObject

/**
 * A machine's settings as the website reads them from a snapshot. Word for word
 * normalizeMachineConfiguration of public-site/src/queue/machineConfiguration.js; QueuePageParityTest
 * holds the two together.
 */
data class MachineConfiguration(
    val remark: String,
    /** MAIMAI_DX, CHUNITHM, ONGEKI, DANCE_CUBE, TAIKO_NO_TATSUJIN or OTHER. */
    val gameType: String,
    val customGameType: String,
    /** CHINA, INTERNATIONAL, JAPAN, DABING, RINNET, OTHER or HIDDEN. */
    val server: String,
    val customServer: String,
    val gameVersion: String,
    val gameVersionVisible: Boolean,
    val capacity: Int,
    val soloRoundMinutes: Int,
    val sharedRoundMinutes: Int
)

object MachineConfigurations {
    private val GAME_TYPES = setOf("MAIMAI_DX", "CHUNITHM", "ONGEKI", "DANCE_CUBE", "TAIKO_NO_TATSUJIN", "OTHER")
    private val SERVERS = setOf("CHINA", "INTERNATIONAL", "JAPAN", "DABING", "RINNET", "OTHER", "HIDDEN")
    private val SERVER_CONFIGURABLE_GAME_TYPES = setOf("MAIMAI_DX", "CHUNITHM", "ONGEKI")
    private val MIDDLE_DOT_SPACING =
        Regex("[$JS_SPACE_NOT_LINE_BREAK]*·[$JS_SPACE_NOT_LINE_BREAK]*")

    /** A middle dot without the spaces around it, as 左侧·机台 A; line breaks stay. */
    fun compactMiddleDots(value: String): String = value.replace(MIDDLE_DOT_SPACING, "·")

    fun formatMiddleDots(value: String): String = compactMiddleDots(value)

    private fun normalizedString(value: Any?): String = (value as? String)?.let(::jsTrim).orEmpty()

    private fun normalizedInteger(value: Any?, fallback: Int): Int {
        val number = jsNumber(value)
        return if (number == kotlin.math.floor(number) && number >= 1 && number <= 120) number.toInt() else fallback
    }

    private fun inferredRemark(name: Any?, machineId: String?): String {
        val normalizedName = compactMiddleDots(normalizedString(name))
        val suffix = if (!machineId.isNullOrEmpty()) "·机台 $machineId" else ""
        if (suffix.isNotEmpty() && normalizedName.endsWith(suffix)) {
            return jsTrim(normalizedName.dropLast(suffix.length))
        }
        return normalizedName
    }

    /** [source] is the machine of a snapshot; [fallback] its definition (letter and name). */
    fun normalize(source: Any?, fallback: MachineDefinition): MachineConfiguration {
        val machine = source as? JSONObject ?: JSONObject()
        val raw = machine.value("configuration") ?: machine.value("machine_configuration") ?: machine
        // An array counts as an object without fields, as in JavaScript.
        val configuration = raw as? JSONObject ?: JSONObject()
        val gameTypeValue = jsString(configuration.value("game_type") ?: configuration.value("gameType") ?: "MAIMAI_DX")
            .uppercase()
        val gameType = if (gameTypeValue in GAME_TYPES) gameTypeValue else "MAIMAI_DX"
        val serverValue = jsString(
            configuration.value("server") ?: configuration.value("server_region")
                ?: configuration.value("serverRegion") ?: "HIDDEN"
        ).uppercase()
        val server = if (gameType in SERVER_CONFIGURABLE_GAME_TYPES && serverValue in SERVERS) serverValue else "HIDDEN"
        val capacity = if (jsNumber(configuration.value("capacity") ?: machine.value("capacity")) == 1.0) 1 else 2
        // The website also tries fallback.remark here; a machine definition never has one.
        val remark = normalizedString(machine.value("remark") ?: configuration.value("remark")).ifEmpty { null }
            ?: inferredRemark(machine.value("name") ?: fallback.name, fallback.id).ifEmpty { null }
            ?: if (fallback.id.isNotEmpty()) "机台 ${fallback.id}" else "机台"
        val gameVersion = normalizedString(configuration.value("game_version") ?: configuration.value("gameVersion"))
        val gameVersionVisible = (
            configuration.flag("game_version_visible") || configuration.flag("gameVersionVisible") ||
                configuration.flag("show_game_version") || configuration.flag("showGameVersion")
            ) && gameVersion.isNotEmpty()
        return MachineConfiguration(
            remark = remark,
            gameType = gameType,
            customGameType = normalizedString(
                configuration.value("custom_game_type") ?: configuration.value("customGameType")
            ),
            server = server,
            customServer = normalizedString(configuration.value("custom_server") ?: configuration.value("customServer")),
            gameVersion = gameVersion,
            gameVersionVisible = gameVersionVisible,
            capacity = capacity,
            soloRoundMinutes = normalizedInteger(
                configuration.value("solo_round_minutes") ?: configuration.value("soloRoundMinutes"), 12
            ),
            sharedRoundMinutes = normalizedInteger(
                configuration.value("shared_round_minutes") ?: configuration.value("sharedRoundMinutes"), 15
            )
        )
    }
}
