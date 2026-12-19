package org.agentrelay

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import org.json.JSONObject
import java.text.DateFormat
import java.util.Date

/** The relay's own reading of what a project is doing; falls back to the status for older relays. */
internal fun activityTone(pr: JSONObject): Tone = when (pr.optJSONObject("activity")?.strOrNull("kind")) {
    "owner" -> Tone.Waiting
    "blocked" -> Tone.Blocked
    "recovering", "retrying", "queued" -> Tone.Auto
    "ci" -> Tone.Ci
    "agent", "working" -> Tone.Active
    "done" -> Tone.Done
    "paused", "stopped" -> Tone.Idle
    else -> projectTone(pr.str("status"))
}

internal fun clockTime(epochSeconds: Double): String =
    DateFormat.getTimeInstance(DateFormat.SHORT).format(Date((epochSeconds * 1000).toLong()))

/** One line under the status: what is happening, and when the next automatic attempt is due. */
internal fun activityLine(pr: JSONObject): String? {
    val a = pr.optJSONObject("activity") ?: return null
    val next = a.dbl("next_at")?.let { " · next attempt ${clockTime(it)}" }.orEmpty()
    return listOfNotNull(a.strOrNull("detail"), next.ifBlank { null }).joinToString("").ifBlank { null }
}

/** Where the project's time went. Development time is what the time budget counts. */
@Composable
internal fun TimeBreakdown(pr: JSONObject) {
    val p = palette
    val t = pr.optJSONObject("timing") ?: return
    val budgets = t.optJSONObject("budgets")
    val dev = t.optDouble("development")
    val agent = t.optDouble("agent_execution")
    SectionLabel("Time")
    budgets?.dbl("development_hours")?.let { h ->
        LimitBar("Development", "${duration(dev)} of ${h.trimZeros()} h", (dev / (h * 3600)).toFloat())
    }
    budgets?.dbl("agent_minutes")?.let { m ->
        LimitBar("Agent execution", "${duration(agent)} of ${m.trimZeros()} min", (agent / (m * 60)).toFloat())
    } ?: KeyValue("Agent execution", duration(agent) + " (no budget)")
    KeyValue("Waiting for CI", duration(t.optDouble("ci")))
    KeyValue("Relay orchestration", duration(t.optDouble("orchestration")))
    KeyValue("Waiting for you", duration(t.optDouble("owner")))
    KeyValue("Paused", duration(t.optDouble("paused")))
    val recovery = t.optDouble("recovery") + t.optDouble("provider_queue")
    if (recovery > 0) KeyValue("Recovery and queueing", duration(recovery))
    KeyValue("Lifetime", duration(t.optDouble("lifetime")) +
        (t.optDouble("untracked").takeIf { it > 0 }?.let { " (${duration(it)} before time tracking)" } ?: ""))
    Text("Paused time, time waiting for you, and recovery do not count toward the development budget.",
        style = MaterialTheme.typography.labelSmall, color = p.faint)
}

private fun Double.trimZeros() = if (this % 1.0 == 0.0) toInt().toString() else toString()

@Composable
private fun LimitBar(label: String, value: String, fraction: Float) {
    val p = palette
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Row {
            Text(label, style = MaterialTheme.typography.labelMedium, color = p.muted, modifier = Modifier.weight(1f))
            Text(value, style = MaterialTheme.typography.labelMedium, color = if (fraction >= 1f) p.danger else p.text)
        }
        LinearProgressIndicator(progress = { fraction.coerceIn(0f, 1f) }, modifier = Modifier.fillMaxWidth(),
            color = if (fraction >= 0.9f) p.warning else p.accent, trackColor = p.raised)
    }
}
