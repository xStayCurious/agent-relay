package org.agentrelay

import org.json.JSONObject

/** Export only typed counters, known states and relay-generated identifiers. Never copy raw errors or prompts. */
internal fun diagnosticReport(project: JSONObject): String = buildString {
    fun state(value: String) = value.takeIf { it in setOf(
        "running", "blocked", "uncertain", "paused", "stopped", "done", "checking_repo", "planning",
        "awaiting_approval", "answering", "needs_environment", "todo", "failed", "fixing", "ci", "working",
        "merging", "review", "skipped", "superseded", "replanning", "docs_only", "reply", "context",
        "conflict", "merge", "codex", "claude", "worker", "manager", "reviewer", "troubleshooter",
        "high", "medium", "low", "max", "xhigh", "connection", "rate_limit", "timeout", "server"
    ) } ?: "-"
    fun id(value: String) = value.takeIf { it.matches(Regex("t[0-9]{1,4}")) } ?: "-"
    fun sha(value: String) = value.takeIf { it.matches(Regex("[0-9a-f]{40}")) }?.take(10) ?: "-"
    appendLine("AgentRelay / ${state(project.str("status"))} • iterations ${project.optInt("iterations")}/${project.optInt("max_iterations")}")
    val active = project.optJSONObject("active")
    appendLine("Scheduled ${id(project.optJSONObject("next")?.str("task").orEmpty())}")
    active?.let { appendLine("Active ${id(it.str("task"))} ${state(it.str("provider"))} ${state(it.str("role"))} effort ${state(it.str("requested_effort"))}") }
    project.optJSONObject("timing")?.let { timing ->
        appendLine(listOf("agent_execution", "ci", "owner", "provider_queue", "recovery").filter { timing.has(it) }
            .joinToString { "$it=${timing.optLong(it)}s" })
    }
    project.optJSONObject("recovery")?.let { appendLine("Backoff ${state(it.str("kind"))} attempt ${it.optInt("attempts")}") }
    project.optJSONArray("tasks").objs().forEach { t ->
        appendLine("${id(t.str("id"))} ${state(t.str("status"))} ${sha(t.str("base"))}→${sha(t.str("sha"))} " +
            "PR=${t.optLong("pr", -1)} run=${t.optLong("run", -1)} attempts=${t.optInt("attempts")} " +
            "reads=${t.optJSONArray("requested_files")?.length() ?: "-"} supplied=${t.optJSONArray("context_files")?.length() ?: "-"} " +
            "history=" + t.optJSONArray("history").objs().takeLast(4).joinToString { state(it.str("kind")) })
    }
}
