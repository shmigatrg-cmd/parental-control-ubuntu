@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package com.parental.remote.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.parental.remote.data.Schedule
import com.parental.remote.ui.theme.LocalStyle

val DAYS_ORDER: List<String> = listOf("mon", "tue", "wed", "thu", "fri", "sat", "sun")

val DAY_LABELS: Map<String, String> = linkedMapOf(
    "mon" to "Пн",
    "tue" to "Вт",
    "wed" to "Ср",
    "thu" to "Чт",
    "fri" to "Пт",
    "sat" to "Сб",
    "sun" to "Вс"
)

fun formatMinutes(value: Double): String = formatMinutes(Math.round(value).toInt())

fun formatMinutes(value: Int): String {
    val total = if (value < 0) 0 else value
    val hours = total / 60
    val minutes = total % 60
    return when {
        hours > 0 && minutes > 0 -> "$hours ч $minutes мин"
        hours > 0 -> "$hours ч"
        else -> "$minutes мин"
    }
}

fun scheduleSummary(schedule: Schedule): String {
    if (!schedule.enabled) return "Без ограничения по часам"
    val days = DAYS_ORDER.mapNotNull { day ->
        if (schedule.days.contains(day)) DAY_LABELS[day] else null
    }
    val dayText = when {
        days.size == DAYS_ORDER.size -> "каждый день"
        days.isEmpty() -> "дни не выбраны"
        else -> days.joinToString(", ")
    }
    return "${schedule.from}–${schedule.to}, $dayText"
}

@Composable
fun SectionCard(
    title: String? = null,
    content: @Composable ColumnScope.() -> Unit
) {
    val style = LocalStyle.current
    Card(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(style.radius),
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceContainerHighest
        ),
        border = style.cardBorder,
        elevation = CardDefaults.cardElevation(
            defaultElevation = if (style.flat) 0.dp else 1.dp
        )
    ) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            if (title != null) {
                Text(
                    text = if (style.upperTitles) title.uppercase() else title,
                    style = MaterialTheme.typography.titleMedium
                )
            }
            content()
        }
    }
}

@Composable
fun Pill(
    text: String,
    container: Color = MaterialTheme.colorScheme.secondaryContainer,
    content: Color = MaterialTheme.colorScheme.onSecondaryContainer
) {
    val style = LocalStyle.current
    Surface(
        color = container,
        contentColor = content,
        shape = if (style.mono) RoundedCornerShape(4.dp) else MaterialTheme.shapes.large,
        border = if (style.mono) BorderStroke(1.dp, content.copy(alpha = 0.35f)) else null
    ) {
        Text(
            text = if (style.mono) text.uppercase() else text,
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
            style = MaterialTheme.typography.labelMedium
        )
    }
}

@Composable
fun LabeledRow(label: String, value: String) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        Text(
            text = value,
            style = MaterialTheme.typography.bodyMedium,
            fontWeight = FontWeight.Medium
        )
    }
}

@Composable
fun SetupCard(onOpenSettings: () -> Unit) {
    SectionCard(title = "Сначала настройте подключение") {
        Text(
            "Укажите IP-адрес ноутбука, логин и пароль учётной записи с правами sudo, " +
                "а затем установите агент — приложение сможет управлять временем и приложениями.",
            style = MaterialTheme.typography.bodyMedium
        )
        Button(onClick = onOpenSettings, modifier = Modifier.fillMaxWidth()) {
            Text("Открыть настройки")
        }
    }
}

@Composable
fun EmptyStateCard(state: UiState, onRefresh: () -> Unit) {
    SectionCard(title = "Нет данных с компьютера") {
        Text(
            if (state.loading) "Запрашиваем состояние…" else "Не удалось получить состояние. Проверьте подключение и нажмите «Обновить».",
            style = MaterialTheme.typography.bodyMedium
        )
        Button(onClick = onRefresh, modifier = Modifier.fillMaxWidth()) {
            Text("Обновить")
        }
    }
}
