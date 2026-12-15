package org.agentrelay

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

@Composable
private fun Choice(label: String, options: List<Pair<String, String>>, value: String, onChange: (String) -> Unit) {
    Text(label, style = MaterialTheme.typography.labelMedium, color = palette.muted)
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(5.dp)) {
        options.forEach { (key, text) -> FilterPill(text, value == key) { onChange(key) } }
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
    var team by rememberSaveable { mutableStateOf("") }
    var teams by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var login by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()
    LaunchedEffect(Unit) {
        runCatching { model.projects("/github") }.getOrNull()?.let { login = it.str("login") }
        try { teams = optionalProjectRead { model.projects("/teams") }?.optJSONArray("teams").objs() }
        catch (e: CancellationException) { throw e }
        catch (_: Exception) { }

    }
    val existing = mode != "new" && mode != "brainstorm"
    val roleModels = remember { mutableStateMapOf<String, String?>() }
    var picking by remember { mutableStateOf<String?>(null) }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(dens.pad + 4.dp), verticalArrangement = Arrangement.spacedBy(dens.gap)) {
        Text("New project", style = MaterialTheme.typography.headlineSmall)
        OutlinedTextField(idea, { idea = it }, label = { Text("Idea or objective") }, minLines = 4, modifier = Modifier.fillMaxWidth(),
            placeholder = { Text("e.g. An Android app that splits restaurant bills and remembers friends") })
        Panel(Modifier.fillMaxWidth()) {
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
        }
        Panel(Modifier.fillMaxWidth()) {
        Choice("Code delivery", listOf("relay" to "Relay edits", "push" to "Agent push"), delivery) { delivery = it }
        Text(if (delivery == "relay") "The relay applies source edits returned by the assigned worker."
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
            style = MaterialTheme.typography.bodySmall, color = palette.faint,
        )
        }
        if (teams.isNotEmpty()) {
            val options = teams.associateBy { it.str("id") }
            Choice("Development team", listOf("" to "Use global default") + options.map { (id, t) ->
                id to (t.str("name") + if (t.str("status") == "experimental") " · Experimental" else "")
            }, team) { team = it }
        }
        if (teams.isEmpty()) Panel(Modifier.fillMaxWidth()) {
            SectionLabel("Agent models")
            Roles.all.forEach { role ->
                Row(Modifier.fillMaxWidth().clickable { picking = role }.padding(vertical = 3.dp), verticalAlignment = Alignment.CenterVertically) {
                    RoleMark(role)
                    Text("  " + Roles.label(role), style = MaterialTheme.typography.labelLarge, modifier = Modifier.weight(1f))
                    Text(roleModels[role] ?: "Global default", style = MaterialTheme.typography.labelSmall.copy(fontFamily = Mono),
                        color = if (roleModels[role] != null) palette.text else palette.faint)
                }
            }
            Text("Escalation, budgets and context limits follow your defaults and the policy preset; change them later in the project's Settings.",
                style = MaterialTheme.typography.labelSmall, color = palette.faint)
        }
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
                            if (team.isNotBlank()) body.put("config", JSONObject().put("team", team))
                            else if (teams.isEmpty() && roleModels.values.any { it != null }) {
                                body.put("config", JSONObject().put("models", JSONObject().apply {
                                    Roles.all.forEach { put(it, roleModels[it] ?: JSONObject.NULL) }
                                }))
                            }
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
    picking?.let { role ->
        ModelChooser(model, "${Roles.label(role)} model", roleModels[role], "Global default", onDismiss = { picking = null }) {
            roleModels[role] = it
            picking = null
        }
    }
}

