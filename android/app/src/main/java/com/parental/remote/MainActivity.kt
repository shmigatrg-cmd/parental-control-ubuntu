package com.parental.remote

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.lifecycle.viewmodel.compose.viewModel
import com.parental.remote.ui.AppViewModel
import com.parental.remote.ui.RootScreen
import com.parental.remote.ui.theme.ParentalTheme

class MainActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val viewModel: AppViewModel = viewModel()
            val state by viewModel.state.collectAsState()
            ParentalTheme(style = state.style, accent = state.accent) {
                RootScreen(viewModel)
            }
        }
    }
}
