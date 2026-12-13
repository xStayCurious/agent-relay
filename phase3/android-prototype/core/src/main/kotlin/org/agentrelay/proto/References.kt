package org.agentrelay.proto

import java.net.URI
import java.net.URISyntaxException
import java.util.UUID

class ImportRejected(message: String) : IllegalArgumentException(message)

private val CLAUDE_ID = Regex("(?:session|cse)_[A-Za-z0-9]{8,120}")
private val UUID_TEXT = Regex("[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

/** Documented forms only: a bare session_ or cse_ identifier, or claude.ai/code/<id> with an optional scheme. */
fun parseClaudeReference(input: String): String {
    val text = input.trim()
    if (CLAUDE_ID.matches(text)) return text
    val candidate = if ("://" in text) text else "https://$text"
    val uri = try { URI(candidate) } catch (_: URISyntaxException) { throw ImportRejected("Not a Claude session identifier or claude.ai/code URL") }
    val segments = (uri.rawPath ?: "").split("/").filter { it.isNotEmpty() }
    val good = uri.scheme == "https" && uri.host?.lowercase() == "claude.ai" && uri.port == -1 &&
        uri.userInfo == null && segments.size == 2 && segments[0] == "code" && CLAUDE_ID.matches(segments[1])
    if (!good) throw ImportRejected("Not a Claude session identifier or claude.ai/code URL")
    return segments[1]
}

/** The Codex cloud CLI resumes by thread UUID only. URL formats are undocumented, so they are refused. */
fun parseCodexReference(input: String): String {
    val text = input.trim()
    if (!UUID_TEXT.matches(text)) throw ImportRejected("Paste the Codex thread UUID. URLs, names and --last are not supported.")
    return UUID.fromString(text).toString()
}
