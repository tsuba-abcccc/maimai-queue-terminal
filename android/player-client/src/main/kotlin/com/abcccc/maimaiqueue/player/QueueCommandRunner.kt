package com.abcccc.maimaiqueue.player

import org.json.JSONObject
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean

/** The three requests a run makes; each answers with the server's JSON object. */
interface QueueCommandTransport {
    /**
     * POST /api/player-account/queue-commands. Throws [PlayerApiException] with the server's
     * sentence, or [fallbackMessage] where it sent none, and [ConnectionLostException] without
     * an answer; so do the other two.
     */
    fun submitQueueCommand(body: JSONObject, fallbackMessage: String): JSONObject

    /** GET /api/queue-online/commands/{id}. */
    fun readCommand(commandId: String, fallbackMessage: String): JSONObject

    /** GET /api/player-account/queue. */
    fun readAccountQueue(fallbackMessage: String): JSONObject
}

/** How the run of one confirmation ended. */
data class QueueCommandOutcome(
    val source: String,
    val registrationId: String,
    val kind: Kind,
    val title: String,
    /** What the terminal applied. */
    val notice: String,
    /** What it did not and why; for [Kind.UNKNOWN], which changes may or may not have been made. */
    val error: String,
    val loginRequired: Boolean = false
) {
    enum class Kind { SUCCESS, PENDING, UNKNOWN, ERROR }
}

/**
 * Sends the commands of one confirmation on the player's own registration to the terminal and
 * waits for each result, as the website does (public-site/src/queue/queueCommandChain.js).
 *
 * One 更改游玩偏好 confirmation can hold up to three commands. Each is sent only after the
 * terminal has applied the one before, against the state that one left behind. A command that
 * fails ends the run; the outcome then says what was applied and which changes were not.
 *
 * A request that gets no answer is sent again unchanged, so the run never says such a request
 * failed. When the server stays out of reach, the outcome says that the result is unknown.
 *
 * The calls block; run them off the main thread. WebParityTest holds this and the website's
 * module together.
 */
class QueueCommandRunner(
    private val transport: QueueCommandTransport,
    private val waiter: DeliveryWaiter = ThreadSleepWaiter,
    private val newRequestId: () -> String = { UUID.randomUUID().toString() }
) {
    private val running = AtomicBoolean(false)

    /** Whether a run is in progress: one at a time, and nothing else is offered meanwhile. */
    val isRunning: Boolean get() = running.get()

    private class ResultUnknown : Exception()

    private class CommandResult(val status: String, val detail: String)

    private class Delivery(val onConfirming: (Boolean) -> Unit) {
        fun lost() = onConfirming(true)
        fun answered() = onConfirming(false)
    }

    /**
     * Runs [commands] (at least one) on [registration], decided on [state]. The caller has
     * already checked that the first command can be sent. [pairedMachineName] names the other
     * machine of the pair in the outcome of a 更改游玩偏好 confirmation. [onConfirming] is told
     * true while a request without an answer is sent again, and false once the server answers.
     * Null when another run is in progress or there is nothing to run.
     */
    fun run(
        source: String,
        registration: AccountRegistration?,
        state: AccountQueue?,
        commands: List<QueueCommand>,
        pairedMachineName: String? = null,
        queueOperations: List<String>? = null,
        onConfirming: (Boolean) -> Unit = {}
    ): QueueCommandOutcome? {
        if (registration == null || state?.queue == null || commands.isEmpty()) return null
        if (!running.compareAndSet(false, true)) return null
        val registrationId = registration.registrationId
        val delivery = Delivery(onConfirming)
        val several = commands.size > 1
        val applied = mutableListOf<String>()

        fun changeTexts(from: Int): List<String> = commands.drop(from)
            .map { preferenceChangeText(it, pairedMachineName) }
            .filter { it.isNotEmpty() }

        // The changes that were not made, from the failed command on, and why.
        fun unfinished(index: Int, reason: String): String =
            if (!several) sentence(reason) else "以下更改未完成：${changeTexts(index).joinToString("；")}。${sentence(reason)}"

        // The command the terminal has not answered yet, and the ones that were therefore not sent.
        fun stillPending(index: Int): String {
            val waiting = preferenceChangeText(commands[index], pairedMachineName)
            val unsent = changeTexts(index + 1)
            return "以下更改仍在等待现场终端处理：$waiting。请稍后刷新查看。" +
                if (unsent.isNotEmpty()) "以下更改尚未提交：${unsent.joinToString("；")}。" else ""
        }

        // The command whose result is unknown, and the ones that were therefore not sent.
        fun resultUnknown(index: Int): String {
            if (!several) return UNKNOWN_OPERATION_DETAIL
            val uncertain = preferenceChangeText(commands[index], pairedMachineName)
            val unsent = changeTexts(index + 1)
            return "以下更改暂时无法确认是否已经完成：$uncertain。$UNKNOWN_OPERATION_CHECK" +
                if (unsent.isNotEmpty()) "以下更改尚未提交：${unsent.joinToString("；")}。" else ""
        }

        fun failure(index: Int, reason: String, loginRequired: Boolean = false) = QueueCommandOutcome(
            source = source,
            registrationId = registrationId,
            kind = QueueCommandOutcome.Kind.ERROR,
            title = if (applied.isNotEmpty()) "操作未全部完成" else "操作未完成",
            notice = applied.joinToString(""),
            error = unfinished(index, reason),
            loginRequired = loginRequired
        )

        var current: AccountRegistration = registration
        var currentState: AccountQueue = state
        try {
            for ((index, command) in commands.withIndex()) {
                if (index > 0) {
                    currentState = readAccountQueue(delivery)
                    val found = currentState.registrations.firstOrNull { it.registrationId == registrationId }
                    val queue = currentState.queue
                    if (found == null || queue == null) return failure(index, QUEUE_CHANGED_REFUSAL)
                    current = found
                    val reason = QueueActions.unavailableReason(
                        terminalOnline = queue.terminalOnline,
                        remoteActions = queue.remoteActions,
                        registration = current,
                        mode = QueueActionMode.of(command.operation),
                        queueOperations = queueOperations
                    )
                    if (reason.isNotEmpty()) return failure(index, reason)
                }
                val result = sendCommand(currentState, current, command, delivery)
                if (result.status == "APPLIED") {
                    applied += sentence(result.detail)
                    continue
                }
                if (result.status == "PENDING") {
                    // Not a failure: the terminal may still carry this command out. The ones
                    // after it were never sent, and the outcome says so.
                    return QueueCommandOutcome(
                        source = source,
                        registrationId = registrationId,
                        kind = QueueCommandOutcome.Kind.PENDING,
                        title = "等待现场终端处理",
                        notice = if (several) "${applied.joinToString("")}${stillPending(index)}" else result.detail,
                        error = ""
                    )
                }
                return failure(index, result.detail)
            }
            return QueueCommandOutcome(
                source = source,
                registrationId = registrationId,
                kind = QueueCommandOutcome.Kind.SUCCESS,
                title = completedTitle(commands),
                notice = applied.joinToString(""),
                error = ""
            )
        } catch (error: ResultUnknown) {
            // Not a failure: the command may have been carried out. Nothing after it was sent.
            return QueueCommandOutcome(
                source = source,
                registrationId = registrationId,
                kind = QueueCommandOutcome.Kind.UNKNOWN,
                title = CommandDelivery.UNKNOWN_OPERATION_TITLE,
                notice = applied.joinToString(""),
                error = resultUnknown(applied.size)
            )
        } catch (error: Exception) {
            // Before a command is sent nothing is unknown: a reading of the account's queue that
            // fails, also for want of a connection, leaves the rest simply not done.
            val index = applied.size
            if (error is PlayerApiException && error.code == "ACCOUNT_LOGIN_REQUIRED") {
                return failure(index, LOGIN_EXPIRED, loginRequired = true)
            }
            val message = if (error is PlayerApiException || error is ConnectionLostException) error.message else null
            return failure(index, message?.takeIf { it.isNotEmpty() } ?: SUBMIT_FAILED)
        } finally {
            running.set(false)
        }
    }

    // The account's queue as the server has it after the terminal applied the command before.
    private fun readAccountQueue(delivery: Delivery): AccountQueue {
        val payload = CommandDelivery.retryWhileConnectionLost(waiter, onConnectionLost = { delivery.lost() }) {
            transport.readAccountQueue(QUEUE_CHANGED_REFUSAL)
        }
        delivery.answered()
        return AccountQueue.fromJson(payload)
    }

    // Sends one command and waits for its result. The request is made once, with its
    // request_id, and sent again unchanged while it gets no answer.
    private fun sendCommand(
        state: AccountQueue,
        registration: AccountRegistration,
        command: QueueCommand,
        delivery: Delivery
    ): CommandResult {
        val body = operationPayload(state.queue!!, registration, command, newRequestId())
        val response = try {
            CommandDelivery.retryWhileConnectionLost(waiter, onConnectionLost = { delivery.lost() }) {
                transport.submitQueueCommand(body, SUBMIT_FAILED)
            }
        } catch (error: Exception) {
            if (CommandDelivery.isConnectionLost(error)) throw ResultUnknown()
            throw error
        }
        delivery.answered()
        // The server takes the request_id as the command's id.
        val commandId = response.string("command_id")?.takeIf { it.isNotEmpty() } ?: body.getString("request_id")
        return pollCommand(commandId, delivery)
    }

    // Waits for the terminal's answer to one command. A reading that gets no answer is made
    // again, a little later each time, without counting as a reading.
    private fun pollCommand(commandId: String, delivery: Delivery): CommandResult {
        var lastError: PlayerApiException? = null
        for (attempt in 0..POLL_ATTEMPTS) {
            if (attempt > 0) waiter.sleep(POLL_INTERVAL_MS)
            try {
                val payload = CommandDelivery.retryWhileConnectionLost(waiter, onConnectionLost = { delivery.lost() }) {
                    transport.readCommand(commandId, RESULT_UNREADABLE)
                }
                delivery.answered()
                val status = payload.string("status")
                if (status == "PENDING" && attempt < POLL_ATTEMPTS) continue
                val detail = payload.string("result_detail")?.takeIf { it.isNotEmpty() }
                if (status == "APPLIED") return CommandResult("APPLIED", detail ?: "现场终端已完成这次操作。")
                if (status == "PENDING") return CommandResult("PENDING", QUEUE_COMMAND_STILL_PENDING)
                return CommandResult("REJECTED", detail ?: "现场终端没有执行这次操作。")
            } catch (error: Exception) {
                if (CommandDelivery.isConnectionLost(error)) throw ResultUnknown()
                if (error !is PlayerApiException) throw error
                delivery.answered()
                if (error.code == "ACCOUNT_LOGIN_REQUIRED") throw error
                lastError = error
            }
        }
        throw lastError ?: PlayerApiException(RESULT_UNREADABLE)
    }

    companion object {
        const val POLL_INTERVAL_MS = 1_500L
        const val POLL_ATTEMPTS = 30
        const val QUEUE_COMMAND_SUBMITTED_NOTICE = "操作已提交，正在等待现场终端确认。"
        const val UNKNOWN_OPERATION_CHECK = "请在网络恢复后刷新查看登记的最新状态。"
        const val UNKNOWN_OPERATION_DETAIL = "暂时无法确认这次操作是否已经完成。$UNKNOWN_OPERATION_CHECK"
        private const val QUEUE_COMMAND_STILL_PENDING = "操作仍在等待现场终端处理，请稍后刷新查看。"
        private const val QUEUE_CHANGED_REFUSAL = "现场队列已经更新，请刷新后重试。"
        private const val LOGIN_EXPIRED = "登录状态已失效，请重新登录。"
        private const val SUBMIT_FAILED = "暂时无法提交这次操作。"
        private const val RESULT_UNREADABLE = "暂时无法读取现场处理结果。"

        // The title of a completed action, as the terminal titles the same remote operation on
        // its home page.
        private val COMPLETED_OPERATION_TITLES = mapOf(
            QueueOperation.DEFER_ONE_ROUND to "登记将暂缓一次",
            QueueOperation.CANCEL_DEFER_ONE_ROUND to "暂缓一次已取消",
            QueueOperation.SKIP_ONE_TURN to "登记将轮空一次",
            QueueOperation.CANCEL_SKIP_ONE_TURN to "轮空一次已取消",
            QueueOperation.TEMPORARILY_LEAVE to "登记已设为暂时离开",
            QueueOperation.CANCEL_TEMPORARY_LEAVE to "暂时离开已取消",
            QueueOperation.TRANSFER_MACHINE to "登记已转至其他机台",
            QueueOperation.CHANGE_PLAY_PREFERENCE to "游玩偏好已更改",
            QueueOperation.LEAVE_QUEUE to "登记已退出排队",
            QueueOperation.SET_PAIRED_MACHINE_QUEUEING to "两台机台之间的安排已更改",
            QueueOperation.SET_ALLOWS_PASSING to "游玩偏好已更改",
            QueueOperation.CREATE_FIXED_PAIR to "固定组合已建立",
            QueueOperation.RENAME_REGISTRATION to "登记昵称已修改"
        )

        /** One result for a confirmation, titled by its first command. */
        fun completedTitle(commands: List<QueueCommand>): String =
            commands.firstOrNull()?.let { COMPLETED_OPERATION_TITLES[it.operation] } ?: "操作已完成"

        /** What one command of a 更改游玩偏好 confirmation changes, named as its option or tick box is. */
        fun preferenceChangeText(command: QueueCommand, pairedMachineName: String?): String = when (command.operation) {
            QueueOperation.CHANGE_PLAY_PREFERENCE -> {
                val label = PlayPreference.fromWire(command.extra["preference"] as? String)?.label
                if (label != null) "本次游玩偏好改为“$label”" else "更改本次游玩偏好"
            }
            QueueOperation.SET_ALLOWS_PASSING -> {
                // The tick box of a fixed pair is the pair's choice.
                val subject = if (command.fixedPair) "这组固定组合" else "这份登记"
                if (command.extra["allows_passing"] == true) {
                    "允许后方的登记越过$subject"
                } else {
                    "不再允许后方的登记越过$subject"
                }
            }
            QueueOperation.SET_PAIRED_MACHINE_QUEUEING -> {
                // A machine name is set off by spaces (copy guide); 两台机台 is not.
                val machines = if (!pairedMachineName.isNullOrEmpty()) "当前机台和 $pairedMachineName " else "两台机台"
                if (command.extra["also_queues_at_paired_machine"] == true) {
                    "允许系统在${machines}之间安排登记"
                } else {
                    "不再允许系统在${machines}之间安排登记"
                }
            }
            else -> ""
        }

        /** [text] as a sentence: trimmed, with a full stop unless it already ends in one. */
        fun sentence(text: String?): String {
            val trimmed = text.orEmpty().trim()
            if (trimmed.isEmpty()) return ""
            return if (trimmed.last() in "。？！") trimmed else "$trimmed。"
        }

        /**
         * The request for one command, with the state it was decided on: the terminal refuses it
         * when the registration has changed since.
         */
        fun operationPayload(
            queue: AccountQueueContext,
            registration: AccountRegistration,
            command: QueueCommand,
            requestId: String
        ): JSONObject = JSONObject().apply {
            put("request_id", requestId)
            put("operation", command.operation.name)
            put("expected_queue_id", queue.queueId)
            put("expected_registration_id", registration.registrationId)
            put("expected_machine_id", registration.machineId)
            put("expected_position", registration.position?.name ?: JSONObject.NULL)
            put("expected_fixed_pair_id", registration.fixedPairId?.takeIf { it.isNotEmpty() } ?: JSONObject.NULL)
            put("expected_absence_status", registration.absenceStatus)
            put("expected_temporary_away_skipped_turns", registration.temporaryAwaySkippedTurns)
            put("expected_pending_check_in", registration.onlineRegistrationPendingCheckIn)
            put("expected_machine_configuration_revision", queue.machineConfigurationRevision)
            put("expected_machine_stable_id", registration.machineStableId ?: JSONObject.NULL)
            command.extra.forEach { (key, value) -> put(key, value ?: JSONObject.NULL) }
        }
    }
}
