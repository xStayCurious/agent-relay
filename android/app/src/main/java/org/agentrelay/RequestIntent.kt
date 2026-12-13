package org.agentrelay

import java.util.UUID

internal fun validProject(value: String): Boolean {
    val parts = value.split('/')
    if (parts.size != 2) return false
    val (owner, repo) = parts
    return owner.length <= 39 && owner.matches(Regex("[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)*")) &&
        repo.matches(Regex("[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,99}")) &&
        !repo.endsWith('.') && !repo.endsWith(".git", ignoreCase = true)
}

internal enum class RequestAction(val label: String) {
    SEND("Send"), RESUME("Resume"), RETRY("Retry task")
}

internal class RequestIntent(
    val id: String = UUID.randomUUID().toString(),
    var submitted: Boolean = false,
    attempt: Long = 0L,
    cursor: Long = 0L,
    terminal: String? = null,
) {
    var attempt = attempt
        private set
    var cursor = cursor
        private set
    var terminal: String? = terminal
        private set
    val action: RequestAction
        get() = when {
            terminal == "failed" -> RequestAction.RETRY
            submitted -> RequestAction.RESUME
            else -> RequestAction.SEND
        }

    fun observe(number: Long) {
        require(number > 0)
        attempt = number
        cursor = 0L
        terminal = null
    }

    fun advance(nextCursor: Long, status: String) {
        require(nextCursor > cursor)
        when (status) {
            "queued", "running" -> Unit
            "completed", "failed", "unknown", "submitted", "blocked" -> terminal = status
            else -> error("Unknown task status")
        }
        cursor = nextCursor
    }
}
