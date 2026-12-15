import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "com.parental.remote"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.parental.remote"
        minSdk = 26
        targetSdk = 35
        versionCode = 8
        versionName = "1.7.0"
    }

    // Подпись: если рядом лежит локальный ключ (keystore/parental.jks и
    // keystore/keystore.properties), сборки подписываются им — тогда новые APK
    // встают обновлением поверх установленных. В публичном репозитории ключа нет,
    // и используется стандартная debug-подпись (сборка для себя).
    val keystoreFile = file("keystore/parental.jks")
    val keystorePropsFile = file("keystore/keystore.properties")
    val keystoreProps = Properties().apply {
        if (keystorePropsFile.exists()) keystorePropsFile.inputStream().use { load(it) }
    }
    val hasStableKey = keystoreFile.exists() && keystorePropsFile.exists()

    signingConfigs {
        create("stable") {
            if (hasStableKey) {
                storeFile = keystoreFile
                storePassword = keystoreProps.getProperty("storePassword", "")
                keyAlias = keystoreProps.getProperty("keyAlias", "parental")
                keyPassword = keystoreProps.getProperty("keyPassword", "")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            if (hasStableKey) signingConfig = signingConfigs.getByName("stable")
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
        debug {
            if (hasStableKey) signingConfig = signingConfigs.getByName("stable")
            applicationIdSuffix = ".debug"
            versionNameSuffix = "-debug"
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    buildFeatures {
        compose = true
    }

    lint {
        abortOnError = false
        checkReleaseBuilds = false
    }

    packaging {
        resources {
            excludes += setOf(
                "/META-INF/{AL2.0,LGPL2.1}",
                "META-INF/DEPENDENCIES",
                "META-INF/LICENSE*",
                "META-INF/NOTICE*"
            )
        }
    }

    // Файлы агента (pctl.py, install.sh) кладём в assets прямо из ../server,
    // чтобы приложение могло установить агент на ноутбук по SSH в один тап.
    sourceSets.getByName("main").assets.srcDir(rootProject.file("../server"))
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    debugImplementation(composeBom)

    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")

    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")

    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")

    // SSH-клиент. mwiede/jsch — поддерживаемый форк JSch, работает на Android.
    // Диапазон 0.2.+ берёт последнюю совместимую версию; можно закрепить точную,
    // например 0.2.20, если нужна воспроизводимая сборка.
    implementation("com.github.mwiede:jsch:0.2.+")

    debugImplementation("androidx.compose.ui:ui-tooling")
}
