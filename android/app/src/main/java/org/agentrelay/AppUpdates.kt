package org.agentrelay

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.FileProvider
import kotlinx.coroutines.*
import org.json.JSONArray
import java.io.File
import java.lang.Integer.toUnsignedLong
import java.net.URL
import java.security.MessageDigest
import javax.net.ssl.HttpsURLConnection

private const val REPO = "xStayCurious/agent-relay"
private const val RELEASES = "https://github.com/$REPO/releases"
private data class Update(val code: Int, val name: String, val size: Long, val sha: String)

// Public GitHub releases only. This connection never carries the relay keys or a GitHub token.
private fun <T> readHttps(url: String, read: (java.io.InputStream) -> T): T {
    val c = URL(url).openConnection() as HttpsURLConnection
    try {
        c.connectTimeout = 10000
        c.readTimeout = 30000
        c.setRequestProperty("User-Agent", "AgentRelay-Android")
        check(c.responseCode == 200 && c.url.protocol == "https")
        return c.inputStream.use(read)
    } finally { c.disconnect() }
}

private fun discoverUpdate(): Update {
    val releases = readHttps("https://api.github.com/repos/$REPO/releases?per_page=30") {
        JSONArray(it.bufferedReader().readText())
    }
    return releases.objs().mapNotNull { r ->
        if (r.optBoolean("draft") || r.optBoolean("prerelease")) return@mapNotNull null
        val code = Regex("android-b([0-9]+)").matchEntire(r.str("tag_name"))?.groupValues?.get(1)?.toIntOrNull()
            ?: return@mapNotNull null
        val asset = r.optJSONArray("assets").objs().singleOrNull {
            it.str("name").matches(Regex("""AgentRelay-[0-9]+\.[0-9]+\.[0-9]+-b$code\.apk"""))
        } ?: return@mapNotNull null
        val digest = asset.str("digest").removePrefix("sha256:")
        val bytes = asset.optLong("size")
        if (!digest.matches(Regex("[a-f0-9]{64}")) || bytes !in 1L..67108864L) return@mapNotNull null
        Update(code, asset.str("name"), bytes, digest)
    }.maxByOrNull { it.code } ?: error("No release")
}

@Suppress("DEPRECATION")
private fun fetchVerified(context: Context, update: Update): Uri {
    val dir = File(context.cacheDir, "verified-updates").apply { mkdirs() }
    val file = File.createTempFile("update-", ".apk", dir)
    try {
        val digest = MessageDigest.getInstance("SHA-256")
        readHttps("$RELEASES/download/android-b${update.code}/${update.name}") { stream ->
            file.outputStream().use { out ->
                val buf = ByteArray(65536)
                var remaining = update.size
                while (true) {
                    val n = stream.read(buf)
                    if (n < 0) break
                    remaining -= n
                    check(remaining >= 0)
                    digest.update(buf, 0, n)
                    out.write(buf, 0, n)
                }
                check(remaining == 0L)
            }
        }
        check(digest.digest().joinToString("") { "%02x".format(it) } == update.sha)
        val pm = context.packageManager
        val current = pm.getPackageInfo(context.packageName, PackageManager.GET_SIGNATURES)
        val archive = checkNotNull(pm.getPackageArchiveInfo(file.path, PackageManager.GET_SIGNATURES))
        check(archive.packageName == current.packageName && archive.versionCode == update.code &&
            toUnsignedLong(archive.versionCode) > toUnsignedLong(current.versionCode))
        check(checkNotNull(current.signatures?.singleOrNull()) == archive.signatures?.singleOrNull())
        dir.listFiles()?.filter { it != file && it.lastModified() < System.currentTimeMillis() - 86400000L }
            ?.forEach { it.delete() }
        return FileProvider.getUriForFile(context, "${context.packageName}.updates", file)
    } catch (e: Exception) {
        file.delete()
        throw e
    }
}

@Suppress("DEPRECATION")
@Composable
internal fun AppUpdates() {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val installed = remember { context.packageManager.getPackageInfo(context.packageName, 0) }
    var update by remember { mutableStateOf<Update?>(null) }
    var message by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    Text("AgentRelay ${installed.versionName} · b${installed.versionCode}", style = MaterialTheme.typography.titleMedium)
    if (context.packageName != "org.agentrelay") {
        Text("This installation uses a separate distribution channel.")
        return
    }
    Row {
        QuietButton("Check for updates", enabled = !busy) {
            scope.launch {
                busy = true
                update = null
                message = "Checking GitHub…"
                try {
                    val release = withContext(Dispatchers.IO) { discoverUpdate() }
                    update = release.takeIf { it.code > installed.versionCode }
                    message = update?.name ?: "Up to date"
                } catch (e: CancellationException) { throw e }
                catch (_: Exception) { message = "Could not verify release information. Check GitHub or retry." }
                finally { busy = false }
            }
        }
        QuietButton("Release notes ↗") { openWebLink(context, update?.let { "$RELEASES/tag/android-b${it.code}" } ?: RELEASES) }
    }
    if (message.isNotEmpty()) Text(message, style = MaterialTheme.typography.bodySmall)
    update?.let { release ->
        PrimaryButton("Download & install", enabled = !busy) {
            scope.launch {
                busy = true
                try {
                    if (!context.packageManager.canRequestPackageInstalls()) {
                        message = "Allow installation from AgentRelay, return here and tap Download & install again."
                        context.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}")))
                    } else {
                        message = "Checking download, version and signing certificate…"
                        val uri = withContext(Dispatchers.IO) { fetchVerified(context, release) }
                        context.startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(uri, "application/vnd.android.package-archive")
                            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
                        message = "Verified. Finish in the Android installer."
                    }
                } catch (e: CancellationException) { throw e }
                catch (_: Exception) { message = "Could not download, verify or open this update. Keep your installed app and check the release." }
                finally { busy = false }
            }
        }
    }
}
