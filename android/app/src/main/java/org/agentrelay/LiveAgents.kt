package org.agentrelay

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.URI
import java.util.UUID
import javax.net.ssl.HttpsURLConnection

/** Real conversations with Codex Cloud and Claude Cloud through the relay's live gateway. */

private class ApiError(val code: Int, message: String) : IOException(message)

private data class Ev(val id: Int, val kind: String, val text: String)

private suspend fun call(method: String, url: String, key: String, body: JSONObject? = null): String =
    withContext(Dispatchers.IO) {
        val c = URI(url).toURL().openConnection() as HttpsURLConnection
        try {
            c.requestMethod = method
            c.instanceFollowRedirects = false
            c.connectTimeout = 10000
            c.readTimeout = 60000
            c.setRequestProperty("Authorization", "Bearer $key")
            if (body != null) {
                c.doOutput = true
                c.setRequestProperty("Content-Type", "application/json")
                c.outputStream.use { it.write(body.toString().toByteArray()) }
            }
            val code = c.responseCode
            val text = (if (code in 200..299) c.inputStream else c.errorStream)?.bufferedReader()?.use { it.readText() } ?: ""
            if (code !in 200..299) {
                val detail = runCatching { JSONObject(text).opt("detail")?.toString() }.getOrNull()
                throw ApiError(code, detail?.takeIf { it.isNotBlank() } ?: "Relay returned HTTP $code")
            }
            text
        } finally {
            c.disconnect()
        }
    }

private suspend fun stream(url: String, key: String, onLine: suspend (JSONObject) -> Unit) = withContext(Dispatchers.IO) {
    val c = URI(url).toURL().openConnection() as HttpsURLConnection
    try {
        c.instanceFollowRedirects = false
        c.connectTimeout = 10000
        c.readTimeout = 40000 // the relay sends a heartbeat every 10 seconds
        c.setRequestProperty("Authorization", "Bearer $key")
        if (c.responseCode != 200) throw ApiError(c.responseCode, "Relay returned HTTP ${c.responseCode}")
        c.inputStream.bufferedReader().use { reader ->
            while (true) {
                val line = JSONObject(reader.readLine() ?: break)
                withContext(Dispatchers.Main) { onLine(line) }
            }
        }
    } finally {
        c.disconnect()
    }
}

private fun parseEvents(array: JSONArray): List<Ev> =
    (0 until array.length()).map { array.getJSONObject(it) }.map { Ev(it.getInt("id"), it.getString("kind"), it.getString("text")) }

private val HOST = Regex("[a-zA-Z0-9-]+[.][a-zA-Z0-9-]+[.]ts[.]net")
private val KEY = Regex("[a-f0-9]{64}")

@Composable
fun LiveAgents() {
    val context = LocalContext.current
    val store = remember { ConnectionStore(context) }
    var connection by remember { mutableStateOf(runCatching { store.read() }.getOrDefault(Connection())) }
    val connected = connection.host.matches(HOST) && connection.relayKey.matches(KEY)
    if (!connected) {
        ConnectionForm(connection) { saved ->
            runCatching { store.save(saved) }
            connection = saved
        }
        return
    }
    Live("https://${connection.host}", connection.relayKey) {
        runCatching { store.clear() }
        connection = Connection()
    }
}

@Composable
private fun ConnectionForm(initial: Connection, onSave: (Connection) -> Unit) {
    var host by remember { mutableStateOf(initial.host) }
    var key by remember { mutableStateOf(initial.relayKey) }
    Column(Modifier.padding(16.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("Connect to your relay", style = MaterialTheme.typography.titleLarge)
        Text("Use the full Tailscale hostname of your relay (ending in .ts.net) and the relay key. The key is stored encrypted on this phone. Provider logins never touch this app.", fontSize = 13.sp)
        OutlinedTextField(host, { host = it.trim() }, singleLine = true, label = { Text("Relay hostname (.ts.net)") })
        OutlinedTextField(key, { key = it.trim() }, singleLine = true, visualTransformation = PasswordVisualTransformation(), label = { Text("Relay key") })
        Button(enabled = host.matches(HOST) && key.matches(KEY), onClick = { onSave(Connection(host, key, "")) }) { Text("Save and connect") }
    }
}

@Composable
private fun Live(base: String, key: String, onForget: () -> Unit) {
    val scope = rememberCoroutineScope()
    var status by remember { mutableStateOf<JSONObject?>(null) }
    var chats by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var openId by rememberSaveable { mutableStateOf("") }
    var form by rememberSaveable { mutableStateOf("") } // "", "new" or "import"
    var error by remember { mutableStateOf("") }

    suspend fun refresh() {
        try {
            status = JSONObject(call("GET", "$base/live/status", key))
            val list = JSONArray(call("GET", "$base/live/chats", key))
            chats = (0 until list.length()).map { list.getJSONObject(it) }
            error = ""
        } catch (e: IOException) {
            error = "Could not reach the relay: ${e.message}"
        }
    }
    LaunchedEffect(openId, form) { if (openId.isEmpty() && form.isEmpty()) refresh() }

    when {
        openId.isNotEmpty() -> ChatView(base, key, openId) { openId = "" }
        form.isNotEmpty() -> NewChat(base, key, status, importing = form == "import", onCancel = { form = "" }) { id -> form = ""; openId = id }
        else -> Column(Modifier.padding(16.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Agents", style = MaterialTheme.typography.titleLarge)
            if (error.isNotEmpty()) Text(error, color = MaterialTheme.colorScheme.error)
            ProviderCard("Codex Cloud", status?.optJSONObject("codex"),
                "Not signed in. On the relay host run the official: codex login --device-auth")
            ProviderCard("Claude Cloud", status?.optJSONObject("claude"),
                "Not signed in. On the relay host run the official: claude auth login")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = { form = "new" }) { Text("New conversation") }
                OutlinedButton(onClick = { form = "import" }) { Text("Import existing") }
                TextButton(onClick = { scope.launch { refresh() } }) { Text("Refresh") }
            }
            Text("Conversations", fontWeight = FontWeight.SemiBold)
            if (chats.isEmpty()) Text("None yet. Start one, or import a Codex thread ID or Claude session link.", fontSize = 13.sp)
            chats.forEach { c ->
                OutlinedCard(onClick = { openId = c.getString("id") }, modifier = Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(12.dp)) {
                        Text(c.getString("title"), fontWeight = FontWeight.SemiBold)
                        val state = c.getString("state").let { if (it == "ok") "" else " · $it" }
                        Text("${c.getString("provider").replaceFirstChar { it.uppercase() }}$state${if (c.optBoolean("running")) " · working" else ""}", fontSize = 12.sp)
                    }
                }
            }
            TextButton(onClick = onForget) { Text("Forget this connection") }
        }
    }
}

@Composable
private fun ProviderCard(name: String, info: JSONObject?, signInHint: String) {
    OutlinedCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(name, fontWeight = FontWeight.SemiBold)
            when {
                info == null -> Text("Not configured on this relay.", fontSize = 13.sp)
                info.optBoolean("logged_in") -> {
                    Text("Signed in on the relay host.", fontSize = 13.sp, color = Color(0xFF1E6B1E))
                    info.optJSONArray("environments")?.let { Text("Environments: " + (0 until it.length()).joinToString { i -> it.getString(i) }, fontSize = 12.sp) }
                    info.optJSONArray("routines")?.let { Text("Routines: " + (0 until it.length()).joinToString { i -> it.getString(i) }, fontSize = 12.sp) }
                    info.optString("effort_note").takeIf { it.isNotEmpty() }?.let { Text(it, fontSize = 11.sp) }
                    info.optString("reply_note").takeIf { it.isNotEmpty() }?.let { Text(it, fontSize = 11.sp) }
                }
                else -> Text(signInHint, fontSize = 13.sp, color = MaterialTheme.colorScheme.error)
            }
        }
    }
}

@Composable
private fun NewChat(base: String, key: String, status: JSONObject?, importing: Boolean, onCancel: () -> Unit, onCreated: (String) -> Unit) {
    val scope = rememberCoroutineScope()
    var provider by rememberSaveable { mutableStateOf("codex") }
    var title by rememberSaveable { mutableStateOf("") }
    var ref by rememberSaveable { mutableStateOf("") }
    var model by rememberSaveable { mutableStateOf("") }
    var choice by rememberSaveable { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    val options = status?.optJSONObject(provider)?.optJSONArray(if (provider == "codex") "environments" else "routines")
        ?.let { a -> (0 until a.length()).map { a.getString(it) } } ?: emptyList()
    Column(Modifier.padding(16.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(if (importing) "Import an existing conversation" else "New conversation", style = MaterialTheme.typography.titleLarge)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(selected = provider == "codex", onClick = { provider = "codex"; choice = "" }, label = { Text("Codex") })
            FilterChip(selected = provider == "claude", onClick = { provider = "claude"; choice = "" }, label = { Text("Claude") })
        }
        OutlinedTextField(title, { title = it }, singleLine = true, label = { Text("Name (optional)") })
        if (importing) {
            OutlinedTextField(ref, { ref = it.trim() }, label = { Text(if (provider == "codex") "Codex thread ID (UUID)" else "Claude session ID or claude.ai/code link") })
            Text("Imports record the reference only. The first message you send continues that conversation with its own context.", fontSize = 12.sp)
        } else {
            Text(if (provider == "codex") "Environment" else "Routine", fontWeight = FontWeight.SemiBold)
            if (options.isEmpty()) Text("Nothing configured on the relay for ${provider.replaceFirstChar { it.uppercase() }}.", fontSize = 13.sp)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                options.forEach { FilterChip(selected = choice == it, onClick = { choice = it }, label = { Text(it) }) }
            }
            if (provider == "codex") {
                OutlinedTextField(model, { model = it.trim() }, singleLine = true, label = { Text("Model (optional)") })
                Text("Leave blank for the environment default. Reasoning effort cannot be set through the Codex Cloud CLI, so no control is offered.", fontSize = 12.sp)
            } else {
                Text("Model and effort belong to the routine you configured in Claude. The first message starts a new cloud session.", fontSize = 12.sp)
            }
        }
        if (error.isNotEmpty()) Text(error, color = MaterialTheme.colorScheme.error)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(enabled = !busy && (if (importing) ref.isNotEmpty() else choice.isNotEmpty()), onClick = {
                busy = true
                scope.launch {
                    try {
                        val body = JSONObject().put("provider", provider).put("title", title)
                        if (importing) body.put("ref", ref)
                        else if (provider == "codex") { body.put("environment", choice); if (model.isNotEmpty()) body.put("model", model) }
                        else body.put("routine", choice)
                        onCreated(JSONObject(call("POST", "$base/live/chats", key, body)).getString("id"))
                    } catch (e: IOException) {
                        error = e.message ?: "Could not create the conversation"
                    } finally {
                        busy = false
                    }
                }
            }) { Text(if (importing) "Import" else "Create") }
            TextButton(onClick = onCancel) { Text("Cancel") }
        }
    }
}

@Composable
private fun ChatView(base: String, key: String, id: String, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val events = remember { mutableStateListOf<Ev>() }
    var chat by remember { mutableStateOf<JSONObject?>(null) }
    var text by rememberSaveable { mutableStateOf("") }
    var running by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var attach by remember { mutableIntStateOf(0) }
    val scroll = rememberScrollState()

    suspend fun load() {
        val view = JSONObject(call("GET", "$base/live/chats/$id", key))
        chat = view
        events.clear()
        events.addAll(parseEvents(view.getJSONArray("events")))
        running = view.optBoolean("running")
    }
    LaunchedEffect(id) {
        try { load(); if (running) attach++ } catch (e: IOException) { error = e.message ?: "Could not load" }
    }
    // Follow a running task. A dropped connection resumes from the last event; nothing is replayed twice.
    LaunchedEffect(attach) {
        if (attach == 0) return@LaunchedEffect
        var failures = 0
        while (running && failures < 5) {
            try {
                stream("$base/live/chats/$id/events?after=${events.lastOrNull()?.id ?: 0}", key) { line ->
                    if (line.optString("kind") != "heartbeat") {
                        val ev = Ev(line.getInt("id"), line.getString("kind"), line.getString("text"))
                        if (events.none { it.id == ev.id }) events.add(ev)
                        if (ev.kind == "end") running = false
                    }
                }
                failures = 0
                if (events.lastOrNull()?.kind == "end") running = false
            } catch (e: IOException) {
                failures++
                delay(1000L * failures)
            }
        }
        runCatching { load() }
    }
    LaunchedEffect(events.size) { scroll.animateScrollTo(scroll.maxValue) }

    val view = chat
    Column(Modifier.fillMaxSize().imePadding().padding(horizontal = 12.dp)) {
        Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
            TextButton(onClick = onBack) { Text("Back") }
            Column(Modifier.weight(1f)) {
                Text(view?.optString("title") ?: "", fontWeight = FontWeight.SemiBold)
                Text((view?.optString("provider") ?: "").replaceFirstChar { it.uppercase() } +
                    (view?.optString("state")?.takeIf { it != "ok" }?.let { " · $it" } ?: ""), fontSize = 12.sp)
            }
            view?.optString("url")?.takeIf { it.startsWith("https://claude.ai/code/") }?.let { url ->
                TextButton(onClick = { runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) } }) { Text("Open in Claude") }
            }
        }
        Column(Modifier.weight(1f).verticalScroll(scroll), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            events.filter { it.kind != "end" }.forEach { ev ->
                when (ev.kind) {
                    "user" -> Surface(color = MaterialTheme.colorScheme.primaryContainer, shape = MaterialTheme.shapes.medium) {
                        Text(ev.text, Modifier.padding(10.dp).fillMaxWidth())
                    }
                    "agent" -> Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = MaterialTheme.shapes.medium) {
                        Text(ev.text, Modifier.padding(10.dp).fillMaxWidth())
                    }
                    "error" -> Text(ev.text, color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
                    "link" -> if (ev.text.startsWith("https://claude.ai/code/")) {
                        TextButton(onClick = { runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(ev.text))) } }) { Text("Open the session in Claude") }
                    }
                    "thread" -> Text("Thread ${ev.text}", fontSize = 11.sp)
                    else -> Text(ev.text, fontSize = 12.sp)
                }
            }
            if (running) Text("Working…", fontSize = 12.sp)
        }
        if (error.isNotEmpty()) Text(error, color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
        Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(text, { text = it }, Modifier.weight(1f), enabled = !running, label = { Text("Message") }, maxLines = 4)
            if (running) {
                Button(onClick = { scope.launch { runCatching { call("POST", "$base/live/chats/$id/stop", key, JSONObject()) } } }) { Text("Stop") }
            } else {
                Button(enabled = text.isNotBlank(), onClick = {
                    val message = text
                    val messageId = UUID.randomUUID().toString()
                    scope.launch {
                        try {
                            error = ""
                            call("POST", "$base/live/chats/$id/messages", key, JSONObject().put("id", messageId).put("text", message))
                            text = ""
                            running = true
                            load()
                            running = true
                            attach++
                        } catch (e: IOException) {
                            error = e.message ?: "Could not send"
                        }
                    }
                }) { Text("Send") }
            }
        }
    }
}
