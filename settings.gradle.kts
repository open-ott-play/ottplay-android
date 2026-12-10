// Anonymous CI clients get rate limited (HTTP 429) by Maven Central, which broke both the
// Robolectric runtime downloads and ordinary dependency resolution. Google publishes a read-only
// mirror of Maven Central, so consult it first and keep Central only as a fallback for artifacts
// the mirror has not picked up yet (Gradle falls through on 404, not on 429).
pluginManagement {
    repositories {
        google()
        maven("https://maven-central.storage-download.googleapis.com/maven2/") { name = "mavenCentralMirror" }
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        maven("https://maven-central.storage-download.googleapis.com/maven2/") { name = "mavenCentralMirror" }
        mavenCentral()
    }
}
rootProject.name = "ottplay-android"
include(":app", ":core")
