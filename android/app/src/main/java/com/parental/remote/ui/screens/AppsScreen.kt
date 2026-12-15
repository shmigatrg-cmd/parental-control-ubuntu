@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package com.parental.remote.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.parental.remote.data.AppLimit
import com.parental.remote.data.RunningApp
import com.parental.remote.ui.AppViewModel
import com.parental.remote.ui.SectionCard
import com.parental.remote.ui.SetupCard
import com.parental.remote.ui.Tab
import com.parental.remote.ui.UiState
import com.parental.remote.ui.formatMinutes

@Composable
fun AppsScreen(state: UiState, viewModel: AppViewModel) {
    var draft by remember { mutableStateOf("") }
    var limitPattern by remember { mutableStateOf("") }
    var limitMinutes by remember { mutableStateOf("60") }
    var killTarget by remember { mutableStateOf<RunningApp?>(null) }

    val minutesValue = limitMinutes.toIntOrNull() ?: 0

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        if (!state.configured) {
            SetupCard(onOpenSettings = { viewModel.selectTab(Tab.SETTINGS) })
        } else {
            val user = state.selected

            SectionCard(title = "Заблокировать приложение") {
                OutlinedTextField(
                    value = draft,
                    onValueChange = { draft = it },
                    label = { Text("Имя процесса или часть команды") },
                    placeholder = { Text("minecraft") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                Text(
                    "Правило сравнивается с именем файла программы и её командной строкой " +
                        "без учёта регистра. Подойдёт и «minecraft», и «steam», и «firefox».",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Button(
                    onClick = {
                        viewModel.blockApp(draft)
                        draft = ""
                    },
                    enabled = draft.isNotBlank(),
                    modifier = Modifier.fillMaxWidth()
                ) { Text("Заблокировать") }
            }

            SectionCard(title = "Заблокированные приложения") {
                val apps = user?.blockedApps ?: emptyList()
                if (apps.isEmpty()) {
                    Text(
                        "Пока ничего не заблокировано.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                } else {
                    apps.forEach { app ->
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(app.label, style = MaterialTheme.typography.bodyLarge)
                                Text(
                                    app.pattern,
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                            IconButton(onClick = { viewModel.unblockApp(app.id) }) {
                                Icon(
                                    Icons.Default.Delete,
                                    contentDescription = "Разблокировать",
                                    tint = MaterialTheme.colorScheme.error
                                )
                            }
                        }
                    }
                }
            }

            SectionCard(title = "Лимит времени на приложение") {
                OutlinedTextField(
                    value = limitPattern,
                    onValueChange = { limitPattern = it },
                    label = { Text("Имя процесса") },
                    placeholder = { Text("minecraft") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                OutlinedTextField(
                    value = limitMinutes,
                    onValueChange = { input -> limitMinutes = input.filter { it.isDigit() }.take(4) },
                    label = { Text("Минут в день") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    modifier = Modifier.fillMaxWidth()
                )
                Text(
                    "Сколько времени в день можно проводить в этой программе. Когда лимит " +
                        "закончится, приложение закроется и не запустится до следующего дня.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Button(
                    onClick = {
                        viewModel.setAppLimit(limitPattern.trim(), minutesValue)
                        limitPattern = ""
                    },
                    enabled = limitPattern.isNotBlank() && minutesValue in 1..1440,
                    modifier = Modifier.fillMaxWidth()
                ) { Text("Добавить лимит") }

                val limits = user?.appLimits ?: emptyList()
                if (limits.isNotEmpty()) {
                    HorizontalDivider()
                    limits.forEach { limit ->
                        AppLimitRow(
                            limit = limit,
                            onReset = { viewModel.resetAppLimit(limit.id) },
                            onRemove = { viewModel.removeAppLimit(limit.id) }
                        )
                    }
                }
            }

            SectionCard(title = "Запущено сейчас") {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        "Список берётся с ноутбука",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    IconButton(onClick = viewModel::loadRunningApps) {
                        Icon(Icons.Default.Refresh, contentDescription = "Обновить список")
                    }
                }

                if (state.runningApps.isEmpty()) {
                    Text(
                        "Нажмите обновить, чтобы увидеть запущенные графические программы.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                } else {
                    state.runningApps.forEach { app ->
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(app.name, style = MaterialTheme.typography.bodyLarge)
                                Text(
                                    "pid ${app.pid}",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                            Column(horizontalAlignment = Alignment.End) {
                                TextButton(onClick = { killTarget = app }) {
                                    Text("Закрыть", style = MaterialTheme.typography.labelMedium)
                                }
                                TextButton(onClick = { viewModel.blockApp(app.name) }) {
                                    Text("Блокировать", style = MaterialTheme.typography.labelMedium)
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    killTarget?.let { app ->
        AlertDialog(
            onDismissRequest = { killTarget = null },
            title = { Text("Закрыть приложение?") },
            text = {
                Text(
                    "Все процессы «${app.name}» будут завершены — как команда kill в Linux. " +
                        "Несохранённые данные в программе могут потеряться."
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        killTarget = null
                        viewModel.killApp(app.pid)
                    }
                ) { Text("Закрыть") }
            },
            dismissButton = {
                TextButton(onClick = { killTarget = null }) { Text("Отмена") }
            }
        )
    }
}

@Composable
private fun AppLimitRow(limit: AppLimit, onReset: () -> Unit, onRemove: () -> Unit) {
    Column(modifier = Modifier.fillMaxWidth()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = Modifier.weight(1f)) {
                Text(limit.label, style = MaterialTheme.typography.bodyLarge)
                Text(
                    "${formatMinutes(limit.usedMin)} из ${formatMinutes(limit.limitMin)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = if (limit.exhausted) {
                        MaterialTheme.colorScheme.error
                    } else {
                        MaterialTheme.colorScheme.onSurfaceVariant
                    }
                )
            }
            TextButton(onClick = onReset) {
                Text("Сбросить", style = MaterialTheme.typography.labelMedium)
            }
            IconButton(onClick = onRemove) {
                Icon(
                    Icons.Default.Delete,
                    contentDescription = "Снять лимит",
                    tint = MaterialTheme.colorScheme.error
                )
            }
        }
        LinearProgressIndicator(
            progress = { limit.progress },
            modifier = Modifier
                .fillMaxWidth()
                .height(6.dp),
            trackColor = MaterialTheme.colorScheme.surfaceVariant
        )
    }
}
