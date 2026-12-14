package org.agentrelay

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** One chat entry. role: user | agent | note. Status (user messages): sending, processing, completed, queued, failed, unknown. */
internal data class Msg(
    val id: String,
    val role: String,
    val text: String,
    val status: String = "",
    val requestId: String = "",
    val sess: String? = null,
    val model: String? = null,
    val error: String = "",
    val url: String = "",
    val at: Long = 0L,
)

internal data class Convo(
    val id: String,
    val title: String,
    val customTitle: Boolean,
    val profile: String,
    val provider: String,
    val session: String?,
    val model: String?,
    val updated: Long,
    val messages: List<Msg>,
    val pinned: Boolean = false,
    val archived: Boolean = false,
    val unread: Boolean = false,
    /** Native provider link the owner imported or the relay reported, if any. */
    val link: String? = null,
)

internal data class Saved(val current: String?, val hidden: Set<String>, val convos: List<Convo>)

internal fun JSONObject.str(key: String): String = if (isNull(key)) "" else optString(key)
internal fun JSONObject.strOrNull(key: String): String? = str(key).ifBlank { null }

private fun Msg.toJson() = JSONObject().put("id", id).put("role", role).put("text", text).put("status", status)
    .put("requestId", requestId).put("sess", sess ?: JSONObject.NULL).put("model", model ?: JSONObject.NULL)
    .put("error", error).put("url", url).put("at", at)

private fun msgOf(o: JSONObject) = Msg(
    o.getString("id"), o.str("role"), o.str("text"), o.str("status"), o.str("requestId"),
    o.strOrNull("sess"), o.strOrNull("model"), o.str("error"), o.str("url"), o.optLong("at"),
)

private fun Convo.toJson() = JSONObject().put("id", id).put("title", title).put("customTitle", customTitle)
    .put("profile", profile).put("provider", provider).put("session", session ?: JSONObject.NULL)
    .put("model", model ?: JSONObject.NULL).put("updated", updated)
    .put("pinned", pinned).put("archived", archived).put("unread", unread).put("link", link ?: JSONObject.NULL)
    .put("messages", JSONArray().also { a -> messages.forEach { a.put(it.toJson()) } })

private fun convoOf(o: JSONObject): Convo {
    val arr = o.optJSONArray("messages") ?: JSONArray()
    return Convo(
        o.getString("id"), o.str("title"), o.optBoolean("customTitle"), o.str("profile"), o.str("provider"),
        o.strOrNull("session"), o.strOrNull("model"), o.optLong("updated"),
        (0 until arr.length()).map { msgOf(arr.getJSONObject(it)) },
        o.optBoolean("pinned"), o.optBoolean("archived"), o.optBoolean("unread"), o.strOrNull("link"),
    )
}

/** Local persistent chat history: one JSON file in the app's private storage. */
internal class WorkspaceStore(context: Context) {
    private val file = File(context.filesDir, "workspace.json")

    fun load(): Saved = runCatching {
        val o = JSONObject(file.readText())
        val convos = o.optJSONArray("convos") ?: JSONArray()
        val hidden = o.optJSONArray("hidden") ?: JSONArray()
        Saved(
            o.strOrNull("current"),
            (0 until hidden.length()).map { hidden.getString(it) }.toSet(),
            (0 until convos.length()).map { convoOf(convos.getJSONObject(it)) },
        )
    }.getOrDefault(Saved(null, emptySet(), emptyList()))

    fun save(saved: Saved) {
        val json = JSONObject().put("current", saved.current ?: JSONObject.NULL)
            .put("hidden", JSONArray(saved.hidden.toList()))
            .put("convos", JSONArray().also { a -> saved.convos.forEach { a.put(it.toJson()) } })
        val tmp = File(file.path + ".tmp")
        tmp.writeText(json.toString())
        tmp.renameTo(file)
    }
}
