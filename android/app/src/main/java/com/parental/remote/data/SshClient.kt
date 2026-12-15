package com.parental.remote.data

import android.util.Base64
import com.jcraft.jsch.ChannelExec
import com.jcraft.jsch.ChannelSftp
import com.jcraft.jsch.HostKey
import com.jcraft.jsch.HostKeyRepository
import com.jcraft.jsch.JSch
import com.jcraft.jsch.JSchException
import com.jcraft.jsch.Session
import com.jcraft.jsch.UIKeyboardInteractive
import com.jcraft.jsch.UserInfo
import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.security.MessageDigest

data class ExecResult(val exitCode: Int, val stdout: String, val stderr: String)

class RemoteException(
    message: String,
    val kind: Kind = Kind.REMOTE,
    val fingerprint: String? = null
) : Exception(message) {

    enum class Kind { CONNECTION, AUTH, HOST_KEY, SUDO, AGENT_MISSING, REMOTE }
}

/** Отпечаток ключа в формате OpenSSH: SHA256:.... */
internal object HostKeys {
    fun fingerprint(rawKey: ByteArray): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(rawKey)
        return "SHA256:" + Base64.encodeToString(digest, Base64.NO_WRAP or Base64.NO_PADDING)
    }
}

/**
 * Проверка ключа сервера по сохранённому отпечатку.
 * Незнакомый ключ не принимается, но его отпечаток запоминается, чтобы показать пользователю.
 */
internal class TofuHostKeyRepository(private val expected: String?) : HostKeyRepository {

    var seen: String? = null
        private set

    override fun check(host: String?, key: ByteArray?): Int {
        if (key == null) return HostKeyRepository.NOT_INCLUDED
        val fingerprint = HostKeys.fingerprint(key)
        seen = fingerprint
        return if (expected != null && expected == fingerprint) {
            HostKeyRepository.OK
        } else {
            HostKeyRepository.NOT_INCLUDED
        }
    }

    override fun add(hostkey: HostKey?, ui: UserInfo?) = Unit

    override fun remove(host: String?, type: String?) = Unit

    override fun remove(host: String?, type: String?, key: ByteArray?) = Unit

    override fun getKnownHostsRepositoryID(): String = "parental-trust"

    override fun getHostKey(): Array<HostKey> = emptyArray()

    override fun getHostKey(host: String?, type: String?): Array<HostKey> = emptyArray()
}

/** Пароль для SSH и для keyboard-interactive (PAM) на сервере. */
internal class PasswordUserInfo(private val password: String) : UserInfo, UIKeyboardInteractive {

    override fun getPassphrase(): String = password

    override fun getPassword(): String = password

    override fun promptPassword(message: String?): Boolean = true

    override fun promptPassphrase(message: String?): Boolean = true

    override fun promptYesNo(message: String?): Boolean = true

    override fun showMessage(message: String?) = Unit

    override fun promptKeyboardInteractive(
        destination: String?,
        name: String?,
        instruction: String?,
        prompt: Array<out String>?,
        echo: BooleanArray?
    ): Array<String> {
        val count = prompt?.size ?: 1
        return Array(count) { password }
    }
}

/**
 * Тонкая обёртка над JSch: подключение, выполнение команд, загрузка файлов.
 * Все методы блокирующие — вызываются из Dispatchers.IO.
 */
object Ssh {

    private const val CONNECT_TIMEOUT_MS = 20_000
    private const val CHANNEL_TIMEOUT_MS = 15_000

    fun connect(config: ServerConfig, trust: TrustStore): Session {
        val expected = trust.fingerprint(config.host, config.port)
        val repository = TofuHostKeyRepository(expected)

        val jsch = JSch()
        jsch.setHostKeyRepository(repository)

        val session = try {
            jsch.getSession(config.user, config.host, config.port)
        } catch (error: Exception) {
            throw RemoteException(
                "Некорректные данные подключения: ${error.message}",
                RemoteException.Kind.CONNECTION
            )
        }

        session.setPassword(config.password)
        session.setUserInfo(PasswordUserInfo(config.password))
        session.setConfig("StrictHostKeyChecking", "yes")
        session.setConfig("PreferredAuthentications", "password,keyboard-interactive")
        session.setTimeout(CONNECT_TIMEOUT_MS)

        try {
            session.connect(CONNECT_TIMEOUT_MS)
        } catch (error: JSchException) {
            runCatching { session.disconnect() }
            throw translate(error, repository)
        }
        return session
    }

    private fun translate(error: JSchException, repository: TofuHostKeyRepository): RemoteException {
        val raw = error.message ?: ""
        val lower = raw.lowercase()
        return when {
            lower.contains("unknownhostkey") || lower.contains("hostkey") || lower.contains("changed") ->
                RemoteException(
                    "Ключ сервера не подтверждён. Проверьте отпечаток и нажмите «Доверять».",
                    RemoteException.Kind.HOST_KEY,
                    repository.seen
                )

            lower.contains("auth fail") || lower.contains("auth cancel") || lower.contains("userauth") ->
                RemoteException("Неверный логин или пароль SSH", RemoteException.Kind.AUTH)

            lower.contains("timeout") || lower.contains("socket") || lower.contains("connection") ->
                RemoteException(
                    "Нет связи с компьютером. Проверьте IP, порт 22 и что служба ssh запущена.",
                    RemoteException.Kind.CONNECTION
                )

            else -> RemoteException("Ошибка подключения: $raw", RemoteException.Kind.CONNECTION)
        }
    }

    fun exec(
        session: Session,
        command: String,
        stdinText: String? = null,
        timeoutMs: Long = 60_000
    ): ExecResult {
        val channel = try {
            session.openChannel("exec") as ChannelExec
        } catch (error: JSchException) {
            throw RemoteException(
                "Не удалось открыть канал SSH: ${error.message}",
                RemoteException.Kind.CONNECTION
            )
        }

        try {
            channel.setCommand(command)
            channel.setPty(false)

            val stdout = ByteArrayOutputStream()
            val stderr = ByteArrayOutputStream()
            channel.setOutputStream(stdout)
            channel.setErrStream(stderr)
            channel.connect(CHANNEL_TIMEOUT_MS)

            try {
                // getOutputStream() — это поток «в команду» (stdin на сервере),
                // в отличие от setOutputStream(), который принимает её stdout.
                val stdin = channel.getOutputStream()
                if (!stdinText.isNullOrEmpty()) {
                    stdin.write((stdinText + "\n").toByteArray(Charsets.UTF_8))
                    stdin.flush()
                }
                stdin.close()
            } catch (_: Exception) {
                // команда может не читать stdin — это нормально
            }

            val deadline = System.currentTimeMillis() + timeoutMs
            while (!channel.isClosed && System.currentTimeMillis() < deadline) {
                Thread.sleep(40L)
            }
            val finished = channel.isClosed
            val exitCode = if (finished) channel.exitStatus else -1
            return ExecResult(exitCode, stdout.toString("UTF-8"), stderr.toString("UTF-8"))
        } catch (error: JSchException) {
            throw RemoteException(
                "Ошибка выполнения команды: ${error.message}",
                RemoteException.Kind.CONNECTION
            )
        } finally {
            runCatching { channel.disconnect() }
        }
    }

    fun upload(session: Session, input: InputStream, remotePath: String) {
        val channel = try {
            session.openChannel("sftp") as ChannelSftp
        } catch (error: JSchException) {
            throw RemoteException(
                "Сервер не принимает SFTP: ${error.message}",
                RemoteException.Kind.CONNECTION
            )
        }
        try {
            channel.connect(CHANNEL_TIMEOUT_MS)
            channel.put(input, remotePath)
        } catch (error: JSchException) {
            throw RemoteException(
                "Не удалось загрузить файл: ${error.message}",
                RemoteException.Kind.REMOTE
            )
        } finally {
            runCatching { channel.disconnect() }
        }
    }
}
