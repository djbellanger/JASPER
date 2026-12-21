plugins {
    id("com.android.application")
}

// JASPER on the watch. Same app id and signing key as the phone app: the watch and phone only talk to an app
// with the same id and key.
android {
    namespace = "com.djbellanger.jasper.watch"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.djbellanger.jasper"
        minSdk = 30
        targetSdk = 35
        versionCode = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()
        versionName = "0.1.0"
    }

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
    implementation("com.google.android.gms:play-services-wearable:19.0.0")
}
