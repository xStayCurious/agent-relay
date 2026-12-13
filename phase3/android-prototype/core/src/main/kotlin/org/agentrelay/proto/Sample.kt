package org.agentrelay.proto

/** Mock data for the prototype. Model names are placeholders: real catalogs come from discovery or owner entry. */
object Sample {
    val providers = Matrix.load()

    val project = Project("proj-demo", "Example demo", listOf("example/demo"))
    val otherProject = Project("proj-other", "Example docs", listOf("example/docs"))

    val codexWorker = Connection(
        "conn-codex", "Codex worker (Pi)", "codex_cloud", Role.WORKER, AuthStatus.VERIFIED, "owner account (label)",
        "2 min ago", listOf(Environment("env-demo", "demo-repo environment")), listOf("example/demo"), "model-standard", null,
    )
    val codexManager = Connection(
        "conn-codex-mgr", "Codex manager (Pi)", "codex_cloud", Role.MANAGER, AuthStatus.VERIFIED, "owner account (label)",
        "2 min ago", emptyList(), emptyList(), "model-standard", "medium",
    )
    val claudeSlots = Connection(
        "conn-claude", "Claude executor slots", "claude_trigger", Role.WORKER, AuthStatus.UNKNOWN, null, null,
        listOf(Environment("slot-fast", "Fast slot", "claude-model-fast", "low"),
            Environment("slot-deep", "Deep slot", "claude-model-deep", "max")),
        listOf("example/demo"), null, null,
    )
    val claudeFollowUp = Connection(
        "conn-claude-fu", "Claude follow-up (not set up)", "claude_followup", Role.WORKER, AuthStatus.NOT_CONFIGURED, null,
        null, emptyList(), emptyList(), null, null,
    )
    val connections = listOf(codexWorker, codexManager, claudeSlots, claudeFollowUp).associateBy { it.id }

    val catalogs = mapOf(
        "conn-codex" to listOf(
            ModelEntry("model-standard", "Standard", Source.DISCOVERED, Availability.AVAILABLE, listOf("low", "medium", "high"), "medium"),
            ModelEntry("model-compact", "Compact", Source.DISCOVERED, Availability.AVAILABLE, listOf("low", "high"), "low"),
            ModelEntry("model-retired", "Retired", Source.DISCOVERED, Availability.UNAVAILABLE, listOf("low"), "low"),
            ModelEntry("owner-added", "Owner-added (manual)", Source.MANUAL, Availability.UNVERIFIED, emptyList(), null),
        ),
    )

    val profiles = listOf(
        Profile("pr-lead", "Lead engineer", "Owns design and integration", true, "auto", "auto", null, "worker", "write_branch", "per_plan", 2, 60),
        Profile("pr-sec", "Independent security reviewer", "Reviews only, never edits", true, "auto", "auto", null, "reviewer", "read_only", "per_task", 1, 30),
        Profile("pr-fix", "Quick bug fixer", "Smallest correct fix", true, "codex_cloud", "model-compact", null, "worker", "propose_changes", "per_task", 3, 15),
        Profile("pr-arch", "Architecture specialist", "Boundaries and risk", false, "auto", "auto", null, "reviewer", "read_only", "per_plan", 1, 45),
    )

    val conversations = listOf(
        Conversation("cv-1", "Fix login redirect", "codex_cloud", "conn-codex", "proj-demo", ConversationState.ACTIVE, "dispatched", "0198c1d2-…", "Sprint 4"),
        Conversation("cv-2", "Imported: auth review", "claude_followup", "conn-claude-fu", null, ConversationState.UNVERIFIED, "imported", "session_01HJ…", "Imported"),
        Conversation("cv-3", "Refactor cache layer", "claude_followup", "conn-claude-fu", "proj-demo", ConversationState.ARCHIVED, "imported", "session_01AB…", "Sprint 3"),
        Conversation("cv-4", "Docs sweep", "codex_cloud", "conn-codex", "proj-other", ConversationState.ACTIVE, "dispatched", "0198c1d2-…", ""),
        Conversation("cv-5", "Old migration", "claude_followup", "conn-claude-fu", "proj-demo", ConversationState.INACCESSIBLE, "imported", "session_01CD…", "Sprint 2"),
    ).associateBy { it.id }

    val plan = listOf(
        PlanTask("t1", "Add input validation", "codex", "conn-codex", "model-standard", null, "env-demo", null,
            mapOf("connection" to "session", "model" to "profile", "environment" to "project")),
        PlanTask("t2", "Review auth changes", "codex", "conn-codex", "model-retired", null, "env-demo", null,
            mapOf("connection" to "session", "model" to "task", "environment" to "project")),
        PlanTask("t3", "Update docs", "claude", "conn-claude", "claude-model-fast", "low", "slot-fast", null,
            mapOf("connection" to "session", "environment" to "task")),
    )
}
