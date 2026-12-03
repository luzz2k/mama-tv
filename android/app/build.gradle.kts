plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Adresse von info.json. Im GitHub-Workflow automatisch gesetzt,
// lokal z. B.: gradle assembleDebug -PinfoUrl=https://name.github.io/mama-tv/info.json
val infoUrl: String = System.getenv("INFO_URL")
    ?: (project.findProperty("infoUrl") as String?)
    ?: ""

val laufNummer: Int = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()

android {
    namespace = "de.familie.mamatv"
    compileSdk = 34

    defaultConfig {
        applicationId = "de.familie.mamatv"
        minSdk = 21
        targetSdk = 34
        versionCode = laufNummer
        versionName = "1.$laufNummer"
        buildConfigField("String", "INFO_URL", "\"$infoUrl\"")
    }

    buildFeatures {
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    val media3 = "1.4.1"
    implementation("androidx.media3:media3-exoplayer:$media3")
    implementation("androidx.media3:media3-exoplayer-hls:$media3")
    implementation("androidx.media3:media3-ui:$media3")
}
