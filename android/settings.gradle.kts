pluginManagement { repositories { google(); mavenCentral(); gradlePluginPortal() } }
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories { google(); mavenCentral() }
}
rootProject.name = "GoSArm64Preflight"
include(":app", ":unity-host-plugin", ":android-bootstrap")

// Keep module IDs stable while grouping Android sources under this build root.
project(":app").projectDir = file("app")
project(":unity-host-plugin").projectDir = file("bridge")
project(":android-bootstrap").projectDir = file("bootstrap")
