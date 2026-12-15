package com.parental.remote.data

import org.json.JSONArray
import org.json.JSONObject

/** Все дни недели в формате, который понимает агент. */
val ALL_DAYS: List<String> = listOf("mon", "tue", "wed", "thu", "fri", "sat", "sun")

data class Schedule(
    val enabled: Boolean = false,
    val from: String = "08:00",
    val to: String = "21:00",
    val days: List<String> = ALL_DAYS
)

data class BlockedApp(
    val id: String,
    val pattern: String,
    val label: String
)

/** Лимит времени в день на конкретное приложение. */
data class AppLimit(
    val id: String,
    val pattern: String,
    val label: String,
    val limitMin: Int,
    val usedMin: Double,
    val remainingMin: Double,
    val exhausted: Boolean
) {
    val progress: Float
        get() {
            if (limitMin <= 0) return 0f
            return (usedMin / limitMin.toDouble()).toFloat().coerceIn(0f, 1f)
        }
}

data class UserStatus(
    val user: String = "",
    val enabled: Boolean = true,
    val limitMin: Int = 0,
    val bonusMin: Int = 0,
    val limitTotalMin: Int = 0,
    val usedMin: Double = 0.0,
    val remainingMin: Double = 0.0,
    val exhausted: Boolean = false,
    val schedule: Schedule = Schedule(),
    val inSchedule: Boolean = true,
    val sessionActive: Boolean = false,
    val sessionLocked: Boolean = false,
    val blockedApps: List<BlockedApp> = emptyList(),
    val appLimits: List<AppLimit> = emptyList(),
    val events: List<String> = emptyList()
) {
    val progress: Float
        get() {
            if (limitTotalMin <= 0) return if (usedMin > 0.0) 1f else 0f
            return (usedMin / limitTotalMin.toDouble()).toFloat().coerceIn(0f, 1f)
        }
}

data class AgentStatus(
    val version: String = "",
    val hostname: String = "",
    val paused: Boolean = false,
    val sites: List<String> = emptyList(),
    val systemUsers: List<String> = emptyList(),
    val users: List<UserStatus> = emptyList()
) {
    fun user(name: String): UserStatus? {
        if (users.isEmpty()) return null
        return users.firstOrNull { it.user == name } ?: users.first()
    }
}

data class RunningApp(
    val pid: Int,
    val name: String,
    val cmd: String
)

/** Снимок экрана компьютера. */
class Screenshot(
    val bytes: ByteArray,
    val mime: String,
    val method: String
)

internal fun parseStringList(array: JSONArray?): List<String> {
    if (array == null) return emptyList()
    val result = ArrayList<String>(array.length())
    for (index in 0 until array.length()) {
        val value = array.optString(index, "")
        if (value.isNotEmpty()) result.add(value)
    }
    return result
}

internal fun parseSchedule(json: JSONObject?): Schedule {
    if (json == null) return Schedule()
    val days = parseStringList(json.optJSONArray("days")).ifEmpty { ALL_DAYS }
    return Schedule(
        enabled = json.optBoolean("enabled", false),
        from = json.optString("from", "08:00"),
        to = json.optString("to", "21:00"),
        days = days
    )
}

internal fun parseUser(json: JSONObject): UserStatus {
    val apps = ArrayList<BlockedApp>()
    val array = json.optJSONArray("blocked_apps")
    if (array != null) {
        for (index in 0 until array.length()) {
            val item = array.optJSONObject(index) ?: continue
            apps.add(
                BlockedApp(
                    id = item.optString("id", ""),
                    pattern = item.optString("pattern", ""),
                    label = item.optString("label", item.optString("pattern", ""))
                )
            )
        }
    }
    return UserStatus(
        user = json.optString("user", ""),
        enabled = json.optBoolean("enabled", true),
        limitMin = json.optInt("limit_min", 0),
        bonusMin = json.optInt("bonus_min", 0),
        limitTotalMin = json.optInt("limit_total_min", 0),
        usedMin = json.optDouble("used_min", 0.0),
        remainingMin = json.optDouble("remaining_min", 0.0),
        exhausted = json.optBoolean("exhausted", false),
        schedule = parseSchedule(json.optJSONObject("schedule")),
        inSchedule = json.optBoolean("in_schedule", true),
        sessionActive = json.optBoolean("session_active", false),
        sessionLocked = json.optBoolean("session_locked", false),
        blockedApps = apps,
        appLimits = parseAppLimits(json.optJSONArray("app_limits")),
        events = parseStringList(json.optJSONArray("events"))
    )
}

internal fun parseAppLimits(array: JSONArray?): List<AppLimit> {
    if (array == null) return emptyList()
    val result = ArrayList<AppLimit>(array.length())
    for (index in 0 until array.length()) {
        val item = array.optJSONObject(index) ?: continue
        result.add(
            AppLimit(
                id = item.optString("id", ""),
                pattern = item.optString("pattern", ""),
                label = item.optString("label", item.optString("pattern", "")),
                limitMin = item.optInt("limit_min", 0),
                usedMin = item.optDouble("used_min", 0.0),
                remainingMin = item.optDouble("remaining_min", 0.0),
                exhausted = item.optBoolean("exhausted", false)
            )
        )
    }
    return result
}

fun parseStatus(json: JSONObject): AgentStatus {
    val users = ArrayList<UserStatus>()
    val array = json.optJSONArray("users")
    if (array != null) {
        for (index in 0 until array.length()) {
            val item = array.optJSONObject(index) ?: continue
            users.add(parseUser(item))
        }
    }
    return AgentStatus(
        version = json.optString("version", ""),
        hostname = json.optString("hostname", ""),
        paused = json.optBoolean("paused", false),
        sites = parseStringList(json.optJSONArray("sites")),
        systemUsers = parseStringList(json.optJSONArray("system_users")),
        users = users
    )
}

fun parseRunningApps(json: JSONObject): List<RunningApp> {
    val result = ArrayList<RunningApp>()
    val array = json.optJSONArray("apps") ?: return result
    for (index in 0 until array.length()) {
        val item = array.optJSONObject(index) ?: continue
        val name = item.optString("name", "")
        if (name.isEmpty()) continue
        result.add(
            RunningApp(
                pid = item.optInt("pid", 0),
                name = name,
                cmd = item.optString("cmd", "")
            )
        )
    }
    return result
}
