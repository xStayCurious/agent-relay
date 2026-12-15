package org.agentrelay

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import org.json.JSONObject

/** The relay's read-only check of an existing repository: problems with the failed operation and the fix,
 *  then identity, default branch, build and the CI workflow it gates on. */
@Composable
internal fun RepositoryCheckView(report: JSONObject) {
    val p = palette
    var showWorkflow by remember { mutableStateOf(false) }
    val problems = report.optJSONArray("problems").objs()
    val ok = report.optBoolean("ok")
    SectionLabel("Repository check")
    Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
        Pill(if (ok) "Compatible" else "Needs attention", if (ok) p.success else p.danger, filled = true)
        report.strOrNull("full_name")?.let { Pill(it, p.muted) }
        if (report.has("private") && !report.isNull("private")) Pill(if (report.optBoolean("private")) "Private" else "Public", p.muted)
    }
    problems.forEach { pr ->
        Text(pr.str("message"), style = MaterialTheme.typography.bodySmall, color = if (pr.optBoolean("blocking")) p.danger else p.warning)
        Text("Failed operation: " + pr.str("operation"), style = MaterialTheme.typography.labelSmall.copy(fontFamily = Mono), color = p.faint)
        if (pr.str("fix").isNotBlank()) Text(pr.str("fix"), style = MaterialTheme.typography.labelSmall, color = p.muted)
    }
    report.strOrNull("login")?.let { KeyValue("Token account", it, mono = true) }
    report.strOrNull("default_branch")?.let { KeyValue("Default branch", it, mono = true) }
    report.optJSONObject("permissions")?.let { perms ->
        KeyValue("Account role", when {
            perms.optBoolean("admin") -> "admin"; perms.optBoolean("push") -> "write"; perms.optBoolean("pull") -> "read"; else -> "none"
        })
    }
    report.strOrNull("build")?.let { build ->
        KeyValue("Build", build + report.optJSONArray("markers").strs().takeIf { it.isNotEmpty() }?.let { " · " + it.joinToString(", ") }.orEmpty())
    }
    if (report.optInt("files") > 0) KeyValue("Files", "${report.optInt("files")} · " + report.optJSONArray("top").strs().take(12).joinToString(" "))
    val workflows = report.optJSONArray("workflows").objs()
    if (workflows.isNotEmpty() || report.has("workflow")) {
        KeyValue("CI gate", report.strOrNull("workflow") ?: "none found", if (report.strOrNull("workflow") != null) p.text else p.warning, mono = true)
        workflows.forEach { w ->
            Text("${if (w.optBoolean("eligible")) "✓" else "–"} ${w.str("path").removePrefix(".github/workflows/")}: ${w.str("reason")}",
                style = MaterialTheme.typography.labelSmall, color = if (w.optBoolean("eligible")) p.muted else p.faint)
        }
    }
    report.optJSONArray("warnings").strs().forEach { Text(it, style = MaterialTheme.typography.labelSmall, color = p.warning) }
    report.optJSONObject("suggested_workflow")?.let { s ->
        Text("Suggested ${s.str("path")}: ${s.str("summary")}.", style = MaterialTheme.typography.labelSmall, color = p.muted)
        if (s.strOrNull("content") != null) {
            QuietButton(if (showWorkflow) "Hide workflow" else "Show workflow") { showWorkflow = !showWorkflow }
            if (showWorkflow) Text(s.str("content"), style = MaterialTheme.typography.labelSmall.copy(fontFamily = Mono),
                color = p.muted, modifier = Modifier.horizontalScroll(rememberScrollState()))
        }
    }
}

/** What each role will request and what the provider's own list says that resolves to, before any turn runs. */
@Composable
internal fun EffectiveAgentsView(agents: JSONObject?, note: String) {
    val p = palette
    SectionLabel("Effective agents")
    if (agents == null) {
        Text(note.ifBlank { "Loading…" }, style = MaterialTheme.typography.labelSmall, color = p.faint)
        return
    }
    Roles.all.forEach { role ->
        val seat = agents.optJSONObject(role) ?: return@forEach
        val provider = seat.str("provider")
        val requested = seat.strOrNull("model")
        val expected = seat.strOrNull("expected_model")
        val effort = seat.strOrNull("effort")
        KeyValue(Roles.label(role), listOfNotNull(
            Providers.label(provider),
            (requested ?: "default") + (expected?.takeIf { it != requested }?.let { " → $it" } ?: if (expected == null && requested == null) " (resolves at first turn)" else ""),
            effort?.let { if (seat.optBoolean("effort_applied")) "$it effort" else "effort not applied" },
        ).joinToString(" · "), mono = true)
    }
    Text("“→” is what the provider's own model list says the request resolves to on this relay's account. A default can be a larger model: set an explicit model to control usage.",
        style = MaterialTheme.typography.labelSmall, color = p.faint)
}
