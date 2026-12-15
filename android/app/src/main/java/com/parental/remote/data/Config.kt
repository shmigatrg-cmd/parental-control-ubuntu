package com.parental.remote.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Настройки подключения к ноутбуку. */
data class ServerConfig(
    val host: String = "",
    val port: Int = 22,
    val user: String = "",
    val password: String = "",
    val sudoPassword: String = "",
    val managedUser: String = ""
) {
    val isComplete: Boolean
        get() = host.isNotBlank() && user.isNotBlank() && password.isNotBlank() && port in 1..65535

    val endpoint: String
        get() = "$host:$port"
}

/**
 * Шифрование паролей через Android Keystore (AES/GCM).
 * Ключ живёт в аппаратном хранилище, в файлах приложения лежит только шифротекст.
 */
object SecretStore {

    private const val KEYSTORE = "AndroidKeyStore"
    private const val ALIAS = "parental_secret_key_v1"
    private const val PREFIX = "v1:"

    private fun secretKey(): SecretKey {
        val keyStore = KeyStore.getInstance(KEYSTORE)
        keyStore.load(null)
        val existing = keyStore.getEntry(ALIAS, null) as? KeyStore.SecretKeyEntry
        if (existing != null) return existing.secretKey

        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE)
        generator.init(
            KeyGenParameterSpec.Builder(
                ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
        )
        return generator.generateKey()
    }

    fun encrypt(plain: String): String {
        if (plain.isEmpty()) return ""
        return try {
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.ENCRYPT_MODE, secretKey())
            val encrypted = cipher.doFinal(plain.toByteArray(Charsets.UTF_8))
            PREFIX +
                Base64.encodeToString(cipher.iv, Base64.NO_WRAP) + ":" +
                Base64.encodeToString(encrypted, Base64.NO_WRAP)
        } catch (error: Exception) {
            ""
        }
    }

    fun decrypt(value: String): String {
        if (value.isEmpty() || !value.startsWith(PREFIX)) return ""
        return try {
            val parts = value.removePrefix(PREFIX).split(":")
            if (parts.size != 2) {
                ""
            } else {
                val iv = Base64.decode(parts[0], Base64.NO_WRAP)
                val data = Base64.decode(parts[1], Base64.NO_WRAP)
                val cipher = Cipher.getInstance("AES/GCM/NoPadding")
                cipher.init(Cipher.DECRYPT_MODE, secretKey(), GCMParameterSpec(128, iv))
                String(cipher.doFinal(data), Charsets.UTF_8)
            }
        } catch (error: Exception) {
            ""
        }
    }
}

/** Хранилище настроек: обычные поля в SharedPreferences, пароли — в шифрованном виде. */
class ConfigStore(context: Context) {

    private val prefs = context.applicationContext
        .getSharedPreferences("parental_config", Context.MODE_PRIVATE)

    fun load(): ServerConfig {
        return ServerConfig(
            host = prefs.getString(KEY_HOST, "").orEmpty().trim(),
            port = prefs.getInt(KEY_PORT, 22),
            user = prefs.getString(KEY_USER, "").orEmpty().trim(),
            password = SecretStore.decrypt(prefs.getString(KEY_PASSWORD, "").orEmpty()),
            sudoPassword = SecretStore.decrypt(prefs.getString(KEY_SUDO, "").orEmpty()),
            managedUser = prefs.getString(KEY_MANAGED, "").orEmpty().trim()
        )
    }

    fun save(config: ServerConfig) {
        prefs.edit()
            .putString(KEY_HOST, config.host.trim())
            .putInt(KEY_PORT, config.port)
            .putString(KEY_USER, config.user.trim())
            .putString(KEY_PASSWORD, SecretStore.encrypt(config.password))
            .putString(KEY_SUDO, SecretStore.encrypt(config.sudoPassword))
            .putString(KEY_MANAGED, config.managedUser.trim())
            .apply()
    }

    /** Выбранный цветовой профиль: system / green / yellow / blue. */
    fun loadAccent(): String = prefs.getString(KEY_ACCENT, "system").orEmpty()

    fun saveAccent(value: String) {
        prefs.edit().putString(KEY_ACCENT, value).apply()
    }

    /** Выбранный стиль оформления: classic / ios / cyber / minimal. */
    fun loadStyle(): String = prefs.getString(KEY_STYLE, "classic").orEmpty()

    fun saveStyle(value: String) {
        prefs.edit().putString(KEY_STYLE, value).apply()
    }

    private companion object {
        const val KEY_HOST = "host"
        const val KEY_PORT = "port"
        const val KEY_USER = "user"
        const val KEY_PASSWORD = "password"
        const val KEY_SUDO = "sudo_password"
        const val KEY_MANAGED = "managed_user"
        const val KEY_ACCENT = "accent"
        const val KEY_STYLE = "style"
    }
}

/**
 * Проверка ключа сервера (TOFU): при первом подключении отпечаток показывается
 * пользователю, после подтверждения сохраняется и проверяется на каждом сеансе.
 */
class TrustStore(context: Context) {

    private val prefs = context.applicationContext
        .getSharedPreferences("parental_trust", Context.MODE_PRIVATE)

    private fun key(host: String, port: Int): String = "fp_${host.lowercase()}:$port"

    fun fingerprint(host: String, port: Int): String? = prefs.getString(key(host, port), null)

    fun remember(host: String, port: Int, fingerprint: String) {
        prefs.edit().putString(key(host, port), fingerprint).apply()
    }

    fun forget(host: String, port: Int) {
        prefs.edit().remove(key(host, port)).apply()
    }
}
