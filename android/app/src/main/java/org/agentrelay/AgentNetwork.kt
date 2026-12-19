package org.agentrelay

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject

private fun networkLevels(agents: List<Agent>, collapsed: Set<String>): Map<Int, List<Agent>> {
    val byId = agents.associateBy { it.id }
    return agents.mapNotNull { agent ->
        var depth = 0
        var parent = agent.parent
        val visited = mutableSetOf(agent.id)
        while (parent != null && parent in byId && visited.add(parent)) {
            if (parent in collapsed) return@mapNotNull null
            depth++
            parent = byId[parent]?.parent
        }
        depth to agent
    }.groupBy({ it.first }, { it.second })
}

@Composable
internal fun AgentNetwork(project: JSONObject, agents: List<Agent>, snapshot: JSONObject?, inspect: (Agent) -> Unit, modifier: Modifier = Modifier) {
    val p = palette
    val tasks = project.optJSONArray("tasks").objs().associateBy { it.str("id") }
    var zoom by rememberSaveable { mutableFloatStateOf(1f) }
    var collapsedIds by rememberSaveable { mutableStateOf(emptyList<String>()) }
    val levels = networkLevels(agents, collapsedIds.toSet())
    val maxColumns = levels.values.maxOfOrNull { it.size } ?: 0
    val nodes = levels.flatMap { (depth, row) -> row.mapIndexed { i, a ->
        a to Offset(i + (maxColumns - row.size) / 2f, depth.toFloat())
    } }.toMap()
    val locations = nodes.entries.associate { it.key.id to it.value }
    val assigned = nodes.keys.filter { it.current && it.task != null }.groupBy { it.task }
    val tile = 184.dp * zoom
    val height = 112.dp * zoom
    val horizontal = rememberScrollState()
    val vertical = rememberScrollState()
    Column(modifier, verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            QuietButton("Zoom out", enabled = zoom > 0.65f) { zoom = (zoom - 0.18f).coerceAtLeast(0.65f) }
            QuietButton("Zoom in", enabled = zoom < 1.4f) { zoom = (zoom + 0.18f).coerceAtMost(1.4f) }
            QuietButton("Reset") { zoom = 1f; collapsedIds = emptyList() }
        }
        if (agents.isEmpty()) {
            Text("No agent sessions recorded yet.", color = p.muted, style = MaterialTheme.typography.bodySmall)
            return@Column
        }
        Text("Solid: delegation  ·  Dashed: dependency  ·  Purple: replacement", style = MaterialTheme.typography.labelSmall, color = p.muted)
        BoxWithConstraints(Modifier.fillMaxWidth().weight(1f).border(1.dp, p.border, RoundedCornerShape(8.dp))) {
            val canvasWidth = maxOf(maxWidth, tile * maxColumns)
            val xInset = (canvasWidth - tile * maxColumns) / 2
            Box(Modifier.fillMaxSize().horizontalScroll(horizontal).verticalScroll(vertical)) {
                Box(Modifier.width(canvasWidth).height(height * ((levels.keys.maxOrNull() ?: 0) + 1))) {
                    val roleColor = roleColor("manager")
                    Canvas(Modifier.matchParentSize()) {
                        fun anchor(point: Offset, bottom: Boolean) = Offset(
                            xInset.toPx() + tile.toPx() * (point.x + 0.5f),
                            height.toPx() * (point.y + if (bottom) 0.84f else 0.12f),
                        )
                        snapshot?.optJSONArray("edges").objs().forEach { edge ->
                            val from = locations[edge.str("from")]
                            val to = locations[edge.str("to")]
                            if (from != null && to != null) {
                                val delegated = edge.str("kind") == "delegated"
                                drawLine(if (delegated) p.accent else roleColor, anchor(from, true), anchor(to, false),
                                    strokeWidth = 1.5.dp.toPx())
                            }
                        }
                        nodes.forEach { (a, point) ->
                            if (snapshot == null) locations[a.parent]?.let { parent ->
                                drawLine(p.accent, anchor(parent, true), anchor(point, false), strokeWidth = 1.5.dp.toPx())
                            }
                            if (a.current) tasks[a.task]?.optJSONArray("depends_on").strs().forEach { task ->
                                val dependency = assigned[task]?.singleOrNull()?.let { locations[it.id] }
                                if (dependency != null) drawLine(p.warning, anchor(dependency, true), anchor(point, true),
                                    strokeWidth = 1.5.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(7f, 5f)))
                            }
                        }
                    }
                    nodes.forEach { (a, point) ->
                        val shape = RoundedCornerShape(8.dp)
                        val color = when (a.tone) {
                            Tone.Active -> p.accent
                            Tone.Blocked -> p.danger
                            Tone.Waiting -> p.warning
                            Tone.Done -> p.success
                            Tone.Idle -> p.muted
                            Tone.Ci, Tone.Auto -> p.info
                        }
                        val children = agents.count { it.parent == a.id }
                        Column(
                            Modifier.offset(xInset + tile * point.x + 8.dp * zoom, height * (point.y + 0.12f))
                                .width(tile - 16.dp * zoom).height(height * 0.72f)
                                .background(p.raised, shape).border(1.dp, color, shape)
                                .clickable(onClickLabel = "Inspect agent") { inspect(a) }.padding(6.dp * zoom),
                            verticalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(Roles.label(a.role) + " · " + Providers.label(a.provider), color = p.text,
                                fontSize = (12 * zoom).sp)
                            Text(tasks[a.task]?.let(::taskTitle) ?: toneLabel(a.tone), color = p.muted,
                                fontSize = (11 * zoom).sp, maxLines = 2, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                Text(toneLabel(a.tone), color = color, fontSize = (10 * zoom).sp)
                                if (children > 0) Text(if (a.id in collapsedIds) "+ $children" else "− $children",
                                    color = p.accent, fontSize = (11 * zoom).sp,
                                    modifier = Modifier.clickable(onClickLabel = if (a.id in collapsedIds) "Expand branch" else "Collapse branch") {
                                        collapsedIds = if (a.id in collapsedIds) collapsedIds - a.id else collapsedIds + a.id
                                    })
                            }
                        }
                    }
                }
            }
        }
    }
}
