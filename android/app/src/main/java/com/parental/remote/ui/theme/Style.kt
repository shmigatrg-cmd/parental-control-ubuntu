package com.parental.remote.ui.theme

import androidx.compose.foundation.BorderStroke
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/**
 * Визуальный стиль приложения. Цвета внутри стиля фиксированы: в макетах
 * тёмная «cyber» и светлые «iOS»/«минимализм» — часть узнаваемости.
 */
enum class UiStyle(val key: String, val label: String, val hint: String) {
    CLASSIC(
        "classic",
        "Классическая",
        "Как сейчас: фото на фоне, свой цвет акцента"
    ),
    IOS(
        "ios",
        "iOS",
        "Светлая, крупные скругления, кольцо прогресса"
    ),
    CYBER(
        "cyber",
        "Кибер",
        "Тёмная, неоновый зелёный, моноширинные подписи"
    ),
    MINIMAL(
        "minimal",
        "Минимализм",
        "Светлая мята, плоские карточки, без фото"
    );

    companion object {
        fun fromKey(value: String?): UiStyle =
            values().firstOrNull { it.key == value } ?: CLASSIC
    }
}

/** Параметры, которые компоненты читают через CompositionLocal. */
data class StyleTokens(
    val style: UiStyle = UiStyle.CLASSIC,
    val dark: Boolean = true,
    val photo: Boolean = true,
    val radius: Dp = 16.dp,
    val cardBorder: BorderStroke? = null,
    val ring: Boolean = false,
    val mono: Boolean = false,
    val upperTitles: Boolean = false,
    val flat: Boolean = false
)

val LocalStyle = staticCompositionLocalOf { StyleTokens() }
