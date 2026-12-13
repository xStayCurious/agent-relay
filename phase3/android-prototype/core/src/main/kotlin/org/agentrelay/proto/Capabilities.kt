package org.agentrelay.proto

import org.json.JSONObject

/** Evidence class of a capability. Nothing is live-account verified yet. */
enum class Support(val key: String) {
    DOCUMENTED("documented"), LOCALLY_VERIFIED("locally_verified"), LIVE_VERIFIED("live_verified"),
    UNSUPPORTED("unsupported"), UNKNOWN("unknown");

    val available: Boolean get() = this == DOCUMENTED || this == LOCALLY_VERIFIED || this == LIVE_VERIFIED

    companion object {
        fun of(key: String): Support = entries.first { it.key == key }
    }
}

data class Cell(val support: Support, val note: String)

data class Provider(
    val kind: String, val displayName: String, val relayLoginRequired: Boolean, val policyDisabled: String,
    val gates: List<String>, val cells: Map<String, Cell>,
) {
    fun cell(capability: String): Cell = cells[capability] ?: Cell(Support.UNKNOWN, "Not researched")
}

/** What a control may do. A control the provider cannot honor is shown disabled with its class and reason. */
data class ControlState(val enabled: Boolean, val support: Support, val reason: String)

fun Provider.controlState(capability: String, gatesCleared: Set<String> = emptySet()): ControlState {
    val cell = cell(capability)
    if (policyDisabled.isNotEmpty()) return ControlState(false, cell.support, "Disabled by policy: $policyDisabled")
    if (!cell.support.available) return ControlState(false, cell.support, cell.note.ifEmpty { cell.support.key })
    val missing = gates.filter { it !in gatesCleared }
    if (missing.isNotEmpty()) return ControlState(false, cell.support, "Gated: " + missing.joinToString(", "))
    return ControlState(true, cell.support, cell.note)
}

object Matrix {
    fun load(): Map<String, Provider> =
        parse(Matrix::class.java.getResourceAsStream("/capabilities.json")!!.bufferedReader().readText())

    fun parse(json: String): Map<String, Provider> {
        val root = JSONObject(json)
        return root.keySet().sorted().associateWith { kind ->
            val p = root.getJSONObject(kind)
            val cells = p.getJSONObject("cells")
            Provider(
                kind, p.getString("display_name"), p.getBoolean("relay_login_required"),
                p.getString("policy_disabled"), p.getJSONArray("gates").map { it as String },
                cells.keySet().associateWith {
                    Cell(Support.of(cells.getJSONObject(it).getString("support")), cells.getJSONObject(it).getString("note"))
                },
            )
        }
    }
}
