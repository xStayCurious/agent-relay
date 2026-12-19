package org.agentrelay

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject

@Composable
private fun toneColor(t: Tone): Color = when (t) {
    Tone.Active -> palette.info; Tone.Waiting -> palette.warning; Tone.Blocked -> palette.danger
    Tone.Done -> palette.success; Tone.Idle -> palette.idle; Tone.Ci, Tone.Auto -> palette.info
}

@Composable
private fun columnColor(key: String): Color = when (key) {
    "assigned" -> palette.accent; "progress" -> palette.info; "reviewing" -> roleColor("reviewer")
    "building" -> roleColor("manager"); "approval" -> palette.warning; "blocked" -> palette.danger
    "done" -> palette.success; else -> palette.faint
}

// =====================================================================================================
// Projects home
// =====================================================================================================

private fun projectReadError(error: Exception, hasSnapshot: Boolean): String {
    if (error is RelayHttpError && error.status == 404) return describe(error)
    return if (error is java.io.IOException && error !is RelayHttpError) {
        if (hasSnapshot) "Reconnecting to relay… Showing last known status." else "Reconnecting to relay…"
    } else describe(error)
}

private suspend fun supplementalProjectRead(read: suspend () -> JSONObject): JSONObject? = try {
    read()
} catch (e: CancellationException) {
    throw e
} catch (_: Exception) {
    null
}

@Composable
internal fun ProjectsScreen(model: WorkspaceModel, visible: Boolean, open: (String) -> Unit, create: () -> Unit) {
    var data by remember { mutableStateOf<JSONObject?>(null) }
    var limits by remember { mutableStateOf<JSONObject?>(null) }
    var error by remember { mutableStateOf("") }
    LaunchedEffect(model.connected, visible) {
        if (!model.connected || !visible) return@LaunchedEffect
        while (true) {
            try {
                data = model.projects()
                error = ""
            } catch (e: Exception) {
                if (e is CancellationException) throw e
                error = projectReadError(e, data != null)
            }
            delay(if (error.isEmpty()) 8000 else 2000)
        }
    }
    LaunchedEffect(model.connected, visible) {
        if (!model.connected || !visible) return@LaunchedEffect
        while (true) {
            limits = supplementalProjectRead { model.projects("/usage") } ?: limits
            delay(64000)
        }
    }
    val p = palette
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(dens.pad + 2.dp), verticalArrangement = Arrangement.spacedBy(dens.gap)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Projects", style = MaterialTheme.typography.headlineSmall, color = p.text)
                Text("Your autonomous development team", style = MaterialTheme.typography.bodySmall, color = p.muted)
            }
            PrimaryButton("New project", enabled = model.connected, onClick = create)
        }
        if (!model.connected) Text("Connect to the relay in Settings first.", color = p.muted, style = MaterialTheme.typography.bodySmall)
        if (error.isNotBlank()) {
            Text(error,
                color = p.danger, style = MaterialTheme.typography.bodySmall)
        }
        val d = data ?: return@Column
        val list = d.optJSONArray("projects").objs()
        // Fleet summary across projects: only counted from relay records.
        val running = list.count { activityTone(it) in setOf(Tone.Active, Tone.Ci, Tone.Auto) }
        val waiting = list.count { activityTone(it) == Tone.Waiting }
        val blocked = list.count { activityTone(it) == Tone.Blocked }
        val usage = usageOf(limits?.optJSONObject("totals"))
        Panel(Modifier.fillMaxWidth()) {
            Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                Stat("$running", "active", color = if (running > 0) p.info else p.text)
                Stat("$waiting", "need you", color = if (waiting > 0) p.warning else p.text)
                Stat("$blocked", "blocked", color = if (blocked > 0) p.danger else p.text)
                Stat("${usage.turns}", "agent turns")
                Stat(if (usage.anyReported) compactNumber(usage.tokens) else "—", "tokens reported")
            }
            QuotaStrip(limits?.optJSONObject("limits"))
        }
        if (!d.optBoolean("github")) {
            Text("No GitHub token on the relay: projects can plan but cannot create repositories.", color = p.warning,
                style = MaterialTheme.typography.bodySmall)
        }
        if (list.isEmpty()) {
            Panel(Modifier.fillMaxWidth()) {
                Text("No projects yet", style = MaterialTheme.typography.titleSmall)
                Text("Describe an idea. The manager plans it, asks for approvals, and Codex agents build it in GitHub.",
                    style = MaterialTheme.typography.bodySmall, color = p.muted)
            }
        }
        val wide = LocalConfiguration.current.screenWidthDp >= 720
        list.chunked(if (wide) 2 else 1).forEach { row ->
            Row(horizontalArrangement = Arrangement.spacedBy(dens.gap)) {
                row.forEach { ProjectCard(it, it.strOrNull("name") ?: it.str("title"), Modifier.weight(1f)) { open(it.str("id")) } }
                if (row.size == 1 && wide) Spacer(Modifier.weight(1f))
            }
        }
    }
}

@Composable
internal fun ProjectCard(s: JSONObject, name: String, modifier: Modifier, open: () -> Unit) {
    val p = palette
    val status = s.str("status")
    val tone = activityTone(s)
    val counts = s.optJSONObject("tasks")
    fun n(k: String) = counts?.optInt(k) ?: 0
    val total = counts?.keys()?.asSequence()?.sumOf { counts.optInt(it) } ?: 0
    Panel(modifier, onClick = open, accent = toneColor(tone)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            StatusDot(toneColor(tone), pulsing = tone == Tone.Active)
            Spacer(Modifier.width(8.dp))
            Text(name, style = MaterialTheme.typography.titleSmall,
                modifier = Modifier.weight(1f))
            s.optInt("pending_approvals").takeIf { it > 0 }?.let { Pill("$it decision${if (it > 1) "s" else ""}", p.warning) }
        }
        Text(PROJECT_STATUS[status] ?: status, style = MaterialTheme.typography.labelMedium, color = toneColor(tone))
        if (total > 0) {
            StackBar(listOf(n("done") to p.success, (n("working") + n("fixing")) to p.info, (n("ci") + n("merging")) to roleColor("manager"),
                n("review") to p.warning, n("failed") to p.danger, (n("todo") + n("skipped")) to p.overlay))
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            if (total > 0) Text("${n("done")}/$total tasks", style = MaterialTheme.typography.labelSmall, color = p.muted)
            Text("${s.optInt("iterations")}/${s.optInt("max_iterations")} iterations", style = MaterialTheme.typography.labelSmall, color = p.muted)
            val u = usageOf(s.optJSONObject("usage"))
            if (u.anyReported) Text("${compactNumber(u.tokens)} tok", style = MaterialTheme.typography.labelSmall, color = p.muted)
            Spacer(Modifier.weight(1f))
            Text(ago((s.optDouble("updated", 0.0) * 1000).toLong()), style = MaterialTheme.typography.labelSmall, color = p.faint)
        }
        s.strOrNull("repository")?.let { Text(it, style = MaterialTheme.typography.labelSmall.copy(fontFamily = Mono), color = p.faint) }
        s.optJSONObject("latest_build")?.let { b ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                StatusDot(p.success, size = 6.dp)
                Spacer(Modifier.width(6.dp))
                Text("Verified build · ${b.str("title")}", style = MaterialTheme.typography.labelSmall, color = p.success,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

/** Provider subscription windows from the official read; says so when unavailable instead of guessing. */
@Composable
internal fun QuotaStrip(limits: JSONObject?) {
    val p = palette
    if (limits == null) return
    if (!limits.optBoolean("available")) {
        Text("Codex quota: " + limits.str("reason").ifBlank { "not available" }, style = MaterialTheme.typography.labelSmall, color = p.faint)
        return
    }
    val snaps = listOfNotNull(limits.optJSONObject("primary")) + limits.optJSONArray("by_limit").objs()
    val seen = mutableSetOf<List<Any?>>()
    snaps.forEach { s ->
        s.optJSONArray("windows").objs().forEach window@{ w ->
            val used = w.dbl("used_percent")?.toInt() ?: return@window
            val duplicate = listOf(w.dbl("window_minutes"), w.dbl("resets_at"), used)
            if (duplicate.take(2).any { it != null } && !seen.add(duplicate)) return@window
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(listOfNotNull(s.strOrNull("name") ?: "Codex", w.optInt("window_minutes").takeIf { it > 0 }?.let { windowLabel(it) })
                    .joinToString(" · "), style = MaterialTheme.typography.labelSmall, color = p.muted, modifier = Modifier.width(120.dp),
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
                Meter(used / 100f, if (used >= 90) p.danger else if (used >= 70) p.warning else p.accent, Modifier.weight(1f))
                Text(" $used%", style = MaterialTheme.typography.labelSmall, color = p.text)
                w.optLong("resets_at").takeIf { it > 0 }?.let {
                    Text(" · resets ${ago(it * 1000)}", style = MaterialTheme.typography.labelSmall, color = p.faint)
                }
            }
        }
    }
}

private fun windowLabel(minutes: Int) = when {
    minutes >= 10080 && minutes % 10080 == 0 -> "${minutes / 10080}w"
    minutes >= 1440 && minutes % 1440 == 0 -> "${minutes / 1440}d"
    minutes >= 60 -> "${minutes / 60}h"
    else -> "${minutes}m"
}

// =====================================================================================================
// Project command center
// =====================================================================================================

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun ProjectScreen(model: WorkspaceModel, pid: String, visible: Boolean, back: () -> Unit) {
    var project by remember(pid) { mutableStateOf<JSONObject?>(null) }
    var snapshot by remember(pid) { mutableStateOf<JSONObject?>(null) }
    var providerData by remember(pid) { mutableStateOf<JSONObject?>(null) }
    var activity by remember(pid) { mutableStateOf<JSONObject?>(null) }
    var limits by remember(pid) { mutableStateOf<JSONObject?>(null) }
    var error by remember { mutableStateOf("") }
    var note by remember { mutableStateOf("") }
    var tick by remember { mutableIntStateOf(0) }
    var tab by rememberSaveable(pid) { mutableStateOf("overview") }
    var inspect by remember { mutableStateOf<Agent?>(null) }
    var feedbackOpen by remember { mutableStateOf(false) }
    var feedbackBuild by remember { mutableStateOf<JSONObject?>(null) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(pid, tick, visible) {
        if (!visible) return@LaunchedEffect
        while (true) {
            try {
                project = model.projects("/$pid")
                error = ""
            } catch (e: Exception) {
                if (e is CancellationException) throw e
                error = projectReadError(e, project != null)
            }
            delay(if (error.isEmpty()) 5000 else 2000)
        }
    }
    LaunchedEffect(pid, tick, visible) {
        if (!visible) return@LaunchedEffect
        while (true) {
            snapshot = supplementalProjectRead { model.projects("/$pid/agents") } ?: snapshot
            activity = supplementalProjectRead { model.projects("/$pid/activity?limit=150") } ?: activity
            delay(10000)
        }
    }
    LaunchedEffect(pid, visible) {
        if (!visible) return@LaunchedEffect
        while (true) {
            providerData = supplementalProjectRead { model.projects("/providers") } ?: providerData
            limits = supplementalProjectRead { model.projects("/usage") }?.optJSONObject("limits") ?: limits
            delay(60000)
        }
    }
    fun send(path: String, body: JSONObject, done: String) {
        scope.launch {
            try {
                model.projects("/$pid$path", body)
                note = done
                tick++
            } catch (e: Exception) {
                if (e is CancellationException) throw e
                note = describe(e)
            }
        }
    }
    val p = palette
    var renaming by rememberSaveable(pid) { mutableStateOf(false) }
    Column(Modifier.fillMaxSize()) {
        val pr = project
        if (pr == null) {
            Row(Modifier.padding(dens.pad), verticalAlignment = Alignment.CenterVertically) {
                QuietButton("‹ Projects", onClick = back)
                Spacer(Modifier.width(10.dp))
                if (error.isBlank()) CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp) else Text(error, color = p.danger)
            }
            return@Column
        }
        Header(pr, pr.strOrNull("name") ?: pr.str("title"), back, note, error, rename = if (snapshot != null || pr.has("name")) ({ renaming = true }) else null, send = ::send, feedback = { feedbackBuild = null; feedbackOpen = true }, configure = { tab = "settings" })
        val pending = pr.optJSONArray("approvals").objs().count { it.str("status") == "pending" } +
            (if (pr.str("status") in setOf("answering", "uncertain")) 1 else 0)
        TabStrip(
            listOf("overview" to "Overview", "agents" to "Agents", "tasks" to "Tasks", "activity" to "Activity",
                "resources" to "Resources", "builds" to "Builds", "settings" to "Settings"),
            tab, { tab = it }, badges = mapOf("overview" to pending),
        )
        Box(Modifier.weight(1f).fillMaxWidth()) {
            when (tab) {
                "overview" -> OverviewTab(model, pr, activity, snapshot, ::send, openTab = { tab = it }, inspect = { inspect = it })
                "agents" -> AgentsTab(pr, snapshot) { inspect = it }
                "tasks" -> TasksTab(pr, activity, snapshot)
                "activity" -> ActivityTab(pr, activity)
                "resources" -> ResourcesTab(pr, activity, limits, providerData) {
                    scope.launch { providerData = optionalProjectRead { model.projects("/providers") } ?: providerData; limits = runCatching { model.projects("/usage?refresh=true") }.getOrNull()?.optJSONObject("limits") ?: limits }
                }
                "builds" -> BuildsTab(pr, ::send) { feedbackBuild = it; feedbackOpen = true }
                "settings" -> ProjectSettingsTab(model, pr, ::send)
            }
        }
    }
    if (renaming) {
        var name by rememberSaveable(pid) { mutableStateOf(project?.strOrNull("name") ?: project?.str("title").orEmpty()) }
        AlertDialog(
            onDismissRequest = { renaming = false },
            title = { Text("Project display name") },
            text = { OutlinedTextField(name, { name = it.take(60) }, singleLine = true,
                label = { Text("Short name") }) },
            confirmButton = { TextButton(enabled = name.isNotBlank(), onClick = { send("/rename", JSONObject().put("name", name.trim()), "Name update queued."); renaming = false }) { Text("Save") } },
            dismissButton = { TextButton(onClick = { renaming = false }) { Text("Cancel") } },
        )
    }
    inspect?.let { selected ->
        val a = project?.let { agentsOf(it, snapshot) }?.firstOrNull { it.id == selected.id } ?: selected
        ModalBottomSheet(onDismissRequest = { inspect = null }, containerColor = p.surface) {
            AgentDetail(project ?: return@ModalBottomSheet, activity, snapshot, a) { inspect = it }
        }
    }
    if (feedbackOpen) {
        var text by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { feedbackOpen = false },
            containerColor = p.surface,
            title = { Text(feedbackBuild?.let { "Feedback on ${it.str("title")}" } ?: "Feedback for the team") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("Added as the next task, ahead of the backlog.", style = MaterialTheme.typography.bodySmall, color = p.muted)
                    OutlinedTextField(text, { text = it }, minLines = 3, modifier = Modifier.fillMaxWidth())
                }
            },
            confirmButton = {
                TextButton(enabled = text.isNotBlank(), onClick = {
                    val context = feedbackBuild?.let { b ->
                        "Build run #${b.str("run")} from task ${b.str("task")}, commit ${b.str("sha").take(12)}. "
                    }.orEmpty()
                    // The current feedback contract preserves this context in the task objective.
                    send("/feedback", JSONObject().put("text", (context + text.trim()).take(2000)), "Feedback queued as the next task.")
                    feedbackOpen = false
                }) { Text("Send") }
            },
            dismissButton = { TextButton(onClick = { feedbackOpen = false }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun Header(pr: JSONObject, name: String, back: () -> Unit, note: String, error: String, rename: (() -> Unit)?,
                   send: (String, JSONObject, String) -> Unit, feedback: () -> Unit, configure: () -> Unit) {
    val p = palette
    val context = LocalContext.current
    val status = pr.str("status")
    val tone = activityTone(pr)
    Column(Modifier.fillMaxWidth().background(p.bg).padding(horizontal = dens.pad + 2.dp, vertical = dens.row),
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("‹", style = MaterialTheme.typography.titleLarge, color = p.muted,
                modifier = Modifier.clip(RoundedCornerShape(6.dp)).clickable(onClick = back).padding(horizontal = 6.dp))
            Column(Modifier.weight(1f)) {
                Text(name, style = MaterialTheme.typography.titleLarge, modifier = if (rename == null) Modifier else Modifier.clickable(onClickLabel = "Edit project display name", onClick = rename))
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    StatusDot(toneColor(tone), pulsing = tone == Tone.Active && pr.optJSONObject("active") != null)
                    Text(pr.optJSONObject("activity")?.strOrNull("label") ?: PROJECT_STATUS[status] ?: status,
                        style = MaterialTheme.typography.labelMedium, color = toneColor(tone))
                    pr.strOrNull("repository")?.let { repo ->
                        Text("GitHub ↗", style = MaterialTheme.typography.labelSmall.copy(fontFamily = Mono), color = p.faint,
                            maxLines = 1, overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.clickable { openWebLink(context, "https://github.com/$repo") })
                    }
                }
            }
        }
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            if (status == "uncertain") {
                PrimaryButton("Retry step") { send("/control", JSONObject().put("action", "retry"), "Retrying after inspection…") }
                QuietButton("Skip task", tint = p.warning) { send("/control", JSONObject().put("action", "skip"), "Skipping the active task…") }
            } else if (status in setOf("paused", "blocked", "stopped", "done")) {
                if (status != "done") PrimaryButton(if (status == "blocked" && pr.strOrNull("blocked_task") != null) "Resume / retry" else "Resume") { send("/control", JSONObject().put("action", "resume"), "Resuming…") }
            } else {
                QuietButton("❚❚ Pause") { send("/control", JSONObject().put("action", "pause"), "Pausing after the current step…") }
            }
            if (status !in setOf("stopped", "done")) QuietButton("■ Stop", tint = p.danger) { send("/control", JSONObject().put("action", "stop"), "Stopping after the current step…") }
            if (pr.strOrNull("repository") != null && status in setOf("paused", "blocked", "stopped", "done", "awaiting_approval", "needs_environment")) {
                QuietButton("↻ Re-check repository") { send("/control", JSONObject().put("action", "recheck"), "Checking the repository…") }
            }
            if (status != "uncertain") QuietButton("✎ Feedback", onClick = feedback)
            QuietButton("⚙ Configure", onClick = configure)
        }
        if (pr.str("reason").isNotBlank() && status in setOf("paused", "blocked", "stopped", "done", "uncertain")) {
            Text(pr.str("reason"), style = MaterialTheme.typography.bodySmall, color = if (tone == Tone.Blocked) p.danger else p.muted)
        } else activityLine(pr)?.let { line ->
            Text(line, style = MaterialTheme.typography.bodySmall, color = if (tone == Tone.Waiting) p.warning else p.muted)
        }
        if (note.isNotBlank()) Text(note, style = MaterialTheme.typography.labelSmall, color = p.accent)
        if (error.isNotBlank()) Text(error, style = MaterialTheme.typography.labelSmall, color = p.danger)
    }
}

// ---- Overview ----------------------------------------------------------------------------------------

@Composable
private fun OverviewTab(model: WorkspaceModel, pr: JSONObject, activity: JSONObject?, snapshot: JSONObject?, send: (String, JSONObject, String) -> Unit,
                        openTab: (String) -> Unit, inspect: (Agent) -> Unit) {
    val p = palette
    val context = LocalContext.current
    val tasks = pr.optJSONArray("tasks").objs()
    val done = tasks.count { it.str("status") == "done" }
    val agents = agentsOf(pr, snapshot).filter { it.current || it.tone == Tone.Active }
    val usage = usageOf(pr.optJSONObject("usage"))
    val wide = LocalConfiguration.current.screenWidthDp >= 720
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(dens.pad + 2.dp), verticalArrangement = Arrangement.spacedBy(dens.gap)) {
        NeedsYou(pr, send)
        // Hero: progress ring + objective + limits
        Panel(Modifier.fillMaxWidth()) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Ring(if (tasks.isEmpty()) 0f else done.toFloat() / tasks.size, p.success, if (tasks.isEmpty()) "—" else "$done/${tasks.size}", "tasks")
                Spacer(Modifier.width(14.dp))
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    SectionLabel("Current objective")
                    val active = pr.optJSONObject("active")
                    val current = tasks.firstOrNull { it.str("status") in setOf("working", "fixing", "ci", "merging", "review") }
                    val next = pr.optJSONObject("next")
                    val nextTask = next?.let { n -> tasks.firstOrNull { it.str("id") == n.str("task") } }
                    val objective = when {
                        next != null && nextTask != null -> when (next.str("state")) {
                            "next" -> "Next: " + taskTitle(nextTask)
                            "blocked" -> "Blocked: " + taskTitle(nextTask)
                            else -> taskTitle(nextTask)
                        }
                        current != null -> taskTitle(current)
                        active?.str("role") == "manager" -> "Manager: " + (PROJECT_STATUS[pr.str("status")] ?: "planning")
                        else -> tasks.firstOrNull { it.str("id") == nextTask(pr) }?.let { "Next: " + taskTitle(it) }
                            ?: (PROJECT_STATUS[pr.str("status")] ?: pr.str("status"))
                    }
                    Text(objective, style = MaterialTheme.typography.titleSmall)
                    next?.strOrNull("reason")?.let { Text(it.replaceFirstChar { c -> c.uppercase() }, style = MaterialTheme.typography.labelSmall, color = p.muted) }
                    current?.let { t ->
                        val col = BOARD.first { it.key == boardColumn(pr, t, null) }
                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            Pill(col.label, columnColor(col.key))
                            t.optJSONObject("agent")?.let { a -> Pill(Roles.label(a.str("role")), roleColor(a.str("role"))) }
                            if (t.optInt("attempts") > 1 || t.optInt("ci_attempts") > 0) Pill("retry ${t.optInt("attempts") + t.optInt("ci_attempts") - 1}", p.warning)
                        }
                    }
                }
            }
            val maxH = pr.optDouble("max_hours", 8.0)
            val dev = pr.optJSONObject("timing")?.dbl("development")
            if (dev != null) LimitRow("Development time", "${duration(dev)} of ${maxH}h", (dev / (maxH * 3600)).toFloat())
            else {
                val elapsed = nowSeconds() - pr.optDouble("started_at", nowSeconds())
                LimitRow("Time", "${duration(elapsed)} of ${maxH.toInt()}h", (elapsed / (maxH * 3600)).toFloat())
            }
            LimitRow("Iterations", "${pr.optInt("iterations")} of ${pr.optInt("max_iterations")}",
                pr.optInt("iterations").toFloat() / pr.optInt("max_iterations").coerceAtLeast(1))
        }
        // Team + resources side by side on wide screens
        val team: @Composable (Modifier) -> Unit = { m ->
            Panel(m) {
                SectionLabel("Team") { Text("Agents ›", style = MaterialTheme.typography.labelSmall, color = p.accent, modifier = Modifier.clickable { openTab("agents") }) }
                Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                    listOf(Tone.Active, Tone.Ci, Tone.Waiting, Tone.Blocked).forEach { t ->
                        Stat("${agents.count { it.tone == t }}", toneLabel(t).lowercase(), color = if (agents.any { it.tone == t } && t != Tone.Idle) toneColor(t) else p.text)
                    }
                }
                if (agents.isEmpty()) Text("No agent has run yet.", style = MaterialTheme.typography.bodySmall, color = p.muted)
                agents.sortedBy { it.tone.ordinal }.take(5).forEach { a -> AgentLine(a, pr) { inspect(a) } }
            }
        }
        val resources: @Composable (Modifier) -> Unit = { m ->
            Panel(m) {
                SectionLabel("Resources") { Text("Details ›", style = MaterialTheme.typography.labelSmall, color = p.accent, modifier = Modifier.clickable { openTab("resources") }) }
                Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                    Stat(if (pr.has("usage")) "${usage.turns}" else "—", "agent turns")
                    Stat(if (pr.has("usage")) duration(usage.seconds) else "—", "agent time")
                    Stat(if (usage.anyReported) compactNumber(usage.tokens) else "—", "tokens")
                }
                val turns = activity?.optJSONArray("turns").objs().reversed().takeLast(30)
                if (turns.isNotEmpty()) Bars(turns.mapNotNull { turnTokens(it)?.toFloat() }, p.accent)
                Text(
                    if (usage.anyReported) "Provider-reported on ${usage.reported} of ${usage.turns} turns."
                    else "Token usage unavailable for these turns.",
                    style = MaterialTheme.typography.labelSmall, color = p.faint,
                )
            }
        }
        if (wide) Row(horizontalArrangement = Arrangement.spacedBy(dens.gap)) { team(Modifier.weight(1f)); resources(Modifier.weight(1f)) }
        else { team(Modifier.fillMaxWidth()); resources(Modifier.fillMaxWidth()) }
        // Board summary
        if (tasks.isNotEmpty()) {
            Panel(Modifier.fillMaxWidth(), onClick = { openTab("tasks") }) {
                SectionLabel("Tasks")
                val next = nextTask(pr)
                val grouped = tasks.groupBy { boardColumn(pr, it, next) }
                StackBar(BOARD.map { (grouped[it.key]?.size ?: 0) to columnColor(it.key) }, height = 8.dp)
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    BOARD.filter { grouped[it.key] != null }.forEach { c ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            StatusDot(columnColor(c.key), size = 6.dp)
                            Text(" ${c.label} ${grouped[c.key]?.size}", style = MaterialTheme.typography.labelSmall, color = p.muted)
                        }
                    }
                }
            }
        }
        pr.optJSONArray("events").objs()
            .filter { it.str("kind") in setOf("build", "merge", "decision", "approval", "failover", "blocked", "error", "review") }
            .take(3).takeIf { it.isNotEmpty() }?.let { recent ->
                Panel(Modifier.fillMaxWidth()) {
                    SectionLabel("Recent activity") { QuietButton("Timeline") { openTab("activity") } }
                    recent.forEach { e ->
                        Text(e.str("text"), style = MaterialTheme.typography.bodySmall, color = p.muted)
                    }
                }
            }
        val clipboard = androidx.compose.ui.platform.LocalClipboardManager.current
        QuietButton("Copy sanitized diagnostics") {
            clipboard.setText(androidx.compose.ui.text.AnnotatedString(diagnosticReport(pr)))
        }
        // Latest build
        pr.optJSONArray("builds").objs().firstOrNull()?.let { b ->
            Panel(Modifier.fillMaxWidth(), accent = p.success) {
                SectionLabel("Latest passing CI run")
                Text(b.str("title"), style = MaterialTheme.typography.titleSmall)
                BuildSource(pr, b)
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    b.optJSONArray("artifacts").objs().forEach { a -> QuietButton("↓ ${a.str("name")}", tint = p.success) { openWebLink(context, a.str("url")) } }
                }
            }
        }
        pr.optJSONObject("plan")?.let { plan ->
            Panel(Modifier.fillMaxWidth()) {
                SectionLabel("Plan")
                Text(plan.str("summary"), style = MaterialTheme.typography.bodySmall)
                Text(listOf(plan.str("platform"), plan.str("stack"), "build: " + plan.str("build")).filter { it.isNotBlank() }.joinToString(" · "),
                    style = MaterialTheme.typography.labelSmall, color = p.faint)
            }
        }
    }
}

@Composable
private fun LimitRow(label: String, value: String, fraction: Float) {
    val p = palette
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(label, style = MaterialTheme.typography.labelSmall, color = p.muted, modifier = Modifier.width(72.dp))
        Meter(fraction, if (fraction >= 0.9f) p.danger else if (fraction >= 0.7f) p.warning else p.accent, Modifier.weight(1f))
        Text("  $value", style = MaterialTheme.typography.labelSmall, color = p.text)
    }
}

/** Owner decisions first: answers, approvals, interrupted operations. */
@Composable
private fun NeedsYou(pr: JSONObject, send: (String, JSONObject, String) -> Unit) {
    val p = palette
    val context = LocalContext.current
    if (pr.str("status") == "answering") {
        Panel(Modifier.fillMaxWidth(), accent = p.warning) {
            SectionLabel("The manager asks")
            pr.optJSONArray("questions").strs().forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) }
            var answers by remember { mutableStateOf("") }
            OutlinedTextField(answers, { answers = it }, minLines = 3, modifier = Modifier.fillMaxWidth(), placeholder = { Text("Your answers") })
            PrimaryButton("Send answers", enabled = answers.isNotBlank()) { send("/answers", JSONObject().put("answers", answers), "Sent to the manager.") }
        }
    }
    if (pr.str("status") == "uncertain") {
        Panel(Modifier.fillMaxWidth(), accent = p.danger) {
            SectionLabel("Interrupted operation")
            pr.optJSONObject("flight")?.let { f ->
                Text(f.str("operation"), style = MaterialTheme.typography.titleSmall)
                f.strOrNull("thread")?.let { Text("Codex thread $it", style = MaterialTheme.typography.labelSmall.copy(fontFamily = Mono), color = p.faint) }
            }
            Text("Check the Codex thread and GitHub first. Retry repeats the step; Skip task drops the active task.",
                style = MaterialTheme.typography.bodySmall, color = p.muted)
        }
    }
    pr.strOrNull("blocked_task")?.takeIf { pr.str("status") == "blocked" }?.let { id ->
        pr.optJSONArray("tasks").objs().firstOrNull { it.str("id") == id && it.str("status") in setOf("failed", "skipped") }
    }?.let { task -> BlockedTask(pr, task, send) }
    pr.optJSONArray("tasks").objs().filter { it.str("status") == "done" && it.optBoolean("docs_only") }.takeIf { it.isNotEmpty() }?.let { tasks ->
        Panel(Modifier.fillMaxWidth(), accent = p.warning) {
            SectionLabel("Completed without implementation")
            Text("These tasks merged documentation only, so their work was not delivered. Reopen to run them again with access to the whole repository; the merged pull requests are kept.",
                style = MaterialTheme.typography.bodySmall, color = p.muted)
            tasks.forEach { t ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(taskTitle(t), style = MaterialTheme.typography.labelLarge, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        Text("PR #${t.optInt("pr")}: " + t.optJSONArray("changed").strs().joinToString(", "),
                            style = MaterialTheme.typography.labelSmall.copy(fontFamily = Mono), color = p.faint, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                    QuietButton("Reopen") { send("/control", JSONObject().put("action", "reopen").put("task", t.str("id")), "Reopening ${t.str("id")}…") }
                }
            }
        }
    }
    pr.optJSONObject("repo_check")?.takeIf { check ->
        !check.optBoolean("ok") || pr.str("status") == "checking_repo" ||
            pr.optJSONArray("approvals").objs().any { it.str("kind") == "add_workflow" && it.str("status") == "pending" }
    }?.let { check -> Panel(Modifier.fillMaxWidth(), accent = if (check.optBoolean("ok")) p.warning else p.danger) { RepositoryCheckView(check) } }
    if (pr.str("status") != "awaiting_approval" && pr.str("status") != "needs_environment") return
    pr.optJSONArray("approvals").objs().filter { it.str("status") == "pending" }.forEach { a ->
        Panel(Modifier.fillMaxWidth(), accent = p.warning) {
            SectionLabel(when (a.str("kind")) {
                "create_repo" -> "Create repository"; "use_repo" -> "Use repository"; "start_task" -> "Start task"
                "merge" -> "Merge"; "environment" -> "Codex environment"; "failover" -> "Provider failover"
                "restart_task" -> "Replace closed PR"; "change_ci" -> "Changed CI workflow"
                "add_workflow" -> "Add CI workflow"; else -> "Decision"
            })
            Text(a.str("text"), style = MaterialTheme.typography.bodyMedium)
            if (a.str("kind") == "environment") {
                var env by remember { mutableStateOf("") }
                QuietButton("Open Codex environments ↗") { openWebLink(context, "https://chatgpt.com/codex/settings/environments") }
                OutlinedTextField(env, { env = it.trim() }, singleLine = true, placeholder = { Text("Environment link or ID") }, modifier = Modifier.fillMaxWidth())
                PrimaryButton("Save environment", enabled = env.isNotBlank()) { send("/environment", JSONObject().put("reference", env), "Environment saved.") }
            } else {
                var name by remember(a.str("id")) { mutableStateOf(a.str("value")) }
                if (a.str("kind") == "create_repo") {
                    OutlinedTextField(name, { name = it.trim() }, singleLine = true, placeholder = { Text("Repository name") }, modifier = Modifier.fillMaxWidth())
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    PrimaryButton("Approve") {
                        val body = JSONObject().put("decision", "approve")
                        if (a.str("kind") == "create_repo" && name.isNotBlank()) body.put("value", name)
                        send("/approvals/${a.str("id")}", body, "Approved.")
                    }
                    QuietButton("Reject", tint = p.danger) { send("/approvals/${a.str("id")}", JSONObject().put("decision", "reject"), "Rejected.") }
                }
            }
        }
    }
}

/** A task the scheduler stopped on: the exact failure and the owner's recovery choices. */
@Composable
private fun BlockedTask(pr: JSONObject, task: JSONObject, send: (String, JSONObject, String) -> Unit) {
    val p = palette
    val id = task.str("id")
    var addressing by remember(id) { mutableStateOf(false) }
    val failure = task.optJSONObject("last_failure")
    val queued = pr.optJSONArray("tasks").objs().count { it.optBoolean("feedback") && it.str("status") == "todo" }
    Panel(Modifier.fillMaxWidth(), accent = p.danger) {
        SectionLabel("Blocked task")
        Text(taskTitle(task), style = MaterialTheme.typography.titleSmall)
        Text(failure?.strOrNull("reason")?.replaceFirstChar { it.uppercase() } ?: pr.str("reason"),
            style = MaterialTheme.typography.bodySmall, color = p.danger)
        failure?.strOrNull("detail")?.takeIf { it.isNotBlank() }?.let {
            Text(it, style = MaterialTheme.typography.labelSmall.copy(fontFamily = Mono), color = p.muted, maxLines = 6, overflow = TextOverflow.Ellipsis)
        }
        val tries = task.optJSONArray("history").objs().size
        if (tries > 0) Text("$tries recorded failure${if (tries == 1) "" else "s"}; the next attempt is given them to diagnose.",
            style = MaterialTheme.typography.labelSmall, color = p.faint)
        if (queued > 0) Text("$queued feedback task${if (queued == 1) "" else "s"} queued; feedback runs before this task.",
            style = MaterialTheme.typography.labelSmall, color = p.accent)
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            PrimaryButton("Address feedback") { addressing = true }
            QuietButton("↻ Retry") { send("/control", JSONObject().put("action", "retry").put("task", id), "Retrying $id with the failure diagnosed…") }
            QuietButton("✂ Replan") { send("/control", JSONObject().put("action", "replan").put("task", id), "The manager will split $id…") }
            QuietButton("Skip", tint = p.warning) { send("/control", JSONObject().put("action", "skip").put("task", id), "Skipping $id…") }
        }
    }
    if (addressing) {
        var text by remember(id) { mutableStateOf("") }
        var replace by remember(id) { mutableStateOf(false) }
        AlertDialog(
            onDismissRequest = { addressing = false },
            containerColor = p.surface,
            title = { Text("Feedback on $id") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Pill("Amend this task", if (!replace) p.accent else p.muted, filled = !replace) { replace = false }
                        Pill("Replace it", if (replace) p.accent else p.muted, filled = replace) { replace = true }
                    }
                    Text(if (replace) "A new feedback task replaces $id; tasks that depend on $id wait for it."
                         else "$id runs next with your guidance and its earlier failures.",
                        style = MaterialTheme.typography.bodySmall, color = p.muted)
                    OutlinedTextField(text, { text = it }, minLines = 3, modifier = Modifier.fillMaxWidth())
                }
            },
            confirmButton = {
                TextButton(enabled = text.isNotBlank(), onClick = {
                    send("/feedback", JSONObject().put("text", text.trim().take(2000)).put("task", id)
                        .put("mode", if (replace) "supersede" else "amend"), "Feedback applied to $id.")
                    addressing = false
                }) { Text("Send") }
            },
            dismissButton = { TextButton(onClick = { addressing = false }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun AgentLine(a: Agent, pr: JSONObject, onClick: () -> Unit) {
    val p = palette
    val task = a.task?.let { id -> pr.optJSONArray("tasks").objs().firstOrNull { it.str("id") == id } }
    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).clickable(onClick = onClick).padding(vertical = 3.dp),
        verticalAlignment = Alignment.CenterVertically) {
        RoleMark(a.role)
        Spacer(Modifier.width(8.dp))
        Column(Modifier.weight(1f)) {
            Text(Roles.label(a.role) + (task?.let { " · " + it.str("title") } ?: ""), style = MaterialTheme.typography.labelLarge,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(agentModelLine(a), style = MaterialTheme.typography.labelSmall,
                color = p.faint, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        StatusDot(toneColor(a.tone), pulsing = a.tone == Tone.Active, size = 7.dp)
        Text(" " + toneLabel(a.tone), style = MaterialTheme.typography.labelSmall, color = toneColor(a.tone))
    }
}

// ---- Agents ------------------------------------------------------------------------------------------

private data class TreeRow(val depth: Int, val last: List<Boolean>, val agent: Agent)

@Composable
private fun AgentsTab(pr: JSONObject, snapshot: JSONObject?, inspect: (Agent) -> Unit) {
    val p = palette
    val agents = agentsOf(pr, snapshot)
    var showPast by rememberSaveable { mutableStateOf(false) }
    var network by rememberSaveable { mutableStateOf(true) }
    val visible = agents.filter { showPast || it.current || it.tone == Tone.Active }
    val branches = visible.groupBy { it.parent?.takeIf { parent -> visible.any { it.id == parent } } }
    val visited = mutableSetOf<String>()
    val rows = ArrayList<TreeRow>()
    fun add(a: Agent, ancestors: List<Boolean>) {
        if (!visited.add(a.id)) return
        rows += TreeRow(ancestors.size, ancestors, a)
        branches[a.id].orEmpty().forEachIndexed { index, child ->
            add(child, ancestors + (index == branches[a.id].orEmpty().lastIndex))
        }
    }
    branches[null].orEmpty().forEach { add(it, emptyList()) }
    visible.forEach { add(it, emptyList()) }
    Column(Modifier.fillMaxSize().padding(horizontal = dens.pad, vertical = 6.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            FilterPill("Network", network) { network = true }
            FilterPill("Tree", !network) { network = false }
            FilterPill(if (showPast) "All sessions" else "Current sessions", showPast) { showPast = !showPast }
        }
        if (network) AgentNetwork(pr, visible, snapshot, inspect, Modifier.weight(1f))
        else Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            if (rows.isEmpty()) Text("No agent sessions recorded yet.", color = p.muted)
            rows.forEach { row -> TreeLine(row, pr) { inspect(row.agent) } }
        }
    }
}

@Composable
private fun TreeLine(row: TreeRow, pr: JSONObject, onClick: () -> Unit) {
    val p = palette
    val indent = 18.dp
    val line = p.borderStrong
    Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min).clip(RoundedCornerShape(6.dp))
        .clickable(onClick = onClick), verticalAlignment = Alignment.CenterVertically) {
        // Connector gutter: vertical rails for open ancestors, elbow for this node.
        if (row.depth > 0) {
            Canvas(Modifier.width(indent * row.depth).fillMaxHeight()) {
                val step = indent.toPx()
                for (level in 0 until row.depth) {
                    val x = step * level + step / 2
                    val isOwn = level == row.depth - 1
                    val ancestorDone = row.last.getOrElse(level) { false }
                    if (isOwn) {
                        drawLine(line, Offset(x, 0f), Offset(x, if (ancestorDone) size.height / 2 else size.height), 1.5f)
                        drawLine(line, Offset(x, size.height / 2), Offset(x + step / 2, size.height / 2), 1.5f)
                    } else if (!ancestorDone) {
                        drawLine(line, Offset(x, 0f), Offset(x, size.height), 1.5f)
                    }
                }
            }
        }
        Box(Modifier.weight(1f).padding(vertical = 3.dp, horizontal = 4.dp)) {
            AgentNode(row.agent, pr)
        }
    }
}

@Composable
private fun TaskNode(id: String, pr: JSONObject) {
    val p = palette
    val task = pr.optJSONArray("tasks").objs().firstOrNull { it.str("id") == id } ?: return
    val col = boardColumn(pr, task, nextTask(pr))
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(id, style = MaterialTheme.typography.labelSmall.copy(fontFamily = Mono), color = p.faint)
        Spacer(Modifier.width(6.dp))
        Text(taskTitle(task), style = MaterialTheme.typography.labelLarge, color = p.muted, modifier = Modifier.weight(1f))
        Pill(BOARD.first { it.key == col }.label, columnColor(col))
    }
}

@Composable
private fun AgentNode(a: Agent, pr: JSONObject) {
    val p = palette
    val c = roleColor(a.role)
    val shape = RoundedCornerShape(8.dp)
    Row(Modifier.fillMaxWidth().clip(shape).background(if (a.tone == Tone.Active) c.copy(alpha = 0.08f) else p.raised)
        .border(1.dp, if (a.tone == Tone.Active) c.copy(alpha = 0.6f) else p.border, shape).padding(8.dp),
        verticalAlignment = Alignment.CenterVertically) {
        RoleMark(a.role, 26.dp)
        Spacer(Modifier.width(8.dp))
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(1.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(Roles.label(a.role), style = MaterialTheme.typography.labelLarge, color = c)
                Text("  " + Providers.label(a.provider), style = MaterialTheme.typography.labelSmall, color = Providers.color(a.provider))
                if (!a.current && a.tone != Tone.Active) Text("  previous", style = MaterialTheme.typography.labelSmall, color = p.faint)
            }
            Text(modelLabel(a.model, a.source) + (a.confirmed?.let { "  →  $it (confirmed)" } ?: ""),
                style = MaterialTheme.typography.labelSmall.copy(fontFamily = Mono), color = p.text, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(listOfNotNull(
                a.effort?.let { "effort $it · not applied" },
                a.turns?.let { "$it turn${if (it == 1) "" else "s"}" },
                a.seconds?.let { duration(it) },
                a.tokens?.let { "${compactNumber(it)} tok" },
                if (!a.recorded && !a.starting) "not recorded" else null,
            ).joinToString(" · ").ifBlank { "starting…" }, style = MaterialTheme.typography.labelSmall, color = p.faint, maxLines = 1)
        }
        Column(horizontalAlignment = Alignment.End) {
            StatusDot(toneColor(a.tone), pulsing = a.tone == Tone.Active)
            Text(toneLabel(a.tone), style = MaterialTheme.typography.labelSmall, color = toneColor(a.tone))
        }
    }
}

@Composable
private fun AgentDetail(pr: JSONObject, activity: JSONObject?, snapshot: JSONObject?, a: Agent, open: (Agent) -> Unit) {
    val p = palette
    val all = agentsOf(pr, snapshot)
    val turns = activity?.optJSONArray("turns").objs().filter { (a.session != null && it.strOrNull("thread") == a.session) || it.strOrNull("agent") == a.id || (a.starting && it.str("role") == a.role && it.strOrNull("task") == a.task) }
    val children = all.filter { it.parent == a.id && it.id != a.id }
    val tasks = (turns.mapNotNull { it.strOrNull("task") } + a.history + listOfNotNull(a.task)).distinct()
    Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            RoleMark(a.role, 32.dp)
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text(Roles.label(a.role) + " agent", style = MaterialTheme.typography.titleMedium)
                Text(Providers.label(a.provider), style = MaterialTheme.typography.labelMedium, color = Providers.color(a.provider))
            }
            Pill(toneLabel(a.tone), toneColor(a.tone))
        }
        Panel(Modifier.fillMaxWidth()) {
            KeyValue("Requested model", modelLabel(a.model, a.source), mono = true)
            KeyValue("Model source", a.source)
            KeyValue("Confirmed model", a.confirmed ?: "Not reported", valueColor = if (a.confirmed == null) p.faint else p.success, mono = a.confirmed != null)
            KeyValue("Reasoning effort", a.effort?.let {
                when (a.effortApplied) {
                    true -> "$it · applied"
                    false -> "$it · not applied"
                    null -> "$it requested · application unconfirmed"
                }
            } ?: "Provider default")
            KeyValue("Session", a.session ?: "Unavailable", mono = true)
            a.execution?.let { KeyValue("Execution", if (it == "local_cli") "CLI on relay host" else "Provider hosted") }
            a.created?.let { KeyValue("Started", ago((it * 1000).toLong())) }
            a.turns?.let { KeyValue("Turns", it.toString()) }
            a.seconds?.let { KeyValue("Execution time", duration(it)) }
            KeyValue("Tokens", a.tokens?.let { "${compactNumber(it)} (provider-reported thread total)" } ?: "Not reported")
        }
        SectionLabel("Instructions")
        Text(a.instructions ?: "No agent-specific instructions recorded.", style = MaterialTheme.typography.bodySmall, color = p.muted)
        all.firstOrNull { it.id == a.parent && it.id != a.id }?.let { parent ->
            SectionLabel("Parent agent")
            AgentLine(parent, pr) { open(parent) }
        }
        if (tasks.isNotEmpty()) {
            SectionLabel("Task history")
            tasks.forEach { id -> TaskNode(id, pr) }
        }
        SectionLabel("Conversation turns")
        if (turns.isEmpty()) Text("No recorded turns for this thread.", style = MaterialTheme.typography.bodySmall, color = p.faint)
        turns.forEach { TurnRow(it) }
        Text("Recorded turn metadata includes timing, models and provider usage when available.", style = MaterialTheme.typography.labelSmall, color = p.faint)
        a.replacedBy?.let { replacement ->
            all.firstOrNull { it.id == replacement }?.let { next ->
                SectionLabel("Replacement")
                AgentLine(next, pr) { open(next) }
            }
        }
        if (children.isNotEmpty()) {
            SectionLabel("Child agents")
            children.forEach { c -> AgentLine(c, pr) { open(c) } }
        }
    }
}

@Composable
private fun TurnRow(t: JSONObject) {
    val p = palette
    var open by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).background(p.raised).clickable { open = !open }.padding(8.dp).animateContentSize()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            RoleMark(t.str("role"), 18.dp)
            Spacer(Modifier.width(6.dp))
            Text(Roles.label(t.str("role")) + (t.strOrNull("task")?.let { " · $it" } ?: ""), style = MaterialTheme.typography.labelMedium, modifier = Modifier.weight(1f))
            Text(duration(t.optDouble("seconds", 0.0)), style = MaterialTheme.typography.labelSmall, color = p.muted)
            Spacer(Modifier.width(8.dp))
            Text(turnTokens(t)?.let { compactNumber(it) + " tok" } ?: "— tok", style = MaterialTheme.typography.labelSmall, color = p.muted)
            Spacer(Modifier.width(8.dp))
            val ok = t.str("outcome") == "completed"
            StatusDot(if (ok) p.success else p.warning, size = 6.dp)
        }
        Text((t.strOrNull("requested_model") ?: "provider default") + (t.strOrNull("confirmed_model")?.let { " → $it" } ?: ""),
            style = MaterialTheme.typography.labelSmall.copy(fontFamily = Mono), color = p.faint)
        AnimatedVisibility(open) {
            Column(Modifier.padding(top = 4.dp)) {
                KeyValue("Started", ago((t.optDouble("started", 0.0) * 1000).toLong()))
                KeyValue("Outcome", t.str("outcome"))
                KeyValue("Model source", t.str("model_source"))
                KeyValue("Effort", t.strOrNull("requested_effort")?.let { "$it (not applied)" } ?: "provider default")
                KeyValue("Thread", (t.strOrNull("thread") ?: "—") + if (t.optBoolean("new_thread")) " (new)" else " (resumed)", mono = true)
                KeyValue("Prompt / reply", "${t.optInt("prompt_chars")} / ${t.optInt("reply_chars")} chars")
                t.optJSONObject("usage")?.let { u ->
                    KeyValue("Tokens", "in ${u.optLong("input_tokens")} (cached ${u.optLong("cached_input_tokens")}) · out ${u.optLong("output_tokens")} (reasoning ${u.optLong("reasoning_output_tokens")})")
                } ?: KeyValue("Tokens", "Not reported by the provider")
            }
        }
    }
}

// ---- Tasks -------------------------------------------------------------------------------------------

@Composable
private fun TasksTab(pr: JSONObject, activity: JSONObject?, snapshot: JSONObject?) {
    val p = palette
    val tasks = pr.optJSONArray("tasks").objs()
    val next = nextTask(pr)
    val agents = agentsOf(pr, snapshot)
    val active = pr.optJSONObject("active")
    fun assignment(t: JSONObject): Agent? {
        val taskId = t.str("id")
        val assignedId = snapshot?.optJSONArray("assignments").objs().filter { it.str("task") == taskId }
            .maxByOrNull { it.optDouble("at", 0.0) }?.strOrNull("agent")
        agents.firstOrNull { it.id == assignedId }?.let { return it }
        val agentId = if (active != null && active.strOrNull("task") == taskId) active.strOrNull("thread")
            else t.optJSONObject("agent")?.strOrNull("thread") ?: t.strOrNull("session")
        return agents.firstOrNull { (agentId != null && (it.id == agentId || it.session == agentId)) || (agentId == null && it.starting && it.task == taskId) }
    }
    val wide = LocalConfiguration.current.screenWidthDp >= 720
    val columnWidth: Dp = if (wide) 280.dp else (LocalConfiguration.current.screenWidthDp * 0.72f).dp
    var board by rememberSaveable { mutableStateOf(wide) }
    var filters by rememberSaveable { mutableStateOf(false) }
    var stage by rememberSaveable { mutableStateOf("all") }
    var provider by rememberSaveable { mutableStateOf("all") }
    var agentId by rememberSaveable { mutableStateOf("all") }
    val matched = tasks.filter { task ->
        val assigned = assignment(task)
        (stage == "all" || boardColumn(pr, task, next) == stage) &&
            (provider == "all" || provider == assigned?.provider) && (agentId == "all" || agentId == assigned?.id)
    }
    val grouped = matched.groupBy { boardColumn(pr, it, next) }
    if (tasks.isEmpty()) {
        Text("No backlog yet. The manager creates tasks after planning.", color = p.muted, modifier = Modifier.padding(16.dp),
            style = MaterialTheme.typography.bodySmall)
        return
    }
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.padding(horizontal = dens.pad, vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            FilterPill("List", !board) { board = false }
            FilterPill("Board", board) { board = true }
            val count = listOf(stage, provider, agentId).count { it != "all" }
            FilterPill(if (count > 0) "Filters ($count)" else "Filters", filters) { filters = !filters }
        }
        if (filters) Column(Modifier.padding(horizontal = dens.pad, vertical = 4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            FilterRow(listOf("all") + BOARD.map { it.key }, stage,
                { k -> BOARD.firstOrNull { it.key == k }?.label ?: "All stages" }, { p.accent }) { stage = it }
            FilterRow(listOf("all") + agents.map { it.provider }.distinct(), provider,
                { if (it == "all") "All providers" else Providers.label(it) }, { p.accent }) { provider = it }
            val assigned = tasks.mapNotNull(::assignment).distinctBy { it.id }
            FilterRow(listOf("all") + assigned.map { it.id }, agentId, { id ->
                assigned.firstOrNull { it.id == id }?.let { "${Roles.label(it.role)} · ${it.task ?: it.id.take(6)}" } ?: "All agents"
            }, { p.accent }) { agentId = it }
        }
        if (matched.isEmpty()) {
            Text("No tasks match these filters.", color = p.muted, modifier = Modifier.padding(dens.pad))
        } else {
            val groups = BOARD.filter { it.key in grouped }
            val render: @Composable (BoardColumn) -> Unit = { col ->
                val items = grouped[col.key].orEmpty()
                SectionLabel("${col.label} · ${items.size}")
                items.forEach { task -> key(task.str("id")) { TaskCard(pr, task, col.key, activity, assignment(task)) } }
            }
            if (board) {
                Row(Modifier.fillMaxSize().horizontalScroll(rememberScrollState()).padding(horizontal = dens.pad),
                    horizontalArrangement = Arrangement.spacedBy(dens.gap)) {
                    groups.forEach { col ->
                        Column(Modifier.width(columnWidth).fillMaxHeight().verticalScroll(rememberScrollState()),
                            verticalArrangement = Arrangement.spacedBy(dens.row)) { render(col) }
                    }
                }
            } else {
                Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = dens.pad),
                    verticalArrangement = Arrangement.spacedBy(dens.row)) {
                    groups.forEach { render(it) }
                }
            }
        }
    }
}

@Composable
private fun TaskCard(pr: JSONObject, t: JSONObject, column: String, activity: JSONObject?, assigned: Agent?) {
    val p = palette
    val context = LocalContext.current
    val repo = pr.strOrNull("repository")
    var open by remember(t.str("id")) { mutableStateOf(false) }
    val agent = t.optJSONObject("agent")
    val tasks = pr.optJSONArray("tasks").objs().associateBy { it.str("id") }
    Panel(Modifier.fillMaxWidth().animateContentSize(), onClick = { open = !open }, accent = columnColor(column)) {
        Row(verticalAlignment = Alignment.Top) {
            Text(taskTitle(t), style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
        }
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(5.dp), verticalAlignment = Alignment.CenterVertically) {
            if (t.str("phase").isNotBlank()) {
                StatusDot(roleColor(t.str("phase")), pulsing = true, size = 6.dp)
                Pill(Roles.label(t.str("phase")) + " working", roleColor(t.str("phase")))
            }
            if (assigned != null) {
                Pill("${Providers.label(assigned.provider)} · ${Roles.label(assigned.role)}", roleColor(assigned.role))
            } else if (agent != null) {
                Pill(Roles.label(agent.str("role")) + " · " + (agent.strOrNull("requested_model") ?: "default"), roleColor(agent.str("role")))
            }
            t.optInt("pr").takeIf { it > 0 }?.let { Pill("PR #$it", p.muted) }
            val retries = t.optInt("attempts").coerceAtLeast(1) - 1 + t.optInt("ci_attempts")
            if (retries > 0) Pill("$retries retr${if (retries == 1) "y" else "ies"}", p.warning)
            if (t.str("status") == "skipped") Pill(if (t.str("skipped_by") == "owner") "skipped by you" else "skipped", p.faint)
            if (t.str("status") == "superseded") Pill("replaced by " + t.optJSONArray("superseded_by").strs().joinToString(", "), p.faint)
            if (t.str("status") == "replanning") Pill("replanning", p.warning)
            t.strOrNull("replaces")?.let { Pill("replaces $it", p.muted) }
            if (t.optBoolean("feedback")) Pill("your feedback", p.accent)
            if (t.optBoolean("docs_only")) Pill("docs only", p.warning)
            if (t.optInt("context_rounds") > 0) Pill("${t.optInt("context_rounds")} file requests", p.muted)
        }
        val deps = t.optJSONArray("depends_on").strs()
        if (deps.isNotEmpty()) {
            Row(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("needs", style = MaterialTheme.typography.labelSmall, color = p.faint)
                deps.forEach { d ->
                    val s = tasks[d]?.str("status")
                    Pill(d, when (s) { "done" -> p.success; "failed", "skipped" -> p.danger; else -> p.muted })
                }
            }
        }
        AnimatedVisibility(open) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(t.str("objective"), style = MaterialTheme.typography.bodySmall)
                SectionLabel("Acceptance")
                Text(t.str("acceptance"), style = MaterialTheme.typography.bodySmall, color = p.muted)
                if (t.str("summary").isNotBlank()) {
                    SectionLabel("Agent summary")
                    Text(t.str("summary"), style = MaterialTheme.typography.bodySmall, color = p.muted)
                }
                t.strOrNull("branch")?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = p.muted) }
                for ((field, label) in listOf("requested_files" to "Requested files", "context_files" to "Supplied files")) {
                    val files = t.optJSONArray(field).strs()
                    if (files.isNotEmpty()) {
                        var expanded by remember(field, t.str("id")) { mutableStateOf(false) }
                        QuietButton("$label · ${files.size}") { expanded = !expanded }
                        if (expanded) Text(files.joinToString("\n"), style = MaterialTheme.typography.labelSmall, color = p.muted)
                    }
                }
                val build = pr.optJSONArray("builds").objs().firstOrNull { it.str("task") == t.str("id") && it.str("sha") == t.str("sha") }
                build?.let { b ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        StatusDot(p.success, size = 6.dp)
                        Text("  CI passed at ${b.str("sha").take(8)}", style = MaterialTheme.typography.labelSmall, color = p.success)
                    }
                }
                t.optJSONArray("guidance").strs().takeIf { it.isNotEmpty() }?.let { g ->
                    SectionLabel("Your guidance")
                    g.forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) }
                }
                val failure = t.optJSONObject("last_failure")?.takeIf { t.str("status") in setOf("failed", "skipped", "superseded", "replanning", "todo") }
                if (failure != null) {
                    SectionLabel("Last failure")
                    Text(failure.str("reason"), style = MaterialTheme.typography.bodySmall, color = p.danger)
                } else if (t.str("ci_notes").isNotBlank()) {
                    SectionLabel("Last failure")
                    Text(t.str("ci_notes"), style = MaterialTheme.typography.labelSmall.copy(fontFamily = Mono), color = p.danger, maxLines = 8, overflow = TextOverflow.Ellipsis)
                }
                SectionLabel("History")
                KeyValue("Attempts", "${t.optInt("attempts")} implementation · ${t.optInt("ci_attempts")} CI/review fixes")
                t.optJSONArray("context_files").strs().takeIf { it.isNotEmpty() }?.let { KeyValue("Context files", it.joinToString(", "), mono = true) }
                pr.optJSONArray("events").objs().filter { it.strOrNull("task") == t.str("id") }.take(6).forEach { e ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        StatusDot(severityColor(e.str("severity")), size = 5.dp)
                        Text("  " + e.str("text"), style = MaterialTheme.typography.labelSmall, color = p.muted, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (repo != null && t.optInt("issue") > 0) QuietButton("Issue #${t.optInt("issue")} ↗") { openWebLink(context, "https://github.com/$repo/issues/${t.optInt("issue")}") }
                    if (repo != null && t.optInt("pr") > 0) QuietButton("PR #${t.optInt("pr")} ↗") { openWebLink(context, "https://github.com/$repo/pull/${t.optInt("pr")}") }
                }
            }
        }
    }
}

// ---- Activity ----------------------------------------------------------------------------------------

@Composable
private fun ActivityTab(pr: JSONObject, activity: JSONObject?) {
    val p = palette
    val events = pr.optJSONArray("events").objs()
    var role by rememberSaveable { mutableStateOf("all") }
    var severity by rememberSaveable { mutableStateOf("all") }
    var task by rememberSaveable { mutableStateOf("all") }
    var kind by rememberSaveable { mutableStateOf("all") }
    var view by rememberSaveable { mutableStateOf("timeline") }
    var filters by rememberSaveable { mutableStateOf(false) }
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.padding(horizontal = dens.pad + 2.dp, vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                FilterPill("Timeline", view == "timeline") { view = "timeline" }
                FilterPill("Agent turns", view == "turns") { view = "turns" }
                val count = (if (view == "timeline") listOf(role, severity, task, kind) else listOf(role, task)).count { it != "all" }
                FilterPill(if (count > 0) "Filters ($count)" else "Filters", filters) { filters = !filters }
            }
            if (filters) {
                FilterRow(listOf("all") + Roles.all + "owner", role, { if (it == "all") "Everyone" else Roles.label(it) }, { if (it == "all") p.accent else roleColor(it) }) { role = it }
                if (view == "timeline") {
                    FilterRow(listOf("all", "error", "warning", "success", "info"), severity, { if (it == "all") "Any severity" else it.replaceFirstChar { c -> c.uppercase() } },
                        { if (it == "all") p.accent else severityColor(it) }) { severity = it }
                    val kinds = events.map { it.str("kind") }.distinct()
                    FilterRow(listOf("all") + kinds, kind, { if (it == "all") "Any type" else kindLabel(it) }, { p.accent }) { kind = it }
                }
                val taskIds = pr.optJSONArray("tasks").objs().map { it.str("id") }
                if (taskIds.isNotEmpty()) FilterRow(listOf("all") + taskIds, task, { if (it == "all") "All tasks" else it }, { p.accent }) { task = it }
            }
        }
        HorizontalDivider(color = p.border)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = dens.pad + 2.dp, vertical = 8.dp)) {
            if (view == "turns") {
                val turns = activity?.optJSONArray("turns").objs().filter {
                    (role == "all" || it.str("role") == role) && (task == "all" || it.strOrNull("task") == task)
                }
                if (turns.isEmpty()) Text("No agent turns recorded yet.", color = p.faint, style = MaterialTheme.typography.bodySmall)
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) { turns.forEach { TurnRow(it) } }
            } else {
                val shown = events.filter {
                    (role == "all" || eventRole(it) == role) && (severity == "all" || it.str("severity") == severity) &&
                        (task == "all" || it.strOrNull("task") == task) && (kind == "all" || it.str("kind") == kind)
                }
                if (shown.isEmpty()) Text("Nothing matches these filters.", color = p.faint, style = MaterialTheme.typography.bodySmall)
                val byDay = shown.groupBy { event ->
                    java.text.DateFormat.getDateInstance(java.text.DateFormat.MEDIUM)
                        .format(java.util.Date((event.optDouble("at", 0.0) * 1000).toLong()))
                }
                byDay.forEach { (day, items) ->
                    SectionLabel(day, Modifier.padding(vertical = 6.dp))
                    items.forEachIndexed { i, e -> key(e.str("at"), e.str("kind"), e.str("text"), i) { TimelineItem(e, i == items.lastIndex) } }
                }
            }
        }
    }
}

@Composable
internal fun FilterRow(options: List<String>, selected: String, label: (String) -> String, color: @Composable (String) -> Color, pick: (String) -> Unit) {
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(5.dp)) {
        options.forEach { o -> FilterPill(label(o), o == selected, color(o)) { pick(o) } }
    }
}

@Composable
private fun TimelineItem(e: JSONObject, last: Boolean) {
    val p = palette
    var open by remember { mutableStateOf(false) }
    val sev = severityColor(e.str("severity"))
    val role = eventRole(e)
    Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min)) {
        Box(Modifier.width(18.dp).fillMaxHeight()) {
            val rail = p.border
            Canvas(Modifier.fillMaxSize()) {
                val x = size.width / 2
                if (!last) drawLine(rail, Offset(x, 12.dp.toPx()), Offset(x, size.height), 1.5f)
            }
            Box(Modifier.padding(top = 5.dp).align(Alignment.TopCenter)) { StatusDot(sev, size = 8.dp) }
        }
        Column(Modifier.weight(1f).padding(bottom = 10.dp).clip(RoundedCornerShape(6.dp))
            .clickable(enabled = e.strOrNull("detail") != null) { open = !open }.padding(horizontal = 4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                Text(kindLabel(e.str("kind")), style = MaterialTheme.typography.labelMedium, color = sev)
                role?.let { Pill(Roles.label(it), roleColor(it)) }
                e.strOrNull("provider")?.let { Pill(Providers.label(it), Providers.color(it)) }
                e.strOrNull("task")?.let { Pill(it, p.muted) }
                Spacer(Modifier.weight(1f))
                Text(ago((e.optDouble("at", 0.0) * 1000).toLong()), style = MaterialTheme.typography.labelSmall, color = p.faint)
            }
            Text(e.str("text"), style = MaterialTheme.typography.bodySmall, color = p.text, maxLines = if (open) 20 else 3, overflow = TextOverflow.Ellipsis)
            e.strOrNull("detail")?.let { d ->
                if (open) Text(d, style = MaterialTheme.typography.labelSmall.copy(fontFamily = Mono), color = p.muted,
                    modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).background(p.raised).padding(8.dp))
                else Text("details ›", style = MaterialTheme.typography.labelSmall, color = p.accent)
            }
        }
    }
}

// ---- Resources ---------------------------------------------------------------------------------------

@Composable
private fun ResourcesTab(pr: JSONObject, activity: JSONObject?, limits: JSONObject?, providerData: JSONObject?, refresh: () -> Unit) {
    val p = palette
    val usage = usageOf(pr.optJSONObject("usage"))
    val turns = activity?.optJSONArray("turns").objs()
    val effective = pr.optJSONObject("effective")
    val budgets = effective?.optJSONObject("budgets")
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(dens.pad + 2.dp), verticalArrangement = Arrangement.spacedBy(dens.gap)) {
        Panel(Modifier.fillMaxWidth()) {
            SectionLabel("Consumption")
            Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                Stat(if (usage.anyReported) compactNumber(usage.input) else "—", "input tok")
                Stat(if (usage.anyReported) compactNumber(usage.cached) else "—", "cached")
                Stat(if (usage.anyReported) compactNumber(usage.output) else "—", "output tok")
                Stat(if (usage.anyReported) compactNumber(usage.reasoning) else "—", "reasoning")
            }
            Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                Stat("${usage.turns}", "turns")
                Stat(duration(usage.seconds), "agent time")
                Stat("${usage.reported}/${usage.turns}", "turns with usage")
            }
            val coverage = pr.optJSONObject("usage")
            val before = coverage?.dbl("unmeasured_before")
            if (before != null) Text("Usage before ${java.text.DateFormat.getDateInstance().format(java.util.Date((before * 1000).toLong()))} was not recorded.",
                style = MaterialTheme.typography.labelSmall, color = p.muted)
            if (!usage.anyReported || usage.reported < usage.turns) Text("Token totals include reported turns only.",
                style = MaterialTheme.typography.labelSmall, color = p.muted)
        }
        if (turns.isNotEmpty()) {
            Panel(Modifier.fillMaxWidth()) {
                SectionLabel("Per turn · oldest to newest")
                val series = turns.reversed().takeLast(48)
                Text("Tokens · reported turns", style = MaterialTheme.typography.labelSmall, color = p.muted)
                val reported = series.mapNotNull { turnTokens(it)?.toFloat() }
                if (reported.isEmpty()) Text("No token telemetry in this window.", color = p.muted, style = MaterialTheme.typography.bodySmall)
                else Bars(reported, p.accent)
                Text("Duration", style = MaterialTheme.typography.labelSmall, color = p.muted)
                Bars(series.mapNotNull { it.dbl("seconds")?.toFloat() }, p.info)
            }
            Panel(Modifier.fillMaxWidth()) {
                SectionLabel("By role")
                val byRole = turns.groupBy { it.str("role") }
                val totalSec = turns.sumOf { it.optDouble("seconds", 0.0) }.coerceAtLeast(1.0)
                StackBar(Roles.all.map { r -> (byRole[r].orEmpty().sumOf { it.optDouble("seconds", 0.0) }).toInt() to roleColor(r) }, height = 8.dp)
                Roles.all.filter { byRole[it] != null }.forEach { r ->
                    val list = byRole[r].orEmpty()
                    val tok = list.mapNotNull { turnTokens(it) }
                    val sec = list.sumOf { it.optDouble("seconds", 0.0) }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        RoleMark(r, 18.dp)
                        Text("  " + Roles.label(r), style = MaterialTheme.typography.labelMedium, modifier = Modifier.weight(1f))
                        Text("${list.size} turns · ${duration(sec)} · ${(sec / totalSec * 100).toInt()}%" +
                            (if (tok.isNotEmpty()) " · ${compactNumber(tok.sum())} tok" else ""),
                            style = MaterialTheme.typography.labelSmall, color = p.muted)
                    }
                }
            }
        }
        Panel(Modifier.fillMaxWidth()) {
            SectionLabel("Limits and budgets")
            LimitRow("Iterations", "${pr.optInt("iterations")} / ${pr.optInt("max_iterations")}", pr.optInt("iterations").toFloat() / pr.optInt("max_iterations").coerceAtLeast(1))
            if (pr.has("timing")) TimeBreakdown(pr) else {
                val elapsed = nowSeconds() - pr.optDouble("started_at", nowSeconds())
                LimitRow("Time", "${duration(elapsed)} / ${pr.optDouble("max_hours", 8.0).toInt()}h", (elapsed / (pr.optDouble("max_hours", 8.0) * 3600)).toFloat())
            }
            budgets?.let { b ->
                b.optInt("max_turns").takeIf { it > 0 }?.let { LimitRow("Turns", "${usage.turns} / $it", usage.turns.toFloat() / it) }
                b.optLong("max_tokens").takeIf { it > 0 }?.let { LimitRow("Tokens", "${compactNumber(usage.tokens)} / ${compactNumber(it)}", usage.tokens.toFloat() / it) }
                b.dbl("max_turn_hours")?.let { LimitRow("Agent time", "${duration(usage.seconds)} / ${it}h", (usage.seconds / (it * 3600)).toFloat()) }
                b.optInt("quota_pause_percent").takeIf { it > 0 }?.let { Text("Pauses when a Codex quota window reaches $it%.", style = MaterialTheme.typography.labelSmall, color = p.muted) }
            }
            if (budgets == null || listOf("max_turns", "max_tokens", "max_turn_hours", "quota_pause_percent").all { budgets.isNull(it) }) {
                Text("No resource budgets set. Add them in Settings.", style = MaterialTheme.typography.labelSmall, color = p.faint)
            }
        }
        Panel(Modifier.fillMaxWidth()) {
            SectionLabel("Provider subscriptions") { Text("Refresh", style = MaterialTheme.typography.labelSmall, color = p.accent, modifier = Modifier.clickable(onClick = refresh)) }
            if (providerData == null) {
                if (limits == null) Text("Quota data unavailable", style = MaterialTheme.typography.labelSmall, color = p.faint) else QuotaStrip(limits)
            } else providerData.optJSONArray("providers").objs().forEach { provider ->
                val providerId = provider.str("id")
                val quota = provider.optJSONObject("quota")
                val health = provider.optJSONObject("health")
                SectionLabel(provider.strOrNull("label") ?: Providers.label(providerId))
                Text(listOfNotNull(provider.str("execution").let { if (it == "local_cli") "CLI on relay host" else "Provider hosted" },
                    health?.strOrNull("state")?.replace('_', ' '), health?.strOrNull("reason"))
                    .joinToString(" · "), color = p.muted, style = MaterialTheme.typography.bodySmall)
                val windows = quota?.optJSONArray("windows").objs().distinctBy { w ->
                    listOf(w.str("limit"), w.opt("window_minutes"), w.opt("resets_at"), w.opt("used_percent"), w.str("status"))
                }
                if (windows.isEmpty()) Text(quota?.strOrNull("reason") ?: "Quota data unavailable", color = p.muted,
                    style = MaterialTheme.typography.bodySmall)
                windows.forEach { w ->
                    val used = w.dbl("used_percent")
                    val label = w.optInt("window_minutes").takeIf { it > 0 }?.let(::windowLabel) ?: w.str("window")
                    if (used != null) LimitRow(label, "${used.toInt()}% used", (used / 100).toFloat())
                    else KeyValue(label, w.strOrNull("status")?.replace('_', ' ') ?: "Usage not reported")
                }
                val totals = pr.optJSONObject("usage")?.optJSONObject("by_provider")?.optJSONObject(providerId)
                if (totals != null) {
                    val u = usageOf(totals)
                    KeyValue("Project usage", "${u.turns} turns · ${duration(u.seconds)} · " +
                        if (u.anyReported) "${compactNumber(u.tokens)} reported tokens" else "tokens not reported")
                }
            }
            limits?.optJSONObject("primary")?.strOrNull("plan")?.let { Text("Plan: $it", style = MaterialTheme.typography.labelSmall, color = p.muted) }
        }
        Panel(Modifier.fillMaxWidth(), raised = true) {
            SectionLabel("What Codex reports")
            Text("Models are requested when a thread starts; Codex does not report the serving model unless it reroutes. " +
                "Reasoning effort cannot be set for Codex Cloud with the installed CLI, so requested efforts are recorded only.",
                style = MaterialTheme.typography.bodySmall, color = p.muted)
        }
    }
}

// ---- Builds ------------------------------------------------------------------------------------------

@Composable
private fun BuildsTab(pr: JSONObject, send: (String, JSONObject, String) -> Unit, feedback: (JSONObject) -> Unit) {
    val p = palette
    val context = LocalContext.current
    val builds = pr.optJSONArray("builds").objs()
    val activeBuilds = pr.optJSONArray("tasks").objs().filter { it.str("status") in setOf("ci", "fixing") }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(dens.pad + 2.dp), verticalArrangement = Arrangement.spacedBy(dens.gap)) {
        activeBuilds.forEach { task ->
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatusDot(if (task.str("status") == "fixing") p.warning else p.info)
                Text(taskTitle(task), modifier = Modifier.weight(1f), style = MaterialTheme.typography.labelLarge)
                Text(if (task.str("status") == "fixing") "CI correction" else "Awaiting CI", style = MaterialTheme.typography.labelSmall, color = p.muted)
            }
        }
        if (builds.isEmpty()) Text("No passing CI runs yet. A build appears once CI passes for an agent's exact commit.",
            style = MaterialTheme.typography.bodySmall, color = p.muted)
        builds.forEachIndexed { i, b ->
            Panel(Modifier.fillMaxWidth(), accent = if (i == 0) p.success else null) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(b.str("title"), style = MaterialTheme.typography.labelLarge, modifier = Modifier.weight(1f))
                    if (i == 0) Pill("latest", p.success)
                }
                BuildSource(pr, b)
                val accepted = b.has("owner_accepted_at")
                Text(when {
                    accepted -> "Functional checks confirmed by owner"
                    b.optJSONArray("artifacts").objs().isEmpty() -> "CI passed · no artifact reported"
                    else -> "CI passed · functionality unconfirmed"
                }, color = if (accepted) p.success else p.muted, style = MaterialTheme.typography.bodySmall)
                if (!accepted && b.has("attempt") && b.optJSONArray("artifacts").objs().isNotEmpty()) {
                    var confirm by remember(b.str("run"), b.str("attempt")) { mutableStateOf(false) }
                    QuietButton("Record device check") { confirm = true }
                    if (confirm) AlertDialog(onDismissRequest = { confirm = false },
                        title = { Text("Did this build work?") },
                        text = { Text("Confirm only if you ran this artifact, reached the feature and checked the expected behavior. For a failure, use Feedback.") },
                        confirmButton = { TextButton(onClick = {
                            confirm = false
                            send("/acceptance", JSONObject().put("run", b.getLong("run")).put("attempt", b.getInt("attempt"))
                                .put("sha", b.str("sha")), "Device check queued.")
                        }) { Text("I verified it") } },
                        dismissButton = { TextButton(onClick = { confirm = false }) { Text("Cancel") } })
                }
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    b.optJSONArray("artifacts").objs().forEach { a ->
                        QuietButton(if (a.str("name").contains("apk", ignoreCase = true)) "Download APK ↗" else "Download ${a.str("name")} ↗", tint = p.success) { openWebLink(context, a.str("url")) }
                    }
                    QuietButton("CI run ↗") { openWebLink(context, b.str("url")) }
                    QuietButton("Feedback") { feedback(b) }
                    pr.strOrNull("repository")?.let { repo ->
                        if (b.optInt("pr") > 0) QuietButton("PR #${b.optInt("pr")} ↗") {
                            openWebLink(context, "https://github.com/$repo/pull/${b.optInt("pr")}")
                        }
                    }
                }
            }
        }
        if (builds.isNotEmpty()) {
            Text("Artifacts download from GitHub while signed in. For an APK: download, unzip, open the .apk.",
                style = MaterialTheme.typography.labelSmall, color = p.faint)
        }
    }
}

@Composable
private fun BuildSource(project: JSONObject, build: JSONObject) {
    val context = LocalContext.current
    val repo = project.strOrNull("repository")
    val sha = build.str("sha")
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(ago((build.optDouble("at", 0.0) * 1000).toLong()), style = MaterialTheme.typography.labelSmall, color = palette.muted)
        if (repo != null && sha.matches(Regex("[a-f0-9]{40}"))) {
            QuietButton("Commit ${sha.take(7)} ↗") { openWebLink(context, "https://github.com/$repo/commit/$sha") }
        }
    }
}

// ---- Settings ----------------------------------------------------------------------------------------

@Composable
private fun ProjectSettingsTab(model: WorkspaceModel, pr: JSONObject, send: (String, JSONObject, String) -> Unit) {
    val p = palette
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(dens.pad + 2.dp), verticalArrangement = Arrangement.spacedBy(dens.gap)) {
        Panel(Modifier.fillMaxWidth()) {
            SectionLabel("Run limits and autonomy")
            var iterations by remember { mutableStateOf(pr.optInt("max_iterations").toString()) }
            var hours by remember { mutableStateOf(pr.optDouble("max_hours", 8.0).toString()) }
            var agentMinutes by remember { mutableStateOf(pr.dbl("max_agent_minutes")?.toString() ?: "") }
            var autonomy by remember { mutableStateOf(pr.str("autonomy")) }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(iterations, { iterations = it.filter(Char::isDigit).take(2) }, label = { Text("Max iterations") }, singleLine = true, modifier = Modifier.weight(1f))
                OutlinedTextField(hours, { hours = it.filter { c -> c.isDigit() || c == '.' }.take(4) }, label = { Text("Development hours") }, singleLine = true, modifier = Modifier.weight(1f))
                OutlinedTextField(agentMinutes, { agentMinutes = it.filter { c -> c.isDigit() || c == '.' }.take(5) }, label = { Text("Agent minutes") }, singleLine = true, modifier = Modifier.weight(1f))
            }
            Text("Development hours count relay work, agent turns and CI, not paused time or time waiting for you. Agent minutes count provider execution; blank means no limit.",
                style = MaterialTheme.typography.labelSmall, color = p.faint)
            FilterRow(listOf("every_task", "milestones", "autonomous", "notify"), autonomy,
                { mapOf("every_task" to "Every task", "milestones" to "Milestones", "autonomous" to "Autonomous", "notify" to "Only notify")[it] ?: it },
                { p.accent }) { autonomy = it }
            val action = when {
                pr.optBoolean("supports_configure") -> "configure"
                pr.str("status") in setOf("paused", "blocked", "stopped", "done") -> "resume"
                else -> "pause"
            }
            Text(if (action == "configure") "Saving keeps the current project state." else if (action == "resume") "Saving resumes the project." else "Saving pauses after the current step; resume when ready.",
                style = MaterialTheme.typography.labelSmall, color = p.faint)
            PrimaryButton("Save limits", enabled = pr.str("status") != "uncertain") {
                send("/control", JSONObject().put("action", action).put("max_iterations", (iterations.toIntOrNull() ?: 10).coerceIn(1, 60))
                    .put("max_hours", (hours.toDoubleOrNull() ?: 8.0).coerceIn(0.5, 72.0)).put("autonomy", autonomy)
                    .put("max_agent_minutes", agentMinutes.toDoubleOrNull()?.coerceIn(1.0, 4320.0) ?: 0.0), "Limits updated.")
            }
        }
        pr.optJSONObject("repo_check")?.let { check -> Panel(Modifier.fillMaxWidth()) { RepositoryCheckView(check) } }
        TeamSettings(model, pr) { send("/policy", it, "Team policy update queued.") }
        PolicyEditor(model, pr.optJSONObject("config") ?: JSONObject(), pr.optJSONObject("effective"), project = true) { body ->
            send("/policy", body, "Policy saved. Changed models apply from the next turn.")
        }
    }
}
