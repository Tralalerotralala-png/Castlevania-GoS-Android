plugins { id("com.android.application") }
android {
    namespace = "org.gosrecomp.diagnostic"
    compileSdk = 35
    ndkVersion = "27.2.12479018"
    defaultConfig {
        applicationId = "org.gosrecomp.touchprobe"
        minSdk = 26
        targetSdk = 28
        versionCode = 2
        versionName = "0.2-touch"
        testInstrumentationRunner = "org.gosrecomp.diagnostic.NativeLoadInstrumentation"
        ndk { abiFilters += listOf("arm64-v8a") }
        externalNativeBuild { cmake { cppFlags += listOf("-std=c++17", "-Wall", "-Wextra", "-Werror") } }
    }
    externalNativeBuild { cmake { path = file("src/main/cpp/CMakeLists.txt"); version = "3.22.1" } }
    buildTypes { getByName("release") { isMinifyEnabled = false } }
}
dependencies { implementation(project(":unity-host-plugin")) }
