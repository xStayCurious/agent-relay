package org.agentrelay

import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.*
import org.json.JSONObject
import java.io.IOException
import java.net.URI
import javax.net.ssl.HttpsURLConnection

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        setContent { MaterialTheme { Chat() } }
    }
}

@Composable
private fun Chat() {
    var host by remember { mutableStateOf("") }
    var token by remember { mutableStateOf("") }
    var project by remember { mutableStateOf("") }
    var prompt by remember { mutableStateOf("") }
    var history by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val intent = remember(host.lowercase(), project.lowercase(), prompt.trim()) { RequestIntent() }
    var uiRevision by remember { mutableIntStateOf(0) }
    val action = remember(intent, uiRevision) { intent.action }
    val projectValid = validProject(project)
    Column(Modifier.safeDrawingPadding().imePadding().verticalScroll(rememberScrollState())
        .padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("AgentRelay · Mock", style = MaterialTheme.typography.headlineSmall)
        OutlinedTextField(host, { host = it }, enabled = !busy, singleLine = true,
            label = { Text("Relay hostname (.ts.net)") })
        OutlinedTextField(token, { token = it }, enabled = !busy, singleLine = true,
            visualTransformation = PasswordVisualTransformation(), label = { Text("Relay key") })
        OutlinedTextField(project, { project = it }, enabled = !busy, singleLine = true,
            label = { Text("Owner/repository") })
        Text(history)
        OutlinedTextField(prompt, { prompt = it }, enabled = !busy, label = { Text("Request") })
        if (project.isNotEmpty() && !projectValid) Text("Enter a valid ASCII owner/repository.")
        Button(enabled = !busy && prompt.isNotBlank() && projectValid &&
            host.matches(Regex("[a-zA-Z0-9-]+[.][a-zA-Z0-9-]+[.]ts[.]net")) &&
            token.matches(Regex("[a-f0-9]{64}")), onClick = {
            busy = true
            if (action == RequestAction.SEND) history += "\n$project · $prompt\n"
            scope.launch {
                try {
                    val endpoint = URI("https://$host/requests")
                    val body = JSONObject().put("id", intent.id).put("project", project)
                        .put("prompt", prompt).toString()
                    if (action == RequestAction.RETRY) {
                        val failedAttempt = intent.attempt
                        val retry = URI("$endpoint/${intent.id}/attempts/$failedAttempt/retry")
                        val result = withContext(Dispatchers.IO) { post(retry, token, "{}") }
                        check(result.getString("id") == intent.id)
                        check(result.getLong("attempt") == failedAttempt + 1)
                        intent.observe(result.getLong("attempt"))
                    } else if (intent.attempt == 0L) {
                        intent.submitted = true
                        val result = withContext(Dispatchers.IO) { post(endpoint, token, body) }
                        check(result.getString("id") == intent.id)
                        intent.observe(result.getLong("attempt"))
                    }
                    follow(endpoint, token, intent) { history += "$it\n" }
                    when (intent.terminal) {
                        "completed" -> prompt = ""
                        "failed" -> history += "Task failed. Start a new attempt with Retry task.\n"
                    }
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    history += "Could not confirm the result. Check the connection and use ${intent.action.label}.\n"
                } finally {
                    uiRevision++
                    busy = false
                }
            }
        }) { Text(if (busy) "Waiting…" else action.label) }
    }
}

private suspend fun post(uri: URI, key: String, body: String): JSONObject {
    var result: JSONObject? = null
    exchange(uri, key, body) { result = JSONObject(it) }
    return checkNotNull(result)
}

private suspend fun follow(endpoint: URI, token: String, intent: RequestIntent, onStatus: (String) -> Unit) {
    var interruptions = 0
    while (intent.terminal == null) {
        val stream = URI("$endpoint/${intent.id}/events?attempt=${intent.attempt}&after=${intent.cursor}")
        try {
            withContext(Dispatchers.IO) {
                exchange(stream, token, null) { line ->
                    val event = JSONObject(line)
                    if (event.optString("type") != "heartbeat") {
                        val status = event.getString("status")
                        withContext(Dispatchers.Main) {
                            check(event.getLong("attempt") == intent.attempt)
                            intent.advance(event.getLong("cursor"), status)
                            onStatus(status)
                        }
                        interruptions = 0
                    }
                }
            }
        } catch (e: IOException) {
            if (intent.terminal != null) return
        }
        if (intent.terminal == null) {
            if (++interruptions > 3) throw IOException("Stream interrupted")
            delay(250L * interruptions)
        }
    }
}

private suspend fun exchange(uri: URI, key: String, body: String?, consume: suspend (String) -> Unit) {
    val connection = uri.toURL().openConnection() as HttpsURLConnection
    try {
        connection.instanceFollowRedirects = false
        connection.connectTimeout = 10000
        connection.readTimeout = 15000
        connection.setRequestProperty("Authorization", "Bearer $key")
        if (body != null) {
            connection.requestMethod = "POST"
            connection.doOutput = true
            connection.setRequestProperty("Content-Type", "application/json")
            connection.outputStream.use { it.write(body.toByteArray()) }
        }
        val status = connection.responseCode
        if (status == 503) throw IOException("Relay unavailable")
        check(status == 200)
        connection.inputStream.bufferedReader().use { reader ->
            while (true) consume(reader.readLine() ?: break)
        }
    } finally {
        connection.disconnect()
    }
}
