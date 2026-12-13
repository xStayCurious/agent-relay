package org.agentrelay

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.URI
import java.util.UUID

private fun JSONArray.strings(): List<String> = (0 until length()).map { getString(it) }

@Composable
internal fun DirectPanel(host: String, token: String, owner: String, ready: Boolean) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var profiles by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var selected by rememberSaveable { mutableStateOf("") }
    var session by rememberSaveable { mutableStateOf("") }
    var model by rememberSaveable { mutableStateOf("") }
    var prompt by rememberSaveable { mutableStateOf("") }
    var pendingId by rememberSaveable { mutableStateOf("") }
    var sentBody by rememberSaveable { mutableStateOf("") }
    var receipt by rememberSaveable { mutableStateOf("") }
    var error by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var accountStatus by remember(selected) { mutableStateOf("") }

    suspend fun call(path: String, body: String? = null): JSONObject =
        request(URI("https://$host/direct/$path"), token, body, owner)

    suspend fun refreshProfiles() {
        if (!ready) return
        val response = call("profiles").getJSONArray("profiles")
        profiles = (0 until response.length()).map { response.getJSONObject(it) }
        if (profiles.none { it.getString("id") == selected }) selected = profiles.firstOrNull()?.getString("id") ?: ""
    }

    suspend fun watch(id: String) {
        while (true) {
            val result = call("messages/$id")
            receipt = result.toString()
            if (result.getString("status") != "sending") return
            delay(1200)
        }
    }

    fun send(body: String, id: String) {
        busy = true
        error = ""
        scope.launch {
            try {
                val accepted = try {
                    call("messages", body)
                } catch (failure: RelayHttpError) {
                    if (failure.status in setOf(401, 403, 404, 422)) {
                        pendingId = ""
                        sentBody = ""
                        error = failure.message ?: "Relay rejected message"
                        return@launch
                    }
                    throw failure
                }
                receipt = accepted.toString()
                watch(id)
            } catch (failure: IOException) {
                error = (failure.message ?: "Connection interrupted") + " · Check or resend the same request."
            } finally {
                busy = false
            }
        }
    }

    LaunchedEffect(ready) {
        if (ready) {
            try {
                refreshProfiles()
                if (pendingId.isNotBlank() && (receipt.isBlank() || JSONObject(receipt).optString("status") == "sending")) {
                    watch(pendingId)
                }
            } catch (failure: IOException) {
                error = failure.message ?: "Direct relay unavailable"
            }
        }
    }

    val result = receipt.takeIf { it.isNotBlank() }?.let(::JSONObject)
    val state = result?.optString("status")
    val pending = pendingId.isNotEmpty() && (state == null || state == "sending")
    val profile = profiles.firstOrNull { it.getString("id") == selected }
    val provider = profile?.optString("provider") ?: ""
    if (!ready) Text("Enter the relay and owner approval keys above.")
    if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
    TextButton(enabled = ready && !busy, onClick = {
        scope.launch {
            try {
                error = ""
                refreshProfiles()
            } catch (failure: IOException) {
                error = failure.message ?: "Cannot load provider profiles"
            }
        }
    }) { Text("Refresh profiles") }

    profiles.forEach { candidate ->
        val id = candidate.getString("id")
        FilterChip(selected = id == selected, enabled = !busy && !pending, onClick = {
            if (selected != id) {
                selected = id
                session = ""
                model = ""
            }
        }, label = { Text(candidate.getString("name")) })
    }
    if (profile != null) {
        if (!profile.isNull("environment")) Text("Environment · " + profile.getString("environment"))
        TextButton(enabled = ready && !busy, onClick = {
            val id = selected
            scope.launch {
                try {
                    call("profiles/$id/check", "{}")
                    error = ""
                    accountStatus = "Provider CLI reports a signed-in account."
                } catch (failure: IOException) {
                    accountStatus = ""
                    error = failure.message ?: "Account check failed"
                }
            }
        }) { Text("Check account") }
        if (accountStatus.isNotEmpty()) Text(accountStatus)
        if (provider == "claude") {
            Text("Use an existing Claude Cloud session. Provider replies open in Claude.")
            TextButton(onClick = {
                openProvider(context, "https://claude.ai/code")
            }) { Text("Open Claude Cloud") }
        }
        OutlinedTextField(session, { session = it }, enabled = !busy && !pending, singleLine = true,
            label = { Text(if (provider == "claude") "Session ID or Claude Cloud link" else "Thread UUID (blank starts a new thread)") })
        profile.getJSONArray("sessions").strings().take(12).forEach { existing ->
            FilterChip(selected = session == existing, enabled = !busy && !pending,
                onClick = { session = existing; model = "" }, label = { Text(existing) })
        }
        if (provider == "codex" && session.isBlank()) {
            profile.getJSONArray("models").strings().forEach { available ->
                FilterChip(selected = model == available, enabled = !busy && !pending,
                    onClick = { model = if (model == available) "" else available }, label = { Text(available) })
            }
        }
        OutlinedTextField(prompt, { prompt = it }, modifier = Modifier.fillMaxWidth(), enabled = !busy && !pending,
            label = { Text("Message") })
        Button(enabled = ready && !busy && !pending && prompt.isNotBlank() &&
            (provider == "codex" || session.isNotBlank()), onClick = {
            val id = UUID.randomUUID().toString()
            sentBody = JSONObject().put("id", id).put("profile", selected).put("prompt", prompt)
                .put("session", session.trim().takeIf { it.isNotBlank() } ?: JSONObject.NULL)
                .put("model", model.takeIf { it.isNotBlank() && session.isBlank() } ?: JSONObject.NULL).toString()
            pendingId = id
            receipt = ""
            send(sentBody, id)
        }) { Text(if (provider == "codex") "Send to Codex Cloud" else "Send to Claude Cloud") }
    }

    if (pending && !busy) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            TextButton(enabled = ready, onClick = {
                scope.launch {
                    try {
                        error = ""
                        watch(pendingId)
                    } catch (failure: IOException) {
                        error = failure.message ?: "Cannot check message"
                    }
                }
            }) { Text("Check message") }
            if (state == null && sentBody.isNotEmpty()) {
                TextButton(enabled = ready, onClick = { send(sentBody, pendingId) }) { Text("Resend same request") }
            }
        }
    }
    if (result != null) {
        Text(when (state) {
            "sending" -> "Waiting for provider…"
            "completed" -> "Codex turn completed"
            "queued" -> "Claude confirmed the message was queued"
            "rejected" -> "Could not send. Check the provider login and profile."
            "unknown" -> "Delivery uncertain. Inspect the existing cloud conversation before sending again."
            else -> "Provider status unavailable"
        })
        if (!result.isNull("text")) Text(result.getString("text"))
        if (!result.isNull("session")) {
            val id = result.getString("session")
            Text("Conversation · $id")
            if (!pending && result.optString("profile") == selected) {
                TextButton(onClick = {
                    session = id
                    model = ""
                    prompt = ""
                }) { Text("Continue this conversation") }
            }
        }
        if (!result.isNull("url")) {
            val url = Uri.parse(result.getString("url"))
            if (url.scheme == "https" && url.host == "claude.ai" && url.path?.startsWith("/code/") == true) {
                TextButton(onClick = { openProvider(context, url.toString()) }) { Text("Read reply in Claude") }
            }
        }
    }
}

private fun openProvider(context: android.content.Context, url: String) {
    runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) }
}
