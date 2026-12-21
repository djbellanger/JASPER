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
        // The engine runs as Python inside the app (Chaquopy). Phones are arm64. (x86_64, for the emulator,
        // was dropped to keep the app small: the speech libraries are large.)
        ndk { abiFilters += listOf("arm64-v8a") }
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

    // Compress the speech libraries inside the APK: a smaller download, unpacked once at install
    packaging {
        jniLibs { useLegacyPackaging = true }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    // "Hey Jasper": sherpa-onnx keyword spotter, offline (Apache 2.0). It isn't on Maven, so the build
    // workflow downloads its release AAR into app/libs and checks its SHA-256 first. The model is in assets/kws.
    implementation(files("libs/sherpa-onnx-1.13.8.aar"))
    implementation("org.jetbrains.kotlin:kotlin-stdlib:2.1.0")
    implementation("org.apache.commons:commons-compress:1.27.1")   // unpacks JASPER's Piper voices (.tar.bz2)
    implementation("com.google.android.gms:play-services-wearable:19.0.0")   // JASPER on the watch
}

// The engine itself is the jasper/ package at the top of this repo. The build workflow copies it into
// src/main/python/jasper (ignored by git), next to the app's glue (src/main/python/jasper_app.py).
chaquopy {
    defaultConfig {
        version = "3.12"
        pyc { src = false }
    }
}
