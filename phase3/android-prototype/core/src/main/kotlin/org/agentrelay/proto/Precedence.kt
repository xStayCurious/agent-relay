package org.agentrelay.proto

/** Lowest to highest priority. Owner policy is a filter applied afterwards, not a layer. */
val LAYERS = listOf("account", "project", "profile", "session", "task")
val FIELDS = setOf("connection_id", "provider", "model", "effort", "environment_id", "conversation_id", "permissions")

data class Resolved(val values: Map<String, String>, val provenance: Map<String, String>)

/** Per field, later layers win and null means unset. Provenance names the layer that supplied each field. */
fun resolveLayers(layers: Map<String, Map<String, String?>>): Resolved {
    require(layers.keys.all { it in LAYERS }) { "Unknown layer" }
    val values = linkedMapOf<String, String>()
    val provenance = linkedMapOf<String, String>()
    for (name in LAYERS) {
        for ((key, value) in layers[name].orEmpty()) {
            require(key in FIELDS) { "Unknown configuration field $key" }
            if (value != null) {
                values[key] = value
                provenance[key] = name
            }
        }
    }
    return Resolved(values, provenance)
}
