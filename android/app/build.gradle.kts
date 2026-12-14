plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

// The Python engine is the same package used on Windows/Linux (../../imou_azan).
// It's copied into src/main/python before each build (see syncPython below).
val syncPython by tasks.registering(Sync::class) {
    from(rootProject.file("../imou_azan")) {
        exclude("**/__pycache__/**")
    }
    into(file("src/main/python/imou_azan"))
}
tasks.named("preBuild") { dependsOn(syncPython) }
tasks.matching { it.name.startsWith("merge") && it.name.endsWith("PythonSources") }.configureEach { dependsOn(syncPython) }

fun readVersion(): String {
    val init = rootProject.file("../imou_azan/__init__.py").readText()
    return Regex("__version__ = \"([^\"]+)\"").find(init)!!.groupValues[1]
}
val appVersion = readVersion()
val parts = appVersion.split(".").map { it.toIntOrNull() ?: 0 }

android {
    namespace = "io.github.meetasharali.imouazan"
    compileSdk = 35

    defaultConfig {
        applicationId = "io.github.meetasharali.imouazan"
        minSdk = 26
        targetSdk = 35
        versionCode = parts[0] * 10000 + parts[1] * 100 + parts[2]
        versionName = appVersion
        ndk {
            abiFilters += listOf("arm64-v8a")
        }
    }

    signingConfigs {
        create("release") {
            val ks = System.getenv("ANDROID_KEYSTORE_FILE")
            if (ks != null && file(ks).exists()) {
                storeFile = file(ks)
                storePassword = System.getenv("ANDROID_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("ANDROID_KEY_ALIAS")
                keyPassword = System.getenv("ANDROID_KEY_PASSWORD")
            } else {
                // no private key configured: fall back to the debug key so the APK is still installable
                initWith(getByName("debug"))
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

chaquopy {
    defaultConfig {
        version = "3.12"
        System.getenv("CHAQUOPY_BUILD_PYTHON")?.let { buildPython(it) }
        // data files (azan recording, web page) must exist as real files
        extractPackages("imou_azan")
    }
}
