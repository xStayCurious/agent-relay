plugins {
    kotlin("jvm")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.compose")
}

dependencies {
    implementation(project(":core"))
    implementation(compose.desktop.currentOs)
    implementation(compose.material3)
}

// Headless, software-rendered PNGs of the prototype screens.
tasks.register<JavaExec>("renderScreens") {
    classpath = sourceSets["main"].runtimeClasspath
    mainClass.set("org.agentrelay.proto.ui.RenderKt")
    args(layout.projectDirectory.dir("../../../docs/phase3/screenshots/compose").asFile.absolutePath)
    systemProperty("java.awt.headless", "true")
}
