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
import java.net.URI
import java.util.UUID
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
    val id = remember(host, project, prompt) { UUID.randomUUID().toString() }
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
        Button(enabled = !busy && prompt.isNotBlank() && project.isNotBlank() &&
            host.matches(Regex("[a-zA-Z0-9-]+[.][a-zA-Z0-9-]+[.]ts[.]net")) &&
            token.matches(Regex("[a-f0-9]{64}")), onClick = {
            busy = true
            history += "\n$project · $prompt\n"
            scope.launch {
                try {
                    val body = JSONObject().put("id", id).put("project", project)
                        .put("prompt", prompt).toString()
                    val endpoint = URI("https://$host/requests")
                    withContext(Dispatchers.IO) {
                        exchange(endpoint, token, body) { check(JSONObject(it).getString("id") == id) }
                        var completed = false
                        exchange(URI("$endpoint/$id/events"), token, null) {
                            val state = JSONObject(it).getString("status")
                            withContext(Dispatchers.Main) { history += "$state\n" }
                            completed = state == "completed"
                        }
                        check(completed)
                    }
                    prompt = ""
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    history += "Check connection, key and request. Send unchanged to retry.\n"
                } finally {
                    busy = false
                }
            }
        }) { Text(if (busy) "Waiting…" else "Send") }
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
            connection.doOutput = true
            connection.setRequestProperty("Content-Type", "application/json")
            connection.outputStream.use { it.write(body.toByteArray()) }
        }
        check(connection.responseCode == 200)
        connection.inputStream.bufferedReader().use { reader ->
            while (true) consume(reader.readLine() ?: break)
        }
    } finally {
        connection.disconnect()
    }
}
