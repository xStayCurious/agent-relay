package org.agentrelay.proto

enum class Mode(val label: String, val hint: String) {
    AUTOMATIC("Automatic", "The manager picks provider, model and effort inside your limits."),
    MANUAL("Manual", "The manager proposes. You override each task before approving."),
    DIRECT("Direct", "Talk to one provider and model. No manager."),
    EXISTING("Existing", "Continue a provider-side conversation with its own context."),
}

data class Selections(
    val profileId: String? = null, val connectionId: String? = null, val model: String? = null,
    val effort: String? = null, val conversationId: String? = null,
)

data class ComposerState(val mode: Mode, val projectId: String, val sel: Selections = Selections(), val advanced: Boolean = false)

private val PICKS = mapOf(
    Mode.AUTOMATIC to setOf("profile"), Mode.MANUAL to setOf("profile"),
    Mode.DIRECT to setOf("profile", "connection", "model", "effort"), Mode.EXISTING to setOf("conversation", "effort"),
)

/** Switching keeps the chat and the project. Selections the new mode cannot honor are cleared and reported. */
fun ComposerState.switchMode(next: Mode): Pair<ComposerState, List<String>> {
    val keep = PICKS.getValue(next)
    val notices = mutableListOf<String>()
    fun <T> clearIf(value: T?, name: String): T? =
        if (value != null && name !in keep) { notices += "Cleared $name: not chosen directly in ${next.label.lowercase()} mode"; null } else value
    val s = sel.copy(
        profileId = clearIf(sel.profileId, "profile"), connectionId = clearIf(sel.connectionId, "connection"),
        model = clearIf(sel.model, "model"), effort = clearIf(sel.effort, "effort"),
        conversationId = clearIf(sel.conversationId, "conversation"),
    )
    return copy(mode = next, sel = s) to notices
}

/** Choosing a model re-validates effort. The model is never changed on the owner's behalf. */
fun ComposerState.withModel(model: String, catalog: List<ModelEntry>): Pair<ComposerState, List<String>> {
    val entry = catalog.firstOrNull { it.id == model }
    val notices = mutableListOf<String>()
    var effort = sel.effort
    if (effort != null && (entry == null || effort !in entry.efforts)) {
        notices += "Effort \"$effort\" is not offered by $model and was cleared"
        effort = null
    }
    return copy(sel = sel.copy(model = model, effort = effort)) to notices
}

data class ComposerView(
    val modelControl: ControlState, val effortControl: ControlState, val effortOptions: List<String>,
    val blockers: List<String>, val notes: List<String>,
)

fun composerView(
    state: ComposerState, providers: Map<String, Provider>, connections: Map<String, Connection>,
    catalogs: Map<String, List<ModelEntry>>, conversations: Map<String, Conversation>,
): ComposerView {
    val blockers = mutableListOf<String>()
    val notes = mutableListOf<String>(state.mode.hint)
    val off = ControlState(false, Support.UNKNOWN, "")
    var model = off
    var effort = off
    var options = emptyList<String>()
    when (state.mode) {
        Mode.AUTOMATIC, Mode.MANUAL -> {
            model = ControlState(false, Support.DOCUMENTED, "Chosen by the manager or per task on the plan")
            effort = model
        }
        Mode.DIRECT -> {
            val connection = state.sel.connectionId?.let { connections[it] }
            if (connection == null) blockers += "Choose a connection" else {
                val provider = providers.getValue(connection.provider)
                model = provider.controlState("set_model_on_start", provider.gates.toSet())
                effort = provider.controlState("set_effort_on_start", provider.gates.toSet())
                val catalog = catalogs[connection.id].orEmpty()
                if (state.sel.model == null) blockers += "Choose a model" else when (
                    val r = catalog.resolve(state.sel.model, state.sel.effort, allowUnverified = true)
                ) {
                    is Resolution.UnknownModel -> blockers += "Model is not in this connection's catalog"
                    is Resolution.Unavailable -> blockers += "Model is unavailable on this connection. Choose another: " + r.alternatives.joinToString(", ").ifEmpty { "none" }
                    is Resolution.EffortUnsupported -> blockers += r.reason
                    is Resolution.Ok -> Unit
                }
                if (state.sel.effort != null && !effort.enabled) blockers += "This provider cannot take an effort per task: ${effort.reason}"
                options = catalog.firstOrNull { it.id == state.sel.model }?.efforts.orEmpty()
            }
        }
        Mode.EXISTING -> {
            model = ControlState(false, Support.DOCUMENTED, "Inherited from the conversation")
            effort = model
            val conversation = state.sel.conversationId?.let { conversations[it] }
            when {
                conversation == null -> blockers += "Choose a conversation"
                conversation.projectId == null -> blockers += "Bind this conversation to a project first"
                conversation.projectId != state.projectId -> blockers += "This conversation belongs to a different project"
                !conversation.state.sendable -> blockers += "The conversation is ${conversation.state.label.lowercase()}"
                conversation.state == ConversationState.UNVERIFIED -> notes += "Not yet verified with the provider"
            }
        }
    }
    return ComposerView(model, effort, options, blockers, notes)
}
