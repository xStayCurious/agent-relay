plugins {
    id("com.android.application") version "8.7.3"
    id("org.jetbrains.kotlin.android") version "2.0.21"
    id("org.jetbrains.kotlin.plugin.compose") version "2.0.21"
}
android {
    namespace = "org.agentrelay"
    compileSdk = 35
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    defaultConfig {
        // The release identity: keep this ID and the signing certificate unchanged so updates install in place.
        // A self-hosted fork that signs with its own key may set its own ID with -Pagentrelay.applicationId.
        applicationId = (findProperty("agentrelay.applicationId") as String?) ?: "org.agentrelay"
        minSdk = 26
        targetSdk = 35
        // Release builds get their version from the release workflow (one more than the last android-b* tag).
        versionCode = (findProperty("agentrelay.versionCode") as String?)?.toInt() ?: 1
        versionName = (findProperty("agentrelay.versionName") as String?) ?: "0.9.0"
        manifestPlaceholders["appLabel"] = "AgentRelay"
    }
    buildTypes {
        // CI debug builds are signed with each runner's throwaway debug key, so they install as a separate
        // "AgentRelay Dev" app and never collide with the permanently signed release.
        getByName("debug") {
            applicationIdSuffix = ".dev"
            versionNameSuffix = "-dev"
            manifestPlaceholders["appLabel"] = "AgentRelay Dev"
        }
        // Release builds are left unsigned by Gradle; android/release/sign.sh signs them outside the build so
        // build plugins and dependencies never see the signing key.
        getByName("release") { isMinifyEnabled = false }
    }
    lint { checkReleaseBuilds = false }
    buildFeatures { compose = true }
}
dependencies {
    testImplementation("junit:junit:4.13.2")
    implementation(platform("androidx.compose:compose-bom:2024.12.01"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.activity:activity-compose:1.10.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
}
kotlin { jvmToolchain(17) }
