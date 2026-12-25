package com.inventoryiq.counter.ui

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import dagger.hilt.android.AndroidEntryPoint

@AndroidEntryPoint
class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent { InventoryTheme { InventoryScreen(hiltViewModel()) } }
    }
}

private val LightColors = lightColorScheme(
    primary = Color(0xFF0B5C5E),
    onPrimary = Color.White,
    primaryContainer = Color(0xFFCDE8E8),
    onPrimaryContainer = Color(0xFF002021),
    secondaryContainer = Color(0xFFD9E5E5),
    onSecondaryContainer = Color(0xFF111E1E),
    background = Color(0xFFF7FAFA),
    surface = Color(0xFFF7FAFA),
    surfaceContainer = Color(0xFFEBF0F0),
)
private val DarkColors = darkColorScheme(
    primary = Color(0xFF8FD3D5),
    onPrimary = Color(0xFF003738),
    primaryContainer = Color(0xFF0B4F51),
    onPrimaryContainer = Color(0xFFCDE8E8),
    secondaryContainer = Color(0xFF324B4B),
    onSecondaryContainer = Color(0xFFCDE8E8),
    background = Color(0xFF0F1515),
    surface = Color(0xFF0F1515),
    surfaceContainer = Color(0xFF1A2222),
)

@Composable
fun InventoryTheme(content: @Composable () -> Unit) =
    MaterialTheme(if (isSystemInDarkTheme()) DarkColors else LightColors, content = content)
