@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package com.parental.remote.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import com.parental.remote.data.ServerConfig
import com.parental.remote.ui.AppViewModel
import com.parental.remote.ui.SectionCard
import com.parental.remote.ui.UiState
import com.parental.remote.ui.theme.ThemeAccent
import com.parental.remote.ui.theme.UiStyle

@Composable
fun SettingsScreen(state: UiState, viewModel: AppViewModel) {
    var host by remember(state.config.host) { mutableStateOf(state.config.host) }
    var port by remember(state.config.port) { mutableStateOf(state.config.port.toString()) }
    var user by remember(state.config.user) { mutableStateOf(state.config.user) }
    var password by remember(state.config.password) { mutableStateOf(state.config.password) }
    var sudoPassword by remember(state.config.sudoPassword) { mutableStateOf(state.config.sudoPassword) }
    var managedUser by remember(state.config.managedUser) { mutableStateOf(state.config.managedUser) }
    var passwordVisible by remember { mutableStateOf(false) }
    var sudoVisible by remember { mutableStateOf(false) }
    var showUserPicker by remember { mutableStateOf(false) }

    val draft = ServerConfig(
        host = host.trim(),
        port = port.toIntOrNull() ?: 22,
        user = user.trim(),
        password = password,
        sudoPassword = sudoPassword,
        managedUser = managedUser.trim()
    )

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        SectionCard(title = "Подключение к ноутбуку") {
            OutlinedTextField(
                value = host,
                onValueChange = { host = it },
                label = { Text("IP-адрес или имя компьютера") },
                placeholder = { Text("192.168.1.10") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
            OutlinedTextField(
                value = port,
                onValueChange = { input -> port = input.filter { it.isDigit() }.take(5) },
                label = { Text("Порт SSH") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.fillMaxWidth()
            )
            OutlinedTextField(
                value = user,
                onValueChange = { user = it },
                label = { Text("Логин администратора") },
                placeholder = { Text("parent") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
            OutlinedTextField(
                value = password,
                onValueChange = { password = it },
                label = { Text("Пароль SSH") },
                singleLine = true,
                visualTransformation = if (passwordVisible) VisualTransformation.None
                else PasswordVisualTransformation(),
                modifier = Modifier.fillMaxWidth()
            )
            TextButton(onClick = { passwordVisible = !passwordVisible }) {
                Text(if (passwordVisible) "Скрыть пароль" else "Показать пароль")
            }

            OutlinedTextField(
                value = sudoPassword,
                onValueChange = { sudoPassword = it },
                label = { Text("Пароль sudo (необязательно)") },
                singleLine = true,
                visualTransformation = if (sudoVisible) VisualTransformation.None
                else PasswordVisualTransformation(),
                modifier = Modifier.fillMaxWidth()
            )
            Text(
                "Нужен только для первой установки агента (и если правило sudoers удалили). " +
                    "После установки поле можно очистить: агент запускается через правило " +
                    "sudoers, а пароль администратора на телефоне не хранится.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            TextButton(onClick = { sudoVisible = !sudoVisible }) {
                Text(if (sudoVisible) "Скрыть пароль sudo" else "Показать пароль sudo")
            }

            Button(
                onClick = { viewModel.saveConfig(draft) },
                enabled = host.isNotBlank() && user.isNotBlank() && password.isNotBlank(),
                modifier = Modifier.fillMaxWidth()
            ) { Text("Сохранить и подключиться") }

            OutlinedButton(
                onClick = { viewModel.testConnection(draft) },
                modifier = Modifier.fillMaxWidth()
            ) { Text("Проверить подключение") }
        }

        SectionCard(title = "Учётная запись под контролем") {
            OutlinedTextField(
                value = managedUser,
                onValueChange = { managedUser = it },
                label = { Text("Имя пользователя") },
                placeholder = { Text("kid") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(
                    onClick = { showUserPicker = true },
                    modifier = Modifier.weight(1f)
                ) { Text("Выбрать из списка") }
                OutlinedButton(
                    onClick = { viewModel.saveConfig(draft.copy(managedUser = managedUser.trim())) },
                    modifier = Modifier.weight(1f)
                ) { Text("Применить") }
            }
            Text(
                "Это отдельная учётная запись ребёнка на ноутбуке. Логин администратора " +
                    "указывается выше — под ним приложение подключается по SSH.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }

        SectionCard(title = "Тема оформления") {
            Text(
                "Стиль меняет палитру, форму карточек и шрифт подписей.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            UiStyle.values().forEach { option ->
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable { viewModel.setStyle(option) },
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    RadioButton(
                        selected = state.style == option,
                        onClick = { viewModel.setStyle(option) }
                    )
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = option.label,
                            style = MaterialTheme.typography.bodyLarge
                        )
                        Text(
                            text = option.hint,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                    Text(
                        text = "●",
                        color = styleColor(option),
                        style = MaterialTheme.typography.titleMedium
                    )
                }
            }
        }

        if (state.style == UiStyle.CLASSIC) {
            SectionCard(title = "Цвет") {
                Text(
                    "Акцентный цвет классической темы. «Как в системе» на Android 12+ берёт цвета с обоев.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                ThemeAccent.values().forEach { option ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { viewModel.setAccent(option) },
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        RadioButton(
                            selected = state.accent == option,
                            onClick = { viewModel.setAccent(option) }
                        )
                        Text(
                            text = option.label,
                            style = MaterialTheme.typography.bodyLarge,
                            modifier = Modifier.weight(1f)
                        )
                        Text(
                            text = "●",
                            color = accentColor(option),
                            style = MaterialTheme.typography.titleMedium
                        )
                    }
                }
            }
        }

        SectionCard(title = "Агент на компьютере") {
            val status = state.status
            if (status != null) {
                Text(
                    "Версия ${status.version}, компьютер ${status.hostname}",
                    style = MaterialTheme.typography.bodyMedium
                )
            } else {
                Text(
                    "Агент ещё не отвечал.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            Button(
                onClick = { viewModel.installAgent(draft) },
                enabled = !state.installing && host.isNotBlank() && user.isNotBlank() && password.isNotBlank(),
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(if (state.installing) "Установка…" else "Установить или обновить агент")
            }
            Text(
                "Приложение загрузит pctl.py и install.sh по SFTP в /tmp и запустит установщик " +
                    "через sudo. Нужны права администратора на ноутбуке.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            if (state.installLog.isNotBlank()) {
                HorizontalDivider()
                Text(
                    text = state.installLog,
                    style = MaterialTheme.typography.bodySmall,
                    fontFamily = FontFamily.Monospace,
                    modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(max = 260.dp)
                        .verticalScroll(rememberScrollState())
                )
            }

            HorizontalDivider()

            OutlinedButton(
                onClick = { viewModel.installTools() },
                enabled = !state.toolsInstalling && host.isNotBlank() && user.isNotBlank() && password.isNotBlank(),
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(
                    if (state.toolsInstalling) "Установка пакетов…"
                    else "Установить средства снятия экрана"
                )
            }
            Text(
                "Нужно для кнопки «Показать экран»: ставит gnome-screenshot и grim через apt, " +
                    "если их ещё нет на компьютере.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            if (state.toolsLog.isNotBlank()) {
                HorizontalDivider()
                Text(
                    text = state.toolsLog,
                    style = MaterialTheme.typography.bodySmall,
                    fontFamily = FontFamily.Monospace,
                    modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(max = 220.dp)
                        .verticalScroll(rememberScrollState())
                )
            }
        }

        SectionCard(title = "Ключ сервера") {
            Text(
                text = if (state.hostKey.isBlank()) "Ключ ещё не подтверждён"
                else state.hostKey,
                style = MaterialTheme.typography.bodySmall,
                fontFamily = FontFamily.Monospace
            )
            Text(
                "При первом подключении приложение покажет отпечаток ключа SSH. " +
                    "Сверьте его с ноутбуком: ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            OutlinedButton(
                onClick = { viewModel.forgetHostKey() },
                modifier = Modifier.fillMaxWidth()
            ) { Text("Забыть ключ") }
        }

        SectionCard(title = "Как это работает") {
            Text(
                "1. На ноутбуке должна быть включена служба ssh и установлен агент pctl.\n" +
                    "2. Приложение подключается по SSH и запускает команды агента через sudo.\n" +
                    "3. Служба parental-agent раз в 20 секунд считает время сеанса, блокирует экран " +
                    "при исчерпании лимита, гасит запрещённые программы и следит за расписанием.\n" +
                    "4. Все настройки хранятся на ноутбуке, приложение только отдаёт команды.",
                style = MaterialTheme.typography.bodySmall
            )
            Text(
                "Подробная инструкция — в файле README.md рядом с проектом.",
                style = MaterialTheme.typography.bodySmall,
                fontWeight = FontWeight.Medium
            )
        }
    }

    if (showUserPicker) {
        UserPickerDialog(
            users = state.status?.systemUsers ?: emptyList(),
            onSelect = { name ->
                managedUser = name
                showUserPicker = false
            },
            onDismiss = { showUserPicker = false }
        )
    }
}

private fun accentColor(accent: ThemeAccent): Color = when (accent) {
    ThemeAccent.GREEN -> Color(0xFF2E6B4F)
    ThemeAccent.YELLOW -> Color(0xFFC9A227)
    ThemeAccent.BLUE -> Color(0xFF1E5FA8)
    ThemeAccent.SYSTEM -> Color(0xFF8A8A8A)
}

private fun styleColor(style: UiStyle): Color = when (style) {
    UiStyle.CLASSIC -> Color(0xFF2E6B4F)
    UiStyle.IOS -> Color(0xFF3E9B72)
    UiStyle.CYBER -> Color(0xFF3BE08A)
    UiStyle.MINIMAL -> Color(0xFF2F7D5B)
}

@Composable
private fun UserPickerDialog(
    users: List<String>,
    onSelect: (String) -> Unit,
    onDismiss: () -> Unit
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Учётные записи на компьютере") },
        text = {
            Column(
                modifier = Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                if (users.isEmpty()) {
                    Text(
                        "Список пуст. Сначала сохраните настройки и подключитесь.",
                        style = MaterialTheme.typography.bodyMedium
                    )
                } else {
                    users.forEach { name ->
                        TextButton(
                            onClick = { onSelect(name) },
                            modifier = Modifier.fillMaxWidth()
                        ) { Text(name) }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(onClick = onDismiss) { Text("Закрыть") }
        }
    )
}
