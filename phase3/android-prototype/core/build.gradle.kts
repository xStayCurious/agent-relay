plugins { kotlin("jvm") }

dependencies {
    implementation("org.json:json:20240303")
    testImplementation(kotlin("test"))
}

tasks.test {
    useJUnitPlatform()
    // The shared fixtures live next to the Python reference models.
    systemProperty("fixtures.dir", layout.projectDirectory.dir("../../fixtures").asFile.absolutePath)
}

// One source of truth: the capability matrix exported by the Python reference models.
tasks.processResources {
    from(layout.projectDirectory.dir("../../fixtures")) { include("capabilities.json") }
}
