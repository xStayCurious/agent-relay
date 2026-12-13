package org.agentrelay.proto

enum class Role { MANAGER, WORKER, BOTH }
enum class AuthStatus(val label: String) {
    NOT_CONFIGURED("Not configured"), NEEDS_LOGIN("Needs sign-in"), VERIFIED("Verified"), EXPIRED("Expired"), UNKNOWN("Unknown")
}

/** A connection profile describes an account on the relay host. It never holds a credential. */
data class Environment(val id: String, val name: String, val declaredModel: String? = null, val declaredEffort: String? = null)

data class Connection(
    val id: String, val name: String, val provider: String, val role: Role, val auth: AuthStatus,
    val identity: String?, val lastConnected: String?, val environments: List<Environment>,
    val repositories: List<String>, val defaultModel: String?, val defaultEffort: String?,
)

enum class ConversationState(val label: String, val sendable: Boolean) {
    UNVERIFIED("Unverified", true), ACTIVE("Active", true), STALE("Stale", false), ARCHIVED("Archived", false),
    EXPIRED("Expired", false), INACCESSIBLE("Inaccessible", false), DELETED("Deleted", false)
}

data class Conversation(
    val id: String, val title: String, val provider: String, val connectionId: String, val projectId: String?,
    val state: ConversationState, val origin: String, val ref: String?, val folder: String = "",
)

data class Profile(
    val id: String, val name: String, val description: String, val enabled: Boolean, val provider: String,
    val model: String, val effort: String?, val role: String, val permissions: String, val approval: String,
    val concurrency: Int, val timeoutMinutes: Int,
)

data class Project(val id: String, val name: String, val repositories: List<String>)

data class PlanTask(
    val id: String, val objective: String, val agent: String, val connectionId: String, val model: String?,
    val effort: String?, val environment: String?, val conversationId: String?, val sources: Map<String, String>,
)
