package org.agentrelay

import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import org.json.JSONArray
import org.json.JSONObject


private fun JSONObject?.nstr(key: String): String? = this?.takeIf { it.has(key) && !it.isNull(key) }?.optString(key)?.ifBlank { null }

/**
 * Model and resource policy. For a project, unset values inherit the global defaults; globally, unset means the
 * provider default or the policy preset. Saves one partial policy body.
 */
@Composable
internal fun PolicyEditor(model: WorkspaceModel, config: JSONObject, effective: JSONObject?, project: Boolean,
                          issues: JSONArray? = effective?.optJSONArray("issues"), save: (JSONObject) -> Unit) {
    val p = palette
    // One seat per role (provider, model, effort, fallback). Codex-era models/efforts become explicit Codex seats.
    val seats = remember(config.toString()) {
        mutableStateMapOf<String, JSONObject?>().apply {
            Roles.all.forEach { role ->
                val agent = config.optJSONObject("agents")?.optJSONObject(role)
                val legacyModel = config.optJSONObject("models").nstr(role)
                val legacyEffort = config.optJSONObject("efforts").nstr(role)
                put(role, agent?.let { JSONObject(it.toString()) } ?: if (legacyModel != null || legacyEffort != null)
                    JSONObject().put("provider", "codex").apply { legacyModel?.let { put("model", it) }; legacyEffort?.let { put("effort", it) } }
                else null)
            }
        }
    }
    var providers by remember { mutableStateOf(AGENT_PROVIDERS) }
    LaunchedEffect(Unit) {
        try {
            optionalProjectRead { model.projects("/providers", null, "GET") }?.optJSONArray("providers").objs()
                .filter { it.optBoolean("enabled") }.map { it.str("id") }.takeIf { it.isNotEmpty() }?.let { providers = it }
        } catch (e: Exception) { if (e is kotlinx.coroutines.CancellationException) throw e }
    }
    val problems = issues.objs()
    val esc = config.optJSONObject("escalation")
    var escModel by remember(config.toString()) { mutableStateOf(esc.nstr("model")) }
    var escProvider by remember(config.toString()) { mutableStateOf(esc.nstr("provider")) }
    val escMemory = remember { mutableMapOf<String, String?>() }
    var escAfter by remember(config.toString()) { mutableStateOf(esc?.optInt("after", 2)?.toString() ?: "2") }
    val b = config.optJSONObject("budgets")
    var maxTurns by remember(config.toString()) { mutableStateOf(b.nstr("max_turns") ?: "") }
    var maxTokens by remember(config.toString()) { mutableStateOf(b.nstr("max_tokens") ?: "") }
    var maxHours by remember(config.toString()) { mutableStateOf(b.nstr("max_turn_hours") ?: "") }
    var quota by remember(config.toString()) { mutableStateOf(b.nstr("quota_pause_percent") ?: "") }
    val pb = b?.optJSONObject("providers")
    var codexTurns by remember(config.toString()) { mutableStateOf(pb?.optJSONObject("codex").nstr("max_turns") ?: "") }
    var claudeTurns by remember(config.toString()) { mutableStateOf(pb?.optJSONObject("claude").nstr("max_turns") ?: "") }
    val ctx = config.optJSONObject("context")
    var customContext by remember(config.toString()) { mutableStateOf(ctx != null) }
    val eff = effective?.optJSONObject("context")
    var files by remember(config.toString()) { mutableStateOf((ctx ?: eff)?.optInt("max_files", 8)?.toString() ?: "8") }
    var chars by remember(config.toString()) { mutableStateOf((ctx ?: eff)?.optInt("max_source_chars", 16000)?.toString() ?: "16000") }
    var rounds by remember(config.toString()) { mutableStateOf((ctx ?: eff)?.optInt("max_rounds", 4)?.toString() ?: "4") }
    var roundChars by remember(config.toString()) { mutableStateOf((ctx ?: eff)?.optInt("round_chars", 24000)?.toString() ?: "24000") }
    var managerReview by remember(config.toString()) { mutableStateOf(config.nstr("manager_review") ?: "inherit") }
    var review by remember(config.toString()) { mutableStateOf(if (config.has("review") && !config.isNull("review")) config.optBoolean("review").toString() else "inherit") }
    var picking by remember { mutableStateOf(false) }

    fun inherited(role: String): String {
        val seat = effective?.optJSONObject("agents")?.optJSONObject(role)
        val prov = seat.nstr("provider") ?: return if (project) "Inherits the team and global defaults" else "Default team seat"
        if (seat.nstr("provider_source") == "project") return "Inherits the team and global defaults once saved"
        val from = when (seat.nstr("provider_source")) { "team" -> "team"; "global" -> "global"; else -> "default" }
        val expected = seat.nstr("expected_model")?.takeIf { it != seat.nstr("model") }?.let { " → $it" }.orEmpty()
        return "Inherits ${Providers.label(prov)} · ${seat.nstr("model") ?: "provider default"}$expected ($from)"
    }

    Panel(Modifier.fillMaxWidth()) {
        SectionLabel(if (project) "Agents for this project" else "Default agents")
        Roles.all.forEach { role ->
            val current = effective?.optJSONObject("agents")?.optJSONObject(role)
            SeatEditor(model, role, seats[role], inherited(role), providers,
                problems.filter { it.nstr("role") == role }.map { it.str("message") },
                expected = current?.takeIf { it.nstr("provider") == seats[role]?.nstr("provider") && it.nstr("model") == seats[role]?.nstr("model") }
                    ?.nstr("expected_model")) { seats[role] = it }
        }
        Text("Each provider has its own model list and effort levels. Switching a role's provider restores that provider's earlier choice. " +
            "Claude applies the requested effort; Codex Cloud uses its own default effort. A changed model on a running project starts that agent's next turn in a new thread with a summary of the work so far.",
            style = MaterialTheme.typography.labelSmall, color = p.faint)
    }

    Panel(Modifier.fillMaxWidth()) {
        SectionLabel("Escalation")
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("After", style = MaterialTheme.typography.labelMedium, color = p.muted)
            Spacer(Modifier.width(6.dp))
            OutlinedTextField(escAfter, { escAfter = it.filter(Char::isDigit).take(2) }, singleLine = true, modifier = Modifier.width(64.dp))
            Spacer(Modifier.width(6.dp))
            Text("failures on a task, switch developer and troubleshooter to", style = MaterialTheme.typography.labelMedium, color = p.muted, modifier = Modifier.weight(1f))
        }
        FilterRow(listOf("") + (providers + listOfNotNull(escProvider)).distinct(), escProvider.orEmpty(),
            { if (it.isEmpty()) "No escalation" else Providers.label(it) }, { if (it.isEmpty()) p.accent else Providers.color(it) }) { next ->
            escProvider?.let { escMemory[it] = escModel }
            escProvider = next.ifEmpty { null }
            escModel = escProvider?.let { escMemory[it] }
        }
        if (escProvider == null && escModel != null) Text("Saved escalation model $escModel has no provider; choose the provider it belongs to.",
            style = MaterialTheme.typography.labelSmall, color = p.warning)
        escProvider?.let { ep ->
            Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).clickable { picking = true }.padding(vertical = 4.dp)) {
                Text(escModel ?: "Choose a ${Providers.label(ep)} model", style = MaterialTheme.typography.labelLarge.copy(fontFamily = Mono),
                    color = if (escModel != null) p.text else p.faint, modifier = Modifier.weight(1f))
                Text("Choose", style = MaterialTheme.typography.labelSmall, color = p.accent)
            }
        }
        problems.filter { it.nstr("field") == "escalation" }.forEach {
            Text(it.str("message"), style = MaterialTheme.typography.labelSmall, color = p.danger)
        }
        Text("Failures are unusable replies, failed CI runs and review rejections. Escalation switches the developer and troubleshooter to this provider and model; its effort is the provider default.",
            style = MaterialTheme.typography.labelSmall, color = p.faint)
    }

    Panel(Modifier.fillMaxWidth()) {
        SectionLabel("Resource budgets")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            NumberField("Max agent turns", maxTurns, Modifier.weight(1f)) { maxTurns = it }
            NumberField("Max tokens", maxTokens, Modifier.weight(1f)) { maxTokens = it }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            NumberField("Max agent hours", maxHours, Modifier.weight(1f), decimal = true) { maxHours = it }
            NumberField("Pause at quota %", quota, Modifier.weight(1f)) { quota = it }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            NumberField("Codex turns", codexTurns, Modifier.weight(1f)) { codexTurns = it }
            NumberField("Claude turns", claudeTurns, Modifier.weight(1f)) { claudeTurns = it }
        }
        Text((if (project) "Blank inherits the global budgets. " else "Blank means no budget. ") +
            "Reaching a project budget pauses the project. Reaching a provider budget makes that provider unavailable, " +
            "so its roles fail over or pause. Token budgets count only provider-reported usage.",
            style = MaterialTheme.typography.labelSmall, color = p.faint)
    }

    Panel(Modifier.fillMaxWidth()) {
        SectionLabel("Context and turn economy")
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            FilterPill("Policy preset", !customContext) { customContext = false }
            FilterPill("Custom", customContext) { customContext = true }
        }
        if (customContext) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                NumberField("Files shown first", files, Modifier.weight(1f)) { files = it }
                NumberField("Source characters", chars, Modifier.weight(1f)) { chars = it }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                NumberField("File request rounds", rounds, Modifier.weight(1f)) { rounds = it }
                NumberField("Characters per round", roundChars, Modifier.weight(1f)) { roundChars = it }
            }
        } else {
            Text(eff?.let { "Preset: ${it.optInt("max_files")} files, ${it.optInt("max_source_chars")} characters per turn; " +
                "up to ${it.optInt("max_rounds", 4)} rounds of requested files." }
                ?: "Rapid 6 files / 12k chars · Balanced 10 / 20k · Production 14 / 28k.",
                style = MaterialTheme.typography.labelSmall, color = p.muted)
        }
        Text("Manager review", style = MaterialTheme.typography.labelMedium, color = p.muted)
        Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
            listOf("inherit" to "Preset", "each_task" to "Each task", "milestone" to "Milestones", "end" to "Backlog end").forEach { (k, l) ->
                FilterPill(l, managerReview == k) { managerReview = k }
            }
        }
        Text("Reviewer before merge", style = MaterialTheme.typography.labelMedium, color = p.muted)
        Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
            listOf("inherit" to "Preset", "true" to "On", "false" to "Off").forEach { (k, l) -> FilterPill(l, review == k) { review = k } }
        }
        Text("Workers see an index of the whole repository and the most relevant files, and can request any other file, search or listing in follow-up rounds that do not count as attempts.",
            style = MaterialTheme.typography.labelSmall, color = p.faint)
    }

    var problem by remember { mutableStateOf("") }
    if (problem.isNotBlank()) Text(problem, color = p.danger, style = MaterialTheme.typography.bodySmall)
    PrimaryButton(if (project) "Save project policy" else "Save defaults") {
        problem = ""
        val body = JSONObject()
        if (escProvider != null && escModel == null) { problem = "Choose an escalation model, or turn escalation off."; return@PrimaryButton }
        val agents = JSONObject().apply { Roles.all.forEach { r -> seats[r]?.takeIf { it.length() > 0 }?.let { put(r, it) } } }
        body.put("agents", if (agents.length() == 0) JSONObject.NULL else agents)
        body.put("models", JSONObject.NULL)  // Codex-era per-role models now live in the seats above
        body.put("efforts", JSONObject.NULL)
        body.put("escalation", escModel?.let { m -> JSONObject().put("model", m).put("after", (escAfter.toIntOrNull() ?: 2).coerceIn(1, 10))
            .apply { escProvider?.let { put("provider", it) } } } ?: JSONObject.NULL)
        val budgets = JSONObject()
        maxTurns.toIntOrNull()?.let { budgets.put("max_turns", it.coerceIn(1, 1000)) }
        maxTokens.toLongOrNull()?.let { budgets.put("max_tokens", it.coerceIn(1000, 10_000_000_000)) }
        maxHours.toDoubleOrNull()?.takeIf { it > 0 }?.let { budgets.put("max_turn_hours", it.coerceAtMost(500.0)) }
        quota.toIntOrNull()?.let { budgets.put("quota_pause_percent", it.coerceIn(1, 100)) }
        val perProvider = JSONObject()
        codexTurns.toIntOrNull()?.let { perProvider.put("codex", JSONObject().put("max_turns", it.coerceIn(1, 1000))) }
        claudeTurns.toIntOrNull()?.let { perProvider.put("claude", JSONObject().put("max_turns", it.coerceIn(1, 1000))) }
        pb?.optJSONObject("codex")?.opt("max_tokens")?.let { if (perProvider.has("codex")) perProvider.getJSONObject("codex").put("max_tokens", it) }
        pb?.optJSONObject("claude")?.opt("max_tokens")?.let { if (perProvider.has("claude")) perProvider.getJSONObject("claude").put("max_tokens", it) }
        if (perProvider.length() > 0) budgets.put("providers", perProvider)
        body.put("budgets", if (budgets.length() == 0) JSONObject.NULL else budgets)
        body.put("context", if (customContext) JSONObject().put("max_files", (files.toIntOrNull() ?: 8).coerceIn(0, 30))
            .put("max_source_chars", (chars.toIntOrNull() ?: 16000).coerceIn(0, 28000))
            .put("max_rounds", (rounds.toIntOrNull() ?: 4).coerceIn(0, 8))
            .put("round_chars", (roundChars.toIntOrNull() ?: 24000).coerceIn(2000, 28000)) else JSONObject.NULL)
        body.put("manager_review", if (managerReview == "inherit") JSONObject.NULL else managerReview)
        body.put("review", when (review) { "true" -> true; "false" -> false; else -> JSONObject.NULL })
        save(body)
    }

    val ep = escProvider
    if (picking && ep != null) {
        ProviderModelPicker(model, ep, "Escalation model", escModel, "No escalation", onDismiss = { picking = false }) { chosen ->
            escModel = chosen
            if (chosen == null) escProvider = null
            picking = false
        }
    }
}

@Composable
private fun NumberField(label: String, value: String, modifier: Modifier, decimal: Boolean = false, onChange: (String) -> Unit) {
    OutlinedTextField(value, { v -> onChange(v.filter { it.isDigit() || (decimal && it == '.') }.take(12)) },
        label = { Text(label, maxLines = 1) }, singleLine = true, modifier = modifier)
}
