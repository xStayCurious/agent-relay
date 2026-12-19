package org.agentrelay

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

internal suspend fun optionalProjectRead(read: suspend () -> JSONObject): JSONObject? = try {
    read()
} catch (e: RelayHttpError) {
    if (e.status == 404 || e.status == 405) null else throw e
}

@Composable
internal fun TeamSettings(model: WorkspaceModel, project: JSONObject, submit: (JSONObject) -> Unit) {
    val p = palette
    var data by remember { mutableStateOf<JSONObject?>(null) }
    var providers by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var issue by remember { mutableStateOf("") }
    var saving by remember { mutableStateOf(false) }
    var edit by remember { mutableStateOf<JSONObject?>(null) }
    val scope = rememberCoroutineScope()
    val config = project.optJSONObject("config")
    var team by rememberSaveable(config?.strOrNull("team")) { mutableStateOf(config?.strOrNull("team") ?: "") }
    var failover by rememberSaveable(config?.strOrNull("failover")) { mutableStateOf(config?.strOrNull("failover") ?: "") }
    LaunchedEffect(Unit) {
        try {
            data = optionalProjectRead { model.projects("/teams") }
            if (data != null) providers = optionalProjectRead { model.projects("/providers") }?.optJSONArray("providers").objs()
        } catch (e: Exception) {
            if (e is CancellationException) throw e
            issue = describe(e)
        }
    }
    SectionLabel("Development team")
    if (issue.isNotBlank()) Text(issue, color = p.danger, style = MaterialTheme.typography.bodySmall)
    val document = data ?: run {
        Text("Team settings become available when the relay exposes the teams API.",
            color = p.muted, style = MaterialTheme.typography.bodySmall)
        return
    }
    val teams = document.optJSONArray("teams").objs().associateBy { it.str("id") }
    val default = document.str("default")
    fun saveTeam(newDefault: String, updated: JSONObject? = null) {
        scope.launch {
            saving = true
            try {
                val custom = teams.values.filter { !it.optBoolean("builtin") && it.str("id") != updated?.str("id") }
                val response = model.projects("/teams",
                    JSONObject().put("teams", JSONArray(custom + listOfNotNull(updated))).put("default", newDefault), "PUT")
                data = if (response.has("teams")) response else model.projects("/teams")
                edit = null
                issue = ""
            } catch (e: Exception) {
                if (e is CancellationException) throw e
                issue = describe(e)
            } finally {
                saving = false
            }
        }
    }
    FilterRow(listOf("") + teams.keys, team, { id ->
        if (id.isEmpty()) "Default · ${teams[default]?.str("name") ?: default}"
        else teams[id]?.let { t -> t.str("name") + if (t.str("status") == "experimental") " · Experimental" else "" } ?: id
    }, { p.accent }) { team = it }
    val selected = teams[team.ifBlank { default }]
    val effective = project.optJSONObject("effective")?.optJSONObject("agents")
    val assigned = selected?.optJSONObject("agents")
    listOf("manager", "worker", "troubleshooter", "reviewer").forEach { role ->
        val spec = assigned?.optJSONObject(role) ?: effective?.optJSONObject(role)
        val provider = spec?.strOrNull("provider")
        if (spec != null && provider != null && spec.opt("enabled") != false) {
            val cap = providers.firstOrNull { it.str("id") == provider }
            KeyValue(Roles.label(role), listOfNotNull(
                Providers.label(provider),
                if (cap?.optBoolean("enabled") == false) "Unavailable" else if (cap?.str("execution") == "local_cli") "CLI on relay" else null,
                spec.strOrNull("model")).joinToString(" · "))
        }
    }
    FilterRow(listOf("", "off", "ask", "automatic"), failover, {
        when (it) { "off" -> "Pause"; "ask" -> "Ask before failover"; "automatic" -> "Automatic failover"; else -> "Team failover" }
    }, { p.accent }) { failover = it }
    Text("Assignments follow the selected team’s roles.", style = MaterialTheme.typography.labelSmall, color = p.muted)
    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        PrimaryButton("Apply to project", enabled = !saving) {
            submit(JSONObject().put("team", team.ifBlank { null } ?: JSONObject.NULL)
                .put("failover", failover.ifBlank { null } ?: JSONObject.NULL))
        }
        QuietButton("Make default", enabled = team.isNotBlank() && !saving) { saveTeam(team) }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        QuietButton("New team", enabled = !saving) {
            edit = JSONObject().put("id", "team-" + UUID.randomUUID().toString().take(8)).put("name", "").put("agents", JSONObject())
        }
        selected?.takeIf { !it.optBoolean("builtin") }?.let { t ->
            QuietButton("Edit team", enabled = !saving) { edit = t }
        }
    }
    Text("Per-role overrides for this project are under Agents below.", style = MaterialTheme.typography.labelSmall, color = p.faint)
    edit?.let { seed ->
        TeamEditor(model, seed, providers, saving, document.optJSONObject("issues")?.optJSONArray(seed.str("id")).objs(),
            { edit = null }) { saveTeam(default, it) }
    }
}

@Composable
private fun TeamEditor(model: WorkspaceModel, seed: JSONObject, providers: List<JSONObject>, saving: Boolean,
                       issues: List<JSONObject>, close: () -> Unit, save: (JSONObject) -> Unit) {
    val p = palette
    var name by remember(seed) { mutableStateOf(seed.str("name")) }
    var failover by remember(seed) { mutableStateOf(seed.strOrNull("failover") ?: "ask") }
    var role by remember(seed) { mutableStateOf("manager") }
    val specs = remember(seed) { mutableStateMapOf<String, JSONObject>().apply {
        val existing = seed.optJSONObject("agents")
        existing?.keys()?.forEach { key -> existing.optJSONObject(key)?.let { put(key, it) } }
    } }
    val enabled = providers.filter { it.optBoolean("enabled") }.map { it.str("id") }.ifEmpty { AGENT_PROVIDERS }
    AlertDialog(
        onDismissRequest = { if (!saving) close() },
        title = { Text("Reusable team") },
        text = {
            Column(Modifier.heightIn(max = 520.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(name, { name = it.take(60) }, label = { Text("Team name") }, singleLine = true)
                Roles.all.forEach { r ->
                    SeatEditor(model, r, specs[r], "Default team seat", enabled,
                        issues.filter { it.strOrNull("role") == r }.map { it.str("message") }) { updated ->
                        if (updated == null || updated.length() == 0) specs.remove(r) else specs[r] = updated
                    }
                }
                if (specs.values.any { it.strOrNull("provider") == "claude" })
                    Text("Experimental · Claude roles run through the Claude CLI on the relay.", color = p.warning, style = MaterialTheme.typography.labelSmall)
                SectionLabel("Role instructions")
                FilterRow(Roles.all, role, Roles::label, { p.accent }) { role = it }
                OutlinedTextField(specs[role]?.str("instructions").orEmpty(), { text ->
                    val next = JSONObject((specs[role] ?: JSONObject()).toString())
                    if (text.isBlank()) next.remove("instructions") else next.put("instructions", text.take(2000))
                    if (next.length() == 0) specs.remove(role) else specs[role] = next
                }, label = { Text("${Roles.label(role)} instructions") })
                FilterRow(listOf("off", "ask", "automatic"), failover,
                    { when (it) { "off" -> "Pause"; "ask" -> "Ask to fail over"; else -> "Auto failover" } }, { p.accent }) { failover = it }
            }
        },
        confirmButton = { TextButton(enabled = name.isNotBlank() && !saving, onClick = {
            save(JSONObject().put("id", seed.str("id")).put("name", name.trim())
                .put("agents", JSONObject(specs.toMap())).put("failover", failover))
        }) { Text(if (saving) "Saving…" else "Save team") } },
        dismissButton = { TextButton(onClick = close, enabled = !saving) { Text("Cancel") } },
    )
}
