@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package com.parental.remote.ui.screens

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.parental.remote.data.Schedule
import com.parental.remote.data.UserStatus
import com.parental.remote.ui.AppViewModel
import com.parental.remote.ui.DAYS_ORDER
import com.parental.remote.ui.DAY_LABELS
import com.parental.remote.ui.EmptyStateCard
import com.parental.remote.ui.LabeledRow
import com.parental.remote.ui.Pill
import com.parental.remote.ui.SectionCard
import com.parental.remote.ui.SetupCard
import com.parental.remote.ui.Tab
import com.parental.remote.ui.UiState
import com.parental.remote.ui.formatMinutes
import com.parental.remote.ui.scheduleSummary
import com.parental.remote.ui.theme.LocalStyle

private enum class HomeAction { LOCK, LOGOUT, SHUTDOWN, REBOOT }

@Composable
fun HomeScreen(state: UiState, viewModel: AppViewModel) {
    var showTimeDialog by remember { mutableStateOf(false) }
    var showLimitDialog by remember { mutableStateOf(false) }
    var showScheduleDialog by remember { mutableStateOf(false) }
    var confirmAction by remember { mutableStateOf<HomeAction?>(null) }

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
            if (user == null) {
                EmptyStateCard(state, viewModel::refresh)
            } else {
                if (state.config.managedUser.isBlank()) {
                    SectionCard(title = "Не выбрана учётная запись") {
                        Text(
                            "Выберите, за кем следит контроль: без этого команды не выполняются.",
                            style = MaterialTheme.typography.bodyMedium
                        )
                        Button(
                            onClick = { viewModel.selectTab(Tab.SETTINGS) },
                            modifier = Modifier.fillMaxWidth()
                        ) { Text("Выбрать в настройках") }
                    }
                }
                ComputerCard(state, user)
                RemainingCard(user)
                TimeButtons(
                    onAdd = viewModel::addTime,
                    onSubtract = viewModel::subtractTime,
                    onCustom = { showTimeDialog = true }
                )
                SessionCard(
                    onLock = { confirmAction = HomeAction.LOCK },
                    onLogout = { confirmAction = HomeAction.LOGOUT },
                    onShutdown = { confirmAction = HomeAction.SHUTDOWN },
                    onReboot = { confirmAction = HomeAction.REBOOT },
                    onShowScreen = viewModel::showScreen,
                    screenshotLoading = state.screenshotLoading
                )
                LimitCard(user) { showLimitDialog = true }
                ScheduleCard(
                    user = user,
                    onChangeEnabled = { enabled ->
                        viewModel.setSchedule(user.schedule.copy(enabled = enabled))
                    },
                    onEdit = { showScheduleDialog = true }
                )
                if (user.events.isNotEmpty()) {
                    EventsCard(user)
                }
            }
        }
        Spacer(Modifier.height(8.dp))
    }

    if (showTimeDialog) {
        TimeDialog(
            onDismiss = { showTimeDialog = false },
            onApply = { minutes, add ->
                showTimeDialog = false
                if (add) viewModel.addTime(minutes) else viewModel.subtractTime(minutes)
            }
        )
    }

    if (showLimitDialog) {
        LimitDialog(
            current = state.selected?.limitMin ?: 120,
            onDismiss = { showLimitDialog = false },
            onApply = { minutes ->
                showLimitDialog = false
                viewModel.setLimit(minutes)
            }
        )
    }

    if (showScheduleDialog) {
        ScheduleDialog(
            schedule = state.selected?.schedule ?: Schedule(),
            onDismiss = { showScheduleDialog = false },
            onApply = { schedule ->
                showScheduleDialog = false
                viewModel.setSchedule(schedule)
            }
        )
    }

    confirmAction?.let { action ->
        ConfirmDialog(
            action = action,
            onDismiss = { confirmAction = null },
            onConfirm = {
                confirmAction = null
                when (action) {
                    HomeAction.LOCK -> viewModel.lockScreen()
                    HomeAction.LOGOUT -> viewModel.logout()
                    HomeAction.SHUTDOWN -> viewModel.shutdown()
                    HomeAction.REBOOT -> viewModel.reboot()
                }
            }
        )
    }

    state.screenshot?.let { image ->
        ScreenshotDialog(
            image = image,
            onClose = viewModel::dismissScreenshot,
            onRefresh = viewModel::showScreen
        )
    }
}

@Composable
private fun ScreenshotDialog(image: ImageBitmap, onClose: () -> Unit, onRefresh: () -> Unit) {
    AlertDialog(
        onDismissRequest = onClose,
        title = { Text("Экран компьютера") },
        text = {
            Image(
                bitmap = image,
                contentDescription = "Снимок экрана",
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(10.dp)),
                contentScale = ContentScale.Fit
            )
        },
        confirmButton = {
            TextButton(onClick = onClose) { Text("Закрыть") }
        },
        dismissButton = {
            TextButton(onClick = onRefresh) { Text("Обновить") }
        }
    )
}

@Composable
private fun ComputerCard(state: UiState, user: UserStatus) {
    SectionCard {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Column {
                Text(
                    state.status?.hostname?.takeIf { it.isNotBlank() } ?: state.config.host,
                    style = MaterialTheme.typography.titleMedium
                )
                Text(
                    text = state.config.endpoint,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            if (state.lastSync.isNotBlank()) {
                Text(
                    text = state.lastSync,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Pill(if (user.enabled) "Контроль включён" else "Контроль выключен")
            Pill(if (user.sessionActive) "Сеанс активен" else "Сеанс не активен")
        }
        if (!user.inSchedule || user.sessionLocked) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (!user.inSchedule) {
                    Pill(
                        "Вне разрешённых часов",
                        MaterialTheme.colorScheme.errorContainer,
                        MaterialTheme.colorScheme.onErrorContainer
                    )
                }
                if (user.sessionLocked) {
                    Pill(
                        "Экран заблокирован",
                        MaterialTheme.colorScheme.errorContainer,
                        MaterialTheme.colorScheme.onErrorContainer
                    )
                }
            }
        }
    }
}

@Composable
private fun RemainingCard(user: UserStatus) {
    val style = LocalStyle.current
    when {
        style.ring -> IosRemainingCard(user)
        style.mono -> CyberRemainingCard(user)
        else -> PlainRemainingCard(user)
    }
}

@Composable
private fun IosRemainingCard(user: UserStatus) {
    SectionCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                Text(
                    "Осталось сегодня",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Text(
                    formatMinutes(user.remainingMin),
                    style = MaterialTheme.typography.displaySmall,
                    fontWeight = FontWeight.SemiBold
                )
                Text(
                    "Использовано ${formatMinutes(user.usedMin)} из ${formatMinutes(user.limitTotalMin)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            ProgressRing(progress = 1f - user.progress, diameter = 84.dp)
        }
    }
}

@Composable
private fun CyberRemainingCard(user: UserStatus) {
    SectionCard {
        Text(
            "Осталось",
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        Text(
            formatMinutes(user.remainingMin),
            style = MaterialTheme.typography.displaySmall,
            color = MaterialTheme.colorScheme.primary
        )
        LinearProgressIndicator(
            progress = { user.progress },
            modifier = Modifier
                .fillMaxWidth()
                .height(6.dp),
            color = MaterialTheme.colorScheme.primary,
            trackColor = MaterialTheme.colorScheme.surfaceVariant
        )
        Text(
            "${formatMinutes(user.usedMin)} / ${formatMinutes(user.limitTotalMin)}",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
    }
}

@Composable
private fun PlainRemainingCard(user: UserStatus) {
    SectionCard {
        Text(
            "Осталось сегодня",
            style = MaterialTheme.typography.labelLarge,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        Text(
            formatMinutes(user.remainingMin),
            style = MaterialTheme.typography.displaySmall,
            fontWeight = FontWeight.SemiBold
        )
        LinearProgressIndicator(
            progress = { user.progress },
            modifier = Modifier
                .fillMaxWidth()
                .height(8.dp),
            trackColor = MaterialTheme.colorScheme.surfaceVariant
        )
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            Text(
                "Использовано ${formatMinutes(user.usedMin)}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Text(
                "Лимит ${formatMinutes(user.limitTotalMin)}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
    }
}

@Composable
private fun ProgressRing(progress: Float, diameter: Dp) {
    val track = MaterialTheme.colorScheme.surfaceVariant
    val accent = MaterialTheme.colorScheme.primary
    Canvas(modifier = Modifier.size(diameter)) {
        val strokeWidth = 8.dp.toPx()
        val inset = strokeWidth / 2f
        val arcSize = Size(size.width - strokeWidth, size.height - strokeWidth)
        drawArc(
            color = track,
            startAngle = -90f,
            sweepAngle = 360f,
            useCenter = false,
            topLeft = Offset(inset, inset),
            size = arcSize,
            style = Stroke(width = strokeWidth, cap = StrokeCap.Round)
        )
        drawArc(
            color = accent,
            startAngle = -90f,
            sweepAngle = 360f * progress.coerceIn(0f, 1f),
            useCenter = false,
            topLeft = Offset(inset, inset),
            size = arcSize,
            style = Stroke(width = strokeWidth, cap = StrokeCap.Round)
        )
    }
}

@Composable
private fun TimeButtons(
    onAdd: (Int) -> Unit,
    onSubtract: (Int) -> Unit,
    onCustom: () -> Unit
) {
    SectionCard(title = "Время на сегодня") {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilledTonalButton(
                onClick = { onAdd(15) },
                modifier = Modifier.weight(1f),
                contentPadding = PaddingValues(horizontal = 4.dp, vertical = 8.dp)
            ) { Text("+15", style = MaterialTheme.typography.labelLarge) }

            FilledTonalButton(
                onClick = { onAdd(30) },
                modifier = Modifier.weight(1f),
                contentPadding = PaddingValues(horizontal = 4.dp, vertical = 8.dp)
            ) { Text("+30", style = MaterialTheme.typography.labelLarge) }

            OutlinedButton(
                onClick = { onSubtract(15) },
                modifier = Modifier.weight(1f),
                contentPadding = PaddingValues(horizontal = 4.dp, vertical = 8.dp)
            ) { Text("−15", style = MaterialTheme.typography.labelLarge) }

            OutlinedButton(
                onClick = { onSubtract(30) },
                modifier = Modifier.weight(1f),
                contentPadding = PaddingValues(horizontal = 4.dp, vertical = 8.dp)
            ) { Text("−30", style = MaterialTheme.typography.labelLarge) }
        }
        TextButton(onClick = onCustom, modifier = Modifier.fillMaxWidth()) {
            Text("Другое количество минут")
        }
    }
}

@Composable
private fun SessionCard(
    onLock: () -> Unit,
    onLogout: () -> Unit,
    onShutdown: () -> Unit,
    onReboot: () -> Unit,
    onShowScreen: () -> Unit,
    screenshotLoading: Boolean
) {
    SectionCard(title = "Сеанс и компьютер") {
        Button(onClick = onLock, modifier = Modifier.fillMaxWidth()) {
            Icon(Icons.Default.Lock, contentDescription = null)
            Spacer(Modifier.width(8.dp))
            Text("Заблокировать экран")
        }
        OutlinedButton(
            onClick = onShowScreen,
            enabled = !screenshotLoading,
            modifier = Modifier.fillMaxWidth()
        ) {
            Text(if (screenshotLoading) "Снимаем экран…" else "Показать экран")
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = onLogout, modifier = Modifier.weight(1f)) {
                Text("Завершить сеанс", style = MaterialTheme.typography.labelLarge)
            }
            OutlinedButton(onClick = onShutdown, modifier = Modifier.weight(1f)) {
                Text("Выключить ПК", style = MaterialTheme.typography.labelLarge)
            }
        }
        TextButton(onClick = onReboot, modifier = Modifier.fillMaxWidth()) {
            Text("Перезагрузить компьютер")
        }
    }
}

@Composable
private fun LimitCard(user: UserStatus, onEdit: () -> Unit) {
    SectionCard(title = "Дневной лимит") {
        LabeledRow("Всего на день", formatMinutes(user.limitTotalMin))
        LabeledRow("Начислено сверху", if (user.bonusMin == 0) "—" else "${user.bonusMin} мин")
        LabeledRow("Израсходовано", formatMinutes(user.usedMin))
        if (user.exhausted) {
            HorizontalDivider()
            Text(
                "Лимит исчерпан: экран блокируется автоматически.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error
            )
        }
        OutlinedButton(onClick = onEdit, modifier = Modifier.fillMaxWidth()) {
            Text("Изменить лимит")
        }
    }
}

@Composable
private fun ScheduleCard(
    user: UserStatus,
    onChangeEnabled: (Boolean) -> Unit,
    onEdit: () -> Unit
) {
    SectionCard(title = "Разрешённые часы") {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(scheduleSummary(user.schedule), style = MaterialTheme.typography.bodyMedium)
            }
            Switch(checked = user.schedule.enabled, onCheckedChange = onChangeEnabled)
        }
        OutlinedButton(onClick = onEdit, modifier = Modifier.fillMaxWidth()) {
            Text("Настроить дни и часы")
        }
    }
}

@Composable
private fun EventsCard(user: UserStatus) {
    SectionCard(title = "Журнал") {
        user.events.reversed().take(6).forEach { event ->
            Text(
                text = event,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
    }
}

@Composable
private fun TimeDialog(onDismiss: () -> Unit, onApply: (Int, Boolean) -> Unit) {
    var text by remember { mutableStateOf("20") }
    var subtract by remember { mutableStateOf(false) }
    val value = text.toIntOrNull() ?: 0

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Изменить время") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(
                        selected = !subtract,
                        onClick = { subtract = false },
                        label = { Text("Добавить") }
                    )
                    FilterChip(
                        selected = subtract,
                        onClick = { subtract = true },
                        label = { Text("Отнять") }
                    )
                }
                OutlinedTextField(
                    value = text,
                    onValueChange = { input -> text = input.filter { it.isDigit() }.take(4) },
                    label = { Text("Минуты") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number)
                )
            }
        },
        confirmButton = {
            TextButton(
                enabled = value in 1..600,
                onClick = { onApply(value, !subtract) }
            ) { Text("Применить") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Отмена") }
        }
    )
}

@Composable
private fun LimitDialog(current: Int, onDismiss: () -> Unit, onApply: (Int) -> Unit) {
    var text by remember { mutableStateOf(current.toString()) }
    val value = text.toIntOrNull() ?: 0

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Дневной лимит") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(
                    "Сколько минут в день можно пользоваться компьютером. 0 — запретить полностью.",
                    style = MaterialTheme.typography.bodyMedium
                )
                OutlinedTextField(
                    value = text,
                    onValueChange = { input -> text = input.filter { it.isDigit() }.take(4) },
                    label = { Text("Минут в день") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number)
                )
            }
        },
        confirmButton = {
            TextButton(
                enabled = value in 0..1440,
                onClick = { onApply(value) }
            ) { Text("Сохранить") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Отмена") }
        }
    )
}

@Composable
private fun ScheduleDialog(schedule: Schedule, onDismiss: () -> Unit, onApply: (Schedule) -> Unit) {
    var from by remember { mutableStateOf(schedule.from) }
    var to by remember { mutableStateOf(schedule.to) }
    var days by remember { mutableStateOf(schedule.days.toSet()) }
    val timeValid = Regex("^([01]?\\d|2[0-3]):[0-5]\\d$")

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Разрешённые часы") },
        text = {
            Column(
                modifier = Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                Text(
                    "Вне этих часов экран будет блокироваться. Если конец раньше начала, " +
                        "интервал считается через полночь.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = from,
                        onValueChange = { from = it.take(5) },
                        label = { Text("С") },
                        singleLine = true,
                        modifier = Modifier.weight(1f)
                    )
                    OutlinedTextField(
                        value = to,
                        onValueChange = { to = it.take(5) },
                        label = { Text("По") },
                        singleLine = true,
                        modifier = Modifier.weight(1f)
                    )
                }
                Text("Дни недели", style = MaterialTheme.typography.labelLarge)
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    DAYS_ORDER.chunked(4).forEach { chunk ->
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            chunk.forEach { day ->
                                FilterChip(
                                    selected = days.contains(day),
                                    onClick = {
                                        days = if (days.contains(day)) days - day else days + day
                                    },
                                    label = { Text(DAY_LABELS[day] ?: day) }
                                )
                            }
                        }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(
                enabled = timeValid.matches(from) && timeValid.matches(to) && days.isNotEmpty(),
                onClick = {
                    onApply(
                        Schedule(
                            enabled = true,
                            from = from,
                            to = to,
                            days = DAYS_ORDER.filter { days.contains(it) }
                        )
                    )
                }
            ) { Text("Сохранить") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Отмена") }
        }
    )
}

@Composable
private fun ConfirmDialog(action: HomeAction, onDismiss: () -> Unit, onConfirm: () -> Unit) {
    val title = when (action) {
        HomeAction.LOCK -> "Заблокировать экран?"
        HomeAction.LOGOUT -> "Завершить сеанс?"
        HomeAction.SHUTDOWN -> "Выключить компьютер?"
        HomeAction.REBOOT -> "Перезагрузить компьютер?"
    }
    val text = when (action) {
        HomeAction.LOCK -> "Экран на ноутбуке будет заблокирован сразу."
        HomeAction.LOGOUT -> "Все открытые программы пользователя будут закрыты."
        HomeAction.SHUTDOWN -> "Компьютер выключится. Несохранённые данные могут потеряться."
        HomeAction.REBOOT -> "Компьютер перезагрузится."
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = { Text(text) },
        confirmButton = {
            TextButton(
                onClick = onConfirm,
                colors = ButtonDefaults.textButtonColors(
                    contentColor = MaterialTheme.colorScheme.error
                )
            ) { Text("Да") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Отмена") }
        }
    )
}
