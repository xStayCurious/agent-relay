package org.agentrelay

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.net.URI
import java.util.UUID

@Composable
internal fun ProjectPilot(connection: Connection) {
    val scope = rememberCoroutineScope()
    var catalog by remember(connection) { mutableStateOf<JSONObject?>(null) }
    var error by remember { mutableStateOf("") }
    var working by remember { mutableStateOf(false) }
    var creating by rememberSaveable { mutableStateOf(false) }
    var selected by rememberSaveable { mutableStateOf("") }

    suspend fun api(path: String = "", body: JSONObject? = null) =
        request(URI("https://${connection.host}/projects$path"), connection.relayKey, body?.toString(), connection.ownerKey)

    LaunchedEffect(connection, working) {
        if (working || connection.host.isBlank()) return@LaunchedEffect
        while (true) {
            try {
                catalog = api()
            } catch (e: Exception) {
                if (e is CancellationException) throw e
                error = if (e is RelayHttpError && e.status == 404) "Enable the Projects overlay on the Pi." else describe(e)
            }
            delay(10000)
        }
    }

    fun submit(path: String, body: JSONObject) {
        if (working) return
        working = true
        error = ""
        scope.launch {
            try {
                val result = api("/$path", body)
                selected = result.getString("id")
                creating = false
                catalog = api()
            } catch (e: Exception) {
                if (e is CancellationException) throw e
                error = describe(e)
            } finally {
                working = false
            }
        }
    }

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
        if (connection.host.isBlank()) Text("Connect in Settings first.")
        if (error.isNotEmpty()) Text(error, color = MaterialTheme.colorScheme.error)
        if (working) LinearProgressIndicator(Modifier.fillMaxWidth())
        val data = catalog ?: return@Column
        val list = data.getJSONArray("projects")
        if (creating) {
            NewProject(data.getString("owner"), !working, ::submit)
            TextButton(onClick = { creating = false }, enabled = !working) { Text("Cancel draft") }
        } else {
            Button(onClick = { creating = true }, enabled = !working) { Text("New project") }
            for (index in 0 until list.length()) {
                val project = list.getJSONObject(index)
                val id = project.getString("id")
                OutlinedButton(onClick = { selected = if (selected == id) "" else id }, modifier = Modifier.fillMaxWidth()) {
                    Text(project.str("repo") + " · " + if (project.optBoolean("paused")) "paused" else project.str("state"))
                }
                if (selected == id) key(id) { PilotDetails(project, !working, ::submit) }
            }
        }
    }
}

@Composable
private fun NewProject(owner: String, enabled: Boolean, submit: (String, JSONObject) -> Unit) {
    val id = rememberSaveable { UUID.randomUUID().toString() }
    var idea by rememberSaveable { mutableStateOf("") }
    var target by rememberSaveable { mutableStateOf("") }
    var done by rememberSaveable { mutableStateOf("") }
    var tasks by rememberSaveable { mutableStateOf("") }
    var name by rememberSaveable { mutableStateOf("") }
    var iterations by rememberSaveable { mutableStateOf("2") }
    var minutes by rememberSaveable { mutableStateOf("30") }
    OutlinedTextField(idea, { idea = it }, label = { Text("What should we build?") }, modifier = Modifier.fillMaxWidth())
    if (idea.isBlank()) return
    OutlinedTextField(target, { target = it }, label = { Text("Who will use it and where?") }, modifier = Modifier.fillMaxWidth())
    OutlinedTextField(done, { done = it }, label = { Text("What must the first build do?") }, modifier = Modifier.fillMaxWidth())
    if (target.isBlank() || done.isBlank()) return
    val suggestion = idea.lowercase().replace(Regex("[^a-z0-9]+"), "-").take(40).trim('-')
    OutlinedTextField(name, { name = it }, label = { Text("Private repository under $owner") },
        placeholder = { Text(suggestion) }, modifier = Modifier.fillMaxWidth())
    OutlinedTextField(tasks, { tasks = it }, label = { Text("One task per line, in order") },
        minLines = 3, modifier = Modifier.fillMaxWidth())
    TextButton(onClick = { tasks = "Build the first working version for $target.\nTest the result against the acceptance criteria and fix gaps." }) {
        Text("Use a two-step prototype plan")
    }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedTextField(iterations, { iterations = it }, label = { Text("Tasks (1–10)") }, modifier = Modifier.weight(1f))
        OutlinedTextField(minutes, { minutes = it }, label = { Text("Minutes (5–240)") }, modifier = Modifier.weight(1f))
    }
    val backlog = tasks.lines().map { it.trim() }.filter { it.isNotEmpty() }
    Button(enabled = enabled && backlog.size in 1..10 && (iterations.toIntOrNull() ?: 0) in 1..10 &&
        (minutes.toIntOrNull() ?: 0) in 5..240 && name.ifBlank { suggestion }.isNotBlank(), onClick = {
        submit(id, JSONObject().put("idea", idea).put("name", name.ifBlank { suggestion }).put("target", target)
            .put("acceptance", done).put("tasks", JSONArray(backlog)).put("iterations", iterations.toInt())
            .put("minutes", minutes.toInt()))
    }) { Text("Save and review plan") }
}

@Composable
private fun PilotDetails(p: JSONObject, enabled: Boolean, submit: (String, JSONObject) -> Unit) {
    val context = LocalContext.current
    val state = p.str("state")
    var environment by rememberSaveable { mutableStateOf("") }
    var site by rememberSaveable { mutableStateOf(false) }
    fun act(action: String) = submit(p.str("id") + "/" + action, JSONObject().put("environment", environment).put("site", site))
    Text(p.str("idea"), style = MaterialTheme.typography.titleMedium)
    Text(p.str("target"))
    Text(p.str("acceptance"))
    Text("Codex Cloud · up to ${p.getInt("iterations")} tasks · ${p.getInt("minutes")} minutes")
    val tasks = p.getJSONArray("tasks")
    val results = p.getJSONArray("results")
    for (index in 0 until tasks.length()) {
        Text("${index + 1}. ${tasks.getString(index)}")
        val result = results.optJSONObject(index) ?: continue
        if (result.str("reply").isNotEmpty()) Text(result.str("reply"))
        Row {
            if (result.str("run").isNotEmpty()) TextButton(onClick = { openWebLink(context, result.str("run")) }) {
                Text("CI · " + result.str("conclusion"))
            }
            if (result.str("artifact").isNotEmpty()) TextButton(onClick = { openWebLink(context, result.str("artifact")) }) {
                Text("Download build")
            }
        }
    }
    if (p.str("note").isNotBlank()) Text(p.str("note"))
    if (p.has("repo_id")) {
        TextButton(onClick = { openWebLink(context, "https://github.com/" + p.str("repo")) }) { Text("Open repository") }
        Text(p.str("branch"))
    }
    if (p.str("thread").isNotEmpty()) Text("Codex thread " + p.str("thread"))
    when (state) {
        "draft" -> {
            Text("Create a private copy of " + p.str("template") + " as " + p.str("repo") + "?")
            Button(onClick = { act("create") }, enabled = enabled) { Text("Approve repository creation") }
        }
        "environment" -> {
            Text("Connect a saved Codex Cloud environment limited to this repository. Approve branch pushes and template CI within the displayed limits.")
            OutlinedTextField(environment, { environment = it }, label = { Text("Environment ID or link") })
            Row {
                Checkbox(checked = site, onCheckedChange = { site = it })
                Text("Static website only. Authorize the relay to create the work branch and commit Codex’s HTML to site/index.html for each task.")
            }
            Button(onClick = { act("start") }, enabled = enabled && environment.isNotBlank()) { Text("Approve and start backlog") }
        }
    }
    if (state !in listOf("cancelled", "stopped", "complete", "blocked", "unknown")) {
        Row {
            if (state !in listOf("draft", "environment")) {
                val paused = p.optBoolean("paused")
                TextButton(onClick = { act(if (paused) "resume" else "pause") }, enabled = enabled) {
                    Text(if (paused) "Resume" else "Pause")
                }
            }
            TextButton(onClick = { act("cancel") }, enabled = enabled) { Text("Cancel backlog") }
        }
        Text("Pause and cancel stop future work. An active Cloud task can finish.", style = MaterialTheme.typography.bodySmall)
    }
}
