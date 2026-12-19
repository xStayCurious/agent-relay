package org.agentrelay

import android.content.Context
import androidx.compose.runtime.*
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.URI
import java.util.UUID

internal class ProfileInfo(
    val id: String,
    val name: String,
    val provider: String,
    val environment: String,
    val models: List<String>,
    val sessions: List<String>,
    val instructions: String,
    val defaultModel: String,
)

internal data class Draft(
    val id: String = "",
    val name: String = "",
    val provider: String = "codex",
    val environment: String = "",
    val models: String = "",
    val defaultModel: String = "",
    val instructions: String = "",
    val sessions: List<String> = emptyList(),
    val isNew: Boolean = true,
)

private val HOST = Regex("[a-zA-Z0-9-]+[.][a-zA-Z0-9-]+[.]ts[.]net")
private val KEY = Regex("[a-f0-9]{64}")

private fun JSONArray?.strings(): List<String> =
    if (this == null) emptyList() else (0 until length()).map { optString(it) }.filter { it.isNotBlank() }

private fun profileOf(o: JSONObject) = ProfileInfo(
    o.str("id"), o.str("name").ifBlank { o.str("id") }, o.str("provider"), o.str("environment"),
    o.optJSONArray("models").strings(), o.optJSONArray("sessions").strings(), o.str("instructions"), o.str("default_model"),
)

internal fun providerLabel(provider: String) = if (provider == "claude") "Claude" else "Codex"

internal fun describe(e: Throwable): String = when (e) {
    is RelayHttpError -> e.message ?: "Relay returned HTTP ${e.status}."
    is IOException -> "Cannot reach the relay: ${e.message ?: e.javaClass.simpleName}"
    else -> e.message ?: e.javaClass.simpleName
}

internal class WorkspaceModel(app: Context, private val scope: CoroutineScope) {
    private val connections = ConnectionStore(app)
    private val store = WorkspaceStore(app)
    private val prefs = app.getSharedPreferences("workspace-ui", Context.MODE_PRIVATE)
    private val saved = store.load()
    private val hidden = saved.hidden.toMutableSet()
    private val tracking = HashSet<String>()
    private val discoveryStore = DiscoveryStore(app)
    private val discoveryCache = discoveryStore.load()

    /** Discovered conversation metadata keyed by "provider|scope|id"; persisted on the phone. */
    var discovered by mutableStateOf(discoveryCache.items)
        private set
    var catalog by mutableStateOf(discoveryCache.models)
        private set
    var catalogFetched by mutableStateOf(discoveryCache.modelsFetched)
        private set
    var catalogError by mutableStateOf("")
    var verifiedModels by mutableStateOf(discoveryCache.verified)
        private set

    /** Project-agent model catalogs from the relay, one per provider, never mixed. */
    val providerCatalogs = mutableStateMapOf<String, JSONObject>()
    val providerCatalogErrors = mutableStateMapOf<String, String>()

    suspend fun loadProviderCatalog(provider: String, refresh: Boolean = false) {
        try {
            providerCatalogs[provider] = projects("/providers/$provider/models" + if (refresh) "?refresh=true" else "", null, "GET")
            providerCatalogErrors.remove(provider)
        } catch (e: Exception) {
            if (e is CancellationException) throw e
            providerCatalogErrors[provider] = if (e is RelayHttpError && (e.status == 404 || e.status == 405))
                "This relay does not serve per-provider model lists yet; update the relay." else describe(e)
        }
    }

    /** Owner tier tag for a model; the relay answers with the updated catalog. */
    suspend fun tagModel(provider: String, id: String, tier: String?) {
        providerCatalogs[provider] = projects("/providers/$provider/tags", JSONObject().put("model", id).put("tier", tier ?: JSONObject.NULL))
    }

    /** Local Codex thread whose read-only history is open. */
    var viewing by mutableStateOf<Discovered?>(null)
    private var catalogRequested = false

    var conn by mutableStateOf(Connection())
    var credentialsProblem by mutableStateOf(false)
    var theme by mutableStateOf(prefs.getString("theme", "system") ?: "system")
    var density by mutableStateOf(prefs.getString("density", "compact") ?: "compact")
    var profiles by mutableStateOf<List<ProfileInfo>>(emptyList())
    var providers by mutableStateOf<List<String>>(emptyList())
    var convos by mutableStateOf(saved.convos)
    var currentId by mutableStateOf(saved.current)
    var status by mutableStateOf("")
    var notice by mutableStateOf("")
    var working by mutableStateOf(false)

    val connected: Boolean
        get() = conn.host.matches(HOST) && conn.relayKey.matches(KEY) && conn.ownerKey.matches(KEY) && conn.ownerKey != conn.relayKey
    val busy: Boolean
        get() = convos.any { c -> c.messages.any { it.status == "sending" || it.status == "processing" } }
    val currentConvo: Convo?
        get() = convos.find { it.id == currentId }

    init {
        val read = runCatching { connections.read() }
        conn = read.getOrDefault(Connection())
        credentialsProblem = read.isFailure
        if (connected) {
            refresh()
            resumePending()
        } else status = if (credentialsProblem) "Saved credentials are unavailable. Enter them again." else "Not connected."
    }

    // ---- relay access -------------------------------------------------------------------

    private suspend fun api(path: String, body: JSONObject? = null): JSONObject =
        request(URI("https://${conn.host}/direct/$path"), conn.relayKey, body?.toString(), conn.ownerKey)

    /** Projects autopilot API on the same relay (owner-authorized). */
    suspend fun projects(path: String = "", body: JSONObject? = null, method: String = "POST"): JSONObject =
        request(URI("https://${conn.host}/projects$path"), conn.relayKey, body?.toString(), conn.ownerKey, method)

    suspend fun load() {
        val r = api("profiles")
        providers = r.optJSONArray("providers").strings()
        val arr = r.optJSONArray("profiles") ?: JSONArray()
        profiles = (0 until arr.length()).map { profileOf(arr.getJSONObject(it)) }
        val first = profiles.firstOrNull()
        if (first != null && convos.any { it.profile.isBlank() }) {
            commit(convos.map { if (it.profile.isBlank()) it.copy(profile = first.id, provider = first.provider) else it })
        }
        mergeSessions()
        if ("codex" in providers && !catalogRequested) {
            catalogRequested = true
            scope.launch { refreshCatalog() }
        }
        status = "Connected · ${profiles.size} profile(s)"
    }

    fun refresh() {
        scope.launch {
            status = "Connecting…"
            try {
                load()
            } catch (e: Exception) {
                if (e is CancellationException) throw e
                status = describe(e)
            }
        }
    }

    /** Run a relay operation and show its outcome in [notice]. */
    fun op(block: suspend () -> String) {
        scope.launch {
            working = true
            notice = ""
            try {
                notice = block()
            } catch (e: Exception) {
                if (e is CancellationException) throw e
                notice = describe(e)
            } finally {
                working = false
            }
        }
    }

    fun saveConnection(c: Connection): String? {
        if (!c.host.matches(HOST)) return "Host must look like name.tailnet.ts.net."
        if (!c.relayKey.matches(KEY) || !c.ownerKey.matches(KEY)) return "Keys must be 64 lowercase hex characters."
        if (c.ownerKey == c.relayKey) return "Owner key must differ from the relay key."
        connections.save(c)
        conn = c
        credentialsProblem = false
        refresh()
        resumePending()
        return null
    }

    fun chooseTheme(value: String) {
        theme = value
        prefs.edit().putString("theme", value).apply()
    }

    fun chooseDensity(value: String) {
        density = value
        prefs.edit().putString("density", value).apply()
    }

    // ---- profiles -----------------------------------------------------------------------

    suspend fun saveProfile(d: Draft): String {
        val codex = d.provider == "codex"
        val body = JSONObject().put("id", d.id).put("name", d.name.trim()).put("provider", d.provider)
            .put("environment", d.environment.trim().takeIf { codex && it.isNotEmpty() } ?: JSONObject.NULL)
            .put("models", JSONArray(if (codex) splitList(d.models) else emptyList<String>()))
            .put("sessions", JSONArray(d.sessions))
            .put("instructions", d.instructions)
            .put("default_model", d.defaultModel.trim().takeIf { codex && it.isNotEmpty() } ?: JSONObject.NULL)
        api("profiles", body)
        load()
        return "Saved profile ${d.name.trim()}."
    }

    suspend fun duplicateProfile(p: ProfileInfo): String {
        var id = (p.id + "-copy").take(40)
        var n = 2
        while (profiles.any { it.id == id }) id = (p.id.take(34) + "-copy" + n++)
        return saveProfile(
            Draft(id, p.name + " copy", p.provider, p.environment, p.models.joinToString(", "), p.defaultModel, p.instructions),
        ).replace("Saved", "Duplicated as")
    }

    suspend fun deleteProfile(p: ProfileInfo): String {
        try {
            api("profiles/${p.id}/delete", JSONObject())
        } catch (e: RelayHttpError) {
            if (e.status == 404 || e.status == 405) {
                return "This relay version cannot delete profiles yet. Ask Codex to add POST /direct/profiles/{id}/delete."
            }
            throw e
        }
        load()
        return "Deleted profile ${p.name}."
    }

    suspend fun checkProfile(p: ProfileInfo): String {
        val r = api("profiles/${p.id}/check", JSONObject())
        return "${p.name}: ${r.str("status").ifBlank { "ok" }.replace('_', ' ')}"
    }

    private fun splitList(s: String) = s.split(",", "\n").map { it.trim() }.filter { it.isNotEmpty() }

    // ---- conversations ------------------------------------------------------------------

    private fun persist() = store.save(Saved(currentId, hidden, convos))

    private fun commit(list: List<Convo>) {
        convos = list
        persist()
    }

    private fun update(id: String, f: (Convo) -> Convo) {
        val next = convos.map { if (it.id == id) f(it) else it }
        if (next != convos) commit(next)
    }

    private fun setMsg(cid: String, mid: String, f: (Msg) -> Msg) =
        update(cid) { c -> c.copy(messages = c.messages.map { if (it.id == mid) f(it) else it }) }

    private fun addMsg(cid: String, m: Msg) =
        update(cid) { c -> if (c.messages.any { it.id == m.id }) c else c.copy(messages = c.messages + m, updated = m.at) }

    fun select(id: String) {
        currentId = id
        val c = convos.find { it.id == id }
        if (c != null && c.unread) update(id) { it.copy(unread = false) } else persist()
    }

    fun togglePin(cid: String) = update(cid) { it.copy(pinned = !it.pinned, archived = false) }
    fun toggleArchive(cid: String) = update(cid) { it.copy(archived = !it.archived, pinned = false) }

    /** Last model the owner picked for new chats of a profile (null = profile/provider default). */
    fun lastModel(profile: String): String? = prefs.getString("model.$profile", null)

    /** Shareable native link for a conversation, when one is known. */
    fun nativeLink(c: Convo): String? = when {
        c.link != null -> c.link
        c.provider == "claude" && c.session != null -> "https://claude.ai/code/${c.session}"
        else -> null
    }

    /** Text shared into the app (a Codex or Claude link), waiting for the import dialog. */
    var pendingImport by mutableStateOf("")

    fun newChat() {
        val empty = convos.find { it.messages.isEmpty() && it.session == null }
        if (empty != null) {
            select(empty.id)
            return
        }
        val p = profiles.find { it.id == currentConvo?.profile } ?: profiles.firstOrNull()
        val c = Convo(UUID.randomUUID().toString(), "New chat", false, p?.id ?: "", p?.provider ?: "codex", null, p?.let { lastModel(it.id) },
            System.currentTimeMillis(), emptyList())
        currentId = c.id
        commit(listOf(c) + convos)
    }

    fun setProfile(cid: String, p: ProfileInfo) = update(cid) {
        if (it.session == null) it.copy(profile = p.id, provider = p.provider, model = lastModel(p.id)) else it
    }

    fun setModel(cid: String, model: String?) {
        val c = convos.find { it.id == cid } ?: return
        if (c.session != null) return
        val clean = model?.trim()?.ifBlank { null }
        prefs.edit().putString("model.${c.profile}", clean).apply()
        update(cid) { it.copy(model = clean) }
    }

    fun rename(cid: String, title: String) {
        val t = title.trim()
        if (t.isNotEmpty()) update(cid) { it.copy(title = t.take(80), customTitle = true) }
    }

    fun remove(cid: String) {
        convos.find { it.id == cid }?.session?.let { hidden.add(it) }
        val next = convos.filter { it.id != cid }
        if (currentId == cid) currentId = next.maxByOrNull { it.updated }?.id
        commit(next)
        if (currentId == null) newChat()
    }

    fun clearHistory() {
        hidden.clear()
        currentId = null
        commit(emptyList())
        if (connected) refresh() else newChat()
    }

    private fun mergeSessions() {
        val list = convos.toMutableList()
        var changed = false
        for (p in profiles) for (s in p.sessions) {
            if (s in hidden || list.any { it.profile == p.id && it.session == s }) continue
            val kind = if (p.provider == "claude") "Claude session" else "Codex thread"
            val title = discovered["${p.provider}|cloud|$s"]?.title ?: "$kind ${s.removePrefix("session_").take(8)}"
            list.add(Convo(UUID.randomUUID().toString(), title, false, p.id, p.provider, s, null, 0L, emptyList()))
            changed = true
        }
        if (changed) commit(list)
        if (convos.none { it.id == currentId }) {
            val pick = convos.maxByOrNull { it.updated }
            if (pick != null) select(pick.id) else newChat()
        }
    }

    suspend fun importSession(profileId: String, reference: String): String {
        val r = api("profiles/$profileId/sessions", JSONObject().put("reference", reference.trim()))
        val s = r.str("session")
        if (s.isBlank()) throw IOException("The relay did not return a session id.")
        hidden.remove(s)
        val p = profiles.find { it.id == profileId }
        val provider = p?.provider ?: "codex"
        val existing = convos.find { it.profile == profileId && it.session == s }
        val link = reference.trim().takeIf { it.startsWith("https://") }
        if (existing != null) {
            if (link != null && existing.link == null) update(existing.id) { it.copy(link = link) }
            select(existing.id)
        } else {
            val kind = if (provider == "claude") "Claude session" else "Codex thread"
            val title = discovered["$provider|cloud|$s"]?.title ?: "$kind ${s.removePrefix("session_").take(8)}"
            val c = Convo(UUID.randomUUID().toString(), title, false, profileId, provider, s, null,
                System.currentTimeMillis(), emptyList(), link = link)
            currentId = c.id
            commit(listOf(c) + convos)
        }
        runCatching { load() }
        return "Imported ${providerLabel(provider)} conversation. The relay cannot read earlier history, so new messages continue it."
    }

    // ---- sending ------------------------------------------------------------------------

    fun send(text: String) {
        val c = currentConvo ?: return
        val now = System.currentTimeMillis()
        val first = c.messages.none { it.role == "user" }
        val m = Msg(UUID.randomUUID().toString(), "user", text, "sending", UUID.randomUUID().toString(), c.session,
            if (c.session == null) c.model else null, at = now)
        update(c.id) {
            it.copy(messages = it.messages + m, updated = now, archived = false, title = if (first && !it.customTitle) text.replace('\n', ' ').take(40) else it.title)
        }
        drive(c.id, m.id)
    }

    fun retry(cid: String, mid: String) {
        val c = convos.find { it.id == cid } ?: return
        val m = c.messages.find { it.id == mid } ?: return
        val newAttempt = m.status == "failed"
        setMsg(cid, mid) {
            it.copy(
                status = "sending", error = "", at = System.currentTimeMillis(),
                requestId = if (newAttempt) UUID.randomUUID().toString() else m.requestId,
                sess = if (newAttempt) c.session else m.sess,
                model = if (newAttempt && c.session != null) null else m.model,
            )
        }
        drive(cid, mid, checkFirst = !newAttempt, statusOnly = !newAttempt)
    }

    private fun resumePending() {
        for (c in convos) for (m in c.messages) if (m.status == "sending" || m.status == "processing") drive(c.id, m.id, checkFirst = true)
    }

    private fun payload(c: Convo, m: Msg) = JSONObject().put("id", m.requestId).put("profile", c.profile).put("prompt", m.text)
        .put("session", m.sess ?: JSONObject.NULL).put("model", m.model ?: JSONObject.NULL)

    private fun fail(cid: String, mid: String, status: String, error: String) =
        setMsg(cid, mid) { it.copy(status = status, error = error) }

    private fun drive(cid: String, mid: String, checkFirst: Boolean = false, statusOnly: Boolean = false) {
        if (!connected || !tracking.add(mid)) return
        scope.launch {
            try {
                var post = !checkFirst
                while (true) {
                    val c = convos.find { it.id == cid } ?: return@launch
                    val m = c.messages.find { it.id == mid } ?: return@launch
                    if (m.status != "sending" && m.status != "processing") return@launch
                    if (System.currentTimeMillis() - m.at > 45 * 60_000L) {
                        fail(cid, mid, "unknown", "Timed out waiting for a reply. Check delivery.")
                        return@launch
                    }
                    try {
                        val r = if (post) api("messages", payload(c, m)) else api("messages/${m.requestId}")
                        post = false
                        if (applyReply(cid, mid, m, r)) return@launch
                    } catch (e: RelayHttpError) {
                        when {
                            e.status == 404 && statusOnly -> {
                                fail(cid, mid, "unknown", "The relay has no record of this request. Check the provider conversation before sending again.")
                                return@launch
                            }
                            e.status == 404 && !post -> post = true
                            e.status == 409 -> {
                                fail(cid, mid, "unknown", e.message ?: "The relay reported a conflict. Check delivery before sending again.")
                                return@launch
                            }
                            e.status in 400..499 -> {
                                fail(cid, mid, "failed", e.message ?: "Rejected by the relay.")
                                return@launch
                            }
                            else -> setMsg(cid, mid) { it.copy(error = "Relay error, retrying… ${e.message ?: ""}") }
                        }
                    } catch (e: IOException) {
                        setMsg(cid, mid) { it.copy(error = "Reconnecting…") }
                    }
                    delay(2000)
                }
            } finally {
                tracking.remove(mid)
            }
        }
    }

    /** Applies a relay message status; returns true when it is final. */
    private fun applyReply(cid: String, mid: String, m: Msg, r: JSONObject): Boolean {
        val now = System.currentTimeMillis()
        r.strOrNull("session")?.let { s -> update(cid) { if (it.session == null) it.copy(session = s) else it } }
        r.strOrNull("url")?.takeIf { it.startsWith("https://") }?.let { u -> update(cid) { if (it.link == null) it.copy(link = u) else it } }
        val st = r.str("status")
        if ((st == "completed" || st == "queued") && cid != currentId) update(cid) { it.copy(unread = true) }
        val text = r.str("text")
        val url = r.str("url")
        val err = r.str("error")
        return when (r.str("status")) {
            "completed" -> {
                setMsg(cid, mid) { it.copy(status = "completed", error = "") }
                if (m.sess == null && m.model != null) markVerified(m.model)
                addMsg(cid, Msg("a-" + m.requestId, "agent", text.ifBlank { "(The provider returned no text.)" }, "completed", url = url, at = now))
                true
            }
            "queued" -> {
                setMsg(cid, mid) { it.copy(status = "queued", error = "") }
                addMsg(cid, Msg("n-" + m.requestId, "note", text.ifBlank { "Queued in the Claude session. Replies appear in the Claude app." }, url = url, at = now))
                true
            }
            "rejected" -> {
                fail(cid, mid, "failed", err.ifBlank { "Rejected by the relay." })
                true
            }
            "unknown" -> {
                fail(cid, mid, "unknown", err.ifBlank { "Delivery could not be confirmed. Check the provider conversation before sending again." })
                true
            }
            else -> {
                setMsg(cid, mid) { it.copy(status = "processing", error = "") }
                false
            }
        }
    }

    // ---- discovery (issue #17 contract) ---------------------------------------------------


    private fun saveDiscovery() =
        discoveryStore.save(DiscoveryCache(discovered, catalog, catalogFetched, verifiedModels))

    private fun markVerified(id: String) {
        if (id !in verifiedModels) {
            verifiedModels = verifiedModels + id
            saveDiscovery()
        }
    }

    private fun q(v: String) = java.net.URLEncoder.encode(v, "UTF-8")

    suspend fun discoverPage(provider: String, scope: String, query: String, cursor: String?): DiscoveryPage {
        val r = api("discovery/$provider/conversations?scope=$scope&q=${q(query.trim())}" + (cursor?.let { "&cursor=${q(it)}" } ?: ""))
        val arr = r.optJSONArray("conversations") ?: JSONArray()
        val source = r.str("source")
        val items = (0 until arr.length()).map { i ->
            val o = arr.getJSONObject(i)
            Discovered(provider, r.str("scope").ifBlank { scope }, source, o.str("id"), o.strOrNull("title"),
                o.strOrNull("repository"), o.strOrNull("model"), parseTime(o.opt("updated_at")))
        }.filter { it.id.isNotBlank() }
        if (items.isNotEmpty()) {
            discovered = discovered + items.associateBy { it.key }
            saveDiscovery()
        }
        return DiscoveryPage(items, r.strOrNull("next_cursor"), r.optBoolean("provider_listing"), source)
    }

    /** Cached results for a provider and scope, newest first, shown before the relay answers. */
    fun cachedDiscovery(provider: String, scope: String, query: String): List<Discovered> =
        discovered.values.filter {
            it.provider == provider && it.scope == scope &&
                (query.isBlank() || it.id.contains(query, true) || it.title?.contains(query, true) == true)
        }.sortedByDescending { it.updatedAt }

    suspend fun historyPage(id: String, cursor: String?): Pair<List<Msg>, String?> {
        val r = api("discovery/codex/local/$id/history" + (cursor?.let { "?cursor=${q(it)}" } ?: ""))
        val arr = r.optJSONArray("messages") ?: JSONArray()
        val list = (0 until arr.length()).map { i ->
            val o = arr.getJSONObject(i)
            Msg(o.str("id").ifBlank { UUID.randomUUID().toString() }, if (o.str("role") == "user") "user" else "agent", o.str("text"))
        }
        return list to r.strOrNull("next_cursor")
    }

    suspend fun refreshCatalog() {
        catalogError = ""
        val all = ArrayList<CatalogModel>()
        var cursor: String? = null
        var pages = 0
        try {
            do {
                val r = api("discovery/codex/models" + (cursor?.let { "?cursor=${q(it)}" } ?: ""))
                val arr = r.optJSONArray("models") ?: JSONArray()
                for (i in 0 until arr.length()) {
                    val o = arr.getJSONObject(i)
                    if (o.str("id").isNotBlank()) all.add(CatalogModel(o.str("id"), o.str("title"), o.str("description"), o.optBoolean("is_default"),
                        o.optJSONArray("efforts").let { e -> if (e == null) emptyList() else (0 until e.length()).map { e.optString(it) } },
                        o.strOrNull("default_effort")))
                }
                cursor = r.strOrNull("next_cursor")
            } while (cursor != null && ++pages < 10)
        } catch (e: Exception) {
            if (e is kotlinx.coroutines.CancellationException) throw e
            catalogError = describe(e)
            catalogFetched = System.currentTimeMillis()
            return
        }
        catalog = all.distinctBy { it.id }
        catalogFetched = System.currentTimeMillis()
        saveDiscovery()
    }

    /** One-tap import of a relay-known Cloud conversation. */
    suspend fun adoptCloud(d: Discovered): String {
        val holder = profiles.firstOrNull { it.provider == d.provider && d.id in it.sessions }
        if (holder == null) {
            val p = profiles.firstOrNull { it.provider == d.provider && it.id == currentConvo?.profile }
                ?: profiles.firstOrNull { it.provider == d.provider }
                ?: throw IOException("Create a ${providerLabel(d.provider)} profile first.")
            return importSession(p.id, d.id)
        }
        hidden.remove(d.id)
        val existing = convos.find { it.profile == holder.id && it.session == d.id }
        if (existing != null) {
            if (existing.archived) update(existing.id) { it.copy(archived = false) }
            select(existing.id)
        } else {
            val kind = if (d.provider == "claude") "Claude session" else "Codex thread"
            val c = Convo(UUID.randomUUID().toString(), d.title ?: "$kind ${d.id.removePrefix("session_").take(8)}", false, holder.id,
                d.provider, d.id, null, System.currentTimeMillis(), emptyList())
            currentId = c.id
            commit(listOf(c) + convos)
        }
        return "Opened ${providerLabel(d.provider)} conversation."
    }

    fun isInChats(d: Discovered) = d.scope == "cloud" && convos.any { it.session == d.id && it.provider == d.provider }

    /** Selects a model for a new chat, adding it to the profile's allowed list first when needed (the relay only sends configured models). */
    suspend fun useModel(cid: String, id: String?): String {
        val c = convos.find { it.id == cid } ?: return ""
        val clean = id?.trim()?.ifBlank { null }
        val p = profiles.find { it.id == c.profile }
        if (clean != null && p != null && clean !in p.models) {
            if (p.models.size >= 20) throw IOException("This profile already lists 20 models. Remove one in Agent profiles first.")
            saveProfile(Draft(p.id, p.name, p.provider, p.environment, (p.models + clean).joinToString(", "), p.defaultModel,
                p.instructions, p.sessions, isNew = false))
        }
        setModel(cid, clean)
        return if (clean == null) "Using the default model." else "Using $clean for this new chat."
    }
}

internal fun parseTime(v: Any?): Long = when (v) {
    is Number -> v.toLong().let { if (it in 1 until 100_000_000_000L) it * 1000 else it }
    is String -> v.toLongOrNull()?.let { parseTime(it) }
        ?: runCatching { java.time.OffsetDateTime.parse(v).toInstant().toEpochMilli() }.getOrNull()
        ?: runCatching { java.time.Instant.parse(v).toEpochMilli() }.getOrDefault(0L)
    else -> 0L
}
