package org.agentrelay

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONObject
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

internal data class Connection(val host: String = "", val relayKey: String = "", val ownerKey: String = "")

internal class ConnectionStore(context: Context) {
    private val prefs = context.getSharedPreferences("relay-connection", Context.MODE_PRIVATE)
    private val alias = "agentrelay.connection.v1"

    private fun key(): SecretKey? =
        KeyStore.getInstance("AndroidKeyStore").apply { load(null) }.getKey(alias, null) as? SecretKey

    fun read(): Connection {
        val iv = prefs.getString("iv", null) ?: return Connection()
        val payload = prefs.getString("payload", null) ?: return Connection()
        val secret = checkNotNull(key()) { "Connection key is unavailable" }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, secret, GCMParameterSpec(128, Base64.decode(iv, Base64.NO_WRAP)))
        val data = JSONObject(cipher.doFinal(Base64.decode(payload, Base64.NO_WRAP)).decodeToString())
        return Connection(data.getString("host"), data.getString("relayKey"), data.getString("ownerKey"))
    }

    fun save(connection: Connection) {
        val secret = key() ?: KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
            .apply {
                init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .build())
            }.generateKey()
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, secret)
        val data = JSONObject().put("host", connection.host).put("relayKey", connection.relayKey)
            .put("ownerKey", connection.ownerKey).toString().encodeToByteArray()
        prefs.edit().putString("iv", Base64.encodeToString(cipher.iv, Base64.NO_WRAP))
            .putString("payload", Base64.encodeToString(cipher.doFinal(data), Base64.NO_WRAP)).apply()
    }

    fun clear() {
        prefs.edit().clear().apply()
        KeyStore.getInstance("AndroidKeyStore").apply { load(null) }.deleteEntry(alias)
    }
}
