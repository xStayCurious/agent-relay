package org.agentrelay.proto

enum class Source { DISCOVERED, MANUAL }
enum class Availability { AVAILABLE, UNAVAILABLE, UNVERIFIED }

data class ModelEntry(
    val id: String, val displayName: String, val source: Source, val availability: Availability,
    val efforts: List<String>, val defaultEffort: String?,
)

sealed interface Resolution {
    data class Ok(val effort: String?) : Resolution
    data object UnknownModel : Resolution
    data class Unavailable(val alternatives: List<String>) : Resolution
    data class EffortUnsupported(val reason: String) : Resolution
}

private val EFFORT = Regex("[a-z0-9][a-z0-9_-]{0,31}")

/** An unsupported effort is an error. The provider might silently downgrade it, so it is never sent. */
fun List<ModelEntry>.resolve(model: String, effort: String?, allowUnverified: Boolean): Resolution {
    val entry = firstOrNull { it.id == model } ?: return Resolution.UnknownModel
    val others = filter { it.availability == Availability.AVAILABLE && it.id != entry.id }.map { it.id }
    if (entry.availability == Availability.UNAVAILABLE) return Resolution.Unavailable(others)
    if (entry.availability == Availability.UNVERIFIED && !allowUnverified) return Resolution.Unavailable(others)
    if (effort == null) return Resolution.Ok(entry.defaultEffort)
    if (!EFFORT.matches(effort)) return Resolution.EffortUnsupported("Invalid effort level")
    if (entry.efforts.isEmpty()) return Resolution.EffortUnsupported("${entry.id} does not expose reasoning effort")
    if (effort !in entry.efforts) {
        return Resolution.EffortUnsupported("$effort is not supported by ${entry.id}; supported: " + entry.efforts.joinToString(", "))
    }
    return Resolution.Ok(effort)
}
