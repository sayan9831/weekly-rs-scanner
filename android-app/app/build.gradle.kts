plugins {
    id("com.android.application")
}

val scannerUrl = providers.gradleProperty("APP_URL")
    .orElse("https://weekly-rs-scanner.streamlit.app/")
    .get()
val escapedScannerUrl = scannerUrl
    .replace("\\", "\\\\")
    .replace("\"", "\\\"")

android {
    namespace = "com.sayan9831.weeklyrsscanner"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.sayan9831.weeklyrsscanner"
        minSdk = 29
        targetSdk = 35
        versionCode = 2
        versionName = "1.2.0"
        buildConfigField("String", "APP_URL", "\"$escapedScannerUrl\"")
    }

    buildFeatures {
        buildConfig = true
    }
}
