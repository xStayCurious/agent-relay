package org.agentrelay.proto

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertIs
import kotlin.test.assertTrue

private fun fixture(name: String) = File(System.getProperty("fixtures.dir"), name).readText()

private fun JSONObject.stringOrNull(key: String): String? = if (isNull(key)) null else getString(key)

/** The Kotlin logic must agree with the Python reference on every shared vector. */
class ParityTest {
    @Test fun precedenceVectors() {
        val root = JSONObject(fixture("precedence.json"))
        assertEquals(root.getJSONArray("layers_low_to_high").map { it as String }, LAYERS)
        val cases = root.getJSONArray("cases")
        for (i in 0 until cases.length()) {
            val c = cases.getJSONObject(i)
            val layers = c.getJSONObject("layers").let { l ->
                l.keySet().associateWith { name -> l.getJSONObject(name).let { m -> m.keySet().associateWith { m.stringOrNull(it) } } }
            }
            val resolved = resolveLayers(layers)
            val expectedValues = c.getJSONObject("values").let { v -> v.keySet().associateWith { v.getString(it) } }
            val expectedProvenance = c.getJSONObject("provenance").let { v -> v.keySet().associateWith { v.getString(it) } }
            assertEquals(expectedValues, resolved.values, c.getString("name"))
            assertEquals(expectedProvenance, resolved.provenance, c.getString("name"))
        }
        val errors = root.getJSONArray("errors")
        for (i in 0 until errors.length()) {
            val layers = errors.getJSONObject(i).getJSONObject("layers").let { l ->
                l.keySet().associateWith { name -> l.getJSONObject(name).let { m -> m.keySet().associateWith { m.get(it)?.toString() } } }
            }
            assertFailsWith<IllegalArgumentException>(errors.getJSONObject(i).getString("name")) { resolveLayers(layers) }
        }
    }

    @Test fun effortAndModelVectors() {
        val root = JSONObject(fixture("efforts.json"))
        val catalog = root.getJSONArray("catalog").let { a ->
            (0 until a.length()).map { a.getJSONObject(it) }.map {
                ModelEntry(it.getString("id"), it.getString("id"), Source.valueOf(it.getString("source").uppercase()),
                    Availability.valueOf(it.getString("availability").uppercase()),
                    it.getJSONArray("efforts").map { e -> e as String }, it.stringOrNull("default_effort"))
            }
        }
        val cases = root.getJSONArray("cases")
        for (i in 0 until cases.length()) {
            val c = cases.getJSONObject(i)
            val label = "${c.getString("model")}/${c.opt("effort")}/${c.getString("outcome")}"
            val result = catalog.resolve(c.getString("model"), c.stringOrNull("effort"), c.getBoolean("allow_unverified"))
            when (c.getString("outcome")) {
                "ok" -> assertEquals(c.stringOrNull("effective"), assertIs<Resolution.Ok>(result, label).effort, label)
                "unknown_model" -> assertIs<Resolution.UnknownModel>(result, label)
                "unavailable" -> assertIs<Resolution.Unavailable>(result, label)
                "effort_unsupported" -> assertIs<Resolution.EffortUnsupported>(result, label)
                else -> error("unexpected outcome")
            }
        }
    }

    @Test fun referenceVectors() {
        val root = JSONObject(fixture("references.json"))
        fun pairs(key: String): List<Pair<String, String>> = root.getJSONArray(key).let { a ->
            (0 until a.length()).map { a.getJSONArray(it).let { p -> p.getString(0) to p.getString(1) } }
        }
        fun strings(key: String): List<String> = root.getJSONArray(key).map { it as String }
        for ((input, expected) in pairs("claude_ok")) assertEquals(expected, parseClaudeReference(input), input)
        for (input in strings("claude_bad")) assertFailsWith<ImportRejected>(input) { parseClaudeReference(input) }
        for ((input, expected) in pairs("codex_ok")) assertEquals(expected, parseCodexReference(input), input)
        for (input in strings("codex_bad")) assertFailsWith<ImportRejected>(input) { parseCodexReference(input) }
    }

    @Test fun capabilityMatrixIsThePythonExportAndNothingIsLiveVerified() {
        val matrix = Matrix.load()
        assertTrue(matrix.keys.containsAll(listOf("codex_cloud", "claude_trigger", "claude_followup", "codex_local", "claude_local")))
        assertTrue(matrix.values.none { p -> p.cells.values.any { it.support == Support.LIVE_VERIFIED } })
        val codex = matrix.getValue("codex_cloud")
        assertEquals(Support.UNSUPPORTED, codex.cell("set_effort_on_start").support)
        assertEquals(false, codex.controlState("set_effort_on_start", codex.gates.toSet()).enabled)
        val followup = matrix.getValue("claude_followup")
        assertEquals(false, followup.controlState("follow_up").enabled) // gated until the owner decides
        assertEquals(true, followup.controlState("follow_up", followup.gates.toSet()).enabled)
        assertEquals(false, matrix.getValue("codex_local").controlState("follow_up", emptySet()).enabled) // policy
    }
}
