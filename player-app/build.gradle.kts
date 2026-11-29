plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
}

// The player app (移动端), docs/releases/player-app-plan.md. It shares the version of the other
// components (from 1.0.2 every component has one version); the build number is its own.
val playerAppVersionName = "1.1.0"
val playerAppVersionCode = 1

android {
    namespace = "com.abcccc.maimaiqueue.player.app"
    compileSdk {
        version = release(36) {
            minorApiLevel = 1
        }
    }

    defaultConfig {
        applicationId = "com.abcccc.maimaiqueue.player"
        // 移动端最低安卓 10 (maintainer, 2026-11-28).
        minSdk = 29
        targetSdk = 36
        versionCode = playerAppVersionCode
        versionName = playerAppVersionName
        resValue("string", "app_name", "maimai Q")
        buildConfigField("boolean", "TEST_BUILD", "false")
    }

    buildTypes {
        release {
            // Compose is markedly slower without R8 (design 10.3).
            optimization {
                enable = true
            }
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
        // 测试包 (maintainer 2026-11-29: “先调试”): the release build, signed with the debug key so
        // that it installs without the release keystore, named “1.1.0-test”. A release-signed
        // package cannot replace it; uninstall it first. It may use plain http to this computer
        // and to local-network addresses (src/preview), for a test server on one's own network.
        create("preview") {
            initWith(getByName("release"))
            signingConfig = signingConfigs.getByName("debug")
            matchingFallbacks += listOf("release")
            versionNameSuffix = "-test"
            buildConfigField("boolean", "TEST_BUILD", "true")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
    buildFeatures {
        compose = true
        buildConfig = true
        resValues = true
    }
}

dependencies {
    implementation(project(":player-client"))
    implementation(project(":ui-common"))
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.material.icons.core)
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    // Reading QR codes from camera frames, without Google services (works on phones without them).
    implementation("com.google.zxing:core:3.5.3")
    // Applies the baseline profile at install time (design 10.3).
    implementation("androidx.profileinstaller:profileinstaller:1.4.0")
    testImplementation(libs.junit)
    testImplementation(libs.json)
    debugImplementation(libs.androidx.compose.ui.tooling)
}
