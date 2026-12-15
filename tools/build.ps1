# Собирает debug APK на Windows без Android Studio.
#
# Требования:
#   * JDK 17 (переменная JAVA_HOME)
#   * Android SDK (переменная ANDROID_HOME или ANDROID_SDK_ROOT)
#
# Пример:
#   powershell -ExecutionPolicy Bypass -File tools\build.ps1
#
# Скрипт скачивает Gradle в кэш пользователя и запускает assembleDebug.

param(
    [string]$GradleVersion = "8.11.1"
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$project = Join-Path $root "android"

if (-not (Test-Path $project)) {
    throw "Не найден каталог android рядом с tools/"
}

if (-not $env:JAVA_HOME) {
    throw "Не задан JAVA_HOME. Установите JDK 17 и задайте JAVA_HOME."
}

$sdk = $env:ANDROID_HOME
if (-not $sdk) { $sdk = $env:ANDROID_SDK_ROOT }
if (-not $sdk) {
    $localProperties = Join-Path $project "local.properties"
    if (Test-Path $localProperties) {
        $line = Get-Content $localProperties | Where-Object { $_ -like "sdk.dir=*" } | Select-Object -First 1
        if ($line) { $sdk = $line.Substring(8) }
    }
}
if (-not $sdk) {
    throw "Не задан ANDROID_HOME (или android/local.properties со sdk.dir=...)."
}

$cacheRoot = Join-Path $env:LOCALAPPDATA "parental-gradle"
$zipPath = Join-Path $cacheRoot "gradle-$GradleVersion-bin.zip"
$gradleHome = Join-Path $cacheRoot "gradle-$GradleVersion"

if (-not (Test-Path (Join-Path $gradleHome "bin\gradle.bat"))) {
    New-Item -ItemType Directory -Force -Path $cacheRoot | Out-Null
    if (-not (Test-Path $zipPath)) {
        $url = "https://services.gradle.org/distributions/gradle-$GradleVersion-bin.zip"
        Write-Host "Скачиваем Gradle $GradleVersion ..."
        Invoke-WebRequest -Uri $url -OutFile $zipPath -UseBasicParsing
    }
    Write-Host "Распаковываем ..."
    Expand-Archive -Path $zipPath -DestinationPath $cacheRoot -Force
}

Write-Host "Сборка APK ..."
& (Join-Path $gradleHome "bin\gradle.bat") -p $project assembleDebug --no-daemon

$apk = Join-Path $project "app\build\outputs\apk\debug"
if (Test-Path $apk) {
    Write-Host ""
    Write-Host "Готово. APK лежит в:"
    Get-ChildItem $apk -Filter *.apk | ForEach-Object { Write-Host ("  " + $_.FullName) }
} else {
    throw "Сборка завершилась без APK, смотрите вывод выше."
}
