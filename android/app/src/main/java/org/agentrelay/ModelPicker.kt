package org.agentrelay

import androidx.compose.foundation.clickable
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
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONObject

/** Provider-specific model selection for project agents: one catalog per provider, never mixed. */

internal val AGENT_PROVIDERS = listOf("codex", "claude")
internal val CLAUDE_EFFORT_LEVELS = listOf("low", "medium", "high", "xhigh", "max")
private val MANUAL_ID = Regex("[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
// Name prefixes that can only belong to the other provider; the relay applies the same rule.
private val FOREIGN = mapOf(
    "claude" to Regex("(?i)(gpt|o\\d|codex|chatgpt)([-_.].*)?"),
    "codex" to Regex("(?i)claude([-_.].*)?"),
)

internal fun foreignModel(provider: String, id: String): Boolean = FOREIGN[provider]?.matches(id) == true
internal fun otherProvider(provider: String) = if (provider == "claude") "codex" else "claude"

private fun JSONObject.textOrNull(key: String): String? = if (has(key) && !isNull(key)) optString(key).ifBlank { null } else null

/** The relay's catalog for a provider, loaded once per provider and shared by every picker. */
@Composable
internal fun providerCatalog(model: WorkspaceModel, provider: String?): JSONObject? {
    LaunchedEffect(provider) {
        if (provider != null && model.providerCatalogs[provider] == null) model.loadProviderCatalog(provider)
    }
    return provider?.let { model.providerCatalogs[it] }
}

internal fun catalogRow(catalog: JSONObject?, id: String?): JSONObject? =
    catalog?.optJSONArray("models").objs().firstOrNull { it.str("id") == (id ?: "default") }

/**
 * Effort levels to offer. Claude: the levels the provider lists for this model; when the list is unknown
 * (manual ID or aliases without discovery), Claude's documented levels, marked unconfirmed. Codex Cloud: none.
 */
internal fun effortChoices(provider: String?, catalog: JSONObject?, model: String?): Pair<List<String>, Boolean> {
    if (provider != "claude") return emptyList<String>() to true
    val listed = catalogRow(catalog, model)?.optJSONArray("efforts").strs().filter { it in CLAUDE_EFFORT_LEVELS }
    return if (listed.isNotEmpty()) listed to true else CLAUDE_EFFORT_LEVELS to false
}

private fun sourceLabel(source: String) = when (source) {
    "discovered" -> "Discovered"
    "documented_alias" -> "Documented alias"
    "verified" -> "Verified by use"
    else -> "Manual"
}

/** One role's provider, model, effort and fallback. Switching provider restores that provider's earlier choice. */
@Composable
internal fun SeatEditor(
    model: WorkspaceModel,
    role: String,
    seat: JSONObject?,
    inherited: String,
    providers: List<String>,
    issues: List<String> = emptyList(),
    expected: String? = null,
    onChange: (JSONObject?) -> Unit,
) {
    val p = palette
    var open by remember(role) { mutableStateOf(issues.isNotEmpty()) }
    var picking by remember { mutableStateOf<String?>(null) }  // "model" or "fallback"
    val memory = remember(role) { mutableMapOf<String, JSONObject>() }
    val provider = seat?.textOrNull("provider")
    val chosenModel = seat?.textOrNull("model")
    val effort = seat?.textOrNull("effort")
    val fallback = seat?.optJSONObject("fallback")
    val catalog = providerCatalog(model, provider)
    val (efforts, confirmed) = effortChoices(provider, catalog, chosenModel)

    fun edit(change: JSONObject.() -> Unit) = onChange(JSONObject((seat ?: JSONObject()).toString()).apply(change))
    fun switchTo(next: String) {
        if (next == provider) return
        if (seat != null && provider != null) memory[provider] = JSONObject(seat.toString())
        val instructions = seat?.textOrNull("instructions")
        if (next.isEmpty()) {
            onChange(instructions?.let { JSONObject().put("instructions", it) })
            return
        }
        val restored = memory[next]?.let { JSONObject(it.toString()) } ?: JSONObject().put("provider", next)
        if (instructions != null) restored.put("instructions", instructions)
        if (restored.optJSONObject("fallback")?.textOrNull("provider") == next) restored.remove("fallback")
        onChange(restored)
    }

    val summary = when {
        provider == null -> inherited
        else -> listOfNotNull(Providers.label(provider),
            (chosenModel ?: "provider default") + (expected?.takeIf { it != chosenModel }?.let { " → $it" } ?: ""),
            effort?.let { if (provider == "claude") "$it effort" else "effort $it not applied" }).joinToString(" · ")
    }
    Column(Modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).clickable { open = !open }.padding(vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically) {
            RoleMark(role)
            Spacer(Modifier.width(8.dp))
            Column(Modifier.weight(1f)) {
                Text(Roles.label(role), style = MaterialTheme.typography.labelLarge)
                Text(summary, style = MaterialTheme.typography.labelSmall.copy(fontFamily = Mono), maxLines = 1,
                    overflow = TextOverflow.Ellipsis, color = if (provider != null) p.text else p.faint)
            }
            if (issues.isNotEmpty()) Pill("Needs correction", p.danger)
            Text(if (open) "Close" else "Change", style = MaterialTheme.typography.labelSmall, color = p.accent)
        }
        issues.forEach { Text(it, style = MaterialTheme.typography.labelSmall, color = p.danger) }
        if (open) Column(Modifier.padding(start = 26.dp, bottom = 6.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
            FilterRow(listOf("") + (providers + listOfNotNull(provider)).distinct(), provider.orEmpty(),
                { if (it.isEmpty()) "Inherit" else Providers.label(it) }, { if (it.isEmpty()) p.accent else Providers.color(it) }) { switchTo(it) }
            if (provider != null) {
                Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).clickable { picking = "model" }.padding(vertical = 3.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Text("Model", style = MaterialTheme.typography.labelMedium, color = p.muted, modifier = Modifier.width(64.dp))
                    Text(chosenModel ?: "${Providers.label(provider)} default", style = MaterialTheme.typography.labelLarge.copy(fontFamily = Mono),
                        modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis,
                        color = if (chosenModel != null) p.text else p.faint)
                    Text("Choose", style = MaterialTheme.typography.labelSmall, color = p.accent)
                }
                if (provider == "claude") {
                    FilterRow(listOf("") + efforts, effort.orEmpty(), { it.ifEmpty { "Default effort" } }, { p.accent }) { choice ->
                        edit { if (choice.isEmpty()) remove("effort") else put("effort", choice) }
                    }
                    if (effort != null && effort !in efforts) Text("$effort is not listed for this model; choose another level.",
                        style = MaterialTheme.typography.labelSmall, color = p.danger)
                    if (!confirmed) Text("This model's effort levels are not confirmed by Claude; Claude Code's documented levels are shown.",
                        style = MaterialTheme.typography.labelSmall, color = p.faint)
                } else {
                    Text("Codex Cloud does not accept a reasoning-effort setting; Codex uses its default.",
                        style = MaterialTheme.typography.labelSmall, color = p.faint)
                    if (effort != null) Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Saved effort $effort is recorded only.", style = MaterialTheme.typography.labelSmall,
                            color = p.warning, modifier = Modifier.weight(1f))
                        QuietButton("Clear") { edit { remove("effort") } }
                    }
                }
                val others = (providers + listOfNotNull(fallback?.textOrNull("provider"))).distinct().filter { it != provider }
                if (others.isNotEmpty() || fallback != null) {
                    FilterRow(listOf("") + others, fallback?.textOrNull("provider").orEmpty(),
                        { if (it.isEmpty()) "No fallback" else "${Providers.label(it)} fallback" },
                        { if (it.isEmpty()) p.accent else Providers.color(it) }) { choice ->
                        edit { if (choice.isEmpty()) remove("fallback") else put("fallback", JSONObject().put("provider", choice)) }
                    }
                }
                fallback?.textOrNull("provider")?.let { fp ->
                    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).clickable { picking = "fallback" }.padding(vertical = 3.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        Text("Fallback", style = MaterialTheme.typography.labelMedium, color = p.muted, modifier = Modifier.width(64.dp))
                        Text(fallback.textOrNull("model") ?: "${Providers.label(fp)} default",
                            style = MaterialTheme.typography.labelLarge.copy(fontFamily = Mono), modifier = Modifier.weight(1f),
                            color = if (fallback.textOrNull("model") != null) p.text else p.faint)
                        Text("Choose", style = MaterialTheme.typography.labelSmall, color = p.accent)
                    }
                }
            }
        }
    }
    val target = picking
    val pickProvider = if (target == "fallback") fallback?.textOrNull("provider") else provider
    if (target != null && pickProvider != null) {
        ProviderModelPicker(
            model, pickProvider,
            title = "${Roles.label(role)} ${if (target == "fallback") "fallback " else ""}model",
            current = if (target == "fallback") fallback?.textOrNull("model") else chosenModel,
            emptyLabel = "${Providers.label(pickProvider)} default",
            onDismiss = { picking = null },
        ) { id ->
            if (target == "fallback") edit {
                put("fallback", JSONObject().put("provider", pickProvider).apply { if (id != null) put("model", id) })
            } else edit {
                if (id == null) remove("model") else put("model", id)
                // An effort the new model does not list is cleared rather than sent.
                val (allowed, _) = effortChoices(pickProvider, catalog, id)
                textOrNull("effort")?.let { if (it !in allowed) remove("effort") }
            }
            picking = null
        }
    }
}

/** Searchable, provider-specific model list with source badges, owner tiers and manual entry. */
@Composable
internal fun ProviderModelPicker(model: WorkspaceModel, provider: String, title: String, current: String?, emptyLabel: String,
                                 onDismiss: () -> Unit, onPick: (String?) -> Unit) {
    val p = palette
    val scope = rememberCoroutineScope()
    var query by remember { mutableStateOf("") }
    var filter by remember { mutableStateOf("all") }
    var busy by remember { mutableStateOf(false) }
    var tagError by remember { mutableStateOf("") }
    val catalog = providerCatalog(model, provider)
    val error = model.providerCatalogErrors[provider]
    val rows = catalog?.optJSONArray("models").objs().distinctBy { it.str("id") }
    val q = query.trim()
    val ids = rows.map { it.str("id") }.toSet()
    val shown = rows.filter { r ->
        (q.isEmpty() || listOf("id", "title", "description", "resolved", "family").any { r.str(it).contains(q, true) }) &&
            when (filter) {
                "economical" -> r.str("tier") == "economical"
                "capable" -> r.str("tier") == "capable"
                "verified" -> r.optJSONObject("verified") != null
                else -> true
            }
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = p.surface,
        title = {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(title, modifier = Modifier.weight(1f))
                Pill(Providers.label(provider), Providers.color(provider))
            }
        },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                OutlinedTextField(query, { query = it }, singleLine = true, placeholder = { Text("Search or type a ${Providers.label(provider)} model ID") },
                    modifier = Modifier.fillMaxWidth())
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(when {
                        catalog == null && error == null -> "Loading ${Providers.label(provider)} models from the relay…"
                        catalog == null -> error ?: ""
                        catalog.optBoolean("stale") -> "Last discovered list · ${catalog.textOrNull("error") ?: "role unavailable"}"
                        catalog.str("source") == "documented_alias" -> "Documented aliases only · ${catalog.textOrNull("error") ?: "discovery unavailable"}"
                        catalog.str("source") == "none" -> catalog.textOrNull("error") ?: "No models discovered yet."
                        else -> "${rows.count { it.str("source") == "discovered" }} discovered by the ${Providers.label(provider)} role" +
                            (catalog.optJSONObject("account")?.textOrNull("subscription")?.let { " · $it plan" } ?: "")
                    }, style = MaterialTheme.typography.labelSmall, color = if (error != null && catalog == null) p.danger else p.faint,
                        modifier = Modifier.weight(1f))
                    QuietButton(if (busy) "…" else "Refresh", enabled = !busy) {
                        scope.launch { busy = true; model.loadProviderCatalog(provider, refresh = true); busy = false }
                    }
                }
                FilterRow(listOf("all", "economical", "capable", "verified"), filter, {
                    when (it) { "economical" -> "Economical"; "capable" -> "Higher capability"; "verified" -> "Verified"; else -> "All" }
                }, { p.accent }) { filter = it }
                if (filter in setOf("economical", "capable") && rows.none { it.textOrNull("tier") != null }) {
                    Text("Tiers are your own tags: tap a model's tier pill to set one. The relay does not rank models or estimate cost.",
                        style = MaterialTheme.typography.labelSmall, color = p.faint)
                }
                if (tagError.isNotBlank()) Text(tagError, style = MaterialTheme.typography.labelSmall, color = p.danger)
                LazyColumn(Modifier.heightIn(max = 360.dp)) {
                    item {
                        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).clickable { onPick(null) }.padding(8.dp)) {
                            Text((if (current == null) "✓ " else "") + emptyLabel, style = MaterialTheme.typography.labelLarge)
                            catalog?.textOrNull("default_note")?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = p.faint) }
                        }
                    }
                    if (current != null && current !in ids) item {
                        Row(Modifier.fillMaxWidth().padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text("✓ $current", style = MaterialTheme.typography.labelLarge.copy(fontFamily = Mono), modifier = Modifier.weight(1f))
                            Pill("Manual", p.muted)
                        }
                    }
                    items(shown, key = { it.str("id") }) { r ->
                        val id = r.str("id")
                        val verified = r.optJSONObject("verified")
                        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).clickable { onPick(id) }.padding(8.dp),
                            verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                Text((if (id == current) "✓ " else "") + id, style = MaterialTheme.typography.labelLarge.copy(fontFamily = Mono),
                                    modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
                                if (r.optBoolean("is_default")) Pill("Default", p.accent)
                                Pill(r.textOrNull("tier")?.replaceFirstChar { it.uppercase() } ?: "Tier", p.muted, onClick = {
                                    val order = listOf(null, "economical", "standard", "capable")
                                    val next = order[(order.indexOf(r.textOrNull("tier")) + 1) % order.size]
                                    scope.launch {
                                        try { model.tagModel(provider, id, next); tagError = "" }
                                        catch (e: Exception) { if (e is CancellationException) throw e; tagError = describe(e) }
                                    }
                                })
                            }
                            Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                Pill(sourceLabel(r.str("source")), if (r.str("source") == "discovered") p.success else p.muted)
                                if (verified != null && r.str("source") != "verified") Pill("Verified by use", p.success)
                                r.textOrNull("family")?.let { Pill(it, Providers.color(provider)) }
                            }
                            val title = r.textOrNull("title")?.takeIf { it != id }
                            val detail = listOfNotNull(title, r.textOrNull("description"), r.textOrNull("resolved")?.takeIf { it != id }?.let { "→ $it" })
                            if (detail.isNotEmpty()) Text(detail.joinToString(" · "), style = MaterialTheme.typography.labelSmall, color = p.muted)
                            val efforts = r.optJSONArray("efforts").strs()
                            Text(when {
                                provider == "codex" -> "Effort: Codex Cloud default (not configurable)"
                                efforts.isNotEmpty() -> "Effort: " + efforts.joinToString(" ")
                                else -> "Effort levels not reported"
                            } + (verified?.textOrNull("confirmed")?.let { " · ran as $it" } ?: ""),
                                style = MaterialTheme.typography.labelSmall, color = p.faint)
                        }
                    }
                    if (q.isNotEmpty() && q !in ids && MANUAL_ID.matches(q)) item {
                        if (foreignModel(provider, q)) {
                            Text("“$q” looks like a ${Providers.label(otherProvider(provider))} model. Switch this role's provider to use it.",
                                style = MaterialTheme.typography.labelSmall, color = p.danger, modifier = Modifier.padding(8.dp))
                        } else Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).clickable { onPick(q) }.padding(8.dp)) {
                            Text("Use “$q” as a manual ${Providers.label(provider)} model ID (unverified until a turn runs)",
                                style = MaterialTheme.typography.labelLarge, color = p.accent)
                        }
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Close") } },
    )
}
