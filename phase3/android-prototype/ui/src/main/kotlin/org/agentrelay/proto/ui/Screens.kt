package org.agentrelay.proto.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.agentrelay.proto.AuthStatus
import org.agentrelay.proto.Availability
import org.agentrelay.proto.ComposerState
import org.agentrelay.proto.Mode
import org.agentrelay.proto.Resolution
import org.agentrelay.proto.Sample
import org.agentrelay.proto.Selections
import org.agentrelay.proto.Source
import org.agentrelay.proto.composerView
import org.agentrelay.proto.resolve

private val view = { s: ComposerState -> composerView(s, Sample.providers, Sample.connections, Sample.catalogs, Sample.conversations) }

@Composable
private fun ModeRow(selected: Mode) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Mode.entries.forEach { mode ->
            val on = mode == selected
            Tag(mode.label, if (on) Accent else Color(0xFFE8EAF0), if (on) Color.White else Ink)
        }
    }
}

/** Chat composer. Normal use needs the first row only. Advanced controls sit behind the expander. */
@Composable
fun ChatScreen(state: ComposerState, advancedOpen: Boolean) {
    val v = view(state)
    val connection = state.sel.connectionId?.let { Sample.connections[it] }
    val conversation = state.sel.conversationId?.let { Sample.conversations[it] }
    ScreenFrame("Chats · Example demo", "Chats") {
        ModeRow(state.mode)
        Section("Conversation") {
            InfoCard {
                Text("You: Fix the login redirect after sign-out.", fontSize = 13.sp)
                if (state.mode == Mode.DIRECT) Text("Codex worker · requested model-standard · effective: unconfirmed",
                    fontSize = 11.sp, color = Muted)
                if (state.mode == Mode.EXISTING) Text("Continuing provider thread · context kept", fontSize = 11.sp, color = Muted)
            }
        }
        Section("Send as") {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SelectorField("Project", "Example demo", modifier = Modifier.weight(1f))
                SelectorField("Agent profile", Sample.profiles.firstOrNull { it.id == state.sel.profileId }?.name ?: "None",
                    modifier = Modifier.weight(1f))
            }
            if (state.mode == Mode.EXISTING) {
                SelectorField("Conversation", conversation?.let { "${it.title} · ${it.state.label}" } ?: "Choose…",
                    modifier = Modifier.fillMaxWidth(), warning = v.blockers.isNotEmpty())
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                val providerValue = when {
                    state.mode == Mode.EXISTING -> conversation?.let { Sample.connections[it.connectionId]?.name?.substringBefore(" (") }
                        ?.let { "$it · inherited" } ?: "Inherited from the conversation"
                    connection != null -> "${connection.name.substringBefore(" (")} · ${state.sel.model ?: "choose"}"
                    state.mode == Mode.MANUAL -> "Per task, on the plan"
                    else -> "Chosen for you"
                }
                SelectorField("Provider and model", providerValue,
                    v.modelControl.enabled || state.mode == Mode.DIRECT, v.modelControl.reason, v.modelControl.support,
                    Modifier.weight(1f), warning = v.blockers.any { it.startsWith("Model") })
                val effortValue = state.sel.effort ?: when {
                    v.effortControl.enabled -> "Default"
                    state.mode == Mode.EXISTING -> "Inherited"
                    state.mode == Mode.AUTOMATIC -> "Chosen for you"
                    state.mode == Mode.MANUAL -> "Per task"
                    else -> "Not available"
                }
                SelectorField("Effort", effortValue,
                    v.effortControl.enabled, v.effortControl.reason, v.effortControl.support, Modifier.weight(1f))
            }
        }
        Section(if (advancedOpen) "Advanced ▾" else "Advanced ▸") {
            if (advancedOpen) {
                SelectorField("Execution environment", "demo-repo environment", modifier = Modifier.fillMaxWidth())
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    SelectorField("Permissions", "Propose changes", modifier = Modifier.weight(1f))
                    SelectorField("Timeout", "30 min", modifier = Modifier.weight(1f))
                }
            }
        }
        if (v.blockers.isNotEmpty()) Section("Why you can't send yet") {
            v.blockers.forEach { Text("• $it", fontSize = 12.sp, color = Color(0xFFB3261E)) }
        }
        Section("") { PrimaryButton("Send", v.blockers.isEmpty(), Modifier.fillMaxWidth()) }
    }
}

/** Plan approval. Every task exposes its provider, model, effort and session with the layer that set each. */
@Composable
fun PlanScreen() {
    val catalog = Sample.catalogs.getValue("conn-codex")
    var anyBlocked = false
    ScreenFrame("Approve plan · Manual mode", "Approvals") {
        Section("Review and override each task before approving") {
            Sample.plan.forEach { task ->
                val connection = Sample.connections.getValue(task.connectionId)
                val problem = if (connection.provider == "codex_cloud" && task.model != null) {
                    when (val r = catalog.resolve(task.model!!, task.effort, allowUnverified = false)) {
                        is Resolution.Ok -> null
                        is Resolution.Unavailable -> "Model unavailable on this connection. Available: " + r.alternatives.joinToString(", ")
                        is Resolution.UnknownModel -> "Model not in the catalog"
                        is Resolution.EffortUnsupported -> r.reason
                    }
                } else null
                if (problem != null) anyBlocked = true
                InfoCard {
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text(task.id.uppercase(), fontWeight = FontWeight.Bold, fontSize = 12.sp)
                        Tag(task.agent)
                        if (problem != null) Tag("blocked", Color(0xFFF8DADA), Color(0xFF8C1D1D))
                    }
                    Text(task.objective, fontSize = 13.sp)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        SelectorField("Connection", connection.name.substringBefore(" ("), modifier = Modifier.weight(1f))
                        SelectorField("Model · set by ${task.sources["model"] ?: "slot"}", task.model ?: "—", modifier = Modifier.weight(1f),
                            warning = problem != null)
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        val declared = connection.provider == "claude_trigger"
                        SelectorField("Effort", task.effort ?: "Not available", enabled = declared,
                            reason = if (declared) null else "The cloud CLI passes no effort", support = org.agentrelay.proto.Support.UNSUPPORTED,
                            modifier = Modifier.weight(1f))
                        SelectorField("Session", task.conversationId ?: "New conversation", modifier = Modifier.weight(1f))
                    }
                    if (connection.provider == "claude_trigger") Text("Slot values are owner-declared, not provider-confirmed.", fontSize = 10.sp, color = Muted)
                    if (problem != null) Text(problem, fontSize = 11.sp, color = Color(0xFFB3261E))
                }
            }
        }
        Section("") {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                PrimaryButton("Approve plan", !anyBlocked, Modifier.weight(1f))
                PrimaryButton("Reject", true, Modifier.weight(1f))
            }
            Text("Approval binds the exact requested configuration. Any override changes the digest and asks again.",
                fontSize = 10.sp, color = Muted)
        }
    }
}

@Composable
fun ConnectionsScreen() {
    ScreenFrame("Connections", "More") {
        Section("Saved connections · no credentials are stored in this app") {
            Sample.connections.values.forEach { c ->
                val provider = Sample.providers.getValue(c.provider)
                InfoCard {
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text(c.name, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                        Tag(c.role.name.lowercase())
                        val ok = c.auth == AuthStatus.VERIFIED
                        Tag(c.auth.label, if (ok) Color(0xFFD9F2D9) else Color(0xFFFFEFC7), if (ok) Color(0xFF1E6B1E) else Color(0xFF7A5200))
                    }
                    Text("${c.identity ?: "Identity not discoverable"} · last connected ${c.lastConnected ?: "never"}", fontSize = 11.sp, color = Muted)
                    val caps = listOf("discover_models" to "Models", "set_effort_on_start" to "Effort", "follow_up" to "Follow-up", "branch" to "Branch")
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        caps.forEach { (cap, _) -> SupportTag(provider.cell(cap).support) }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        caps.forEach { (_, name) -> Text(name, fontSize = 9.sp, color = Muted, modifier = Modifier.weight(1f)) }
                    }
                    if (c.auth != AuthStatus.VERIFIED) Text("Sign-in happens on the relay host or the provider's site, never here.", fontSize = 10.sp, color = Muted)
                }
            }
        }
    }
}

@Composable
fun ProfilesScreen() {
    ScreenFrame("Agent profiles", "More") {
        Section("Reusable, project-independent") {
            Sample.profiles.forEach { p ->
                InfoCard {
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text(p.name, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, color = if (p.enabled) Ink else Muted)
                        if (!p.enabled) Tag("disabled", Color(0xFFE8EAF0), Muted)
                        Tag(p.role)
                    }
                    Text(p.description, fontSize = 11.sp, color = Muted)
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        Tag("provider ${p.provider}"); Tag("model ${p.model}"); Tag(p.permissions)
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        Tag("approval ${p.approval.replace('_', ' ')}"); Tag("max ${p.concurrency}"); Tag("${p.timeoutMinutes} min")
                    }
                    Text("Edit · Duplicate · ${if (p.enabled) "Disable" else "Enable"} · Delete", fontSize = 11.sp, color = Accent)
                }
            }
            Text("Automatic routing only picks inside your limits and never skips approval.", fontSize = 10.sp, color = Muted)
        }
    }
}

@Composable
fun ConversationsScreen() {
    ScreenFrame("Cloud conversations", "More") {
        Section("Import by identifier") {
            SelectorField("Codex thread UUID or Claude session ID / claude.ai/code URL", "https://claude.ai/code/session_01AB…",
                modifier = Modifier.fillMaxWidth())
            Text("Import only records the reference. It is unverified and unbound until you choose a project.", fontSize = 10.sp, color = Muted)
        }
        Section("Saved conversations") {
            Sample.conversations.values.forEach { c ->
                val bad = !c.state.sendable
                InfoCard {
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text(c.title, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, color = if (bad) Muted else Ink)
                        Tag(c.state.label, if (bad) Color(0xFFF8DADA) else if (c.state.name == "UNVERIFIED") Color(0xFFFFEFC7) else Color(0xFFD9F2D9),
                            if (bad) Color(0xFF8C1D1D) else Ink)
                    }
                    val project = c.projectId?.let { if (it == "proj-demo") "Example demo" else "Example docs" } ?: "Not bound to a project"
                    Text("${Sample.providers.getValue(c.provider).displayName} · $project · ${c.origin}", fontSize = 11.sp, color = Muted)
                    val open = if (c.provider == "claude_followup") "Open in claude.ai" else "Open in Codex (link format unknown)"
                    val actions = when {
                        bad -> "Cannot receive instructions"
                        c.projectId == null -> "Bind to a project first · Rename · Folder · $open"
                        c.projectId != "proj-demo" -> "Belongs to another project · Rename · Folder · $open"
                        else -> "Use · Rename · Folder · $open"
                    }
                    Text(actions, fontSize = 11.sp, color = if (bad) Muted else Accent)
                }
            }
        }
    }
}

@Composable
fun NavigationScreen() {
    ScreenFrame("More", "More") {
        Section("Sections") {
            listOf("Chats", "Projects", "Agent profiles", "Connections", "Cloud conversations", "Tasks", "Approvals", "Settings").forEach {
                InfoCard { Text(it, fontSize = 14.sp) }
            }
        }
    }
}
