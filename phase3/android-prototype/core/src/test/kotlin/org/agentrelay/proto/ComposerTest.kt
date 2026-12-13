package org.agentrelay.proto

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class ComposerTest {
    private val p = Sample.providers
    private val view = { s: ComposerState -> composerView(s, p, Sample.connections, Sample.catalogs, Sample.conversations) }
    private val base = ComposerState(Mode.DIRECT, "proj-demo", Selections(connectionId = "conn-codex", model = "model-standard"))

    @Test fun modeSwitchKeepsTheProjectAndReportsClearedSelections() {
        val full = base.copy(sel = base.sel.copy(profileId = "pr-lead", effort = "high"))
        val (auto, notices) = full.switchMode(Mode.AUTOMATIC)
        assertEquals("proj-demo", auto.projectId)
        assertEquals("pr-lead", auto.sel.profileId)
        assertNull(auto.sel.connectionId); assertNull(auto.sel.model); assertNull(auto.sel.effort)
        assertEquals(3, notices.size)
        for (mode in Mode.entries) assertEquals("proj-demo", full.switchMode(mode).first.projectId)
    }

    @Test fun effortIsDisabledWithItsReasonWhereTheProviderCannotTakeOne() {
        val v = view(base)
        assertFalse(v.effortControl.enabled)
        assertEquals(Support.UNSUPPORTED, v.effortControl.support)
        assertTrue(v.effortControl.reason.isNotEmpty())
        assertTrue(v.blockers.isEmpty())
        val withEffort = view(base.copy(sel = base.sel.copy(effort = "high")))
        assertTrue(withEffort.blockers.any { "cannot take an effort" in it })
    }

    @Test fun changingModelRevalidatesEffortButNeverChangesTheModel() {
        val catalog = Sample.catalogs.getValue("conn-codex")
        val (next, notices) = base.copy(sel = base.sel.copy(effort = "medium")).withModel("model-compact", catalog)
        assertEquals("model-compact", next.sel.model)
        assertNull(next.sel.effort)
        assertEquals(1, notices.size)
        val (kept, none) = base.copy(sel = base.sel.copy(effort = "high")).withModel("model-standard", catalog)
        assertEquals("high", kept.sel.effort); assertTrue(none.isEmpty())
    }

    @Test fun unavailableUnknownAndMissingModelsBlockSendingAndAreNeverReplaced() {
        val gone = view(base.copy(sel = base.sel.copy(model = "model-retired")))
        assertTrue(gone.blockers.single().startsWith("Model is unavailable"))
        assertTrue("model-standard" in gone.blockers.single() && "model-retired" !in gone.blockers.single().substringAfter("Choose another:"))
        assertTrue(view(base.copy(sel = base.sel.copy(model = "nope"))).blockers.single().contains("not in this connection's catalog"))
        assertEquals(listOf("Choose a model"), view(base.copy(sel = base.sel.copy(model = null))).blockers)
        assertEquals(listOf("Choose a connection"), view(ComposerState(Mode.DIRECT, "proj-demo")).blockers)
    }

    @Test fun existingConversationRulesCoverCrossProjectStaleAndUnboundSelections() {
        fun with(id: String) = ComposerState(Mode.EXISTING, "proj-demo", Selections(conversationId = id))
        assertTrue(view(with("cv-1")).blockers.isEmpty())
        assertEquals(listOf("This conversation belongs to a different project"), view(with("cv-4")).blockers)
        assertEquals(listOf("The conversation is archived"), view(with("cv-3")).blockers)
        assertEquals(listOf("The conversation is inaccessible"), view(with("cv-5")).blockers)
        assertEquals(listOf("Bind this conversation to a project first"), view(with("cv-2")).blockers)
        assertEquals(listOf("Choose a conversation"), view(ComposerState(Mode.EXISTING, "proj-demo")).blockers)
        assertFalse(view(with("cv-1")).modelControl.enabled)
    }

    @Test fun orchestrationModesOfferNoManualModelControlsOnTheComposer() {
        for (mode in listOf(Mode.AUTOMATIC, Mode.MANUAL)) {
            val v = view(ComposerState(mode, "proj-demo"))
            assertFalse(v.modelControl.enabled); assertTrue(v.blockers.isEmpty())
        }
    }

    @Test fun samplePlanContainsAnUnavailableModelSoTheApproveButtonStaysDisabled() {
        val catalog = Sample.catalogs.getValue("conn-codex")
        val bad = Sample.plan.filter { it.model != null && it.connectionId == "conn-codex" }
            .filter { catalog.resolve(it.model!!, it.effort, allowUnverified = false) !is Resolution.Ok }
        assertEquals(listOf("t2"), bad.map { it.id })
    }
}
