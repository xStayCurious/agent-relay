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
    var projectOverride by remember { mutableStateOf(false) }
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
    listOf("manager", "worker", "troubleshooter", "reviewer", "specialist").forEach { role ->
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
    QuietButton("Edit project role overrides", enabled = !saving) { projectOverride = true }
    if (projectOverride) {
        val seed = remember(config?.toString()) {
            JSONObject().put("id", project.str("id")).put("name", "Project role overrides")
                .put("agents", config?.optJSONObject("agents") ?: JSONObject())
                .put("failover", failover.ifBlank { "ask" })
        }
        TeamEditor(model, seed, providers, saving, { projectOverride = false }, project = true) { updated ->
            submit(JSONObject().put("agents", updated.optJSONObject("agents")))
            projectOverride = false
        }
    }
    edit?.let { seed -> TeamEditor(model, seed, providers, saving, { edit = null }) { saveTeam(default, it) } }
}

@Composable
private fun TeamEditor(model: WorkspaceModel, seed: JSONObject, providers: List<JSONObject>, saving: Boolean,
                       close: () -> Unit, project: Boolean = false, save: (JSONObject) -> Unit) {
    val p = palette
    var name by remember(seed) { mutableStateOf(seed.str("name")) }
    var failover by remember(seed) { mutableStateOf(seed.strOrNull("failover") ?: "ask") }
    var role by remember(seed) { mutableStateOf("manager") }
    val specs = remember(seed) { mutableStateMapOf<String, JSONObject>().apply {
        val existing = seed.optJSONObject("agents")
        existing?.keys()?.forEach { key -> existing.optJSONObject(key)?.let { put(key, it) } }
    } }
    val spec = specs[role] ?: JSONObject()
    fun set(key: String, value: Any?) {
        specs[role] = JSONObject(spec.toString()).apply { if (value == null) remove(key) else put(key, value) }
    }
    val provider = spec.strOrNull("provider")
    val info = providers.firstOrNull { it.str("id") == provider }
    val capabilities = info?.optJSONObject("capabilities")
    var catalog by remember(provider) { mutableStateOf<JSONObject?>(null) }
    LaunchedEffect(provider) {
        if (provider in setOf("claude", "codex")) {
            try { catalog = optionalProjectRead { model.projects("/providers/$provider/models") } }
            catch (e: CancellationException) { throw e }
            catch (_: Exception) { }
        }
    }
    AlertDialog(
        onDismissRequest = { if (!saving) close() },
        title = { Text(if (project) "Project role overrides" else "Reusable team") },
        text = {
            Column(Modifier.heightIn(max = 520.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (!project) OutlinedTextField(name, { name = it.take(60) }, label = { Text("Team name") }, singleLine = true)
                FilterRow(listOf("manager", "worker", "troubleshooter", "reviewer", "specialist"), role, Roles::label, { p.accent }) { role = it }
                val choices = providers.filter { it.optBoolean("enabled") && role in it.optJSONArray("roles").strs() }
                FilterRow(listOf("") + choices.map { it.str("id") }, provider.orEmpty(),
                    { if (it.isBlank()) "Inherit" else Providers.label(it) }, { p.accent }) { choice ->
                    if (choice.isBlank()) specs.remove(role)
                    else specs[role] = JSONObject(spec.toString()).put("provider", choice).apply { remove("model"); remove("effort") }
                }
                if (provider != null) {
                    if (provider == "claude" && role != "reviewer") Text("Experimental · Claude ${Roles.label(role).lowercase()}",
                        color = p.warning, style = MaterialTheme.typography.labelSmall)
                    if (capabilities?.optBoolean("model") == true) {
                        val models = catalog?.optJSONArray("models").objs().associateBy { it.str("id") }
                        if (models.isNotEmpty()) FilterRow(listOf("") + models.keys, spec.str("model"),
                            { models[it]?.strOrNull("title") ?: it.ifBlank { "Default model" } }, { p.accent }) { set("model", it.ifBlank { null }) }
                        OutlinedTextField(spec.str("model"), { set("model", it.take(128).ifBlank { null }) }, label = { Text("Model ID") }, singleLine = true)
                        if (capabilities.optBoolean("effort")) {
                            val efforts = models[spec.str("model")]?.optJSONArray("efforts").strs()
                            if (efforts.isNotEmpty()) FilterRow(listOf("") + efforts, spec.str("effort"), { it.ifBlank { "Default effort" } },
                                { p.accent }) { set("effort", it.ifBlank { null }) }
                        } else Text("Reasoning effort unavailable for this provider.", style = MaterialTheme.typography.labelSmall, color = p.muted)
                    }
                    OutlinedTextField(spec.str("instructions"), { set("instructions", it.take(2000).ifBlank { null }) }, label = { Text("Role instructions") })
                    FilterRow(listOf("") + choices.map { it.str("id") }.filter { it != provider },
                        spec.optJSONObject("fallback")?.str("provider").orEmpty(),
                        { if (it.isBlank()) "No fallback" else "${Providers.label(it)} fallback" }, { p.accent }) {
                        set("fallback", if (it.isBlank()) null else JSONObject().put("provider", it))
                    }
                    OutlinedTextField(spec.str("max_turns"), { set("max_turns", it.toIntOrNull()?.takeIf { n -> n > 0 }) },
                        label = { Text("Role turn limit") }, singleLine = true)
                    OutlinedTextField(spec.str("max_tokens"), { set("max_tokens", it.toLongOrNull()?.takeIf { n -> n > 0 }) },
                        label = { Text("Role token budget") }, singleLine = true)
                }
                if (!project) FilterRow(listOf("off", "ask", "automatic"), failover,
                    { when (it) { "off" -> "Pause"; "ask" -> "Ask to fail over"; else -> "Auto failover" } }, { p.accent }) { failover = it }
            }
        },
        confirmButton = { TextButton(enabled = name.isNotBlank() && !saving, onClick = {
            save(JSONObject().put("id", seed.str("id")).put("name", name.trim())
                .put("agents", JSONObject(specs.toMap())).put("failover", failover))
        }) { Text(if (saving) "Saving…" else if (project) "Save overrides" else "Save team") } },
        dismissButton = { TextButton(onClick = close, enabled = !saving) { Text("Cancel") } },
    )
}
