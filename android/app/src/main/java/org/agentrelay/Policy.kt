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
import org.json.JSONObject

private val EFFORTS = listOf("none", "minimal", "low", "medium", "high", "xhigh")
private val MODEL_ID = Regex("[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")

private fun JSONObject?.nstr(key: String): String? = this?.takeIf { it.has(key) && !it.isNull(key) }?.optString(key)?.ifBlank { null }

/**
 * Model and resource policy. For a project, unset values inherit the global defaults; globally, unset means the
 * provider default or the policy preset. Saves one partial policy body.
 */
@Composable
internal fun PolicyEditor(model: WorkspaceModel, config: JSONObject, effective: JSONObject?, project: Boolean, save: (JSONObject) -> Unit) {
    val p = palette
    val models = remember(config.toString()) { mutableStateMapOf<String, String?>().apply { Roles.all.forEach { put(it, config.optJSONObject("models").nstr(it)) } } }
    val efforts = remember(config.toString()) { mutableStateMapOf<String, String?>().apply { Roles.all.forEach { put(it, config.optJSONObject("efforts").nstr(it)) } } }
    val esc = config.optJSONObject("escalation")
    var escModel by remember(config.toString()) { mutableStateOf(esc.nstr("model")) }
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
    var managerReview by remember(config.toString()) { mutableStateOf(config.nstr("manager_review") ?: "inherit") }
    var review by remember(config.toString()) { mutableStateOf(if (config.has("review") && !config.isNull("review")) config.optBoolean("review").toString() else "inherit") }
    var picking by remember { mutableStateOf<String?>(null) }

    fun inherited(role: String): String {
        val m = effective?.optJSONObject("models").nstr(role)
        val src = effective?.optJSONObject("sources").nstr(role)
        return when {
            !project -> "Provider default"
            src == "global" && m != null -> "Inherits $m (global)"
            else -> "Provider default"
        }
    }

    Panel(Modifier.fillMaxWidth()) {
        SectionLabel(if (project) "Agent models for this project" else "Default agent models")
        Roles.all.forEach { role ->
            Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).clickable { picking = role }.padding(vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically) {
                RoleMark(role)
                Spacer(Modifier.width(8.dp))
                Column(Modifier.weight(1f)) {
                    Text(Roles.label(role), style = MaterialTheme.typography.labelLarge)
                    Text(models[role] ?: inherited(role), style = MaterialTheme.typography.labelSmall.copy(fontFamily = Mono),
                        color = if (models[role] != null) p.text else p.faint, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                Text("Change", style = MaterialTheme.typography.labelSmall, color = p.accent)
            }
        }
        Text("Codex applies a model when an agent's thread starts. Changing it on a running project starts that agent's next turn in a new thread with a summary of the work so far.",
            style = MaterialTheme.typography.labelSmall, color = p.faint)
    }

    Panel(Modifier.fillMaxWidth()) {
        SectionLabel("Reasoning effort")
        Roles.all.forEach { role ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(Roles.label(role), style = MaterialTheme.typography.labelMedium, modifier = Modifier.width(104.dp), color = roleColor(role))
                Row(Modifier.weight(1f).horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    FilterPill("default", efforts[role] == null) { efforts[role] = null }
                    EFFORTS.forEach { e -> FilterPill(e, efforts[role] == e) { efforts[role] = e } }
                }
            }
        }
        Text("Recorded as requested, not applied: the installed Codex CLI rejects reasoning-effort settings for Cloud threads, so Codex uses its default. The activity view marks every turn accordingly.",
            style = MaterialTheme.typography.labelSmall, color = p.warning)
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
        Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).clickable { picking = "escalation" }.padding(vertical = 4.dp)) {
            Text(escModel ?: "No escalation", style = MaterialTheme.typography.labelLarge.copy(fontFamily = Mono), color = if (escModel != null) p.text else p.faint, modifier = Modifier.weight(1f))
            Text("Change", style = MaterialTheme.typography.labelSmall, color = p.accent)
        }
        Text("Failures are unusable replies, failed CI runs and review rejections.", style = MaterialTheme.typography.labelSmall, color = p.faint)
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
                NumberField("Source files per turn", files, Modifier.weight(1f)) { files = it }
                NumberField("Source characters", chars, Modifier.weight(1f)) { chars = it }
            }
        } else {
            Text(eff?.let { "Preset: ${it.optInt("max_files")} files, ${it.optInt("max_source_chars")} characters per turn." }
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
        Text("Files are chosen by relevance to the task and any failure notes. The rapid preset favours fewer files, fewer manager turns and no reviewer.",
            style = MaterialTheme.typography.labelSmall, color = p.faint)
    }

    var problem by remember { mutableStateOf("") }
    if (problem.isNotBlank()) Text(problem, color = p.danger, style = MaterialTheme.typography.bodySmall)
    PrimaryButton(if (project) "Save project policy" else "Save defaults") {
        problem = ""
        val body = JSONObject()
        body.put("models", JSONObject().apply { Roles.all.forEach { put(it, models[it] ?: JSONObject.NULL) } })
        body.put("efforts", JSONObject().apply { Roles.all.forEach { put(it, efforts[it] ?: JSONObject.NULL) } })
        body.put("escalation", escModel?.let { JSONObject().put("model", it).put("after", (escAfter.toIntOrNull() ?: 2).coerceIn(1, 10)) } ?: JSONObject.NULL)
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
            .put("max_source_chars", (chars.toIntOrNull() ?: 16000).coerceIn(0, 28000)) else JSONObject.NULL)
        body.put("manager_review", if (managerReview == "inherit") JSONObject.NULL else managerReview)
        body.put("review", when (review) { "true" -> true; "false" -> false; else -> JSONObject.NULL })
        save(body)
    }

    picking?.let { target ->
        ModelChooser(
            model,
            title = if (target == "escalation") "Escalation model" else "${Roles.label(target)} model",
            current = if (target == "escalation") escModel else models[target],
            emptyLabel = if (target == "escalation") "No escalation" else if (project) "Inherit (global default or provider default)" else "Provider default",
            onDismiss = { picking = null },
        ) { chosen ->
            if (target == "escalation") escModel = chosen else models[target] = chosen
            picking = null
        }
    }
}

@Composable
private fun NumberField(label: String, value: String, modifier: Modifier, decimal: Boolean = false, onChange: (String) -> Unit) {
    OutlinedTextField(value, { v -> onChange(v.filter { it.isDigit() || (decimal && it == '.') }.take(12)) },
        label = { Text(label, maxLines = 1) }, singleLine = true, modifier = modifier)
}

/** Searchable model picker over the Pi's discovered catalog, with a manual ID fallback. */
@Composable
internal fun ModelChooser(model: WorkspaceModel, title: String, current: String?, emptyLabel: String,
                          onDismiss: () -> Unit, onPick: (String?) -> Unit) {
    val p = palette
    var query by remember { mutableStateOf("") }
    var loading by remember { mutableStateOf(model.catalog.isEmpty()) }
    LaunchedEffect(Unit) {
        if (System.currentTimeMillis() - model.catalogFetched > 10 * 60 * 1000 || model.catalog.isEmpty()) model.refreshCatalog()
        loading = false
    }
    val q = query.trim()
    val catalog = model.catalog
    val ids = (catalog.map { it.id } + model.verifiedModels).distinct()
    val byId = catalog.associateBy { it.id }
    val shown = ids.filter { q.isEmpty() || it.contains(q, true) || (byId[it]?.title?.contains(q, true) == true) }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = p.surface,
        title = { Text(title) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                OutlinedTextField(query, { query = it }, singleLine = true, placeholder = { Text("Search or type a model ID") }, modifier = Modifier.fillMaxWidth())
                Text(when {
                    loading -> "Updating catalog from the Pi…"
                    model.catalogError.isNotBlank() -> "Catalog unavailable: ${model.catalogError}"
                    else -> "${catalog.size} discovered on the Pi · Cloud availability unverified until used"
                }, style = MaterialTheme.typography.labelSmall, color = p.faint)
                LazyColumn(Modifier.heightIn(max = 340.dp)) {
                    item {
                        Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).clickable { onPick(null) }.padding(8.dp)) {
                            Text((if (current == null) "✓ " else "") + emptyLabel, style = MaterialTheme.typography.labelLarge)
                        }
                    }
                    items(shown, key = { it }) { id ->
                        val m = byId[id]
                        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).clickable { onPick(id) }.padding(8.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text((if (id == current) "✓ " else "") + id, style = MaterialTheme.typography.labelLarge.copy(fontFamily = Mono), modifier = Modifier.weight(1f))
                                if (id in model.verifiedModels) Pill("Cloud-verified", p.success)
                                if (m?.isDefault == true) Pill("default", p.accent)
                            }
                            if (m != null && m.title.isNotBlank() && m.title != id) Text(m.title, style = MaterialTheme.typography.labelSmall, color = p.muted)
                            if (m != null && m.efforts.isNotEmpty()) {
                                Text("efforts: " + m.efforts.joinToString(" ") + (m.defaultEffort?.let { " · default $it" } ?: ""),
                                    style = MaterialTheme.typography.labelSmall, color = p.faint)
                            }
                        }
                    }
                    if (q.isNotEmpty() && q !in ids && MODEL_ID.matches(q)) item {
                        Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).clickable { onPick(q) }.padding(8.dp)) {
                            Text("Use “$q” as a manual model ID", style = MaterialTheme.typography.labelLarge, color = p.accent)
                        }
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Close") } },
    )
}
