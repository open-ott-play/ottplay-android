pluginManagement { repositories { google(); mavenCentral(); gradlePluginPortal() } }
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
        // Robolectric needs three ~100-200 MB instrumented Android runtime jars. Anonymous CI
        // clients get rate limited (HTTP 429) fetching them from Maven Central, so take those
        // immutable artifacts from Google's official Maven Central mirror instead.
        exclusiveContent {
            forRepository {
                maven("https://maven-central.storage-download.googleapis.com/maven2/") { name = "mavenCentralMirror" }
            }
            filter { includeModule("org.robolectric", "android-all-instrumented") }
        }
    }
}
rootProject.name = "ottplay-android"
include(":app", ":core")
