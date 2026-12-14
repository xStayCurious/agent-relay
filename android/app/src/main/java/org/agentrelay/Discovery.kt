package org.agentrelay

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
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

private fun officialPicker(provider: String) =
    if (provider == "claude") "https://claude.ai/code" else "https://chatgpt.com/codex"

private fun scopeLabel(d: Discovered) =
    if (d.scope == "local") "Local on Pi · read-only" else "Cloud · known to this relay"

@Composable
internal fun DiscoveryScreen(model: WorkspaceModel, onImport: () -> Unit, openChat: () -> Unit, openHistory: () -> Unit) {
    val context = LocalContext.current
    val enabled = model.providers.ifEmpty { listOf("codex", "claude") }
    var provider by rememberSaveable { mutableStateOf(enabled.first()) }
    var scopeChoice by rememberSaveable { mutableStateOf("cloud") }
    val scopeName = if (provider == "codex") scopeChoice else "cloud"
    var query by rememberSaveable { mutableStateOf("") }
    var items by remember { mutableStateOf<List<Discovered>>(emptyList()) }
    var next by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(false) }
    var fresh by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var reload by remember { mutableIntStateOf(0) }
    val scope = rememberCoroutineScope()

    // First page is fetched whenever the screen opens, a filter changes or Refresh is tapped; search is debounced.
    LaunchedEffect(provider, scopeName, query, reload) {
        items = model.cachedDiscovery(provider, scopeName, query.trim())
        fresh = false
        next = null
        error = ""
        if (!model.connected) {
            error = "Connect to the relay in Settings first."
            return@LaunchedEffect
        }
        if (query.isNotBlank()) delay(350)
        loading = true
        try {
            val page = model.discoverPage(provider, scopeName, query, null)
            items = page.items
            next = page.next
            fresh = true
        } catch (e: Exception) {
            if (e is CancellationException) throw e
            error = describe(e)
        } finally {
            loading = false
        }
    }

    Column(Modifier.fillMaxSize().padding(horizontal = 12.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 8.dp)) {
            enabled.forEach { prov ->
                FilterChip(selected = provider == prov, onClick = { provider = prov }, label = { Text(providerLabel(prov)) })
            }
            Spacer(Modifier.weight(1f))
            if (loading) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
            TextButton(onClick = { reload++ }, enabled = !loading) { Text("Refresh") }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            FilterChip(selected = scopeName == "cloud", onClick = { scopeChoice = "cloud" }, label = { Text("Cloud") })
            if (provider == "codex") {
                FilterChip(selected = scopeName == "local", onClick = { scopeChoice = "local" }, label = { Text("Local on Pi (read-only)") })
            }
        }
        OutlinedTextField(
            query, { query = it }, singleLine = true, modifier = Modifier.fillMaxWidth(),
            placeholder = { Text(if (scopeName == "local") "Search local thread titles" else "Search by conversation ID") },
        )
        Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = RoundedCornerShape(10.dp), modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp)) {
            Column(Modifier.padding(10.dp)) {
                Text(
                    if (scopeName == "local") {
                        "Codex threads stored by the Codex role on the Pi. You can read their text history here. They are local, not Cloud conversations, so they can't be imported or continued."
                    } else {
                        "Cloud conversations this relay already knows, from imports and chats started here. This is not a full account list: ${providerLabel(provider)} offers no account-wide listing to the relay. To find any other conversation, open ${providerLabel(provider)}, copy its link, then import it here or share it to AgentRelay."
                    },
                    style = MaterialTheme.typography.bodySmall,
                )
                Row {
                    TextButton(onClick = { openWebLink(context, officialPicker(provider)) }) {
                        Text(if (provider == "claude") "Open Claude Code ↗" else "Open Codex Cloud ↗")
                    }
                    TextButton(onClick = onImport) { Text("Import link or ID") }
                }
            }
        }
        if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
        if (model.notice.isNotBlank()) Text(model.notice, style = MaterialTheme.typography.bodySmall)
        if (!fresh && items.isNotEmpty()) Text("Saved results; updating from the relay…", style = MaterialTheme.typography.labelSmall)
        LazyColumn(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp), contentPadding = PaddingValues(vertical = 8.dp)) {
            if (items.isEmpty() && !loading) item {
                Text(if (scopeName == "local") "No local Codex threads found." else "No known Cloud conversations match.", style = MaterialTheme.typography.bodyMedium)
            }
            items(items, key = { it.key }) { d ->
                val inChats = model.isInChats(d)
                OutlinedCard(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(12.dp)) {
                        Text(d.title ?: d.id, style = MaterialTheme.typography.titleSmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        if (d.title != null) Text(d.id, style = MaterialTheme.typography.labelSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(
                            listOfNotNull(scopeLabel(d), if (inChats) "in your chats" else null, d.repository, d.model, ago(d.updatedAt).ifBlank { null })
                                .joinToString(" · "),
                            style = MaterialTheme.typography.labelSmall,
                            color = if (d.scope == "local") MaterialTheme.colorScheme.tertiary else MaterialTheme.colorScheme.primary,
                        )
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 4.dp)) {
                            if (d.scope == "cloud") {
                                Button(onClick = {
                                    model.op {
                                        val r = model.adoptCloud(d)
                                        openChat()
                                        r
                                    }
                                }, enabled = !model.working) { Text(if (inChats) "Open chat" else "Import") }
                            } else {
                                OutlinedButton(onClick = { model.viewing = d; openHistory() }) { Text("View history") }
                            }
                        }
                    }
                }
            }
            val cursor = next
            if (cursor != null) item {
                TextButton(onClick = {
                    scope.launch {
                        loading = true
                        try {
                            val page = model.discoverPage(provider, scopeName, query, cursor)
                            items = (items + page.items).distinctBy { it.key }
                            next = page.next
                        } catch (e: Exception) {
                            if (e is CancellationException) throw e
                            error = describe(e)
                        } finally {
                            loading = false
                        }
                    }
                }, enabled = !loading) { Text("Load more") }
            }
        }
    }
}

@Composable
internal fun HistoryScreen(model: WorkspaceModel, back: () -> Unit) {
    val d = model.viewing
    if (d == null) {
        Column(Modifier.padding(24.dp)) {
            Text("No local thread selected.")
            TextButton(onClick = back) { Text("Back to discovery") }
        }
        return
    }
    var messages by remember(d.key) { mutableStateOf<List<Msg>>(emptyList()) }
    var next by remember(d.key) { mutableStateOf<String?>(null) }
    var loading by remember(d.key) { mutableStateOf(false) }
    var error by remember(d.key) { mutableStateOf("") }
    var started by remember(d.key) { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    fun load(cursor: String?) {
        scope.launch {
            loading = true
            error = ""
            try {
                val (page, more) = model.historyPage(d.id, cursor)
                messages = (messages + page).distinctBy { it.id }
                next = more
            } catch (e: Exception) {
                if (e is CancellationException) throw e
                error = describe(e)
            } finally {
                loading = false
            }
        }
    }
    LaunchedEffect(d.key) {
        if (!started) {
            started = true
            load(null)
        }
    }
    Column(Modifier.fillMaxSize()) {
        Surface(color = MaterialTheme.colorScheme.surfaceVariant, modifier = Modifier.fillMaxWidth()) {
            Column(Modifier.padding(12.dp)) {
                Text(d.title ?: d.id, style = MaterialTheme.typography.titleSmall)
                Text(
                    "Local Codex thread on the Pi · read-only. Text only; tool output and attachments stay in the Codex client. It can't be continued from AgentRelay.",
                    style = MaterialTheme.typography.bodySmall,
                )
                TextButton(onClick = back) { Text("← Back to discovery") }
            }
        }
        if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(12.dp))
        LazyColumn(Modifier.weight(1f).fillMaxWidth(), contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (messages.isEmpty() && !loading && error.isBlank()) item { Text("No text messages in this thread.") }
            items(messages, key = { it.id }) { m ->
                if (m.role == "user") {
                    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.End) {
                        Surface(color = MaterialTheme.colorScheme.primaryContainer, shape = RoundedCornerShape(16.dp), modifier = Modifier.widthIn(max = 520.dp)) {
                            SelectionContainer { Text(m.text, Modifier.padding(horizontal = 12.dp, vertical = 8.dp)) }
                        }
                    }
                } else {
                    Column(Modifier.fillMaxWidth()) {
                        Text("Codex", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
                        SelectionContainer { Markdown(m.text, Modifier.padding(top = 4.dp)) }
                    }
                }
            }
            item {
                if (loading) {
                    CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
                } else {
                    val cursor = next
                    if (cursor != null) TextButton(onClick = { load(cursor) }) { Text("Load more") }
                }
            }
        }
    }
}

private class ModelRow(val id: String, val title: String, val description: String, val badges: List<String>, val verified: Boolean)

@Composable
internal fun ModelPicker(model: WorkspaceModel, c: Convo, onClose: () -> Unit) {
    val p = model.profiles.find { it.id == c.profile }
    var query by remember { mutableStateOf("") }
    var loading by remember { mutableStateOf(true) }
    LaunchedEffect(Unit) {
        model.refreshCatalog()
        loading = false
    }
    val rows = remember(p, model.catalog, model.verifiedModels) {
        val catalog = model.catalog.associateBy { it.id }
        val ids = ((p?.models ?: emptyList()) + model.verifiedModels + model.catalog.map { it.id }).distinct()
        ids.map { id ->
            val m = catalog[id]
            val verified = id in model.verifiedModels
            ModelRow(
                id, m?.title.orEmpty(), m?.description.orEmpty(),
                listOfNotNull(
                    if (verified) "✓ Cloud-verified" else null,
                    if (m != null && !verified) "Discovered · Cloud unverified" else null,
                    if (m?.isDefault == true) "catalog default" else null,
                    if (p != null && id in p.models) "in profile" else null,
                ),
                verified,
            )
        }.sortedWith(compareByDescending<ModelRow> { it.verified }.thenByDescending { p?.models?.contains(it.id) == true })
    }
    val q = query.trim()
    val shown = rows.filter { q.isEmpty() || it.id.contains(q, true) || it.title.contains(q, true) || it.description.contains(q, true) }
    fun choose(id: String?) = model.op {
        val r = model.useModel(c.id, id)
        onClose()
        r
    }
    AlertDialog(
        onDismissRequest = onClose,
        title = { Text("Model for this new chat") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                OutlinedTextField(query, { query = it }, singleLine = true, placeholder = { Text("Search or type a model ID") }, modifier = Modifier.fillMaxWidth())
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (loading) CircularProgressIndicator(Modifier.size(14.dp), strokeWidth = 2.dp)
                    Text(
                        when {
                            loading -> "  Updating catalog from the Pi…"
                            model.catalogError.isNotBlank() -> "Catalog unavailable: ${model.catalogError}"
                            else -> "${model.catalog.size} discovered · updated ${ago(model.catalogFetched)}"
                        },
                        style = MaterialTheme.typography.labelSmall,
                    )
                }
                LazyColumn(Modifier.heightIn(max = 360.dp)) {
                    item {
                        val label = if (p?.defaultModel.isNullOrBlank()) "Provider default" else "Profile default (${p?.defaultModel})"
                        TextButton(onClick = { choose(null) }, enabled = !model.working) {
                            Text((if (c.model == null) "✓ " else "") + label, modifier = Modifier.fillMaxWidth())
                        }
                    }
                    items(shown, key = { it.id }) { r ->
                        TextButton(onClick = { choose(r.id) }, enabled = !model.working) {
                            Column(Modifier.fillMaxWidth()) {
                                Text((if (r.id == c.model) "✓ " else "") + r.id, fontWeight = FontWeight.Medium)
                                if (r.title.isNotBlank() && r.title != r.id) Text(r.title, style = MaterialTheme.typography.bodySmall)
                                if (r.badges.isNotEmpty()) {
                                    Text(
                                        r.badges.joinToString(" · "), style = MaterialTheme.typography.labelSmall,
                                        color = if (r.verified) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                            }
                        }
                    }
                    if (q.isNotEmpty() && rows.none { it.id == q }) item {
                        TextButton(onClick = { choose(q) }, enabled = !model.working) {
                            Text("Use “$q” as a manual model ID", modifier = Modifier.fillMaxWidth())
                        }
                    }
                }
                Text(
                    "Discovered: listed by the Pi's Codex catalog; Codex Cloud may still reject it. Cloud-verified: AgentRelay has created a Cloud thread with it. Choosing a model the profile doesn't list adds it to the profile (up to 20).",
                    style = MaterialTheme.typography.labelSmall,
                )
                if (model.notice.isNotBlank()) Text(model.notice, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
            }
        },
        confirmButton = { TextButton(onClick = onClose) { Text("Close") } },
    )
}
