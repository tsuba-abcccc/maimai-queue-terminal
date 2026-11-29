package com.abcccc.maimaiqueue.player

/** A registration as the passing rules read it from the queue page. */
data class PassingRegistration(
    val registrationId: String?,
    val displayId: String,
    val allowsPassing: Boolean,
    val passingOver: List<String> = emptyList()
)

/**
 * A machine as the passing rules read it: the playing position and the waiting positions.
 * [ownWaitingPositions] is the machine's own order where the page shows the waiting order
 * together with previews of the other machine of a pair.
 */
data class PassingMachine(
    val playing: List<PassingRegistration>,
    val waitingPositions: List<List<PassingRegistration>>,
    val ownWaitingPositions: List<List<PassingRegistration>>? = null
)

/** What letting others pass means for a registration right now. */
data class PassingState(val kind: Kind, val passerName: String? = null, val frontName: String? = null) {
    enum class Kind { ENABLED, SCHEDULED, PLAYING }
}

/**
 * 单人游玩的登记允许后方的登记越过, and the same for a fixed pair; word for word as the website's
 * (public-site/src/queue/soloPassCopy.js). WebParityTest holds the two together.
 */
object SoloPassCopy {
    const val SOLO_TICK_BOX_LABEL =
        "前方的登记允许他人加入，却因这份登记单人游玩而独自占用一个等待位置时，允许后方的登记越过这份登记与前方的登记共同游玩。"
    const val SOLO_TICK_BOX_NOTE =
        "后方的登记也允许他人加入时，可以越过这份登记与前方的登记组成共同游玩，使队列加速推进。越过不会推迟这份登记及其他登记的游玩轮次，但这份登记可能因前方一轮改为两人游玩而稍晚进入游玩位置。"
    const val FIXED_PAIR_TICK_BOX_LABEL =
        "前方的登记允许他人加入，却因这组固定组合排在其后而独自占用一个等待位置时，允许后方的登记越过这组固定组合与前方的登记共同游玩。"
    const val FIXED_PAIR_TICK_BOX_NOTE =
        "后方的登记也允许他人加入时，可以越过这组固定组合与前方的登记组成共同游玩，使队列加速推进。越过不会推迟这组固定组合及其他登记的游玩轮次，但这组固定组合可能因前方一轮改为两人游玩而稍晚进入游玩位置。"
    const val DETAILS_TITLE = "允许后方的登记越过"

    /** The four paragraphs of the explanation, for one registration or for a fixed pair. */
    fun detailsBlocks(fixedPair: Boolean = false): List<String> {
        val subject = if (fixedPair) "这组固定组合" else "这份登记"
        return listOf(
            "开启后，${subject}仍在原来的位置排队，真实的等待顺序不变。",
            "前方的登记允许他人加入，却因${subject}而独自占用一个等待位置时，后方同样允许他人加入的登记可以越过$subject，与前方的登记共同游玩。",
            "越过不会使${subject}晚一轮游玩；系统在每次越过前都会核对，会使任何登记晚一轮时不会越过。前方一轮由一人游玩改为两人游玩，${subject}进入游玩位置的时间可能稍晚。",
            "越过${subject}的登记会显示“将越过”。可以随时在“更改游玩偏好”中取消。"
        )
    }

    /** Whether the terminal has declared that it carries out [operation]. */
    fun terminalSupportsQueueOperation(queueOperations: List<String>?, operation: String): Boolean =
        queueOperations != null && operation in queueOperations

    /** The small line of a waiting registration that will pass over others. */
    fun tileText(firstPassedName: String?, passedCount: Int): String? {
        if (firstPassedName.isNullOrEmpty() || passedCount < 1) return null
        return if (passedCount > 1) {
            "将越过“$firstPassedName”等 $passedCount 份登记"
        } else {
            "将越过“$firstPassedName”"
        }
    }

    /**
     * For every registration that allows passing: what the passing means for it right now, keyed
     * by registration id in the order the registrations are met. One named in the passing_over
     * of a registration in the playing position is being passed over in this round; one named by
     * a waiting registration will be. The front registration is the other one in the passer's
     * position.
     */
    fun statesByRegistrationId(machines: List<PassingMachine>): Map<String, PassingState> {
        val allowing = LinkedHashMap<String, PassingRegistration>()
        val playing = HashMap<String, Pair<String, String>>()
        val scheduled = HashMap<String, Pair<String, String>>()
        for (machine in machines) {
            val groups = buildList {
                add(true to machine.playing)
                (machine.ownWaitingPositions ?: machine.waitingPositions).forEach { add(false to it) }
            }
            for ((isPlaying, registrations) in groups) {
                for (registration in registrations) {
                    val id = registration.registrationId
                    if (registration.allowsPassing && !id.isNullOrEmpty()) allowing[id] = registration
                    val front = registrations.firstOrNull { it !== registration } ?: continue
                    val found = registration.displayId to front.displayId
                    val target = if (isPlaying) playing else scheduled
                    for (passedId in registration.passingOver) {
                        if (passedId !in target) target[passedId] = found
                    }
                }
            }
        }
        return allowing.keys.associateWithTo(LinkedHashMap()) { registrationId ->
            val current = playing[registrationId]
            val coming = scheduled[registrationId]
            when {
                current != null -> PassingState(PassingState.Kind.PLAYING, current.first, current.second)
                coming != null -> PassingState(PassingState.Kind.SCHEDULED, coming.first, coming.second)
                else -> PassingState(PassingState.Kind.ENABLED)
            }
        }
    }

    /**
     * The sentence of the registration's menu for its state. [tellsHowToCancel] is false where
     * the reader is not the player of that registration; [fixedPair] words it for a fixed pair.
     */
    fun statusParts(
        state: PassingState?,
        tellsHowToCancel: Boolean = true,
        fixedPair: Boolean = false
    ): StatusParts? {
        if (state == null) return null
        val subject = if (fixedPair) "这组固定组合" else "这份登记"
        val cancel = if (tellsHowToCancel) "可以在“更改游玩偏好”中取消。" else ""
        if (state.kind == PassingState.Kind.SCHEDULED || state.kind == PassingState.Kind.PLAYING) {
            val front = "“${state.frontName}”"
            val passer = "“${state.passerName}”"
            val isPlaying = state.kind == PassingState.Kind.PLAYING
            return StatusParts(
                before = "前方的${front}与后方的${passer}均允许他人加入，",
                highlighted = if (isPlaying) {
                    "${passer}越过$subject，正在与${front}共同游玩"
                } else {
                    "${passer}将越过${subject}与${front}共同游玩"
                },
                after = if (isPlaying) {
                    "，${subject}的游玩轮次未推迟。$cancel"
                } else {
                    "，${subject}的游玩轮次不会推迟。$cancel"
                }
            )
        }
        return StatusParts("已允许后方的登记越过${subject}与前方的登记共同游玩。$cancel", "", "")
    }
}
