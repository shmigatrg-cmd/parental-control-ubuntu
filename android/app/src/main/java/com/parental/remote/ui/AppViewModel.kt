package com.parental.remote.ui

import android.app.Application
import android.graphics.BitmapFactory
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.parental.remote.data.AgentStatus
import com.parental.remote.data.ParentalRepository
import com.parental.remote.data.RemoteException
import com.parental.remote.data.RunningApp
import com.parental.remote.data.Schedule
import com.parental.remote.data.ServerConfig
import com.parental.remote.data.UserStatus
import com.parental.remote.ui.theme.ThemeAccent
import com.parental.remote.ui.theme.UiStyle
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

enum class Tab { HOME, APPS, SITES, SETTINGS }

data class UiState(
    val config: ServerConfig = ServerConfig(),
    val tab: Tab = Tab.HOME,
    val loading: Boolean = false,
    val status: AgentStatus? = null,
    val runningApps: List<RunningApp> = emptyList(),
    val error: String? = null,
    val toast: String? = null,
    val dialogText: String? = null,
    val pendingFingerprint: String? = null,
    val installLog: String = "",
    val installing: Boolean = false,
    val lastSync: String = "",
    val hostKey: String = "",
    val accent: ThemeAccent = ThemeAccent.SYSTEM,
    val style: UiStyle = UiStyle.CLASSIC,
    val screenshot: ImageBitmap? = null,
    val screenshotLoading: Boolean = false,
    val toolsLog: String = "",
    val toolsInstalling: Boolean = false
) {
    val configured: Boolean get() = config.isComplete
    val selected: UserStatus? get() = status?.user(config.managedUser)
}

class AppViewModel(application: Application) : AndroidViewModel(application) {

    private val repository = ParentalRepository(application)
    private val _state = MutableStateFlow(UiState(config = repository.loadConfig()))
    val state: StateFlow<UiState> = _state.asStateFlow()

    init {
        val config = _state.value.config
        _state.update {
            it.copy(
                hostKey = repository.fingerprint(config).orEmpty(),
                accent = ThemeAccent.fromKey(repository.loadAccent()),
                style = UiStyle.fromKey(repository.loadStyle())
            )
        }
        if (config.isComplete) refresh()
    }

    // ------------------------------------------------------------- оформление

    fun setAccent(accent: ThemeAccent) {
        repository.saveAccent(accent.key)
        _state.update { it.copy(accent = accent) }
    }

    fun setStyle(style: UiStyle) {
        repository.saveStyle(style.key)
        _state.update { it.copy(style = style) }
    }

    // ------------------------------------------------------------- навигация

    fun selectTab(tab: Tab) = _state.update { it.copy(tab = tab) }

    fun clearMessages() = _state.update { it.copy(error = null, toast = null) }

    fun dismissDialog() = _state.update { it.copy(dialogText = null) }

    // ------------------------------------------------------------- настройки

    fun refresh() = task { loadStatusInternal() }

    fun saveConfig(config: ServerConfig) {
        repository.saveConfig(config)
        _state.update {
            it.copy(
                config = config,
                status = null,
                runningApps = emptyList(),
                hostKey = repository.fingerprint(config).orEmpty()
            )
        }
        if (config.isComplete) refresh()
    }

    fun trustHostKey() {
        val fingerprint = _state.value.pendingFingerprint ?: return
        repository.rememberFingerprint(_state.value.config, fingerprint)
        _state.update {
            it.copy(
                pendingFingerprint = null,
                error = null,
                toast = "Ключ сервера сохранён",
                hostKey = fingerprint
            )
        }
        refresh()
    }

    fun dismissHostKey() = _state.update { it.copy(pendingFingerprint = null) }

    fun forgetHostKey() {
        repository.forgetFingerprint(_state.value.config)
        _state.update { it.copy(toast = "Ключ сервера забыт", hostKey = "") }
    }

    fun testConnection(config: ServerConfig) = task {
        val report = repository.selftest(config)
        _state.update { it.copy(dialogText = report) }
    }

    // ------------------------------------------------------------- действия

    fun addTime(minutes: Int) = mutation("Добавлено $minutes мин") { config ->
        repository.addTime(config, minutes)
    }

    fun subtractTime(minutes: Int) = mutation("Отнято $minutes мин") { config ->
        repository.subTime(config, minutes)
    }

    fun setLimit(minutes: Int) = mutation("Новый лимит: $minutes мин") { config ->
        repository.setLimit(config, minutes)
    }

    fun setSchedule(schedule: Schedule) = mutation("Расписание сохранено") { config ->
        repository.setSchedule(config, schedule)
    }

    fun setEnabled(enabled: Boolean) =
        mutation(if (enabled) "Контроль включён" else "Контроль выключен") { config ->
            repository.setEnabled(config, enabled)
        }

    fun lockScreen() = mutation("Экран заблокирован") { config -> repository.lock(config) }

    fun logout() = mutation("Сеанс завершён") { config -> repository.logout(config) }

    fun shutdown() = mutation("Отправлена команда выключения") { config ->
        repository.power(config, "shutdown")
    }

    fun reboot() = mutation("Отправлена команда перезагрузки") { config ->
        repository.power(config, "reboot")
    }

    fun blockSite(domain: String) = mutation("Сайт заблокирован") { config ->
        repository.blockSite(config, domain)
    }

    fun unblockSite(domain: String) = mutation("Сайт разблокирован") { config ->
        repository.unblockSite(config, domain)
    }

    fun unblockApp(id: String) = mutation("Приложение разблокировано") { config ->
        repository.unblockApp(config, id)
    }

    fun setAppLimit(pattern: String, minutes: Int) =
        mutation("Лимит: $minutes мин в день") { config ->
            repository.setAppLimit(config, pattern, minutes)
        }

    fun removeAppLimit(id: String) = mutation("Лимит снят") { config ->
        repository.removeAppLimit(config, id)
    }

    fun resetAppLimit(id: String) = mutation("Счётчик сброшен") { config ->
        repository.resetAppLimit(config, id)
    }

    fun blockApp(text: String) = task {
        val value = text.trim()
        if (value.isEmpty()) return@task
        val config = requireConfig()
        val result = repository.blockApp(config, value)
        val killed = result.optJSONArray("killed")?.length() ?: 0
        val status = repository.status(config)
        _state.update {
            it.copy(
                status = status,
                toast = if (killed > 0) {
                    "Заблокировано, остановлено процессов: $killed"
                } else {
                    "Правило добавлено"
                }
            )
        }
    }

    fun loadRunningApps() = task {
        val config = requireConfig()
        val apps = repository.runningApps(config)
        _state.update {
            it.copy(
                runningApps = apps,
                toast = if (apps.isEmpty()) {
                    "Ничего не найдено: возможно, сеанс пользователя выключен"
                } else {
                    null
                }
            )
        }
    }

    /** Закрыть приложение целиком — как kill в терминале. */
    fun killApp(pid: Int) = task {
        val config = requireConfig()
        val result = repository.killApp(config, pid)
        val name = result.optString("name", "приложение")
        val count = result.optJSONArray("pids")?.length() ?: 0
        val apps = runCatching { repository.runningApps(config) }.getOrDefault(emptyList())
        _state.update {
            it.copy(
                runningApps = apps,
                toast = if (count > 1) "Закрыто: $name ($count процессов)" else "Закрыто: $name"
            )
        }
    }

    /** Снимок экрана компьютера: отдельный флаг загрузки, потому что это долго. */
    fun showScreen() {
        if (_state.value.screenshotLoading) return
        viewModelScope.launch {
            _state.update { it.copy(screenshotLoading = true) }
            try {
                val config = requireConfig()
                val shot = repository.screenshot(config)
                val bitmap = withContext(Dispatchers.Default) {
                    BitmapFactory.decodeByteArray(shot.bytes, 0, shot.bytes.size)?.asImageBitmap()
                } ?: throw RemoteException(
                    "Не удалось разобрать изображение",
                    RemoteException.Kind.REMOTE
                )
                _state.update { it.copy(screenshot = bitmap, screenshotLoading = false) }
            } catch (error: RemoteException) {
                if (error.kind == RemoteException.Kind.HOST_KEY) {
                    _state.update { it.copy(pendingFingerprint = error.fingerprint) }
                }
                _state.update {
                    it.copy(
                        error = error.message ?: "Не удалось получить снимок экрана",
                        screenshotLoading = false
                    )
                }
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                _state.update {
                    it.copy(
                        error = error.message ?: "Не удалось получить снимок экрана",
                        screenshotLoading = false
                    )
                }
            }
        }
    }

    fun dismissScreenshot() = _state.update { it.copy(screenshot = null) }

    /** Доустановка утилит снятия экрана через apt (нужен только рабочий доступ). */
    fun installTools() {
        if (_state.value.toolsInstalling) return
        viewModelScope.launch {
            _state.update { it.copy(toolsInstalling = true, toolsLog = "") }
            try {
                val config = _state.value.config
                if (!config.isComplete) {
                    throw RemoteException(
                        "Заполните настройки подключения",
                        RemoteException.Kind.CONNECTION
                    )
                }
                val json = repository.installTools(config)
                val log = json.optString("log", "")
                val count = json.optJSONArray("installed")?.length() ?: 0
                _state.update {
                    it.copy(
                        toolsInstalling = false,
                        toolsLog = log.ifBlank { "Пакеты уже были установлены" },
                        toast = if (count > 0) {
                            "Установлено пакетов: $count"
                        } else {
                            "Средства снятия экрана уже установлены"
                        }
                    )
                }
            } catch (error: RemoteException) {
                if (error.kind == RemoteException.Kind.HOST_KEY) {
                    _state.update { it.copy(pendingFingerprint = error.fingerprint) }
                }
                _state.update {
                    it.copy(
                        toolsInstalling = false,
                        error = error.message ?: "Не удалось установить пакеты"
                    )
                }
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                _state.update {
                    it.copy(
                        toolsInstalling = false,
                        error = error.message ?: "Не удалось установить пакеты"
                    )
                }
            }
        }
    }

    fun installAgent(config: ServerConfig) {
        if (_state.value.installing) return
        viewModelScope.launch {
            _state.update { it.copy(installing = true, installLog = "", error = null) }
            try {
                repository.installAgent(config) { line ->
                    _state.update { current ->
                        current.copy(
                            installLog = if (current.installLog.isEmpty()) line
                            else current.installLog + "\n" + line
                        )
                    }
                }
                _state.update { it.copy(toast = "Агент установлен") }
                runCatching { loadStatusInternal() }
            } catch (error: RemoteException) {
                if (error.kind == RemoteException.Kind.HOST_KEY) {
                    _state.update { it.copy(pendingFingerprint = error.fingerprint) }
                }
                _state.update { it.copy(error = error.message ?: "Ошибка установки") }
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                _state.update { it.copy(error = error.message ?: "Ошибка установки") }
            } finally {
                _state.update { it.copy(installing = false) }
            }
        }
    }

    // ------------------------------------------------------------- внутреннее

    private suspend fun loadStatusInternal() {
        val config = _state.value.config
        if (!config.isComplete) return
        val status = repository.status(config)
        var updated = config
        if (updated.managedUser.isBlank()) {
            val names = status.users.map { it.user }
            if (names.size == 1) {
                updated = updated.copy(managedUser = names.first())
                repository.saveConfig(updated)
            }
        }
        _state.update {
            it.copy(
                config = updated,
                status = status,
                lastSync = SimpleDateFormat("HH:mm:ss", Locale.getDefault()).format(Date()),
                hostKey = repository.fingerprint(updated).orEmpty()
            )
        }
    }

    private fun requireConfig(): ServerConfig {
        val config = _state.value.config
        if (!config.isComplete) {
            throw RemoteException(
                "Сначала заполните настройки подключения",
                RemoteException.Kind.CONNECTION
            )
        }
        if (config.managedUser.isBlank()) {
            throw RemoteException(
                "Выберите управляемую учётную запись в настройках",
                RemoteException.Kind.CONNECTION
            )
        }
        return config
    }

    private fun mutation(
        message: String?,
        block: suspend (ServerConfig) -> JSONObject
    ) = task {
        val config = requireConfig()
        block(config)
        val status = repository.status(config)
        _state.update { it.copy(status = status, toast = message) }
    }

    private fun task(block: suspend () -> Unit) {
        viewModelScope.launch {
            if (_state.value.loading) return@launch
            _state.update { it.copy(loading = true) }
            try {
                block()
            } catch (error: RemoteException) {
                if (error.kind == RemoteException.Kind.HOST_KEY) {
                    _state.update { it.copy(pendingFingerprint = error.fingerprint) }
                }
                _state.update { it.copy(error = error.message ?: "Ошибка связи") }
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                _state.update { it.copy(error = error.message ?: "Неизвестная ошибка") }
            } finally {
                _state.update { it.copy(loading = false) }
            }
        }
    }
}
