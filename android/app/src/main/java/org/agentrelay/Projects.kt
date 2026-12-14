package org.agentrelay

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject

private fun JSONArray?.objects(): List<JSONObject> =
    if (this == null) emptyList() else (0 until length()).mapNotNull { optJSONObject(it) }

private val STATUS_TEXT = mapOf(
    "interviewing" to "Manager is reading the idea",
    "answering" to "Waiting for your answers",
    "planning" to "Manager is planning",
    "awaiting_approval" to "Waiting for your approval",
    "creating_repo" to "Creating the repository",
    "needs_environment" to "Needs a Codex environment",
    "running" to "Agents are working",
    "paused" to "Paused",
    "blocked" to "Blocked",
    "uncertain" to "Inspect Cloud and GitHub",
    "stopped" to "Stopped",
    "done" to "Done",
)

private fun statusText(s: String) = STATUS_TEXT[s] ?: s

@Composable
private fun statusColor(s: String) = when (s) {
    "answering", "awaiting_approval", "needs_environment", "blocked" -> MaterialTheme.colorScheme.error
    "done" -> MaterialTheme.colorScheme.primary
    "paused", "stopped" -> MaterialTheme.colorScheme.onSurfaceVariant
    else -> MaterialTheme.colorScheme.tertiary
}

private fun secondsAgo(at: Double) = ago((at * 1000).toLong())

/** Home: the owner's projects; tapping one opens its dashboard. */
@Composable
internal fun ProjectsScreen(model: WorkspaceModel, open: (String) -> Unit, create: () -> Unit) {
    var data by remember { mutableStateOf<JSONObject?>(null) }
    var error by remember { mutableStateOf("") }
    var tick by remember { mutableIntStateOf(0) }
    LaunchedEffect(tick, model.connected) {
        if (!model.connected) return@LaunchedEffect
        while (true) {
            try {
                data = model.projects()
                error = ""
            } catch (e: Exception) {
                if (e is CancellationException) throw e
                error = describe(e)
            }
            delay(8000)
        }
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("What should we build?", style = MaterialTheme.typography.headlineSmall)
        Text("Describe an idea or objective. The manager plans it, asks for approvals, and Codex Cloud agents build it in a GitHub repository.",
            style = MaterialTheme.typography.bodyMedium)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = create, enabled = model.connected) { Text("+ New project") }
            OutlinedButton(onClick = { tick++ }, enabled = model.connected) { Text("Refresh") }
        }
        if (!model.connected) Text("Connect to the relay in Settings first.")
        if (error.isNotBlank()) {
            Text(
                if (error.contains("404")) "This relay version has no Projects support yet. Update the relay (see PR notes)." else error,
                color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall,
            )
        }
        val d = data
        if (d != null) {
            if (!d.optBoolean("github")) {
                Text("No GitHub token is configured on the relay: projects can plan, but cannot create repositories yet.",
                    color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
            }
            val list = d.optJSONArray("projects").objects()
            if (list.isEmpty()) Text("No projects yet.", style = MaterialTheme.typography.bodySmall)
            list.forEach { p ->
                val status = p.str("status")
                OutlinedCard(onClick = { open(p.str("id")) }, modifier = Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(12.dp)) {
                        Text(p.str("title"), style = MaterialTheme.typography.titleSmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        Text(statusText(status), color = statusColor(status), style = MaterialTheme.typography.labelMedium)
                        val tasks = p.optJSONObject("tasks")
                        val done = tasks?.optInt("done") ?: 0
                        val total = tasks?.keys()?.asSequence()?.sumOf { tasks.optInt(it) } ?: 0
                        Text(
                            listOfNotNull(
                                p.strOrNull("repository"),
                                if (total > 0) "$done/$total tasks" else null,
                                "${p.optInt("iterations")}/${p.optInt("max_iterations")} iterations",
                                p.optInt("pending_approvals").takeIf { it > 0 }?.let { "$it approval(s) waiting" },
                                secondsAgo(p.optDouble("updated", 0.0)).ifBlank { null },
                            ).joinToString(" · "),
                            style = MaterialTheme.typography.labelSmall,
                        )
                        p.optJSONObject("latest_build")?.let { b ->
                            Text("Latest build: ${b.str("title")} (${b.optJSONArray("artifacts")?.length() ?: 0} artifact(s))",
                                style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.primary)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Choice(label: String, options: List<Pair<String, String>>, value: String, onChange: (String) -> Unit) {
    Text(label, style = MaterialTheme.typography.labelLarge)
    Column(verticalArrangement = Arrangement.spacedBy(0.dp)) {
        options.chunked(2).forEach { row ->
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                row.forEach { (key, text) -> FilterChip(selected = value == key, onClick = { onChange(key) }, label = { Text(text) }) }
            }
        }
    }
}

@Composable
internal fun NewProjectScreen(model: WorkspaceModel, created: (String) -> Unit, cancel: () -> Unit) {
    var idea by rememberSaveable { mutableStateOf("") }
    var mode by rememberSaveable { mutableStateOf("new") }
    var policy by rememberSaveable { mutableStateOf("rapid") }
    var planning by rememberSaveable { mutableStateOf("essential") }
    var autonomy by rememberSaveable { mutableStateOf("milestones") }
    var iterations by rememberSaveable { mutableStateOf("10") }
    var hours by rememberSaveable { mutableStateOf("8") }
    var owner by rememberSaveable { mutableStateOf("") }
    var private by rememberSaveable { mutableStateOf(true) }
    var delivery by rememberSaveable { mutableStateOf("relay") }
    var repository by rememberSaveable { mutableStateOf("") }
    var login by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()
    LaunchedEffect(Unit) {
        runCatching { model.projects("/github") }.getOrNull()?.let { login = it.str("login") }
    }
    val existing = mode != "new" && mode != "brainstorm"
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedTextField(idea, { idea = it }, label = { Text("Idea or objective") }, minLines = 4, modifier = Modifier.fillMaxWidth(),
            placeholder = { Text("e.g. An Android app that splits restaurant bills and remembers friends") })
        Choice("Mode", listOf("new" to "New project", "existing" to "Continue existing", "feature" to "Implement feature",
            "bugfix" to "Fix bug", "audit" to "Audit & optimize", "brainstorm" to "Brainstorm & design"), mode) { mode = it }
        if (existing) {
            OutlinedTextField(repository, { repository = it.trim() }, label = { Text("Repository (owner/name)") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        } else {
            OutlinedTextField(owner, { owner = it.trim() }, label = { Text("GitHub account or organization") }, singleLine = true,
                placeholder = { Text(login.ifBlank { "token account" }) }, modifier = Modifier.fillMaxWidth())
            Row(verticalAlignment = Alignment.CenterVertically) {
                Switch(checked = private, onCheckedChange = { private = it })
                Text(if (private) "  Private repository" else "  Public repository")
            }
        }
        Choice("Code delivery", listOf("relay" to "Relay edits", "push" to "Agent push"), delivery) { delivery = it }
        Text(if (delivery == "relay") "Default Codex Cloud environment. Selected source files go to Codex for editing."
             else "Requires a repository environment with branch push access. Experimental.", style = MaterialTheme.typography.bodySmall)
        Choice("Policy", listOf("rapid" to "Rapid prototype", "balanced" to "Balanced", "production" to "Production-ready"), policy) { policy = it }
        Choice("Planning", listOf("immediate" to "Start immediately", "essential" to "Essential questions",
            "interview" to "Detailed interview", "approval" to "Plan approval"), planning) { planning = it }
        Choice("Autonomy", listOf("every_task" to "Approve every task", "milestones" to "Approve milestones",
            "autonomous" to "Autonomous", "notify" to "Only notify"), autonomy) { autonomy = it }
        Text(
            when (autonomy) {
                "every_task" -> "You approve each task and each merge."
                "milestones" -> "Tasks run and merge on green CI; you approve each new milestone."
                else -> "Tasks run and merge on green CI within the limits below. Repository creation always needs your approval."
            },
            style = MaterialTheme.typography.bodySmall,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(iterations, { iterations = it.filter(Char::isDigit).take(2) }, label = { Text("Max iterations") }, singleLine = true, modifier = Modifier.weight(1f))
            OutlinedTextField(hours, { hours = it.filter { c -> c.isDigit() || c == '.' }.take(4) }, label = { Text("Max hours") }, singleLine = true, modifier = Modifier.weight(1f))
        }
        if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                enabled = idea.trim().length >= 3 && !busy && (!existing || repository.contains('/')),
                onClick = {
                    scope.launch {
                        busy = true
                        error = ""
                        try {
                            val body = JSONObject().put("idea", idea.trim()).put("mode", mode).put("policy", policy)
                                .put("delivery", delivery).put("planning", planning).put("autonomy", autonomy)
                                .put("max_iterations", (iterations.toIntOrNull() ?: 10).coerceIn(1, 60))
                                .put("max_hours", (hours.toDoubleOrNull() ?: 8.0).coerceIn(0.5, 72.0))
                                .put("private", private)
                            if (existing) body.put("repository", repository) else if (owner.isNotBlank()) body.put("github_owner", owner)
                            created(model.projects("", body).str("id"))
                        } catch (e: Exception) {
                            if (e is CancellationException) throw e
                            error = describe(e)
                        } finally {
                            busy = false
                        }
                    }
                },
            ) { Text(if (busy) "Starting…" else "Start project") }
            OutlinedButton(onClick = cancel) { Text("Cancel") }
        }
    }
}

/** Project dashboard: needs-you actions, builds, backlog board, activity. Polls while open. */
@Composable
internal fun ProjectScreen(model: WorkspaceModel, pid: String, back: () -> Unit) {
    val context = LocalContext.current
    var p by remember(pid) { mutableStateOf<JSONObject?>(null) }
    var error by remember { mutableStateOf("") }
    var note by remember { mutableStateOf("") }
    var tick by remember { mutableIntStateOf(0) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(pid, tick) {
        while (true) {
            try {
                p = model.projects("/$pid")
                error = ""
            } catch (e: Exception) {
                if (e is CancellationException) throw e
                error = describe(e)
            }
            delay(5000)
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
    val project = p
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        TextButton(onClick = back) { Text("← All projects") }
        if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
        if (project == null) {
            CircularProgressIndicator(Modifier.size(24.dp))
            return@Column
        }
        val status = project.str("status")
        Text(project.str("title"), style = MaterialTheme.typography.titleLarge)
        Text(statusText(status) + project.str("reason").takeIf { it.isNotBlank() && status in setOf("paused", "blocked", "stopped", "done", "uncertain") }?.let { " — $it" }.orEmpty(),
            color = statusColor(status), style = MaterialTheme.typography.titleSmall)
        if (project.str("error").isNotBlank()) Text(project.str("error"), style = MaterialTheme.typography.bodySmall)
        project.strOrNull("repository")?.let { repo ->
            TextButton(onClick = { openWebLink(context, "https://github.com/$repo") }) { Text("github.com/$repo ↗") }
        }
        Text("${project.optInt("iterations")}/${project.optInt("max_iterations")} iterations · ${project.str("policy")} · autonomy: ${project.str("autonomy").replace('_', ' ')}",
            style = MaterialTheme.typography.labelSmall)
        if (status == "uncertain") {
            project.optJSONObject("flight")?.let { Text(listOfNotNull(it.strOrNull("operation"), it.strOrNull("thread")).joinToString(" · ")) }
            Text("Check the Codex thread and GitHub first. Retry repeats the interrupted step; Skip task drops the active task.",
                style = MaterialTheme.typography.bodySmall)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = { send("/control", JSONObject().put("action", "retry"), "Retrying after inspection…") }) { Text("Retry") }
                OutlinedButton(onClick = { send("/control", JSONObject().put("action", "skip"), "Skipping the active task…") }) { Text("Skip task") }
                OutlinedButton(onClick = { send("/control", JSONObject().put("action", "stop"), "Stopping…") }) { Text("Stop") }
            }
        } else Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (status in setOf("paused", "blocked", "stopped", "done")) {
                Button(onClick = { send("/control", JSONObject().put("action", "resume"), "Resuming…") }) { Text("Resume") }
            } else {
                OutlinedButton(onClick = { send("/control", JSONObject().put("action", "pause"), "Pausing after the current step…") }) { Text("Pause") }
            }
            if (status != "stopped") {
                OutlinedButton(onClick = { send("/control", JSONObject().put("action", "stop"), "Stopping after the current step…") }) { Text("Stop") }
            }
            var limits by remember { mutableStateOf(false) }
            TextButton(onClick = { limits = true }) { Text("Limits") }
            if (limits) LimitsDialog(project, onDismiss = { limits = false }) { body ->
                limits = false
                send("/control", body, "Limits updated.")
            }
        }
        if (note.isNotBlank()) Text(note, style = MaterialTheme.typography.bodySmall)

        // ---- needs you
        if (status == "answering") {
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("The manager asks", style = MaterialTheme.typography.titleSmall)
                    project.optJSONArray("questions")?.let { qs -> (0 until qs.length()).forEach { Text("• " + qs.optString(it)) } }
                    var answers by remember { mutableStateOf("") }
                    OutlinedTextField(answers, { answers = it }, minLines = 3, modifier = Modifier.fillMaxWidth(), label = { Text("Your answers") })
                    Button(onClick = { send("/answers", JSONObject().put("answers", answers), "Sent to the manager.") }, enabled = answers.isNotBlank()) { Text("Send answers") }
                }
            }
        }
        project.optJSONArray("approvals").objects().filter { it.str("status") == "pending" }.forEach { a ->
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("Approval needed", style = MaterialTheme.typography.titleSmall)
                    Text(a.str("text"))
                    if (a.str("kind") == "environment") {
                        var env by remember { mutableStateOf("") }
                        TextButton(onClick = { openWebLink(context, "https://chatgpt.com/codex/settings/environments") }) { Text("Open Codex environments ↗") }
                        Text("Create an environment for the repository there, then paste its link or ID.", style = MaterialTheme.typography.bodySmall)
                        OutlinedTextField(env, { env = it.trim() }, singleLine = true, label = { Text("Environment link or ID") }, modifier = Modifier.fillMaxWidth())
                        Button(onClick = { send("/environment", JSONObject().put("reference", env), "Environment saved.") }, enabled = env.isNotBlank()) { Text("Save environment") }
                    } else {
                        var name by remember(a.str("id")) { mutableStateOf(a.str("value")) }
                        if (a.str("kind") == "create_repo") {
                            OutlinedTextField(name, { name = it.trim() }, singleLine = true, label = { Text("Repository name") }, modifier = Modifier.fillMaxWidth())
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Button(onClick = {
                                val body = JSONObject().put("decision", "approve")
                                if (a.str("kind") == "create_repo" && name.isNotBlank()) body.put("value", name)
                                send("/approvals/${a.str("id")}", body, "Approved.")
                            }) { Text("Approve") }
                            OutlinedButton(onClick = { send("/approvals/${a.str("id")}", JSONObject().put("decision", "reject"), "Rejected.") }) { Text("Reject") }
                        }
                    }
                }
            }
        }

        // ---- plan
        project.optJSONObject("plan")?.let { plan ->
            Text("Plan", style = MaterialTheme.typography.titleMedium)
            Text(plan.str("summary"), style = MaterialTheme.typography.bodyMedium)
            Text(listOf(plan.str("platform"), plan.str("stack"), "build: " + plan.str("build")).filter { it.isNotBlank() }.joinToString(" · "),
                style = MaterialTheme.typography.labelSmall)
        }

        // ---- builds
        val builds = project.optJSONArray("builds").objects()
        if (builds.isNotEmpty()) {
            Text("Builds", style = MaterialTheme.typography.titleMedium)
            builds.take(5).forEach { b ->
                OutlinedCard(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(10.dp)) {
                        Text("Verified commit " + b.str("sha").take(12), style = MaterialTheme.typography.labelSmall)
                        Text("${b.str("task")}: ${b.str("title")}", fontWeight = FontWeight.Medium)
                        Text("CI passed · PR #${b.optInt("pr")} · ${secondsAgo(b.optDouble("at", 0.0))}", style = MaterialTheme.typography.labelSmall)
                        b.optJSONArray("artifacts").objects().forEach { art ->
                            TextButton(onClick = { openWebLink(context, art.str("url")) }) { Text("Download ${art.str("name")} ↗") }
                        }
                        if (b.optJSONArray("artifacts")?.length() == 0) Text("No artifacts in this run.", style = MaterialTheme.typography.labelSmall)
                    }
                }
            }
            Text("Artifacts download from GitHub while signed in. For an APK: download, unzip, open the .apk and allow installs from your browser or file manager.",
                style = MaterialTheme.typography.labelSmall)
            var feedback by remember { mutableStateOf("") }
            OutlinedTextField(feedback, { feedback = it }, minLines = 2, modifier = Modifier.fillMaxWidth(), label = { Text("Feedback on the latest build") })
            Button(onClick = { send("/feedback", JSONObject().put("text", feedback), "Feedback added as the next task."); feedback = "" },
                enabled = feedback.isNotBlank()) { Text("Send feedback") }
        }

        // ---- backlog board
        val tasks = project.optJSONArray("tasks").objects()
        if (tasks.isNotEmpty()) {
            Text("Backlog", style = MaterialTheme.typography.titleMedium)
            val columns = listOf(
                "In progress" to setOf("working", "ci", "fixing", "merging"), "Review" to setOf("review"),
                "To do" to setOf("todo"), "Done" to setOf("done"), "Failed / skipped" to setOf("failed", "skipped"),
            )
            columns.forEach { (label, states) ->
                val items = tasks.filter { it.str("status") in states }
                if (items.isNotEmpty()) {
                    Text("$label (${items.size})", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                    items.forEach { t -> TaskRow(project.strOrNull("repository"), t) }
                }
            }
        }

        // ---- activity
        val events = project.optJSONArray("events").objects()
        if (events.isNotEmpty()) {
            Text("Activity", style = MaterialTheme.typography.titleMedium)
            events.take(40).forEach { e ->
                Column(Modifier.fillMaxWidth().padding(vertical = 2.dp)) {
                    Text("${e.str("kind")} · ${secondsAgo(e.optDouble("at", 0.0))}", style = MaterialTheme.typography.labelSmall,
                        color = if (e.str("kind") == "error") MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(e.str("text"), style = MaterialTheme.typography.bodySmall, maxLines = 6, overflow = TextOverflow.Ellipsis)
                }
            }
        }
    }
}

@Composable
private fun TaskRow(repo: String?, t: JSONObject) {
    val context = LocalContext.current
    Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = RoundedCornerShape(8.dp), modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("${t.str("id")}  ${t.str("title")}", fontWeight = FontWeight.Medium, modifier = Modifier.weight(1f))
                if (t.str("status") in setOf("working", "ci", "fixing", "merging")) CircularProgressIndicator(Modifier.size(14.dp), strokeWidth = 2.dp)
            }
            Text(
                when (t.str("status")) {
                    "working" -> "Codex is working on it"
                    "ci" -> "Waiting for CI"
                    "fixing" -> "Fixing a CI failure"
                    "merging" -> "Merging"
                    "review" -> "CI passed — waiting for your merge approval"
                    else -> t.str("status")
                } + (t.optInt("attempts").takeIf { it > 1 }?.let { " · attempt $it" } ?: ""),
                style = MaterialTheme.typography.labelSmall,
            )
            t.optJSONArray("depends_on")?.let { deps ->
                if (deps.length() > 0) Text("Requires " + (0 until deps.length()).joinToString { deps.optString(it) })
            }
            Text(t.str("objective"), style = MaterialTheme.typography.bodySmall)
            Text(t.str("acceptance"), style = MaterialTheme.typography.bodySmall)
            if (t.str("summary").isNotBlank()) Text(t.str("summary"), style = MaterialTheme.typography.bodySmall, maxLines = 3, overflow = TextOverflow.Ellipsis)
            Row {
                if (repo != null && t.optInt("pr") > 0) {
                    TextButton(onClick = { openWebLink(context, "https://github.com/$repo/pull/${t.optInt("pr")}") }) { Text("PR #${t.optInt("pr")} ↗") }
                }
                if (repo != null && t.optInt("issue") > 0) {
                    TextButton(onClick = { openWebLink(context, "https://github.com/$repo/issues/${t.optInt("issue")}") }) { Text("Issue #${t.optInt("issue")} ↗") }
                }
            }
        }
    }
}

@Composable
private fun LimitsDialog(project: JSONObject, onDismiss: () -> Unit, save: (JSONObject) -> Unit) {
    var iterations by remember { mutableStateOf(project.optInt("max_iterations").toString()) }
    var hours by remember { mutableStateOf(project.optDouble("max_hours", 8.0).toString()) }
    var autonomy by remember { mutableStateOf(project.str("autonomy")) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Limits and autonomy") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                OutlinedTextField(iterations, { iterations = it.filter(Char::isDigit).take(2) }, label = { Text("Max iterations (1-60)") }, singleLine = true)
                OutlinedTextField(hours, { hours = it.filter { c -> c.isDigit() || c == '.' }.take(4) }, label = { Text("Max hours from now (up to 72)") }, singleLine = true)
                Choice("Autonomy", listOf("every_task" to "Every task", "milestones" to "Milestones", "autonomous" to "Autonomous", "notify" to "Only notify"), autonomy) { autonomy = it }
            }
        },
        confirmButton = {
            TextButton(onClick = {
                save(JSONObject().put("action", "resume").put("max_iterations", (iterations.toIntOrNull() ?: 10).coerceIn(1, 60))
                    .put("max_hours", (hours.toDoubleOrNull() ?: 8.0).coerceIn(0.5, 72.0)).put("autonomy", autonomy))
            }) { Text("Save") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}
