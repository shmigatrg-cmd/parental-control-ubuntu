@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package com.parental.remote.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.parental.remote.ui.AppViewModel
import com.parental.remote.ui.SectionCard
import com.parental.remote.ui.SetupCard
import com.parental.remote.ui.Tab
import com.parental.remote.ui.UiState

@Composable
fun SitesScreen(state: UiState, viewModel: AppViewModel) {
    var draft by remember { mutableStateOf("") }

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
            SectionCard(title = "Заблокировать сайт") {
                OutlinedTextField(
                    value = draft,
                    onValueChange = { draft = it },
                    label = { Text("Домен") },
                    placeholder = { Text("youtube.com") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                Text(
                    "Домены прописываются в /etc/hosts ноутбука и действуют на всех пользователей. " +
                        "Браузеры с включённым «безопасным DNS» (DoH) могут обходить такую блокировку.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Button(
                    onClick = {
                        viewModel.blockSite(draft)
                        draft = ""
                    },
                    enabled = draft.isNotBlank(),
                    modifier = Modifier.fillMaxWidth()
                ) { Text("Заблокировать") }
            }

            SectionCard(title = "Заблокированные сайты") {
                val sites = state.status?.sites ?: emptyList()
                if (sites.isEmpty()) {
                    Text(
                        "Список пуст.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                } else {
                    sites.forEach { site ->
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(
                                site,
                                style = MaterialTheme.typography.bodyLarge,
                                modifier = Modifier.weight(1f)
                            )
                            IconButton(onClick = { viewModel.unblockSite(site) }) {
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
        }
    }
}
