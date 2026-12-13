package org.agentrelay

import org.junit.Assert.*
import org.junit.Test

class RequestIntentTest {
    @Test fun failedTaskRetriesWithoutChangingIdentity() {
        val intent = RequestIntent()
        val id = intent.id
        assertEquals(RequestAction.SEND, intent.action)
        intent.submitted = true
        assertEquals(RequestAction.RESUME, intent.action)
        intent.observe(1)
        intent.advance(2, "running")
        assertEquals(2L, intent.cursor)
        assertEquals(RequestAction.RESUME, intent.action)
        intent.advance(3, "failed")
        assertEquals(RequestAction.RETRY, intent.action)
        intent.observe(2)
        assertEquals(id, intent.id)
        assertEquals(0L, intent.cursor)
        assertEquals(RequestAction.RESUME, intent.action)
        assertNotEquals(id, RequestIntent().id)
    }

    @Test fun validatesRepositoryNames() {
        assertTrue(validProject("X-Stay/Agent_relay.v2"))
        listOf("../..", "a/b.git", "a/b.GIT", "a/é", "a/b\n", "a/b.", "a--b/c", "a/_/x")
            .forEach { assertFalse(it, validProject(it)) }
    }
}

class RequestRestorationTest {
    @Test fun restoresCursorAndSeparatesProviderStatesFromFailure() {
        for (status in listOf("submitted", "unknown", "blocked")) {
            val original = RequestIntent()
            original.submitted = true
            original.observe(1)
            original.advance(2, "running")
            original.advance(3, status)
            val restored = RequestIntent(original.id, original.submitted, original.attempt,
                original.cursor, original.terminal)
            assertEquals(original.id, restored.id)
            assertEquals(3L, restored.cursor)
            assertEquals(status, restored.terminal)
            assertEquals(RequestAction.RESUME, restored.action)
        }
    }
}
