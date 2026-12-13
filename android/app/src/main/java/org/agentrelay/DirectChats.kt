package org.agentrelay

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.URI
import java.util.UUID

/**
 * Direct chat with saved conversations. Everything is owner-authorized through the same relay and owner keys
 * as the rest of Direct. History comes from the relay, so it survives restarts and reinstalling the app.
 */
@Composable
internal fun DirectChats(host: String, token: String, owner: String, ready: Boolean) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var view by rememberSaveable { mutableStateOf("list") } // list, chat, import
    var profileId by rememberSaveable { mutableStateOf("") }
    var session by rememberSaveable { mutableStateOf("") }
    var model by rememberSaveable { mutableStateOf("") }
    var draft by rememberSaveable { mutableStateOf("") }
    var pendingId by rememberSaveable { mutableStateOf("") }
    var sentBody by rememberSaveable { mutableStateOf("") }
    var receipt by rememberSaveable { mutableStateOf("") }
    var importRef by rememberSaveable { mutableStateOf("") }
    var importTitle by rememberSaveable { mutableStateOf("") }
    var conversations by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var starters by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var turns by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var error by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var renaming by remember { mutableStateOf<JSONObject?>(null) }
    var renameText by remember { mutableStateOf("") }
    var removing by remember { mutableStateOf<JSONObject?>(null) }
    val historyScroll = rememberScrollState()

    suspend fun api(path: String, body: String? = null): JSONObject = request(URI("https://$host/direct/$path"), token, body, owner)

    suspend fun refresh() {
        if (!ready) return
        val result = api("conversations")
        conversations = result.getJSONArray("conversations").objects()
        starters = result.getJSONArray("starters").objects()
    }

    suspend fun loadTurns() {
        if (session.isBlank() || profileId.isBlank()) { turns = emptyList(); return }
        turns = api("conversations/$profileId/$session/turns").getJSONArray("turns").objects()
    }

    suspend fun watch(id: String) {
        while (true) {
            val result = api("messages/$id")
            receipt = result.toString()
            val state = result.getString("status")
            if (state != "sending") {
                if (!result.isNull("session") && session.isBlank() && result.optString("profile") == profileId) session = result.getString("session")
                runCatching { loadTurns() }
                runCatching { refresh() }
                return
            }
            delay(1500)
        }
    }

    fun send(body: String, id: String) {
        busy = true
        error = ""
        scope.launch {
            try {
                try {
                    api("messages", body)
                } catch (failure: RelayHttpError) {
                    if (failure.status in setOf(401, 403, 404, 409, 422)) {
                        pendingId = ""; sentBody = ""; receipt = ""
                        error = failure.message ?: "Relay rejected the message"
                        return@launch
                    }
                    throw failure
                }
                draft = ""
                watch(id)
            } catch (failure: IOException) {
                error = (failure.message ?: "Connection interrupted") + " · Check or resend the same request."
            } finally {
                busy = false
            }
        }
    }

    LaunchedEffect(ready) {
        if (!ready) return@LaunchedEffect
        try {
            refresh()
            loadTurns()
            if (pendingId.isNotBlank() && (receipt.isBlank() || JSONObject(receipt).optString("status") == "sending")) watch(pendingId)
        } catch (failure: IOException) {
            error = failure.message ?: "Direct relay unavailable"
        }
    }
    LaunchedEffect(view, session, profileId) {
        if (ready && view == "chat") runCatching { loadTurns() }
    }
    LaunchedEffect(turns.size, receipt) { historyScroll.animateScrollTo(historyScroll.maxValue) }

    if (!ready) { Text("Enter the relay and owner approval keys above."); return }
    if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
    val result = receipt.takeIf { it.isNotBlank() }?.let(::JSONObject)
    val state = result?.optString("status")
    val pending = pendingId.isNotEmpty() && (state == null || state == "sending")

    renaming?.let { target ->
        AlertDialog(onDismissRequest = { renaming = null }, title = { Text("Rename conversation") },
            text = { OutlinedTextField(renameText, { renameText = it }, singleLine = true) },
            confirmButton = {
                TextButton(enabled = renameText.isNotBlank(), onClick = {
                    val body = JSONObject().put("profile", target.getString("profile")).put("session", target.getString("session"))
                        .put("title", renameText).toString()
                    renaming = null
                    scope.launch { try { api("conversations/rename", body); refresh() } catch (e: IOException) { error = e.message ?: "Could not rename" } }
                }) { Text("Save") }
            },
            dismissButton = { TextButton(onClick = { renaming = null }) { Text("Cancel") } })
    }
    removing?.let { target ->
        AlertDialog(onDismissRequest = { removing = null }, title = { Text("Remove from this list?") },
            text = { Text("The conversation stays in ${target.optString("provider").replaceFirstChar { it.uppercase() }}. You can import it again later.") },
            confirmButton = {
                TextButton(onClick = {
                    val body = JSONObject().put("profile", target.getString("profile")).put("session", target.getString("session")).toString()
                    removing = null
                    scope.launch { try { api("conversations/remove", body); refresh() } catch (e: IOException) { error = e.message ?: "Could not remove" } }
                }) { Text("Remove") }
            },
            dismissButton = { TextButton(onClick = { removing = null }) { Text("Cancel") } })
    }

    when (view) {
        "import" -> Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Import an existing conversation", style = MaterialTheme.typography.titleMedium)
            Text("Pick the profile it belongs to, then paste a Codex thread ID or a Claude session ID or link. This only records the reference. Your next message continues it with its own context.", fontSize = 13.sp)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                starters.forEach { s ->
                    FilterChip(selected = profileId == s.getString("profile"), onClick = { profileId = s.getString("profile") },
                        label = { Text(s.getString("name")) })
                }
            }
            OutlinedTextField(importRef, { importRef = it.trim() }, modifier = Modifier.fillMaxWidth(), label = { Text("Thread ID, session ID or link") })
            OutlinedTextField(importTitle, { importTitle = it }, modifier = Modifier.fillMaxWidth(), singleLine = true, label = { Text("Name (optional)") })
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(enabled = profileId.isNotBlank() && importRef.isNotBlank() && !busy, onClick = {
                    busy = true
                    val body = JSONObject().put("profile", profileId).put("ref", importRef)
                        .put("title", importTitle.takeIf { it.isNotBlank() } ?: JSONObject.NULL).toString()
                    scope.launch {
                        try {
                            val made = api("conversations/import", body)
                            session = made.getString("session"); importRef = ""; importTitle = ""; error = ""
                            view = "chat"; refresh()
                        } catch (e: IOException) { error = e.message ?: "Import failed" } finally { busy = false }
                    }
                }) { Text("Import") }
                TextButton(onClick = { view = "list" }) { Text("Cancel") }
            }
        }

        "chat" -> {
            val starter = starters.firstOrNull { it.getString("profile") == profileId }
            val conversation = conversations.firstOrNull { it.getString("session") == session && it.getString("profile") == profileId }
            val provider = starter?.optString("provider") ?: conversation?.optString("provider") ?: ""
            Row(verticalAlignment = Alignment.CenterVertically) {
                TextButton(enabled = !pending, onClick = { view = "list"; scope.launch { runCatching { refresh() } } }) { Text("Back") }
                Column(Modifier.weight(1f)) {
                    Text(conversation?.optString("title") ?: if (session.isBlank()) "New ${starter?.optString("name") ?: ""} conversation" else "Conversation",
                        fontWeight = FontWeight.SemiBold)
                    Text((starter?.optString("name") ?: "") + if (session.isBlank()) " · starts with your first message" else "", fontSize = 12.sp)
                }
                if (conversation != null) {
                    TextButton(onClick = { renameText = conversation.optString("title"); renaming = conversation }) { Text("Rename") }
                }
            }
            if (provider == "claude" && session.isNotBlank()) {
                TextButton(onClick = { openUrl(context, "https://claude.ai/code/$session") }) { Text("Open in Claude to read replies") }
            }
            Column(Modifier.fillMaxWidth().height(380.dp).verticalScroll(historyScroll), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                if (turns.isEmpty() && !pending) Text("No messages yet.", fontSize = 13.sp)
                turns.forEach { Bubble(it.optString("prompt"), it.optString("status"), it.optString("text").takeIf { t -> t.isNotEmpty() && !it.isNull("text") }, provider) }
                // A brand-new conversation has no saved turn until the provider names it.
                if (pending && session.isBlank() && sentBody.isNotEmpty()) {
                    Bubble(runCatching { JSONObject(sentBody).getString("prompt") }.getOrDefault(""), "sending", null, provider)
                }
            }
            if (!pending && result != null && state != null && state != "completed" && state != "queued") {
                Text(statusLine(state, provider), color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
            }
            if (!starter?.optJSONArray("models").isNullOrEmpty() && session.isBlank() && provider == "codex") {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    starter!!.getJSONArray("models").strings().forEach { m ->
                        FilterChip(selected = model == m, enabled = !pending, onClick = { model = if (model == m) "" else m }, label = { Text(m) })
                    }
                }
                Text("Model for this new thread. Reasoning effort is not settable through the Codex Cloud CLI.", fontSize = 11.sp)
            }
            OutlinedTextField(draft, { draft = it }, modifier = Modifier.fillMaxWidth(), enabled = !pending && !busy, label = { Text("Message") })
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                Button(enabled = !pending && !busy && draft.isNotBlank(), onClick = {
                    val id = UUID.randomUUID().toString()
                    sentBody = JSONObject().put("id", id).put("profile", profileId).put("prompt", draft)
                        .put("session", session.takeIf { it.isNotBlank() } ?: JSONObject.NULL)
                        .put("model", model.takeIf { it.isNotBlank() && session.isBlank() } ?: JSONObject.NULL).toString()
                    pendingId = id
                    receipt = ""
                    send(sentBody, id)
                }) { Text("Send") }
                if (pending && provider == "codex") {
                    OutlinedButton(onClick = {
                        scope.launch { try { api("messages/$pendingId/stop", "{}") } catch (e: IOException) { error = e.message ?: "Stop failed" } }
                    }) { Text("Stop") }
                }
                if (pending) Text("Working…", fontSize = 13.sp)
            }
            if (pending && !busy) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    TextButton(onClick = { scope.launch { try { error = ""; watch(pendingId) } catch (e: IOException) { error = e.message ?: "Cannot check message" } } }) { Text("Check message") }
                    if (state == null && sentBody.isNotEmpty()) TextButton(onClick = { send(sentBody, pendingId) }) { Text("Resend same request") }
                }
            }
        }

        else -> Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Conversations", style = MaterialTheme.typography.titleMedium)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { view = "import"; if (profileId.isBlank()) profileId = starters.firstOrNull()?.getString("profile") ?: "" }) { Text("Import") }
                TextButton(onClick = { scope.launch { try { error = ""; refresh() } catch (e: IOException) { error = e.message ?: "Refresh failed" } } }) { Text("Refresh") }
            }
            Text("Start new", fontWeight = FontWeight.SemiBold)
            starters.forEach { s ->
                OutlinedButton(enabled = s.optBoolean("can_start"), onClick = {
                    profileId = s.getString("profile"); session = ""; model = ""; turns = emptyList(); view = "chat"
                }) { Text("${s.getString("name")} · new ${if (s.getString("provider") == "codex") "thread" else "session"}" + if (s.optBoolean("can_start")) "" else " (not configured)") }
            }
            if (conversations.isEmpty()) Text("No saved conversations yet. Start one above, or import an existing one.", fontSize = 13.sp)
            conversations.forEach { c ->
                OutlinedCard(onClick = { profileId = c.getString("profile"); session = c.getString("session"); view = "chat"; scope.launch { runCatching { loadTurns() } } },
                    modifier = Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(c.getString("title"), fontWeight = FontWeight.SemiBold)
                        Text(c.getString("profile_name"), fontSize = 12.sp)
                        if (!c.isNull("preview")) Text(c.getString("preview"), fontSize = 12.sp, maxLines = 2)
                        Row {
                            TextButton(onClick = { renameText = c.getString("title"); renaming = c }) { Text("Rename") }
                            TextButton(onClick = { removing = c }) { Text("Remove") }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Bubble(prompt: String, status: String, reply: String?, provider: String) {
    Surface(color = MaterialTheme.colorScheme.primaryContainer, shape = MaterialTheme.shapes.medium, modifier = Modifier.fillMaxWidth()) {
        SelectionContainer { Text(prompt, Modifier.padding(10.dp)) }
    }
    when {
        reply != null -> Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = MaterialTheme.shapes.medium, modifier = Modifier.fillMaxWidth()) {
            SelectionContainer { Text(reply, Modifier.padding(10.dp)) }
        }
        status == "sending" -> Text("Waiting for the provider…", fontSize = 12.sp)
        else -> Text(statusLine(status, provider), fontSize = 12.sp, color = if (status == "queued") MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.error)
    }
}

private fun statusLine(status: String, provider: String) = when (status) {
    "queued" -> "Claude confirmed the message. Replies appear in the Claude app."
    "completed" -> "Codex finished this turn without a text reply."
    "stopped" -> "Stop requested. The cloud task may still be running; check Codex before sending again."
    "rejected" -> "Could not send. Check the provider login and profile on the Pi."
    "unknown" -> "Delivery uncertain. Inspect the existing ${provider.replaceFirstChar { it.uppercase() }} conversation before sending again."
    else -> "Provider status unavailable"
}

private fun JSONArray.objects(): List<JSONObject> = (0 until length()).map { getJSONObject(it) }
private fun JSONArray.strings(): List<String> = (0 until length()).map { getString(it) }
private fun JSONArray?.isNullOrEmpty(): Boolean = this == null || length() == 0

private fun openUrl(context: android.content.Context, url: String) {
    val uri = Uri.parse(url)
    if (uri.scheme == "https" && uri.host == "claude.ai" && uri.path?.startsWith("/code/") == true) {
        runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, uri)) }
    }
}
