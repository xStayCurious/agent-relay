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
    var providers by remember { mutableStateOf<List<String>>(emptyList()) }
    var editing by rememberSaveable { mutableStateOf(false) }
    var editId by rememberSaveable { mutableStateOf("") }
    var editName by rememberSaveable { mutableStateOf("") }
    var editProvider by rememberSaveable { mutableStateOf("codex") }
    var editEnvironment by rememberSaveable { mutableStateOf("") }
    var editModels by rememberSaveable { mutableStateOf("") }
    var editDefault by rememberSaveable { mutableStateOf("") }
    var editInstructions by rememberSaveable { mutableStateOf("") }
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
        val response = call("profiles")
        providers = response.optJSONArray("providers")?.strings().orEmpty()
        val items = response.getJSONArray("profiles")
        profiles = (0 until items.length()).map { items.getJSONObject(it) }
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

    fun edit(value: JSONObject?) {
        editId = value?.optString("id") ?: ("profile-" + UUID.randomUUID().toString().take(12))
        editName = value?.optString("name") ?: ""
        editProvider = value?.optString("provider") ?: providers.firstOrNull().orEmpty()
        editEnvironment = value?.takeUnless { it.isNull("environment") }?.optString("environment").orEmpty()
        editModels = value?.optJSONArray("models")?.strings()?.joinToString(", ").orEmpty()
        editDefault = value?.takeUnless { it.isNull("default_model") }?.optString("default_model").orEmpty()
        editInstructions = value?.optString("instructions").orEmpty()
        editing = true
    }

    if (providers.isNotEmpty()) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            TextButton(enabled = ready && !busy && !pending, onClick = { edit(null) }) { Text("New profile") }
            TextButton(enabled = profile != null && !busy && !pending, onClick = { edit(profile) }) {
                Text("Edit selected profile")
            }
        }
    }

    if (editing) {
        Text("Agent profile", style = MaterialTheme.typography.titleMedium)
        OutlinedTextField(editName, { editName = it }, singleLine = true, label = { Text("Profile name") })
        if (profiles.none { it.getString("id") == editId }) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                providers.forEach { candidate ->
                    FilterChip(selected = editProvider == candidate, onClick = {
                        if (editProvider != candidate) {
                            editProvider = candidate
                            editEnvironment = ""
                            editModels = ""
                            editDefault = ""
                        }
                    },
                        label = { Text(if (candidate == "codex") "Codex Cloud" else "Claude Cloud") })
                }
            }
        }
        if (editProvider == "codex") {
            OutlinedTextField(editEnvironment, { editEnvironment = it }, singleLine = true,
                label = { Text("Environment ID or link (optional)") },
                supportingText = { Text("Leave blank to use Codex Cloud’s default.") })
            OutlinedTextField(editModels, { editModels = it }, label = { Text("Model IDs, separated by commas") })
            OutlinedTextField(editDefault, { editDefault = it }, singleLine = true,
                label = { Text("Default model ID (optional)") })
        }
        OutlinedTextField(editInstructions, { editInstructions = it },
            label = { Text("Instructions added to each message (optional)") })
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(enabled = ready && !busy && editName.isNotBlank(), onClick = {
                val id = editId
                val codex = editProvider == "codex"
                val payload = JSONObject().put("id", id).put("name", editName).put("provider", editProvider)
                    .put("environment", editEnvironment.trim().takeIf { codex && it.isNotBlank() } ?: JSONObject.NULL)
                    .put("models", JSONArray(if (codex) editModels.split(',', '\n')
                        .map { it.trim() }.filter { it.isNotBlank() } else emptyList<String>()))
                    .put("default_model", editDefault.trim().takeIf { codex && it.isNotBlank() } ?: JSONObject.NULL)
                    .put("instructions", editInstructions)
                busy = true
                error = ""
                scope.launch {
                    try {
                        call("profiles", payload.toString())
                        selected = id
                        session = ""
                        model = ""
                        refreshProfiles()
                        editing = false
                    } catch (failure: IOException) {
                        error = failure.message ?: "Could not save profile"
                    } finally {
                        busy = false
                    }
                }
            }) { Text("Save profile") }
            TextButton(enabled = !busy, onClick = { editing = false }) { Text("Cancel") }
        }
        return
    }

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
        if (provider == "codex" && session.isBlank()) {
            val environment = if (profile.isNull("environment")) "Cloud default" else profile.getString("environment")
            Text("Environment · $environment")
        }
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
        val sessions = profile.getJSONArray("sessions").strings()
        OutlinedTextField(session, { session = it; model = "" }, enabled = !busy && !pending, singleLine = true,
            label = { Text("Conversation ID or link") })
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            TextButton(enabled = ready && !busy && !pending && session.isNotBlank(), onClick = {
                val id = selected
                val input = session.trim()
                busy = true
                error = ""
                scope.launch {
                    try {
                        val imported = call("profiles/$id/sessions", JSONObject().put("reference", input).toString())
                        session = imported.getString("session")
                        model = ""
                        refreshProfiles()
                    } catch (failure: IOException) {
                        error = failure.message ?: "Could not import conversation"
                    } finally {
                        busy = false
                    }
                }
            }) { Text("Import conversation") }
            if (provider == "codex") {
                TextButton(enabled = !busy && !pending, onClick = { session = ""; model = "" }) {
                    Text("New conversation")
                }
            }
        }
        sessions.take(12).forEach { existing ->
            FilterChip(selected = session == existing, enabled = !busy && !pending,
                onClick = { session = existing; model = "" }, label = { Text(existing) })
        }
        if (provider == "codex" && session.isBlank()) {
            val defaultModel = profile.takeUnless { it.isNull("default_model") }?.optString("default_model")
            Text("New conversation model · " + (model.ifBlank { defaultModel ?: "Provider default" }))
            profile.getJSONArray("models").strings().forEach { available ->
                FilterChip(selected = model == available, enabled = !busy && !pending,
                    onClick = { model = if (model == available) "" else available }, label = { Text(available) })
            }
        }
        OutlinedTextField(prompt, { prompt = it }, modifier = Modifier.fillMaxWidth(), enabled = !busy && !pending,
            label = { Text("Message") })
        Button(enabled = ready && !busy && !pending && prompt.isNotBlank() &&
            (session.trim() in sessions || (session.isBlank() && provider == "codex")),
            onClick = {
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
        if (!result.isNull("error")) Text(result.getString("error"), color = MaterialTheme.colorScheme.error)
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
