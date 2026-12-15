@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package com.parental.remote.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.List
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import com.parental.remote.R
import com.parental.remote.ui.screens.AppsScreen
import com.parental.remote.ui.screens.HomeScreen
import com.parental.remote.ui.screens.SettingsScreen
import com.parental.remote.ui.screens.SitesScreen

@Composable
fun RootScreen(viewModel: AppViewModel) {
    val state by viewModel.state.collectAsState()
    val snackbarHostState = remember { SnackbarHostState() }
    val message = state.error ?: state.toast

    LaunchedEffect(message) {
        if (message != null) {
            snackbarHostState.showSnackbar(message)
            viewModel.clearMessages()
        }
    }

    BackHandler(enabled = state.tab != Tab.HOME) {
        viewModel.selectTab(Tab.HOME)
    }

    state.pendingFingerprint?.let { fingerprint ->
        HostKeyDialog(
            fingerprint = fingerprint,
            onTrust = viewModel::trustHostKey,
            onDismiss = viewModel::dismissHostKey
        )
    }

    state.dialogText?.let { report ->
        AlertDialog(
            onDismissRequest = viewModel::dismissDialog,
            title = { Text("Проверка подключения") },
            text = {
                Column(
                    modifier = Modifier.verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    Text(
                        text = report,
                        style = MaterialTheme.typography.bodySmall,
                        fontFamily = FontFamily.Monospace
                    )
                }
            },
            confirmButton = {
                TextButton(onClick = viewModel::dismissDialog) { Text("Закрыть") }
            }
        )
    }

    Scaffold(
        containerColor = Color.Transparent,
        topBar = {
            TopAppBar(
                title = { Text(titleFor(state.tab)) },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = Color.Transparent),
                actions = {
                    if (state.configured) {
                        IconButton(onClick = viewModel::refresh) {
                            Icon(Icons.Default.Refresh, contentDescription = "Обновить")
                        }
                    }
                }
            )
        },
        bottomBar = {
            NavigationBar(
                containerColor = MaterialTheme.colorScheme.surface.copy(alpha = 0.94f)
            ) {
                TabButton(Tab.HOME, Icons.Default.Home, R.string.tab_home, state.tab, viewModel)
                TabButton(Tab.APPS, Icons.Default.List, R.string.tab_apps, state.tab, viewModel)
                TabButton(Tab.SITES, Icons.Default.Share, R.string.tab_sites, state.tab, viewModel)
                TabButton(Tab.SETTINGS, Icons.Default.Settings, R.string.tab_settings, state.tab, viewModel)
            }
        },
        snackbarHost = { SnackbarHost(snackbarHostState) }
    ) { innerPadding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
        ) {
            when (state.tab) {
                Tab.HOME -> HomeScreen(state, viewModel)
                Tab.APPS -> AppsScreen(state, viewModel)
                Tab.SITES -> SitesScreen(state, viewModel)
                Tab.SETTINGS -> SettingsScreen(state, viewModel)
            }

            if (state.loading) {
                LinearProgressIndicator(
                    modifier = Modifier
                        .fillMaxWidth()
                        .align(Alignment.TopCenter)
                )
            }
        }
    }
}

@Composable
private fun titleFor(tab: Tab): String = when (tab) {
    Tab.HOME -> stringResource(R.string.tab_home)
    Tab.APPS -> stringResource(R.string.tab_apps)
    Tab.SITES -> stringResource(R.string.tab_sites)
    Tab.SETTINGS -> stringResource(R.string.tab_settings)
}

@Composable
private fun RowScope.TabButton(
    tab: Tab,
    icon: ImageVector,
    labelRes: Int,
    current: Tab,
    viewModel: AppViewModel
) {
    NavigationBarItem(
        selected = current == tab,
        onClick = { viewModel.selectTab(tab) },
        icon = { Icon(icon, contentDescription = null) },
        label = { Text(stringResource(labelRes)) }
    )
}

@Composable
private fun HostKeyDialog(
    fingerprint: String,
    onTrust: () -> Unit,
    onDismiss: () -> Unit
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Новый ключ сервера") },
        text = {
            Column(
                modifier = Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Text(
                    "Приложение подключается к этому компьютеру впервые. Сверьте отпечаток " +
                        "ключа с тем, что выдаёт на ноутбуке команда\n" +
                        "ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub\n" +
                        "Это защищает от подмены сервера.",
                    style = MaterialTheme.typography.bodyMedium
                )
                Text(
                    text = fingerprint,
                    style = MaterialTheme.typography.bodySmall,
                    fontFamily = FontFamily.Monospace
                )
            }
        },
        confirmButton = {
            TextButton(onClick = onTrust) { Text("Доверять") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Отмена") }
        }
    )
}
