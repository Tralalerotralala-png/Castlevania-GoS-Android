plugins { id("com.android.library") }

android {
    namespace = "org.gosrecomp.bootstrap"
    compileSdk = 35
    defaultConfig { minSdk = 26 }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_1_8
        targetCompatibility = JavaVersion.VERSION_1_8
    }
    buildTypes { getByName("release") { isMinifyEnabled = false } }
}
