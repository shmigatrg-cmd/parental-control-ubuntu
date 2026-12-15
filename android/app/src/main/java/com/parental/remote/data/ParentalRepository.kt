package com.parental.remote.data

import android.content.Context
import android.util.Base64
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject

/** Все обращения к агенту на ноутбуке идут через этот класс. */
class ParentalRepository(private val context: Context) {

    private val configStore = ConfigStore(context)
    private val trustStore = TrustStore(context)

    // ---------------------------------------------------------------- настройки

    fun loadConfig(): ServerConfig = configStore.load()

    fun saveConfig(config: ServerConfig) = configStore.save(config)

    fun fingerprint(config: ServerConfig): String? =
        trustStore.fingerprint(config.host, config.port)

    fun rememberFingerprint(config: ServerConfig, value: String) =
        trustStore.remember(config.host, config.port, value)

    fun forgetFingerprint(config: ServerConfig) =
        trustStore.forget(config.host, config.port)

    fun loadAccent(): String = configStore.loadAccent()

    fun saveAccent(key: String) = configStore.saveAccent(key)

    fun loadStyle(): String = configStore.loadStyle()

    fun saveStyle(key: String) = configStore.saveStyle(key)

    // ---------------------------------------------------------------- команды

    suspend fun status(config: ServerConfig): AgentStatus {
        val json = if (config.managedUser.isBlank()) {
            call(config, "status")
        } else {
            call(config, "status", "--user", config.managedUser)
        }
        return parseStatus(json)
    }

    suspend fun addTime(config: ServerConfig, minutes: Int): JSONObject =
        call(config, "add-time", "--minutes", minutes.toString(), *userArgs(config))

    suspend fun subTime(config: ServerConfig, minutes: Int): JSONObject =
        call(config, "sub-time", "--minutes", minutes.toString(), *userArgs(config))

    suspend fun setLimit(config: ServerConfig, minutes: Int): JSONObject =
        call(config, "set-limit", "--minutes", minutes.toString(), *userArgs(config))

    suspend fun setSchedule(config: ServerConfig, schedule: Schedule): JSONObject =
        call(
            config,
            "set-schedule",
            "--start", schedule.from,
            "--end", schedule.to,
            "--days", schedule.days.joinToString(","),
            "--enabled", if (schedule.enabled) "1" else "0",
            *userArgs(config)
        )

    suspend fun setEnabled(config: ServerConfig, enabled: Boolean): JSONObject =
        call(config, "set-enabled", "--enabled", if (enabled) "1" else "0", *userArgs(config))

    suspend fun lock(config: ServerConfig): JSONObject =
        call(config, "lock", *userArgs(config))

    suspend fun logout(config: ServerConfig): JSONObject =
        call(config, "logout", *userArgs(config))

    suspend fun power(config: ServerConfig, action: String): JSONObject =
        call(config, "power", "--action", action)

    suspend fun blockApp(config: ServerConfig, text: String): JSONObject =
        call(
            config,
            "block-app",
            "--id", text,
            "--pattern", text,
            "--label", text,
            *userArgs(config)
        )

    suspend fun unblockApp(config: ServerConfig, id: String): JSONObject =
        call(config, "unblock-app", "--id", id, *userArgs(config))

    /** Лимит времени в день на приложение (минуты). */
    suspend fun setAppLimit(config: ServerConfig, pattern: String, minutes: Int): JSONObject =
        call(
            config,
            "set-app-limit",
            "--pattern", pattern,
            "--label", pattern,
            "--minutes", minutes.toString(),
            *userArgs(config)
        )

    suspend fun removeAppLimit(config: ServerConfig, id: String): JSONObject =
        call(config, "remove-app-limit", "--id", id, *userArgs(config))

    suspend fun resetAppLimit(config: ServerConfig, id: String): JSONObject =
        call(config, "reset-app-limit", "--id", id, *userArgs(config))

    suspend fun runningApps(config: ServerConfig): List<RunningApp> {
        val json = call(config, "running-apps", "--user", config.managedUser)
        return parseRunningApps(json)
    }

    /** Закрыть запущенное приложение (аналог kill): гасит все его процессы. */
    suspend fun killApp(config: ServerConfig, pid: Int): JSONObject =
        call(config, "kill-app", "--pid", pid.toString(), *userArgs(config))

    /** Снимок экрана компьютера. */
    suspend fun screenshot(config: ServerConfig): Screenshot {        val json = call(
            config,
            "screenshot",
            "--user", config.managedUser,
            timeoutMs = 120_000
        )
        val raw = json.optString("image", "")
        if (raw.isEmpty()) {
            throw RemoteException("Агент не вернул изображение", RemoteException.Kind.REMOTE)
        }
        val bytes = Base64.decode(raw, Base64.DEFAULT)
        if (bytes.isEmpty()) {
            throw RemoteException("Снимок экрана получился пустым", RemoteException.Kind.REMOTE)
        }
        return Screenshot(bytes, json.optString("mime", "image/png"), json.optString("method", ""))
    }

    /** Доустановить утилиты снятия экрана (gnome-screenshot, grim) через apt. */
    suspend fun installTools(config: ServerConfig): JSONObject =
        call(config, "install-tools", timeoutMs = 300_000)

    suspend fun blockSite(config: ServerConfig, domain: String): JSONObject =
        call(config, "block-site", "--domain", domain)

    suspend fun unblockSite(config: ServerConfig, domain: String): JSONObject =
        call(config, "unblock-site", "--domain", domain)

    /** Диагностика агента. Не падает при ok=false: отчёт нужен целиком. */
    suspend fun selftest(config: ServerConfig): String {
        val json = call(config, "selftest", requireOk = false)
        val builder = StringBuilder()
        builder.append("Агент: ").append(json.optString("version", "?")).append('\n')
        builder.append("Компьютер: ").append(json.optString("hostname", "?")).append('\n')
        builder.append("Проверка: ").append(if (json.optBoolean("ok", false)) "всё в порядке" else "есть замечания")
        builder.append('\n')
        val checks = json.optJSONArray("checks")
        if (checks != null) {
            for (index in 0 until checks.length()) {
                val item = checks.optJSONObject(index) ?: continue
                val mark = if (item.optBoolean("ok", false)) "OK  " else "ОШИБКА "
                builder.append("\n")
                    .append(mark)
                    .append(item.optString("name", ""))
                    .append(": ")
                    .append(item.optString("detail", ""))
            }
        }
        return builder.toString()
    }

    /**
     * Загружает pctl.py и install.sh по SFTP и запускает установщик через sudo.
     * Файлы лежат в assets (каталог server/ подключён в build.gradle.kts).
     */
    suspend fun installAgent(config: ServerConfig, onLog: (String) -> Unit): String =
        withContext(Dispatchers.IO) {
            val session = Ssh.connect(config, trustStore)
            try {
                val dir = "/tmp/parental-agent"
                onLog("Подключение установлено")
                onLog("Готовим каталог $dir")
                Ssh.exec(session, "mkdir -p $dir && chmod 700 $dir", null, 15_000)

                for (name in listOf("pctl.py", "install.sh")) {
                    onLog("Загружаем $name")
                    val stream = try {
                        context.assets.open(name)
                    } catch (error: Exception) {
                        throw RemoteException(
                            "В сборке приложения нет файла $name. Нужно, чтобы каталог server/ " +
                                "лежал рядом с каталогом android/.",
                            RemoteException.Kind.REMOTE
                        )
                    }
                    stream.use { Ssh.upload(session, it, "$dir/$name") }
                }

                onLog("Запускаем установку, это может занять до минуты…")
                val sudo = if (config.sudoPassword.isNotBlank()) "sudo -S -p '' " else "sudo -n "
                val result = Ssh.exec(
                    session,
                    "LANG=C.UTF-8 ${sudo}bash $dir/install.sh",
                    config.sudoPassword.ifBlank { null },
                    240_000
                )

                val log = buildString {
                    if (result.stdout.isNotBlank()) append(result.stdout.trim())
                    if (result.stderr.isNotBlank()) {
                        if (isNotEmpty()) append('\n')
                        append(result.stderr.trim())
                    }
                }
                onLog(log.ifBlank { "Установка завершена" })

                if (result.exitCode != 0) {
                    throw RemoteException(
                        if (isSudoProblem(result)) {
                            "sudo не принял пароль. Введите пароль администратора в поле " +
                                "«Пароль sudo» и повторите установку."
                        } else {
                            "Установщик завершился с кодом ${result.exitCode}. Смотрите журнал выше."
                        },
                        if (isSudoProblem(result)) RemoteException.Kind.SUDO else RemoteException.Kind.REMOTE
                    )
                }
                log
            } finally {
                runCatching { session.disconnect() }
            }
        }

    // ---------------------------------------------------------------- транспорт

    private fun userArgs(config: ServerConfig): Array<String> =
        if (config.managedUser.isBlank()) emptyArray() else arrayOf("--user", config.managedUser)

    private suspend fun call(
        config: ServerConfig,
        vararg args: String,
        requireOk: Boolean = true,
        timeoutMs: Long = 60_000
    ): JSONObject = withContext(Dispatchers.IO) {
        if (!config.isComplete) {
            throw RemoteException("Заполните настройки подключения", RemoteException.Kind.CONNECTION)
        }
        val quote = args.joinToString(" ") { shellQuote(it) }
        val sudo = if (config.sudoPassword.isNotBlank()) "sudo -S -p '' " else "sudo -n "
        val command = "LANG=C.UTF-8 LC_ALL=C.UTF-8 ${sudo}${AGENT}${if (quote.isEmpty()) "" else " $quote"}"
        val stdin = config.sudoPassword.ifBlank { null }

        val session = Ssh.connect(config, trustStore)
        val result = try {
            Ssh.exec(session, command, stdin, timeoutMs)
        } finally {
            runCatching { session.disconnect() }
        }
        parseResult(result, requireOk)
    }

    private fun parseResult(result: ExecResult, requireOk: Boolean): JSONObject {
        val stdout = result.stdout.trim()
        val parsed = if (stdout.startsWith("{")) {
            runCatching { JSONObject(stdout) }.getOrNull()
        } else {
            null
        }

        if (result.exitCode == 0 && parsed == null) {
            throw RemoteException(
                "Агент вернул неожиданный ответ: ${stdout.take(160)}",
                RemoteException.Kind.REMOTE
            )
        }
        if (parsed != null) {
            if (!parsed.optBoolean("ok", false) && requireOk) {
                throw RemoteException(
                    parsed.optString("error", "Ошибка агента"),
                    RemoteException.Kind.REMOTE
                )
            }
            return parsed
        }
        if (result.exitCode == -1) {
            throw RemoteException("Команда не ответила вовремя", RemoteException.Kind.CONNECTION)
        }

        val stderr = result.stderr.trim()
        throw when {
            isSudoProblem(result) -> RemoteException(
                "sudo не принял пароль. Укажите пароль администратора в настройках " +
                    "или установите правило sudoers (кнопка «Установить агент»).",
                RemoteException.Kind.SUDO
            )

            result.exitCode == 127 || stderr.contains("command not found", true) -> RemoteException(
                "Агент не установлен на компьютере. Откройте «Настройки» → «Установить агент».",
                RemoteException.Kind.AGENT_MISSING
            )

            stderr.contains("invalid choice", true) || stderr.contains("unrecognized arguments", true) ->
                RemoteException(
                    "Агент на компьютере устарел: нажмите «Установить или обновить агент» " +
                        "в настройках, чтобы появились новые команды.",
                    RemoteException.Kind.REMOTE
                )

            else -> RemoteException(
                stderr.ifBlank { "Команда завершилась с кодом ${result.exitCode}" },
                RemoteException.Kind.REMOTE
            )
        }
    }

    private fun isSudoProblem(result: ExecResult): Boolean {
        val text = (result.stderr + "\n" + result.stdout).lowercase()
        return text.contains("a password is required") ||
            text.contains("a terminal is required") ||
            text.contains("incorrect password attempt") ||
            text.contains("sorry, try again") ||
            text.contains("no askpass program specified")
    }

    private fun shellQuote(value: String): String = "'" + value.replace("'", "'\\''") + "'"

    private companion object {
        const val AGENT = "/opt/parental/pctl.py"
    }
}
