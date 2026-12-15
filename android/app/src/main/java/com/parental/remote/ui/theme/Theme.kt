package com.parental.remote.ui.theme

import android.os.Build
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.parental.remote.R

/** Акцентный цвет классической темы. */
enum class ThemeAccent(val key: String, val label: String) {
    SYSTEM("system", "Как в системе"),
    GREEN("green", "Зелёная"),
    YELLOW("yellow", "Жёлтая"),
    BLUE("blue", "Синяя");

    companion object {
        fun fromKey(value: String?): ThemeAccent =
            values().firstOrNull { it.key == value } ?: SYSTEM
    }
}

// ---------------------------------------------------------------- классическая

private val GreenLight = lightColorScheme(
    primary = Color(0xFF2E6B4F),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFB2F2CF),
    onPrimaryContainer = Color(0xFF00210F),
    secondary = Color(0xFF4D6357),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFCFE9D9),
    onSecondaryContainer = Color(0xFF0A1F15),
    tertiary = Color(0xFF7A5C00),
    background = Color(0xFFF7FAF7),
    onBackground = Color(0xFF191C19),
    surface = Color(0xFFF7FAF7),
    onSurface = Color(0xFF191C19),
    surfaceVariant = Color(0xFFDCE5DD),
    onSurfaceVariant = Color(0xFF404943),
    surfaceContainerHighest = Color(0xFFE2EAE4),
    error = Color(0xFFBA1A1A)
)

private val GreenDark = darkColorScheme(
    primary = Color(0xFF96D5B2),
    onPrimary = Color(0xFF00391F),
    primaryContainer = Color(0xFF175233),
    onPrimaryContainer = Color(0xFFB2F2CF),
    secondary = Color(0xFFB4CCBD),
    onSecondary = Color(0xFF20352A),
    secondaryContainer = Color(0xFF364B40),
    onSecondaryContainer = Color(0xFFCFE9D9),
    tertiary = Color(0xFFE8C46A),
    background = Color(0xFF111412),
    onBackground = Color(0xFFE1E3DF),
    surface = Color(0xFF111412),
    onSurface = Color(0xFFE1E3DF),
    surfaceVariant = Color(0xFF404943),
    onSurfaceVariant = Color(0xFFC0C9C2),
    surfaceContainerHighest = Color(0xFF2A2F2B),
    error = Color(0xFFFFB4AB)
)

private val YellowLight = lightColorScheme(
    primary = Color(0xFF6D5E00),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFF8E287),
    onPrimaryContainer = Color(0xFF211B00),
    secondary = Color(0xFF675E3E),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFEFE1BC),
    onSecondaryContainer = Color(0xFF211B00),
    tertiary = Color(0xFF4A6357),
    background = Color(0xFFFDF9EF),
    onBackground = Color(0xFF1D1C16),
    surface = Color(0xFFFDF9EF),
    onSurface = Color(0xFF1D1C16),
    surfaceVariant = Color(0xFFE9E2CF),
    onSurfaceVariant = Color(0xFF4A4739),
    surfaceContainerHighest = Color(0xFFEEE7D4),
    error = Color(0xFFBA1A1A)
)

private val YellowDark = darkColorScheme(
    primary = Color(0xFFE9C349),
    onPrimary = Color(0xFF3A3000),
    primaryContainer = Color(0xFF544600),
    onPrimaryContainer = Color(0xFFF8E287),
    secondary = Color(0xFFD5C7A4),
    onSecondary = Color(0xFF37301C),
    secondaryContainer = Color(0xFF4F4633),
    onSecondaryContainer = Color(0xFFEFE1BC),
    tertiary = Color(0xFFB1CCBE),
    background = Color(0xFF15130C),
    onBackground = Color(0xFFE8E2D3),
    surface = Color(0xFF15130C),
    onSurface = Color(0xFFE8E2D3),
    surfaceVariant = Color(0xFF4A4739),
    onSurfaceVariant = Color(0xFFCDC6B0),
    surfaceContainerHighest = Color(0xFF2C2920),
    error = Color(0xFFFFB4AB)
)

private val BlueLight = lightColorScheme(
    primary = Color(0xFF1E5FA8),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFD3E4FF),
    onPrimaryContainer = Color(0xFF001C39),
    secondary = Color(0xFF52606E),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFD6E4F4),
    onSecondaryContainer = Color(0xFF0F1D29),
    tertiary = Color(0xFF6B5778),
    background = Color(0xFFF8F9FC),
    onBackground = Color(0xFF191C20),
    surface = Color(0xFFF8F9FC),
    onSurface = Color(0xFF191C20),
    surfaceVariant = Color(0xFFDFE2E9),
    onSurfaceVariant = Color(0xFF43474E),
    surfaceContainerHighest = Color(0xFFE4E7EE),
    error = Color(0xFFBA1A1A)
)

private val BlueDark = darkColorScheme(
    primary = Color(0xFFA6C8FF),
    onPrimary = Color(0xFF00325A),
    primaryContainer = Color(0xFF00497F),
    onPrimaryContainer = Color(0xFFD3E4FF),
    secondary = Color(0xFFBAC8D8),
    onSecondary = Color(0xFF25313D),
    secondaryContainer = Color(0xFF3A4855),
    onSecondaryContainer = Color(0xFFD6E4F4),
    tertiary = Color(0xFFD8BCE6),
    background = Color(0xFF111418),
    onBackground = Color(0xFFE1E2E8),
    surface = Color(0xFF111418),
    onSurface = Color(0xFFE1E2E8),
    surfaceVariant = Color(0xFF43474E),
    onSurfaceVariant = Color(0xFFC3C7CF),
    surfaceContainerHighest = Color(0xFF2A2E33),
    error = Color(0xFFFFB4AB)
)

// ---------------------------------------------------------------- iOS

private val IosLight = lightColorScheme(
    primary = Color(0xFF3E9B72),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFDCF2E6),
    onPrimaryContainer = Color(0xFF06301F),
    secondary = Color(0xFF5C7A6B),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFE6F0EA),
    onSecondaryContainer = Color(0xFF16241C),
    tertiary = Color(0xFF7A5C00),
    background = Color(0xFFF2F6F3),
    onBackground = Color(0xFF14201A),
    surface = Color(0xFFFFFFFF),
    onSurface = Color(0xFF14201A),
    surfaceVariant = Color(0xFFE6EFE9),
    onSurfaceVariant = Color(0xFF5B6B62),
    surfaceContainerHighest = Color(0xFFFFFFFF),
    error = Color(0xFFC0392B)
)

// ---------------------------------------------------------------- Cyber

private val CyberDark = darkColorScheme(
    primary = Color(0xFF3BE08A),
    onPrimary = Color(0xFF04160C),
    primaryContainer = Color(0xFF123A26),
    onPrimaryContainer = Color(0xFFA8F5C9),
    secondary = Color(0xFF7BD3A6),
    onSecondary = Color(0xFF062015),
    secondaryContainer = Color(0xFF16301F),
    onSecondaryContainer = Color(0xFFB7F0CE),
    tertiary = Color(0xFFE8C46A),
    background = Color(0xFF070C0A),
    onBackground = Color(0xFFD6F5E3),
    surface = Color(0xFF0B1210),
    onSurface = Color(0xFFD6F5E3),
    surfaceVariant = Color(0xFF14211B),
    onSurfaceVariant = Color(0xFF7FAE93),
    surfaceContainerHighest = Color(0xFF0F1A15),
    error = Color(0xFFFF6B6B)
)

// ---------------------------------------------------------------- минимализм

private val MinimalLight = lightColorScheme(
    primary = Color(0xFF2F7D5B),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFE3F3E9),
    onPrimaryContainer = Color(0xFF0A2A1B),
    secondary = Color(0xFF55736A),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFE9F2EC),
    onSecondaryContainer = Color(0xFF17241D),
    tertiary = Color(0xFF6B5778),
    background = Color(0xFFF4FAF6),
    onBackground = Color(0xFF1A211D),
    surface = Color(0xFFFFFFFF),
    onSurface = Color(0xFF1A211D),
    surfaceVariant = Color(0xFFE6F0E9),
    onSurfaceVariant = Color(0xFF66756C),
    surfaceContainerHighest = Color(0xFFFFFFFF),
    error = Color(0xFFB3261E)
)

// ---------------------------------------------------------------- выбор схемы

private fun classicScheme(accent: ThemeAccent, dark: Boolean, dynamic: ColorScheme?): ColorScheme {
    if (dynamic != null) return dynamic
    return when (accent) {
        ThemeAccent.YELLOW -> if (dark) YellowDark else YellowLight
        ThemeAccent.BLUE -> if (dark) BlueDark else BlueLight
        else -> if (dark) GreenDark else GreenLight
    }
}

private fun tokensFor(style: UiStyle, dark: Boolean): StyleTokens = when (style) {
    UiStyle.IOS -> StyleTokens(
        style = style,
        dark = false,
        photo = false,
        radius = 22.dp,
        ring = true
    )

    UiStyle.CYBER -> StyleTokens(
        style = style,
        dark = true,
        photo = true,
        radius = 6.dp,
        cardBorder = BorderStroke(1.dp, Color(0xFF1E3B2C)),
        mono = true,
        upperTitles = true
    )

    UiStyle.MINIMAL -> StyleTokens(
        style = style,
        dark = false,
        photo = false,
        radius = 14.dp,
        cardBorder = BorderStroke(1.dp, Color(0xFFE1EDE5)),
        flat = true
    )

    UiStyle.CLASSIC -> StyleTokens(style = style, dark = dark, photo = true, radius = 16.dp)
}

private fun shapesFor(radius: Dp): Shapes = Shapes(
    extraSmall = RoundedCornerShape(radius / 2),
    small = RoundedCornerShape(radius * 0.75f),
    medium = RoundedCornerShape(radius),
    large = RoundedCornerShape(radius * 1.25f),
    extraLarge = RoundedCornerShape(radius * 1.5f)
)

private fun monoTypography(): Typography {
    val base = Typography()
    return Typography(
        titleLarge = base.titleLarge.copy(fontFamily = FontFamily.Monospace),
        titleMedium = base.titleMedium.copy(fontFamily = FontFamily.Monospace, letterSpacing = 0.4.sp),
        titleSmall = base.titleSmall.copy(fontFamily = FontFamily.Monospace, letterSpacing = 0.4.sp),
        labelLarge = base.labelLarge.copy(fontFamily = FontFamily.Monospace, letterSpacing = 0.5.sp),
        labelMedium = base.labelMedium.copy(fontFamily = FontFamily.Monospace, letterSpacing = 0.6.sp),
        labelSmall = base.labelSmall.copy(fontFamily = FontFamily.Monospace, letterSpacing = 0.8.sp),
        bodyLarge = base.bodyLarge.copy(fontFamily = FontFamily.Monospace),
        bodyMedium = base.bodyMedium.copy(fontFamily = FontFamily.Monospace),
        bodySmall = base.bodySmall.copy(fontFamily = FontFamily.Monospace)
    )
}

@Composable
fun ParentalTheme(
    style: UiStyle = UiStyle.CLASSIC,
    accent: ThemeAccent = ThemeAccent.SYSTEM,
    content: @Composable () -> Unit
) {
    val systemDark = isSystemInDarkTheme()
    val context = LocalContext.current

    val dark = when (style) {
        UiStyle.CYBER -> true
        UiStyle.IOS, UiStyle.MINIMAL -> false
        UiStyle.CLASSIC -> systemDark
    }

    val dynamic = if (style == UiStyle.CLASSIC &&
        accent == ThemeAccent.SYSTEM &&
        Build.VERSION.SDK_INT >= Build.VERSION_CODES.S
    ) {
        if (dark) dynamicDarkColorScheme(context) else dynamicLightColorScheme(context)
    } else {
        null
    }

    val colors = when (style) {
        UiStyle.IOS -> IosLight
        UiStyle.CYBER -> CyberDark
        UiStyle.MINIMAL -> MinimalLight
        UiStyle.CLASSIC -> classicScheme(accent, dark, dynamic)
    }

    val tokens = tokensFor(style, dark)
    val typography = if (tokens.mono) monoTypography() else Typography()

    CompositionLocalProvider(LocalStyle provides tokens) {
        MaterialTheme(
            colorScheme = colors,
            typography = typography,
            shapes = shapesFor(tokens.radius)
        ) {
            Box(modifier = Modifier.fillMaxSize()) {
                if (tokens.photo) {
                    Image(
                        painter = painterResource(id = R.drawable.app_background),
                        contentDescription = null,
                        modifier = Modifier
                            .fillMaxSize()
                            .alpha(
                                when {
                                    style == UiStyle.CYBER -> 0.45f
                                    dark -> 0.85f
                                    else -> 0.35f
                                }
                            ),
                        contentScale = ContentScale.Crop
                    )
                    Box(
                        modifier = Modifier
                            .fillMaxSize()
                            .background(
                                MaterialTheme.colorScheme.surface.copy(
                                    alpha = when {
                                        style == UiStyle.CYBER -> 0.85f
                                        dark -> 0.55f
                                        else -> 0.80f
                                    }
                                )
                            )
                    )
                } else {
                    Box(
                        modifier = Modifier
                            .fillMaxSize()
                            .background(MaterialTheme.colorScheme.background)
                    )
                }
                content()
            }
        }
    }
}
