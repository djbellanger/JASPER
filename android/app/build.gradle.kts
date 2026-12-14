plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

android {
    namespace = "com.djbellanger.jasper"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.djbellanger.jasper"
        minSdk = 26
        targetSdk = 35
        // versionName is the app's version: bump it when you release (see CHANGELOG.md, "## Android vX.Y.Z").
        // versionCode counts up with every CI build so each build installs over the last.
        versionCode = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()
        versionName = "0.1.0"
        // The engine runs as Python inside the app (Chaquopy). Phones are arm64; x86_64 is for the emulator.
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }

    // The signing key is never in this repo. CI writes it from GitHub secrets (JASPER_KEYSTORE_B64,
    // JASPER_KEY_PASSWORD); without them the build uses Android's throwaway debug key.
    val ks = rootProject.file("signing/jasper.jks")
    val pw = System.getenv("JASPER_KEY_PASSWORD") ?: ""
    signingConfigs {
        create("jasper") {
            storeFile = ks
            storePassword = pw
            keyAlias = "jasper"
            keyPassword = pw
        }
    }

    buildTypes {
        getByName("debug") {
            if (ks.exists() && pw.isNotEmpty()) signingConfig = signingConfigs.getByName("jasper")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    // "Hey Jasper": Vosk speech recognition, offline. The model itself is downloaded in the app (Wake.java).
    implementation("com.alphacephei:vosk-android:0.3.75")
    implementation("net.java.dev.jna:jna:5.18.1@aar")
}

// The engine itself is the jasper/ package at the top of this repo. The build workflow copies it into
// src/main/python/jasper (ignored by git), next to the app's glue (src/main/python/jasper_app.py).
chaquopy {
    defaultConfig {
        version = "3.12"
        pyc { src = false }
    }
}
