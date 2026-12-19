package org.agentrelay

import android.os.Bundle
import androidx.activity.enableEdgeToEdge
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.*
import org.json.JSONObject
import java.io.IOException
import java.net.URI
import javax.net.ssl.HttpsURLConnection

class MainActivity : ComponentActivity() {
    private val shared = mutableStateOf("")
    private val visible = mutableStateOf(false)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        if (savedInstanceState == null) take(intent)
        setContent { WorkspaceApp(shared.value, visible.value) { shared.value = "" } }
    }

    override fun onStart() {
        super.onStart()
        visible.value = true
    }

    override fun onStop() {
        visible.value = false
        super.onStop()
    }

    override fun onNewIntent(intent: android.content.Intent) {
        super.onNewIntent(intent)
        take(intent)
    }

    // A Codex or Claude conversation link shared from another app opens the import dialog.
    private fun take(intent: android.content.Intent?) {
        if (intent?.action == android.content.Intent.ACTION_SEND) {
            shared.value = intent.getStringExtra(android.content.Intent.EXTRA_TEXT).orEmpty()
        }
    }
}

@Composable
internal fun Chat() {
    val context = LocalContext.current
    val store = remember { ConnectionStore(context) }
    val saved = remember { runCatching { store.read() } }
    var showConnection by rememberSaveable { mutableStateOf(saved.getOrDefault(Connection()).host.isBlank()) }
    var host by remember { mutableStateOf(saved.getOrDefault(Connection()).host) }
    var token by remember { mutableStateOf(saved.getOrDefault(Connection()).relayKey) }
    var ownerKey by remember { mutableStateOf(saved.getOrDefault(Connection()).ownerKey) }
    var project by rememberSaveable { mutableStateOf("") }
    var prompt by rememberSaveable { mutableStateOf("") }
    var mock by rememberSaveable { mutableStateOf(false) }
    var direct by rememberSaveable { mutableStateOf(true) }
    var activePlanId by rememberSaveable { mutableStateOf("") }
    var planRequestKey by rememberSaveable { mutableStateOf("") }
    var planState by remember { mutableStateOf<JSONObject?>(null) }
    var history by rememberSaveable { mutableStateOf("") }
    var failure by remember { mutableStateOf(if (saved.isFailure) "Saved credentials unavailable. Re-enter connection." else "") }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val directState = rememberSaveableStateHolder()
    var mockId by rememberSaveable(host.lowercase(), project.lowercase(), prompt.trim()) {
        mutableStateOf(java.util.UUID.randomUUID().toString())
    }
    var mockSent by rememberSaveable(mockId) { mutableStateOf(false) }
    var mockAttempt by rememberSaveable(mockId) { mutableLongStateOf(0L) }
    var mockCursor by rememberSaveable(mockId) { mutableLongStateOf(0L) }
    var mockTerminal by rememberSaveable(mockId) { mutableStateOf<String?>(null) }
    val intent = RequestIntent(mockId, mockSent, mockAttempt, mockCursor, mockTerminal)
    fun saveMock() {
        mockSent = intent.submitted
        mockAttempt = intent.attempt
        mockCursor = intent.cursor
        mockTerminal = intent.terminal
    }
    val action = intent.action
    val connected = host.matches(Regex("[a-zA-Z0-9-]+[.][a-zA-Z0-9-]+[.]ts[.]net")) &&
        token.matches(Regex("[a-f0-9]{64}"))
    val ownerReady = ownerKey.matches(Regex("[a-f0-9]{64}")) && ownerKey != token

    suspend fun loadPlan() {
        if (!connected || activePlanId.isBlank() || mock || direct) return
        val id = activePlanId
        try {
            val result = get(URI("https://$host/plans/$id"), token)
            if (id == activePlanId) planState = result
        } catch (e: IOException) {
            if (!busy && id == activePlanId && planState != null) {
                failure = "Could not refresh task states. Check the connection."
            }
        }
    }
    LaunchedEffect(host, mock, direct, activePlanId) {
        if (connected && !mock && !direct && activePlanId.isNotBlank()) {
            while (true) {
                loadPlan()
                delay(3000)
            }
        }
    }
    val projectValid = validProject(project)
    Column(Modifier.safeDrawingPadding().imePadding().verticalScroll(rememberScrollState())
        .padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("AgentRelay", style = MaterialTheme.typography.headlineSmall)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(selected = direct, onClick = { direct = true; mock = false }, label = { Text("Direct") })
            FilterChip(selected = !mock && !direct, onClick = { direct = false; mock = false },
                label = { Text("Orchestration") })
            FilterChip(selected = mock, onClick = { direct = false; mock = true }, label = { Text("Mock") })
        }
        TextButton(onClick = { showConnection = !showConnection }) {
            Text(if (showConnection) "Hide connection settings" else "Connection settings · $host")
        }
        if (showConnection) {
            OutlinedTextField(host, { host = it; activePlanId = ""; planState = null }, enabled = !busy, singleLine = true,
                label = { Text("Relay hostname (.ts.net)") })
            OutlinedTextField(token, { token = it }, enabled = !busy, singleLine = true,
                visualTransformation = PasswordVisualTransformation(), label = { Text("Relay key") })
            if (!mock) OutlinedTextField(ownerKey, { ownerKey = it }, enabled = !busy, singleLine = true,
                visualTransformation = PasswordVisualTransformation(), label = { Text("Owner approval key") })
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                TextButton(enabled = connected && !busy, onClick = {
                    failure = runCatching { store.save(Connection(host, token, ownerKey)) }
                        .fold({ showConnection = false; "" }, { "Could not save connection credentials." })
                }) { Text("Save connection") }
                TextButton(enabled = !busy, onClick = {
                    runCatching { store.clear() }
                    host = ""; token = ""; ownerKey = ""; activePlanId = ""; planState = null
                }) { Text("Forget connection") }
            }
        }
        if (direct && failure.isNotEmpty()) Text(failure, color = MaterialTheme.colorScheme.error)
        if (direct) {
            directState.SaveableStateProvider("direct:$host") {
                DirectPanel(host, token, ownerKey, connected && ownerReady)
            }
            return@Column
        }
        OutlinedTextField(project, { project = it }, enabled = !busy, singleLine = true,
            label = { Text("Owner/repository") })
        if (mock && history.isNotEmpty()) Text(history)
        if (failure.isNotEmpty()) Text(failure, color = MaterialTheme.colorScheme.error)
        OutlinedTextField(prompt, { prompt = it }, enabled = !busy, label = { Text("Request") })
        if (project.isNotEmpty() && !projectValid) Text("Enter a valid ASCII owner/repository.")
        if (!mock) {
            Button(enabled = !busy && connected && prompt.isNotBlank() && projectValid, onClick = {
                val requestKey = "$project\n${prompt.trim()}"
                if (activePlanId.isBlank() || planRequestKey != requestKey) {
                    activePlanId = java.util.UUID.randomUUID().toString()
                    planRequestKey = requestKey
                    planState = null
                }
                val id = activePlanId
                busy = true
                failure = ""
                scope.launch {
                    try {
                        val request = JSONObject().put("id", id).put("project", project).put("prompt", prompt)
                        post(URI("https://$host/plans"), token, request.toString(), ownerKey.takeIf { ownerReady })
                        loadPlan()
                    } catch (e: IOException) {
                        failure = e.message ?: "Could not submit the request."
                    } finally {
                        busy = false
                    }
                }
            }) { Text(if (busy) "Waiting…" else "Request plan") }
            planState?.let { view ->
                PlanView(view)
                if (view.optString("state") == "proposed") {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("approve", "reject").forEach { decision ->
                            Button(enabled = ownerReady && !busy, onClick = {
                                busy = true
                                failure = ""
                                scope.launch {
                                    try {
                                        val url = URI("https://$host/plans/${view.getString("id")}/$decision/${view.getString("digest")}")
                                        post(url, token, "{}", ownerKey)
                                        loadPlan()
                                    } catch (e: IOException) {
                                        failure = e.message ?: "Could not record the decision."
                                    } finally {
                                        busy = false
                                    }
                                }
                            }) { Text(if (decision == "approve") "Approve plan" else "Reject plan") }
                        }
                    }
                }
            }
        } else Button(enabled = !busy && connected && prompt.isNotBlank() && projectValid, onClick = {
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
                        saveMock()
                    } else if (intent.attempt == 0L) {
                        intent.submitted = true
                        saveMock()
                        val result = withContext(Dispatchers.IO) { post(endpoint, token, body) }
                        check(result.getString("id") == intent.id)
                        intent.observe(result.getLong("attempt"))
                        saveMock()
                    }
                    follow(endpoint, token, intent) { history += "$it\n"; saveMock() }
                    when (intent.terminal) {
                        "completed" -> prompt = ""
                        "failed" -> history += "Task failed. Start a new attempt with Retry task.\n"
                    }
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    history += "Could not confirm the result. Check the connection and use ${intent.action.label}.\n"
                } finally {
                    saveMock()
                    busy = false
                }
            }
        }) { Text(if (busy) "Waiting…" else action.label) }
    }
}

@Composable
private fun PlanView(view: JSONObject) {
    val context = LocalContext.current
    val plan = view.getJSONObject("plan")
    val simulated = view.optBoolean("simulated")
    if (simulated) Text("Simulation · no provider jobs or GitHub changes",
        color = MaterialTheme.colorScheme.primary)
    Text(plan.getString("objective"), style = MaterialTheme.typography.titleLarge)
    Text(plan.getString("project"))
    Text("Plan status · ${view.getString("state")}")
    Text("Approval digest · ${view.getString("digest")}")
    Text("Requirements · ${plan.getJSONArray("requirements").description()}")
    Text("Integration order · ${plan.getJSONArray("integration_order").description()}")
    val statuses = view.optJSONArray("tasks") ?: org.json.JSONArray()
    val tasks = plan.getJSONArray("tasks")
    for (index in 0 until tasks.length()) {
        val task = tasks.getJSONObject(index)
        val name = task.getString("id")
        val state = (0 until statuses.length()).map(statuses::getJSONObject)
            .firstOrNull { it.getString("name") == name }
        Text("$name · ${task.getString("agent")} · ${state?.optString("status") ?: "proposed"}",
            style = MaterialTheme.typography.titleMedium)
        Text(task.getString("objective"))
        Text("Dependencies · ${task.getJSONArray("dependencies").description().ifEmpty { "None" }}")
        Text("Allowed files · ${task.getJSONArray("allowed_paths").description()}")
        Text("Acceptance · ${task.getJSONArray("acceptance_criteria").description()}")
        Text("Tests · ${task.getJSONArray("testing").description()}")
        when (state?.optString("status")) {
            "submitted" -> Text("Provider acknowledged. Awaiting verified GitHub evidence.")
            "unknown" -> Text("Submission is uncertain. Check the provider and GitHub before owner recovery.")
            "blocked" -> Text("Waiting for prerequisites and an owner-approved integration base.")
            "failed" -> Text("Execution failed. Review the relay before authorizing another attempt.")
        }
        val pr = state?.optInt("pr") ?: 0
        val project = plan.getString("project")
        if (simulated && state != null && !state.isNull("head_sha")) {
            Text("Verified simulated evidence · ${state.getString("head_sha").take(12)}")
        }
        if (!simulated && pr > 0 && validProject(project)) {
            TextButton(onClick = {
                val link = "https://github.com/$project/pull/$pr"
                runCatching {
                    context.startActivity(android.content.Intent(android.content.Intent.ACTION_VIEW, android.net.Uri.parse(link)))
                }
            }) { Text("Verified pull request #$pr") }
            Text(state!!.getString("head_sha"))
        }
    }
}

private fun org.json.JSONArray.description(): String =
    (0 until length()).joinToString(", ") { getString(it) }

private suspend fun get(uri: URI, key: String): JSONObject = request(uri, key, null, null)

private suspend fun post(uri: URI, key: String, body: String, owner: String? = null): JSONObject =
    request(uri, key, body, owner)

internal class RelayHttpError(val status: Int, message: String) : IOException(message)

internal suspend fun request(uri: URI, key: String, body: String?, owner: String?, method: String = "POST"): JSONObject =
    withContext(Dispatchers.IO) {
        var result: JSONObject? = null
        exchange(uri, key, body, owner, method) { result = JSONObject(it) }
        result ?: throw IOException("Relay response was empty.")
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

private suspend fun exchange(uri: URI, key: String, body: String?, owner: String? = null, method: String = "POST", consume: suspend (String) -> Unit) {
    val connection = uri.toURL().openConnection() as HttpsURLConnection
    try {
        connection.instanceFollowRedirects = false
        connection.connectTimeout = 10000
        connection.readTimeout = when {
            uri.path == "/plans" && body != null -> 255000
            uri.path.endsWith("/models") -> 35000  // model discovery waits for the provider role's CLI
            else -> 15000
        }
        connection.setRequestProperty("Authorization", "Bearer $key")
        if (owner != null) connection.setRequestProperty("X-AgentRelay-Owner-Key", owner)
        if (body != null) {
            connection.requestMethod = method
            connection.doOutput = true
            connection.setRequestProperty("Content-Type", "application/json")
            connection.outputStream.use { it.write(body.toByteArray()) }
        }
        val status = connection.responseCode
        if (status !in 200..299) {
            val detail = connection.errorStream?.bufferedReader()?.use { reader ->
                val buffer = CharArray(2048)
                val size = reader.read(buffer)
                if (size > 0) runCatching { JSONObject(String(buffer, 0, size)).optString("detail") }.getOrNull()
                else null
            }
            throw RelayHttpError(status, detail?.takeIf { it.isNotBlank() } ?: "Relay returned HTTP $status.")
        }
        connection.inputStream.bufferedReader().use { reader ->
            while (true) consume(reader.readLine() ?: break)
        }
    } finally {
        connection.disconnect()
    }
}
