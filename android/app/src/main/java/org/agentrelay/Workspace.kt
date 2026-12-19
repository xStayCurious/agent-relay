package org.agentrelay

import android.text.format.DateUtils
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable
internal fun WorkspaceApp(shared: String, visible: Boolean, consumeShared: () -> Unit = {}) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val model = remember { WorkspaceModel(context.applicationContext, scope) }
    LaunchedEffect(shared) {
        if (shared.isNotBlank()) {
            model.pendingImport = sharedReference(shared)
            consumeShared()
        }
    }
    val dark = when (model.theme) {
        "light" -> false
        "dark" -> true
        else -> isSystemInDarkTheme()
    }
    val view = androidx.compose.ui.platform.LocalView.current
    val window = (context as? android.app.Activity)?.window
    SideEffect {
        if (window != null) {
            androidx.core.view.WindowInsetsControllerCompat(window, view).apply {
                isAppearanceLightStatusBars = !dark
                isAppearanceLightNavigationBars = !dark
            }
        }
    }
    AgentRelayTheme(dark, model.density) {
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) { Shell(model, visible) }
    }
}

@Composable
private fun Shell(model: WorkspaceModel, visible: Boolean) {
    var screen by rememberSaveable { mutableStateOf(if (model.connected) "projects" else "settings") }
    var projectId by rememberSaveable { mutableStateOf("") }
    val drawer = rememberDrawerState(DrawerValue.Closed)
    val scope = rememberCoroutineScope()
    var importing by remember { mutableStateOf(false) }
    if (importing || model.pendingImport.isNotBlank()) {
        val close = { importing = false; model.pendingImport = "" }
        ImportDialog(model, model.pendingImport, onDone = { close(); screen = "chat"; scope.launch { drawer.close() } }, onDismiss = close)
    }
    BackHandler(enabled = screen != "projects" || drawer.isOpen) {
        if (drawer.isOpen) scope.launch { drawer.close() } else screen = when (screen) {
            "history" -> "discover"
            else -> "projects"
        }
    }
    BoxWithConstraints(Modifier.fillMaxSize().safeDrawingPadding()) {
        val wide = maxWidth >= 840.dp
        val sidebar: @Composable () -> Unit = {
            Sidebar(model, screen, go = { screen = it; scope.launch { drawer.close() } }, onImport = { importing = true })
        }
        val content: @Composable () -> Unit = {
            Column(Modifier.fillMaxSize()) {
                val convo = model.currentConvo
                val title = when (screen) {
                    "studio", "newstudio" -> "AgentRelay Studio"
                    "projects" -> "AgentRelay"
                    "newproject" -> "New project"
                    "project" -> "AgentRelay"
                    "profiles" -> "Agent profiles"
                    "discover" -> "Discover conversations"
                    "history" -> "Local history (read-only)"
                    "settings" -> "Settings"
                    "legacy" -> "Orchestration (legacy)"
                    else -> convo?.title ?: "AgentRelay"
                }
                Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                    if (!wide) TextButton(onClick = { scope.launch { drawer.open() } }) { Text("\u2630", fontSize = 20.sp) }
                    Text(
                        title,
                        style = MaterialTheme.typography.titleMedium,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f).padding(start = if (wide) 16.dp else 0.dp),
                    )
                    if (screen == "chat" && convo != null) {
                        Text(providerLabel(convo.provider), style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(end = 4.dp))
                        val link = model.nativeLink(convo)
                        if (link != null) {
                            val ctx = LocalContext.current
                            TextButton(onClick = { openWebLink(ctx, link) }) { Text("Open \u2197") }
                        }
                        ConvoMenu(model, convo)
                    }
                }
                if (model.busy) LinearProgressIndicator(Modifier.fillMaxWidth()) else HorizontalDivider()
                Box(Modifier.weight(1f).fillMaxWidth()) {
                    when (screen) {
                        "profiles" -> ProfilesScreen(model)
                        "settings" -> SettingsScreen(model, openProfiles = { screen = "profiles" }, openLegacy = { screen = "legacy" }, done = { screen = "chat" })
                        "legacy" -> Chat()
                        "studio" -> Studio(model, open = { projectId = it; screen = "project" }, create = { screen = "newstudio" })
                        "newstudio" -> NewProjectScreen(model, created = { projectId = it; screen = "project" }, cancel = { screen = "studio" }, studio = true)
                        "projects" -> ProjectsScreen(model, visible, open = { projectId = it; screen = "project" }, create = { screen = "newproject" })
                        "newproject" -> NewProjectScreen(model, created = { projectId = it; screen = "project" }, cancel = { screen = "projects" })
                        "project" -> ProjectScreen(model, projectId, visible, back = { screen = "projects" })
                        "discover" -> DiscoveryScreen(model, onImport = { importing = true }, openChat = { screen = "chat" }, openHistory = { screen = "history" })
                        "history" -> HistoryScreen(model, back = { screen = "discover" })
                        else -> ChatScreen(model, openSettings = { screen = "settings" })
                    }
                }
            }
        }
        if (wide) {
            PermanentNavigationDrawer(drawerContent = { PermanentDrawerSheet(Modifier.width(320.dp)) { sidebar() } }, content = content)
        } else {
            ModalNavigationDrawer(drawerState = drawer, drawerContent = { ModalDrawerSheet { sidebar() } }, content = content)
        }
    }
}

internal fun ago(ms: Long): String =
    if (ms <= 0L) "" else DateUtils.getRelativeTimeSpanString(ms, System.currentTimeMillis(), DateUtils.MINUTE_IN_MILLIS).toString()

@Composable
private fun Sidebar(model: WorkspaceModel, screen: String, go: (String) -> Unit, onImport: () -> Unit) {
    var query by rememberSaveable { mutableStateOf("") }
    var renaming by remember { mutableStateOf<Convo?>(null) }
    var removing by remember { mutableStateOf<Convo?>(null) }
    var provider by rememberSaveable { mutableStateOf("all") }
    var showArchived by rememberSaveable { mutableStateOf(false) }
    val q = query.trim()
    val list = remember(model.convos, q, provider) {
        model.convos.filter { c ->
            (provider == "all" || c.provider == provider) &&
                (q.isEmpty() || c.title.contains(q, true) || c.session?.contains(q, true) == true || c.messages.any { it.text.contains(q, true) })
        }.sortedByDescending { it.updated }
    }
    val sections = remember(list) { sectionsOf(list) }
    Column(Modifier.fillMaxHeight().padding(12.dp)) {
        Text("AgentRelay", style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 4.dp, vertical = 8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { go("projects") }, modifier = Modifier.weight(1f)) {
                Text("Projects", color = if (screen.startsWith("project") || screen == "newproject") MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface)
            }
            Button(onClick = { model.newChat(); go("chat") }, modifier = Modifier.weight(1f)) { Text("+ New chat") }
        }
        OutlinedTextField(
            value = query, onValueChange = { query = it }, singleLine = true,
            placeholder = { Text("Search conversations") },
            modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
        )
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.padding(top = 4.dp)) {
            listOf("all" to "All", "codex" to "Codex", "claude" to "Claude").forEach { (key, label) ->
                FilterChip(selected = provider == key, onClick = { provider = key }, label = { Text(label) })
            }
        }
        LazyColumn(Modifier.weight(1f)) {
            if (list.isEmpty()) item { Text("No conversations", Modifier.padding(8.dp), style = MaterialTheme.typography.bodySmall) }
            sections.forEach { (name, convos) ->
                val archived = name == "Archived"
                val open = !archived || showArchived || q.isNotEmpty()
                item(key = "section-$name") {
                    Text(
                        if (archived) "Archived (${convos.size}) " + if (open) "\u25be" else "\u25b8" else name,
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.fillMaxWidth()
                            .then(if (archived) Modifier.clickable { showArchived = !showArchived } else Modifier)
                            .padding(start = 12.dp, top = 12.dp, bottom = 4.dp),
                    )
                }
                if (open) items(convos, key = { it.id }) { c ->
                    ConvoRow(model, c, c.id == model.currentId && screen == "chat", onOpen = { model.select(c.id); go("chat") },
                        onRename = { renaming = c }, onRemove = { removing = c })
                }
            }
        }
        HorizontalDivider(Modifier.padding(vertical = 4.dp))
        NavButton("Import conversation") { onImport() }
        NavButton("Discover conversations", screen == "discover" || screen == "history") { go("discover") }
        NavButton("Agent profiles", screen == "profiles") { go("profiles") }
        NavButton("AgentRelay Studio", screen == "studio" || screen == "newstudio") { go("studio") }
        NavButton("Settings", screen == "settings") { go("settings") }
        NavButton("Orchestration (legacy)", screen == "legacy") { go("legacy") }
    }
    renaming?.let { c ->
        var title by remember(c.id) { mutableStateOf(c.title) }
        AlertDialog(
            onDismissRequest = { renaming = null },
            title = { Text("Rename conversation") },
            text = { OutlinedTextField(title, { title = it }, singleLine = true) },
            confirmButton = { TextButton(onClick = { model.rename(c.id, title); renaming = null }) { Text("Save") } },
            dismissButton = { TextButton(onClick = { renaming = null }) { Text("Cancel") } },
        )
    }
    removing?.let { c ->
        AlertDialog(
            onDismissRequest = { removing = null },
            title = { Text("Remove from list?") },
            text = { Text("Deletes the local copy of \"${c.title}\" on this phone. The provider conversation itself is not touched; import it again any time.") },
            confirmButton = { TextButton(onClick = { model.remove(c.id); removing = null }) { Text("Remove") } },
            dismissButton = { TextButton(onClick = { removing = null }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun NavButton(label: String, selected: Boolean = false, onClick: () -> Unit) {
    TextButton(onClick = onClick, modifier = Modifier.fillMaxWidth()) {
        Text(
            label,
            modifier = Modifier.fillMaxWidth(),
            color = if (selected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface,
        )
    }
}

@Composable
private fun ImportDialog(model: WorkspaceModel, initial: String, onDone: () -> Unit, onDismiss: () -> Unit) {
    val wanted = when {
        initial.contains("claude.ai/") || initial.startsWith("session_") || initial.startsWith("cse_") -> "claude"
        initial.isNotBlank() -> "codex"
        else -> null
    }
    var profileId by remember(initial) {
        mutableStateOf(
            (if (wanted != null) model.profiles.firstOrNull { it.provider == wanted && it.id == model.currentConvo?.profile }
                ?: model.profiles.firstOrNull { it.provider == wanted } else null)?.id
                ?: model.currentConvo?.profile?.takeIf { p -> model.profiles.any { it.id == p } }
                ?: model.profiles.firstOrNull()?.id ?: "",
        )
    }
    var reference by remember(initial) { mutableStateOf(initial) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Import conversation") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Paste a Codex thread ID or chatgpt.com/codex link, or a Claude session ID or claude.ai/code link.", style = MaterialTheme.typography.bodySmall)
                if (model.profiles.isEmpty()) Text("Connect to the relay and create a profile first.")
                model.profiles.forEach { p ->
                    FilterChip(selected = p.id == profileId, onClick = { profileId = p.id }, label = { Text("${p.name} \u00b7 ${providerLabel(p.provider)}") })
                }
                OutlinedTextField(reference, { reference = it }, label = { Text("ID or link") }, minLines = 2, modifier = Modifier.fillMaxWidth())
                if (model.notice.isNotBlank()) Text(model.notice, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
            }
        },
        confirmButton = {
            TextButton(
                enabled = profileId.isNotBlank() && reference.isNotBlank() && !model.working,
                onClick = {
                    model.op {
                        val msg = model.importSession(profileId, reference)
                        onDone()
                        msg
                    }
                },
            ) { Text("Import") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

// ---- chat ----------------------------------------------------------------------------------

@Composable
private fun ChatScreen(model: WorkspaceModel, openSettings: () -> Unit) {
    val convo = model.currentConvo
    if (!model.connected || convo == null) {
        Column(Modifier.fillMaxSize().padding(24.dp), verticalArrangement = Arrangement.Center) {
            Text("Connect to your relay", style = MaterialTheme.typography.titleMedium)
            Text("Enter your Tailscale host and keys in Settings. Provider sign-in stays on the Pi.", Modifier.padding(vertical = 8.dp))
            Button(onClick = openSettings) { Text("Open settings") }
        }
        return
    }
    val listState = rememberLazyListState()
    val last = convo.messages.lastOrNull()
    val pending = convo.messages.lastOrNull { it.role == "user" && (it.status == "sending" || it.status == "processing") }
    LaunchedEffect(convo.id, convo.messages.size, last?.status, pending != null) {
        val count = convo.messages.size + if (pending != null) 1 else 0
        if (count > 0) listState.animateScrollToItem(count - 1)
    }
    Column(Modifier.fillMaxSize()) {
        if (convo.messages.isEmpty()) {
            Column(Modifier.weight(1f).fillMaxWidth().padding(24.dp), verticalArrangement = Arrangement.Center) {
                val p = model.profiles.find { it.id == convo.profile }
                Text("What are we building?", style = MaterialTheme.typography.headlineSmall)
                Text(
                    when {
                        p == null -> "No profile selected. Create one under Agent profiles."
                        convo.provider == "claude" && convo.session == null ->
                            "Claude Cloud can only continue an existing session. Use Import conversation in the sidebar."
                        convo.session != null -> "Continuing ${providerLabel(convo.provider)} conversation ${convo.session.removePrefix("session_").take(8)}."
                        else -> "Messages go to ${p.name} on ${providerLabel(p.provider)} Cloud."
                    },
                    Modifier.padding(top = 8.dp), style = MaterialTheme.typography.bodyMedium,
                )
            }
        } else {
            LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = listState, contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                items(convo.messages, key = { it.id }) { m -> MessageView(model, convo, m) }
                if (pending != null) item(key = "working") { WorkingRow(convo.provider, pending) }
            }
        }
        Composer(model, convo)
    }
}

@Composable
private fun MessageView(model: WorkspaceModel, convo: Convo, m: Msg) {
    val ctx = LocalContext.current
    val clipboard = LocalClipboardManager.current
    when (m.role) {
        "user" -> Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.End) {
            Surface(color = MaterialTheme.colorScheme.primaryContainer, shape = RoundedCornerShape(16.dp), modifier = Modifier.widthIn(max = 520.dp)) {
                SelectionContainer { Text(m.text, Modifier.padding(horizontal = 12.dp, vertical = 8.dp)) }
            }
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 2.dp)) {
                val label = providerLabel(convo.provider)
                when (m.status) {
                    "sending" -> { Spinner(); Text(" Sending\u2026", style = MaterialTheme.typography.labelSmall) }
                    "processing" -> Text("\u2713 Delivered to relay \u00b7 $label is working", style = MaterialTheme.typography.labelSmall)
                    "completed" -> Text("\u2713 Completed", style = MaterialTheme.typography.labelSmall)
                    "queued" -> Text("\u2713 Queued in Claude session", style = MaterialTheme.typography.labelSmall)
                    "failed", "unknown" -> {
                        Text(
                            (if (m.status == "failed") "\u26a0 Failed" else "? Unconfirmed") + if (m.error.isNotBlank()) ": ${m.error}" else "",
                            color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.labelSmall,
                            modifier = Modifier.weight(1f, fill = false),
                        )
                        TextButton(onClick = { model.retry(convo.id, m.id) }, enabled = !model.busy) {
                            Text(if (m.status == "unknown") "Check delivery" else "Retry")
                        }
                    }
                }
            }
        }
        "agent" -> Column(Modifier.fillMaxWidth()) {
            Text(providerLabel(convo.provider), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
            SelectionContainer { Markdown(m.text, Modifier.padding(top = 4.dp)) }
            TextButton(onClick = { clipboard.setText(AnnotatedString(m.text)) }) { Text("Copy reply") }
        }
        else -> Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(m.text, style = MaterialTheme.typography.bodySmall)
            if (m.url.startsWith("https://")) TextButton(onClick = { openWebLink(ctx, m.url) }) { Text("Open in Claude \u2197") }
        }
    }
}

@Composable
private fun Spinner() = CircularProgressIndicator(Modifier.size(12.dp), strokeWidth = 2.dp)

@Composable
private fun Composer(model: WorkspaceModel, c: Convo) {
    val context = LocalContext.current
    var text by rememberSaveable(c.id) { mutableStateOf("") }
    var picking by remember { mutableStateOf(false) }
    if (picking) ModelPicker(model, c, onClose = { picking = false })
    val p = model.profiles.find { it.id == c.profile }
    val locked = c.session != null || c.messages.any { it.status == "sending" || it.status == "processing" || it.status == "unknown" }
    val claudeNeedsSession = c.provider == "claude" && c.session == null
    val canSend = model.connected && p != null && !claudeNeedsSession && !model.busy && text.isNotBlank()
    Column(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 4.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            var profileMenu by remember { mutableStateOf(false) }
            Box {
                TextButton(onClick = { if (!locked) profileMenu = true }) {
                    Text((p?.name ?: "No profile") + if (locked) "" else " \u25be", maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                DropdownMenu(expanded = profileMenu, onDismissRequest = { profileMenu = false }) {
                    model.profiles.forEach { pr ->
                        DropdownMenuItem(
                            text = { Text("${pr.name} \u00b7 ${providerLabel(pr.provider)}") },
                            onClick = { model.setProfile(c.id, pr); profileMenu = false },
                        )
                    }
                }
            }
            if (p != null && p.provider == "codex" && !locked) {
                TextButton(onClick = { picking = true }) {
                    Text((c.model ?: p.defaultModel.ifBlank { "Provider default" }) + " \u25be", maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            } else if (p?.provider == "codex" && c.model != null) {
                Text("Model ${c.model}", style = MaterialTheme.typography.labelSmall, modifier = Modifier.padding(start = 8.dp))
            } else if (p?.provider == "claude") {
                Text("Model set in Claude", style = MaterialTheme.typography.labelSmall, modifier = Modifier.padding(start = 8.dp))
            }
            Spacer(Modifier.weight(1f))
            val link = model.nativeLink(c)
            if (link != null) {
                TextButton(onClick = { openWebLink(context, link) }) { Text("Open in ${providerLabel(c.provider)} \u2197") }
            } else if (c.session != null) {
                Text("Thread ${c.session.take(8)}", style = MaterialTheme.typography.labelSmall, modifier = Modifier.padding(end = 8.dp))
            }
        }
        if (claudeNeedsSession) {
            TextButton(onClick = { openWebLink(context, "https://claude.ai/code") }) { Text("Start a session in Claude") }
            Text("Choose a model in Claude, then import the session link here.", style = MaterialTheme.typography.bodySmall)
        }
        Row(verticalAlignment = Alignment.Bottom) {
            OutlinedTextField(
                value = text, onValueChange = { text = it }, maxLines = 6,
                placeholder = { Text(if (claudeNeedsSession) "Import a Claude session to continue it" else "Message ${p?.name ?: providerLabel(c.provider)}") },
                modifier = Modifier.weight(1f),
            )
            Spacer(Modifier.width(8.dp))
            Button(onClick = { model.send(text.trim()); text = "" }, enabled = canSend) { Text("Send") }
        }
        if (model.busy && c.messages.none { it.status == "sending" || it.status == "processing" }) Text("Another conversation is running; the relay handles one message at a time.", style = MaterialTheme.typography.labelSmall, modifier = Modifier.padding(top = 2.dp))
    }
}

// ---- profiles ------------------------------------------------------------------------------

@Composable
private fun ProfilesScreen(model: WorkspaceModel) {
    var draft by remember { mutableStateOf<Draft?>(null) }
    var deleting by remember { mutableStateOf<ProfileInfo?>(null) }
    val editing = draft
    if (editing != null) {
        ProfileForm(model, editing, close = { draft = null })
        return
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = { draft = Draft() }, enabled = model.connected) { Text("+ New profile") }
            OutlinedButton(onClick = { model.refresh() }, enabled = model.connected) { Text("Refresh") }
        }
        if (model.notice.isNotBlank()) Text(model.notice, style = MaterialTheme.typography.bodySmall)
        if (!model.connected) Text("Connect to the relay in Settings first.")
        model.profiles.forEach { p ->
            OutlinedCard(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(12.dp)) {
                    Text(p.name, style = MaterialTheme.typography.titleSmall)
                    Text(
                        listOf(p.id, providerLabel(p.provider), p.environment.takeIf { it.isNotBlank() }, if (p.models.isNotEmpty()) "${p.models.size} model(s)" else null, "${p.sessions.size} conversation(s)")
                            .filterNotNull().joinToString(" \u00b7 "),
                        style = MaterialTheme.typography.labelSmall,
                    )
                    Row {
                        TextButton(onClick = {
                            draft = Draft(p.id, p.name, p.provider, p.environment, p.models.joinToString(", "), p.defaultModel, p.instructions, p.sessions, isNew = false)
                        }) { Text("Edit") }
                        TextButton(onClick = { model.op { model.duplicateProfile(p) } }, enabled = !model.working) { Text("Duplicate") }
                        TextButton(onClick = { model.op { model.checkProfile(p) } }, enabled = !model.working) { Text("Check account") }
                    }
                    TextButton(onClick = { deleting = p }) { Text("Delete", color = MaterialTheme.colorScheme.error) }
                }
            }
        }
        if (model.connected && model.profiles.isEmpty()) Text("No profiles yet.")
    }
    deleting?.let { p ->
        AlertDialog(
            onDismissRequest = { deleting = null },
            title = { Text("Delete profile?") },
            text = { Text("Removes \"${p.name}\" from the relay. Provider conversations are not deleted.") },
            confirmButton = { TextButton(onClick = { deleting = null; model.op { model.deleteProfile(p) } }) { Text("Delete") } },
            dismissButton = { TextButton(onClick = { deleting = null }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun ProfileForm(model: WorkspaceModel, start: Draft, close: () -> Unit) {
    var d by remember { mutableStateOf(start) }
    val allowed = model.providers.ifEmpty { listOf("codex", "claude") }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(if (d.isNew) "New profile" else "Edit ${d.id}", style = MaterialTheme.typography.titleMedium)
        OutlinedTextField(d.name, { d = d.copy(name = it) }, label = { Text("Name") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        if (d.isNew) {
            OutlinedTextField(
                d.id, { v -> d = d.copy(id = v.lowercase().filter { it.isLetterOrDigit() || it == '-' || it == '_' }.take(40)) },
                label = { Text("ID (letters, digits, - _)") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                allowed.forEach { prov ->
                    FilterChip(
                        selected = d.provider == prov,
                        onClick = {
                            if (d.provider != prov) {
                                d = d.copy(provider = prov, environment = "", models = "", defaultModel = "", sessions = emptyList())
                            }
                        },
                        label = { Text(providerLabel(prov)) },
                    )
                }
            }
        }
        if (d.provider == "codex") {
            OutlinedTextField(
                d.environment, { d = d.copy(environment = it) }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                label = { Text("Codex environment (blank = default)") },
                supportingText = { Text("ID or a chatgpt.com/codex settings link") },
            )
            val models = d.models.split(",", "\n").map { it.trim() }.filter { it.isNotEmpty() }.distinct()
            var chooseDefault by remember { mutableStateOf(false) }
            OutlinedTextField(
                d.models,
                { value ->
                    val savedDefault = d.defaultModel.takeIf { id -> value.split(",", "\n").any { it.trim() == id } }.orEmpty()
                    d = d.copy(models = value, defaultModel = savedDefault)
                },
                label = { Text("Codex Cloud model IDs, comma separated") },
                supportingText = { Text("These choices apply to new conversations.") },
                modifier = Modifier.fillMaxWidth(),
            )
            Box {
                OutlinedButton(onClick = { chooseDefault = true }) {
                    Text(d.defaultModel.ifBlank { "Provider default" })
                }
                DropdownMenu(expanded = chooseDefault, onDismissRequest = { chooseDefault = false }) {
                    (listOf("") + models).forEach { id ->
                        DropdownMenuItem(text = { Text(id.ifBlank { "Provider default" }) }, onClick = {
                            d = d.copy(defaultModel = id)
                            chooseDefault = false
                        })
                    }
                }
            }
        } else {
            Text("Claude uses the model selected for the session in Claude Code.", style = MaterialTheme.typography.bodySmall)
        }
        OutlinedTextField(d.instructions, { d = d.copy(instructions = it) }, label = { Text("Instructions for every message") }, minLines = 3, modifier = Modifier.fillMaxWidth())
        if (model.notice.isNotBlank()) Text(model.notice, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                enabled = d.id.isNotBlank() && d.name.isNotBlank() && !model.working,
                onClick = { model.op { val r = model.saveProfile(d); close(); r } },
            ) { Text("Save") }
            OutlinedButton(onClick = close) { Text("Cancel") }
        }
    }
}

// ---- settings ------------------------------------------------------------------------------

@Composable
private fun SettingsScreen(model: WorkspaceModel, openProfiles: () -> Unit, openLegacy: () -> Unit, done: () -> Unit) {
    var host by rememberSaveable { mutableStateOf(model.conn.host) }
    var relayKey by remember { mutableStateOf(model.conn.relayKey) }
    var ownerKey by remember { mutableStateOf(model.conn.ownerKey) }
    var problem by remember { mutableStateOf("") }
    var confirmClear by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("Relay connection", style = MaterialTheme.typography.titleMedium)
        OutlinedTextField(host, { host = it.trim() }, label = { Text("Tailscale host (name.tailnet.ts.net)") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(relayKey, { relayKey = it.trim() }, label = { Text("Relay key") }, singleLine = true, visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
        OutlinedTextField(ownerKey, { ownerKey = it.trim() }, label = { Text("Owner key") }, singleLine = true, visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Button(onClick = {
                problem = model.saveConnection(Connection(host, relayKey, ownerKey)) ?: ""
            }) { Text("Save & test") }
            if (model.connected) OutlinedButton(onClick = done) { Text("Back to chat") }
        }
        if (problem.isNotBlank()) Text(problem, color = MaterialTheme.colorScheme.error)
        Text(model.status, style = MaterialTheme.typography.bodySmall)
        Text("Keys are stored encrypted with the Android Keystore. Provider sign-in never goes through this app.", style = MaterialTheme.typography.labelSmall)

        HorizontalDivider(Modifier.padding(vertical = 8.dp))
        AppUpdates()
        HorizontalDivider(Modifier.padding(vertical = 8.dp))
        Text("Providers", style = MaterialTheme.typography.titleMedium)
        Text(
            if (model.providers.isEmpty()) "No provider information yet."
            else "Enabled on this relay: " + model.providers.joinToString(", ") { providerLabel(it) },
            style = MaterialTheme.typography.bodySmall,
        )
        Text(
            "Sign in on the Pi: Codex with `codex login --device-auth` as agentrelay-codex; Claude with `claude auth login` as agentrelay-claude.",
            style = MaterialTheme.typography.labelSmall,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = openProfiles) { Text("Agent profiles") }
            OutlinedButton(onClick = openLegacy) { Text("Orchestration (legacy)") }
        }

        HorizontalDivider(Modifier.padding(vertical = 8.dp))
        Text("GitHub", style = MaterialTheme.typography.titleMedium)
        var github by remember { mutableStateOf("Checking\u2026") }
        LaunchedEffect(model.connected) {
            github = if (!model.connected) "Connect to the relay first." else try {
                val r = model.projects("/github")
                if (r.optBoolean("configured")) "Connected as ${r.str("login")} (fine-grained token on the Pi)."
                else "Not configured. Put a fine-grained GitHub token on the Pi (see the Projects deploy notes)."
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                describe(e)
            }
        }
        Text(github, style = MaterialTheme.typography.bodySmall)

        HorizontalDivider(Modifier.padding(vertical = 8.dp))
        Text("Appearance", style = MaterialTheme.typography.titleMedium)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("system" to "System", "light" to "Light", "dark" to "Dark").forEach { (key, label) ->
                FilterPill(label, model.theme == key) { model.chooseTheme(key) }
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("compact" to "Compact", "comfortable" to "Comfortable").forEach { (key, label) ->
                FilterPill(label, model.density == key) { model.chooseDensity(key) }
            }
        }

        HorizontalDivider(Modifier.padding(vertical = 8.dp))
        Text("Project defaults", style = MaterialTheme.typography.titleMedium)
        Text("Models and budgets every project inherits unless it sets its own.", style = MaterialTheme.typography.bodySmall)
        if (model.connected) {
            var defaults by remember { mutableStateOf<org.json.JSONObject?>(null) }
            var saved by remember { mutableStateOf("") }
            val settingsScope = rememberCoroutineScope()
            LaunchedEffect(Unit) {
                defaults = runCatching { model.projects("/settings") }.getOrNull()
            }
            val d = defaults
            if (d == null) Text("Loading project defaults… (needs a relay with Projects model policies)", style = MaterialTheme.typography.labelSmall)
            else PolicyEditor(model, d.optJSONObject("settings") ?: org.json.JSONObject(), null, project = false, issues = d.optJSONArray("issues")) { body ->
                settingsScope.launch {
                    saved = try {
                        defaults = model.projects("/settings", body)
                        "Defaults saved."
                    } catch (e: Exception) {
                        if (e is kotlinx.coroutines.CancellationException) throw e
                        describe(e)
                    }
                }
            }
            if (saved.isNotBlank()) Text(saved, style = MaterialTheme.typography.labelSmall)
        }

        HorizontalDivider(Modifier.padding(vertical = 8.dp))
        Text("Local data", style = MaterialTheme.typography.titleMedium)
        Text("Chats are stored on this phone and survive restarts.", style = MaterialTheme.typography.bodySmall)
        OutlinedButton(onClick = { confirmClear = true }) { Text("Clear local chat history") }
    }
    if (confirmClear) {
        AlertDialog(
            onDismissRequest = { confirmClear = false },
            title = { Text("Clear local history?") },
            text = { Text("Removes all conversations and messages stored on this phone. Provider conversations are unaffected.") },
            confirmButton = { TextButton(onClick = { confirmClear = false; model.clearHistory() }) { Text("Clear") } },
            dismissButton = { TextButton(onClick = { confirmClear = false }) { Text("Cancel") } },
        )
    }
}

private fun sharedReference(text: String): String =
    Regex("https://(?:chatgpt\\.com/codex|claude\\.ai/code)/\\S+").find(text)?.value?.trimEnd('.', ',', ')') ?: text.trim().take(300)

private fun sectionsOf(list: List<Convo>): List<Pair<String, List<Convo>>> {
    val cal = java.util.Calendar.getInstance().apply {
        set(java.util.Calendar.HOUR_OF_DAY, 0); set(java.util.Calendar.MINUTE, 0)
        set(java.util.Calendar.SECOND, 0); set(java.util.Calendar.MILLISECOND, 0)
    }
    val today = cal.timeInMillis
    val day = 24 * 60 * 60 * 1000L
    val groups = linkedMapOf<String, MutableList<Convo>>()
    for (c in list) {
        val name = when {
            c.archived -> "Archived"
            c.pinned -> "Pinned"
            c.updated <= 0L -> "From the relay"
            c.updated >= today -> "Today"
            c.updated >= today - day -> "Yesterday"
            c.updated >= today - 7 * day -> "Previous 7 days"
            c.updated >= today - 30 * day -> "Previous 30 days"
            else -> "Older"
        }
        groups.getOrPut(name) { mutableListOf() }.add(c)
    }
    val order = listOf("Pinned", "Today", "Yesterday", "Previous 7 days", "Previous 30 days", "Older", "From the relay", "Archived")
    return order.mapNotNull { n -> groups[n]?.let { n to it.toList() } }
}

private fun elapsed(seconds: Long): String =
    if (seconds < 60) "${seconds}s" else "${seconds / 60}m ${(seconds % 60).toString().padStart(2, '0')}s"

@Composable
private fun WorkingRow(provider: String, m: Msg) {
    val now by produceState(System.currentTimeMillis(), m.id) {
        while (true) {
            value = System.currentTimeMillis()
            delay(1000)
        }
    }
    val seconds = ((now - m.at) / 1000).coerceAtLeast(0)
    Column(Modifier.fillMaxWidth()) {
        Text(providerLabel(provider), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 6.dp)) {
            CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
            Text(
                "  " + when {
                    m.error.isNotBlank() -> m.error
                    m.status == "sending" -> "Sending to the relay"
                    else -> "${providerLabel(provider)} is working"
                } + " · " + elapsed(seconds),
                style = MaterialTheme.typography.bodyMedium,
            )
        }
        if (seconds > 90) {
            Text(
                "Cloud tasks can take several minutes. You can leave the app; it checks again when reopened.",
                style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = 4.dp),
            )
        }
    }
}

@Composable
private fun ConvoRow(model: WorkspaceModel, c: Convo, selected: Boolean, onOpen: () -> Unit, onRename: () -> Unit, onRemove: () -> Unit) {
    val running = c.messages.any { it.status == "sending" || it.status == "processing" }
    val lastStatus = c.messages.lastOrNull { it.role == "user" }?.status
    val failed = lastStatus == "failed" || lastStatus == "unknown"
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp))
            .background(if (selected) MaterialTheme.colorScheme.secondaryContainer else Color.Transparent)
            .clickable(onClick = onOpen)
            .padding(start = 12.dp, top = 8.dp, bottom = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(
                c.title, maxLines = 1, overflow = TextOverflow.Ellipsis,
                style = MaterialTheme.typography.bodyMedium,
                fontWeight = if (c.unread) FontWeight.Bold else FontWeight.Normal,
            )
            val profile = model.profiles.find { it.id == c.profile }?.name
            Text(
                listOfNotNull(providerLabel(c.provider), profile, ago(c.updated).ifBlank { null }).joinToString(" · "),
                style = MaterialTheme.typography.labelSmall, maxLines = 1, overflow = TextOverflow.Ellipsis,
            )
        }
        when {
            running -> CircularProgressIndicator(Modifier.size(14.dp), strokeWidth = 2.dp)
            c.unread -> Text("●", color = MaterialTheme.colorScheme.primary)
            failed -> Text("!", color = MaterialTheme.colorScheme.error, fontWeight = FontWeight.Bold)
        }
        ConvoMenu(model, c, onRename, onRemove)
    }
}

@Composable
private fun ConvoMenu(model: WorkspaceModel, c: Convo, onRename: (() -> Unit)? = null, onRemove: (() -> Unit)? = null) {
    val context = LocalContext.current
    val clipboard = LocalClipboardManager.current
    var menu by remember { mutableStateOf(false) }
    Box {
        Text("⋮", fontSize = 18.sp, modifier = Modifier.clickable { menu = true }.padding(horizontal = 12.dp, vertical = 4.dp))
        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
            DropdownMenuItem(text = { Text(if (c.pinned) "Unpin" else "Pin") }, onClick = { menu = false; model.togglePin(c.id) })
            if (onRename != null) DropdownMenuItem(text = { Text("Rename") }, onClick = { menu = false; onRename() })
            DropdownMenuItem(text = { Text(if (c.archived) "Unarchive" else "Archive") }, onClick = { menu = false; model.toggleArchive(c.id) })
            val link = model.nativeLink(c)
            if (link != null) {
                DropdownMenuItem(text = { Text("Copy link") }, onClick = { menu = false; clipboard.setText(AnnotatedString(link)) })
                DropdownMenuItem(text = { Text("Share link") }, onClick = {
                    menu = false
                    val send = android.content.Intent(android.content.Intent.ACTION_SEND).setType("text/plain")
                        .putExtra(android.content.Intent.EXTRA_TEXT, link)
                    runCatching {
                        context.startActivity(android.content.Intent.createChooser(send, null).addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK))
                    }
                })
            }
            val session = c.session
            if (session != null) {
                DropdownMenuItem(text = { Text("Copy ${if (c.provider == "claude") "session" else "thread"} ID") }, onClick = {
                    menu = false
                    clipboard.setText(AnnotatedString(session))
                })
            }
            if (onRemove != null) DropdownMenuItem(text = { Text("Remove from list") }, onClick = { menu = false; onRemove() })
        }
    }
}

@Composable
private fun Studio(model: WorkspaceModel, open: (String) -> Unit, create: () -> Unit) {
    val context = LocalContext.current
    var projects by remember { mutableStateOf<List<org.json.JSONObject>?>(null) }
    var message by remember { mutableStateOf("") }
    var refresh by remember { mutableIntStateOf(0) }
    LaunchedEffect(model.connected, refresh) {
        if (!model.connected) return@LaunchedEffect
        try {
            projects = model.projects().optJSONArray("projects").objs().filter {
                it.str("repository").equals("xStayCurious/agent-relay", ignoreCase = true)
            }
            message = "Projects connected"
        } catch (e: kotlinx.coroutines.CancellationException) { throw e }
        catch (_: Exception) { message = "Check relay connection and owner access." }
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
        SectionLabel("Self-development")
        Text("xStayCurious/agent-relay", style = MaterialTheme.typography.titleMedium)
        Text(if (model.connected) message else "Connect your relay in Settings.", style = MaterialTheme.typography.bodySmall)
        Row {
            QuietButton("Refresh") { refresh++ }
            QuietButton("Pull requests ↗") { openWebLink(context, "https://github.com/xStayCurious/agent-relay/pulls") }
            QuietButton("CI ↗") { openWebLink(context, "https://github.com/xStayCurious/agent-relay/actions") }
        }
        projects?.let { list ->
            if (list.isEmpty()) PrimaryButton("Set up project", onClick = create)
            list.forEach { p ->
                ProjectCard(p, p.strOrNull("name") ?: p.str("title"), Modifier.fillMaxWidth()) { open(p.str("id")) }
            }
            Text("Open a project to report bugs with Feedback, review changes or copy diagnostics from Overview.",
                style = MaterialTheme.typography.bodySmall)
        }
        HorizontalDivider()
        AppUpdates()
    }
}
