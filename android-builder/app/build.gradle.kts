plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

android {
    namespace = "org.gosrecomp.builder"
    compileSdk = 35

    defaultConfig {
        applicationId = "org.gosrecomp.builder"
        minSdk = 26
        targetSdk = 34
        versionCode = 101
        versionName = providers.gradleProperty("gosBuilderVersion").getOrElse("1.1.3-dev")

        ndk {
            abiFilters += listOf("arm64-v8a")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    androidResources {
        noCompress += listOf("zip")
    }

    packaging {
        jniLibs {
            useLegacyPackaging = true
        }
    }

    buildTypes {
        getByName("release") {
            isMinifyEnabled = false
        }
    }
}

chaquopy {
    defaultConfig {
        version = "3.12"
        buildPython("python3")
        pip {
            options("--no-deps")
            install("lz4")
            install("attrs")
            install("fsspec")
        }
    }
}

dependencies {
    implementation("androidx.core:core:1.13.1")
    implementation("com.android.tools.build:apksig:8.7.3")
}
