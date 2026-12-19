package org.agentrelay

import org.json.JSONArray
import org.json.JSONObject

/*
 * Derived views over the relay's persisted project JSON. Everything here is computed from real fields;
 * when the relay has no record (older data, provider-internal work), the value stays null and the UI says so.
 */

internal fun JSONArray?.objs(): List<JSONObject> =
    if (this == null) emptyList() else (0 until length()).mapNotNull { optJSONObject(it) }

internal fun JSONArray?.strs(): List<String> =
    if (this == null) emptyList() else (0 until length()).map { optString(it) }

internal fun JSONObject.dbl(key: String): Double? = if (has(key) && !isNull(key)) optDouble(key).takeIf { !it.isNaN() } else null

internal fun nowSeconds() = System.currentTimeMillis() / 1000.0

internal val PROJECT_STATUS = mapOf(
    "checking_repo" to "Checking the repository", "adding_ci" to "Adding the CI workflow",
    "interviewing" to "Manager is reading the idea", "answering" to "Waiting for your answers",
    "planning" to "Manager is planning", "awaiting_approval" to "Waiting for your decision",
    "creating_repo" to "Creating the repository", "needs_environment" to "Needs a Codex environment",
    "running" to "Agents are working", "paused" to "Paused", "blocked" to "Blocked",
    "uncertain" to "Needs inspection", "stopped" to "Stopped", "done" to "Done",
)

/** Waiting means the owner is needed; Ci and Auto are waits the relay handles itself. */
internal enum class Tone { Active, Waiting, Blocked, Idle, Done, Ci, Auto }

internal fun projectTone(status: String) = when (status) {
    "checking_repo", "adding_ci", "interviewing", "planning", "creating_repo", "running" -> Tone.Active
    "answering", "awaiting_approval", "needs_environment" -> Tone.Waiting
    "blocked", "uncertain" -> Tone.Blocked
    "done" -> Tone.Done
    else -> Tone.Idle
}

// ---- task board ------------------------------------------------------------------------------------

internal data class BoardColumn(val key: String, val label: String)

internal val BOARD = listOf(
    BoardColumn("todo", "To do"), BoardColumn("assigned", "Assigned"), BoardColumn("progress", "In progress"),
    BoardColumn("reviewing", "Reviewing"), BoardColumn("building", "Building & testing"), BoardColumn("approval", "Awaiting approval"),
    BoardColumn("blocked", "Blocked"), BoardColumn("done", "Completed"),
)

/** Board column for a task. "Assigned" is the task the engine will start next (dependencies met, nothing active). */
internal fun boardColumn(project: JSONObject, task: JSONObject, next: String?): String {
    val pendingStart = project.optJSONArray("approvals").objs().any {
        it.str("status") == "pending" && it.str("kind") == "start_task" && it.str("task") == task.str("id")
    }
    val tasks = project.optJSONArray("tasks").objs().associateBy { it.str("id") }
    val depsBroken = task.optJSONArray("depends_on").strs().any { d ->
        val dep = tasks[d]
        dep?.str("status") == "failed" || (dep?.str("status") == "skipped" && dep.str("skipped_by") != "owner")
    }
    return when (task.str("status")) {
        "working", "fixing", "replanning" -> "progress"
        "ci" -> if (task.str("phase") == "reviewer") "reviewing" else "building"
        "merging" -> "building"
        "review" -> "approval"
        "failed" -> "blocked"
        "done", "skipped", "superseded" -> "done"
        "todo" -> when {
            pendingStart -> "approval"
            depsBroken -> "blocked"
            task.str("id") == next -> "assigned"
            else -> "todo"
        }
        else -> "todo"
    }
}

/** The task the engine would pick next, mirroring the server's ordering rule. */
internal fun nextTask(project: JSONObject): String? {
    // The relay reports the scheduler's own choice (owner feedback first); older relays do not.
    project.optJSONObject("next")?.let { n -> return if (n.str("state") == "next") n.strOrNull("task") else null }
    if (project.has("next")) return null
    val tasks = project.optJSONArray("tasks").objs()
    if (tasks.any { it.str("status") in setOf("working", "ci", "fixing", "merging", "review") }) return null
    val done = tasks.filter { it.str("status") == "done" }.map { it.str("id") }.toSet()
    return tasks.firstOrNull { it.str("status") == "todo" && done.containsAll(it.optJSONArray("depends_on").strs()) }?.str("id")
}

// ---- agents ----------------------------------------------------------------------------------------

internal data class Agent(
    val id: String, val role: String, val task: String?, val parent: String?,
    val model: String?, val source: String, val effort: String?, val confirmed: String?,
    val turns: Int?, val seconds: Double?, val tokens: Long?, val tone: Tone,
    val created: Double?, val last: Double?, val recorded: Boolean, val starting: Boolean = false,
    val current: Boolean = true, val provider: String = "codex",
    val effortApplied: Boolean? = null, val instructions: String? = null,
    val session: String? = id, val execution: String? = null,
    val history: List<String> = emptyList(), val replacedBy: String? = null,
    val nextModel: String? = null, val nextExpected: String? = null, val nextKnown: Boolean = false,
)

/** Agents genuinely known to AgentRelay: recorded threads, plus sessions referenced by older data and the live turn. */
internal fun agentsOf(project: JSONObject, snapshot: JSONObject? = null): List<Agent> {
    if (snapshot != null) return snapshot.optJSONArray("agents").objs().mapNotNull { record ->
        val id = record.strOrNull("id") ?: return@mapNotNull null
        val usage = record.optJSONObject("usage")
        val inputs = usage?.dbl("input_tokens")
        val outputs = usage?.dbl("output_tokens")
        val state = record.str("state")
        Agent(
            id, record.str("role"), record.strOrNull("task"), record.strOrNull("parent"),
            record.strOrNull("requested_model"), record.strOrNull("model_source") ?: "not recorded",
            record.strOrNull("requested_effort"), record.strOrNull("confirmed_model"),
            record.dbl("turns")?.toInt(), record.dbl("seconds"),
            if (inputs != null && outputs != null) (inputs + outputs).toLong() else null,
            when (state) {
                "running" -> Tone.Active
                "waiting_ci" -> Tone.Ci
                "waiting_owner", "waiting" -> Tone.Waiting
                "failed" -> Tone.Blocked
                "historical" -> if (record.strOrNull("replaced_by") == null) Tone.Done else Tone.Idle
                else -> Tone.Idle
            },
            record.dbl("created"), record.dbl("last"), recorded = record.str("reason") != "legacy",
            starting = id.startsWith("pending:"), current = state != "historical",
            provider = record.str("provider"), effortApplied = record.opt("effort_applied") as? Boolean,
            instructions = record.strOrNull("instructions"), session = record.strOrNull("session"),
            execution = record.strOrNull("execution"), history = record.optJSONArray("tasks").strs(),
            replacedBy = record.strOrNull("replaced_by"),
            nextModel = record.strOrNull("next_model"), nextExpected = record.strOrNull("next_expected_model"),
            nextKnown = record.has("next_provider"),
        )
    }

    val threads = project.optJSONObject("threads") ?: JSONObject()
    val tasks = project.optJSONArray("tasks").objs().associateBy { it.str("id") }
    val active = project.optJSONObject("active")
    val status = project.str("status")
    val manager = project.strOrNull("manager_session")
    fun tone(id: String, role: String, task: String?): Tone {
        if (active != null && active.strOrNull("thread") == id) return Tone.Active
        if (role == "manager") return when (projectTone(status)) {
            Tone.Waiting -> Tone.Waiting; Tone.Blocked -> Tone.Blocked; Tone.Done -> Tone.Done; else -> Tone.Idle
        }
        return when (tasks[task]?.str("status")) {
            "done", "skipped" -> Tone.Done; "failed" -> Tone.Blocked; "review" -> Tone.Waiting; "ci", "merging" -> Tone.Ci; else -> Tone.Idle
        }
    }
    val out = ArrayList<Agent>()
    threads.keys().forEach { id ->
        val t = threads.getJSONObject(id)
        val totals = t.optJSONObject("totals")
        val role = t.strOrNull("role") ?: "worker"
        val task = t.strOrNull("task")
        val current = if (role == "manager") id == manager else tasks[task]?.strOrNull("session") == id
        out += Agent(
            id, role, task, t.strOrNull("parent"), t.strOrNull("model"), t.strOrNull("model_source") ?: "not recorded",
            t.strOrNull("effort"), t.strOrNull("confirmed"), t.optInt("turns"), t.dbl("seconds"),
            totals?.let { it.optLong("input_tokens") + it.optLong("output_tokens") }, tone(id, role, task),
            t.dbl("created"), t.dbl("last"), recorded = true, current = current,
            provider = t.strOrNull("provider") ?: "codex",
            effortApplied = t.opt("effort_applied") as? Boolean, instructions = t.strOrNull("instructions"),
        )
    }
    val known = out.map { it.id }.toSet()
    if (manager != null && manager !in known) {
        out += Agent(manager, "manager", null, null, project.strOrNull("model"), "not recorded", null, null, null, null, null,
            tone(manager, "manager", null), null, null, recorded = false)
    }
    tasks.values.forEach { task ->
        val s = task.strOrNull("session")
        if (s != null && s !in known && out.none { it.id == s }) {
            out += Agent(s, "worker", task.str("id"), null, null, "not recorded", null, null, null, null, null,
                tone(s, "worker", task.str("id")), null, null, recorded = false)
        }
    }
    if (active != null && (active.strOrNull("thread") == null || out.none { it.id == active.str("thread") })) {
        out += Agent(
            active.strOrNull("thread") ?: "starting", active.str("role"), active.strOrNull("task"),
            null, active.strOrNull("requested_model"),
            active.strOrNull("model_source") ?: "provider default", active.strOrNull("requested_effort"), null,
            null, null, null, Tone.Active, active.dbl("started"), null, recorded = false, starting = true, provider = active.strOrNull("provider") ?: "codex",
        )
    }
    return out
}

internal fun toneLabel(t: Tone) = when (t) {
    Tone.Active -> "Working"; Tone.Waiting -> "Waiting on you"; Tone.Blocked -> "Blocked"; Tone.Idle -> "Idle"; Tone.Done -> "Finished"
    Tone.Ci -> "Waiting for CI"; Tone.Auto -> "Retrying automatically"
}

/** The last turn's requested and confirmed models, then what the next turn will request when it differs. */
internal fun agentModelLine(a: Agent): String {
    val last = "last: " + modelLabel(a.model, a.source) + (a.confirmed?.let { " ran $it" } ?: "")
    if (!a.nextKnown || !a.current) return last
    val next = (a.nextModel ?: "default") + (a.nextExpected?.takeIf { it != a.nextModel }?.let { " → $it" } ?: "")
    return if (a.nextModel == a.model) last else "$last · next: $next"
}

internal fun modelLabel(model: String?, source: String) = when {
    model != null -> model
    source == "not recorded" -> "model not recorded"
    else -> "provider default"
}

// ---- usage -----------------------------------------------------------------------------------------

internal data class UsageSummary(val turns: Int, val reported: Int, val seconds: Double, val input: Long, val cached: Long,
                                  val output: Long, val reasoning: Long) {
    val tokens get() = input + output
    val anyReported get() = reported > 0
}

internal fun usageOf(o: JSONObject?) = UsageSummary(
    o?.optInt("turns") ?: 0, o?.optInt("reported_turns") ?: 0, o?.optDouble("seconds", 0.0) ?: 0.0,
    o?.optLong("input_tokens") ?: 0, o?.optLong("cached_input_tokens") ?: 0, o?.optLong("output_tokens") ?: 0,
    o?.optLong("reasoning_output_tokens") ?: 0,
)

internal fun turnTokens(turn: JSONObject): Long? =
    turn.optJSONObject("usage")?.let { it.optLong("input_tokens") + it.optLong("output_tokens") }

// ---- timeline --------------------------------------------------------------------------------------

internal val OWNER_KINDS = setOf("answers", "decision", "feedback", "policy", "resolved", "resumed", "environment")

internal fun eventRole(e: JSONObject): String? = e.strOrNull("role") ?: when {
    e.str("kind") in OWNER_KINDS || e.str("text").contains("by the owner") -> "owner"
    e.str("kind") in setOf("questions", "plan", "manager") -> "manager"
    e.str("kind") == "review" -> "reviewer"
    e.str("kind") == "task" -> "worker"
    else -> null
}

internal fun kindLabel(kind: String) = when (kind) {
    "created" -> "Project"; "questions" -> "Questions"; "answers" -> "Answers"; "plan" -> "Plan"; "approval" -> "Approval"
    "decision" -> "Decision"; "repo" -> "Repository"; "task" -> "Task"; "pr" -> "Pull request"; "ci" -> "CI"
    "build" -> "Build"; "merge" -> "Merge"; "review" -> "Review"; "manager" -> "Manager"; "model" -> "Model"
    "policy" -> "Policy"; "feedback" -> "Feedback"; "error" -> "Error"; "paused" -> "Paused"; "blocked" -> "Blocked"
    "uncertain" -> "Uncertain"; "stopped" -> "Stopped"; "resumed" -> "Resumed"; "resolved" -> "Resolved"
    "environment" -> "Environment"; "done" -> "Done"
    else -> kind.replaceFirstChar { it.uppercase() }
}

internal fun taskTitle(task: JSONObject): String {
    val title = task.str("title")
    val id = Regex.escape(task.str("id"))
    return title.replaceFirst(Regex("^$id(?:\\s*[:·.—-]\\s*|\\s+)", RegexOption.IGNORE_CASE), "")
        .ifBlank { title }
}
