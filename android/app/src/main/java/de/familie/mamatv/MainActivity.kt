package de.familie.mamatv

import android.annotation.SuppressLint
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.speech.tts.TextToSpeech
import android.view.KeyEvent
import android.view.View
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.Locale
import kotlin.concurrent.thread

/**
 * Startseite. Die Oberfläche ist eine HTML-Seite (assets/index.html), weil sich
 * große, klare Kacheln so am einfachsten gestalten lassen. Alles, was das Gerät
 * betrifft (Sender abspielen, andere Apps öffnen, Vorlesen, Daten laden),
 * erledigt die Klasse [Bruecke].
 */
class MainActivity : Activity() {

    private lateinit var web: WebView
    private var vorleser: TextToSpeech? = null
    private var vorleserBereit = false
    private var zuletztGeladen = 0L

    private val cacheDatei by lazy { File(filesDir, "info.json") }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        web = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            setBackgroundColor(0xFF0D1B2A.toInt())
            webViewClient = WebViewClient()
            webChromeClient = WebChromeClient()
            isFocusable = true
            isFocusableInTouchMode = true
            addJavascriptInterface(Bruecke(), "Android")
            loadUrl("file:///android_asset/index.html")
        }
        setContentView(web)
        web.requestFocus()

        vorleser = TextToSpeech(this) { status ->
            if (status == TextToSpeech.SUCCESS) {
                vorleser?.language = Locale.GERMANY
                vorleser?.setSpeechRate(0.85f)
                vorleserBereit = true
            }
        }
    }

    override fun onResume() {
        super.onResume()
        vollbild()
        // Nach längerer Pause (z. B. Fernseher war aus) neue Nachrichten holen
        if (zuletztGeladen > 0 && System.currentTimeMillis() - zuletztGeladen > 20 * 60 * 1000) {
            ladeAusNetz()
        }
    }

    override fun onPause() {
        vorleser?.stop()
        super.onPause()
    }

    override fun onDestroy() {
        vorleser?.shutdown()
        web.destroy()
        super.onDestroy()
    }

    private fun vollbild() {
        @Suppress("DEPRECATION")
        window.decorView.systemUiVisibility = (View.SYSTEM_UI_FLAG_FULLSCREEN
            or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
            or View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY)
    }

    /** Die Zurück-Taste führt immer eine Ebene zurück, aber nie aus der App heraus. */
    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        if (event.keyCode == KeyEvent.KEYCODE_BACK || event.keyCode == KeyEvent.KEYCODE_ESCAPE) {
            if (event.action == KeyEvent.ACTION_UP) {
                vorleser?.stop()
                web.evaluateJavascript("window.zurueck && zurueck()", null)
            }
            return true
        }
        return super.dispatchKeyEvent(event)
    }

    @Deprecated("Rückkehr aus dem Player")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == PLAYER && data != null) {
            val index = data.getIntExtra(PlayerActivity.EXTRA_INDEX, 0)
            web.evaluateJavascript("window.senderBeendet && senderBeendet($index)", null)
        }
    }

    // ------------------------------------------------------------ Daten

    private fun sendeAnSeite(json: String) {
        runOnUiThread {
            web.evaluateJavascript("window.empfangeInfo && empfangeInfo($json)", null)
        }
    }

    private fun ladeAusNetz() {
        val adresse = BuildConfig.INFO_URL
        if (adresse.isBlank()) return
        thread {
            try {
                val verbindung = (URL("$adresse?t=${System.currentTimeMillis() / 60000}")
                    .openConnection() as HttpURLConnection).apply {
                    connectTimeout = 15000
                    readTimeout = 20000
                    useCaches = false
                }
                val text = verbindung.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
                JSONObject(text) // nur prüfen, ob es gültiges JSON ist
                cacheDatei.writeText(text, Charsets.UTF_8)
                zuletztGeladen = System.currentTimeMillis()
                sendeAnSeite(text)
            } catch (e: Exception) {
                // Kein Internet: es bleibt bei den zuletzt gespeicherten Daten
                runOnUiThread {
                    web.evaluateJavascript("window.keinNetz && keinNetz()", null)
                }
            }
        }
    }

    // ------------------------------------------------------------ Brücke zur Seite

    inner class Bruecke {

        /** Erst gespeicherte Daten sofort zeigen, dann aus dem Netz aktualisieren. */
        @JavascriptInterface
        fun ladeInfo() {
            val vorhanden = when {
                cacheDatei.exists() -> cacheDatei.readText(Charsets.UTF_8)
                else -> assets.open("standard.json").bufferedReader(Charsets.UTF_8).use { it.readText() }
            }
            sendeAnSeite(vorhanden)
            ladeAusNetz()
        }

        @JavascriptInterface
        fun spieleSender(senderJson: String, index: Int) {
            runOnUiThread {
                val intent = Intent(this@MainActivity, PlayerActivity::class.java)
                    .putExtra(PlayerActivity.EXTRA_SENDER, senderJson)
                    .putExtra(PlayerActivity.EXTRA_INDEX, index)
                @Suppress("DEPRECATION")
                startActivityForResult(intent, PLAYER)
            }
        }

        /** Öffnet eine installierte App. Gibt false zurück, wenn sie nicht gefunden wurde. */
        @JavascriptInterface
        fun oeffneApp(paketeJson: String, suchwort: String): Boolean {
            val pm = packageManager
            val pakete = JSONArray(paketeJson)
            for (i in 0 until pakete.length()) {
                val paket = pakete.getString(i)
                val start = pm.getLeanbackLaunchIntentForPackage(paket)
                    ?: pm.getLaunchIntentForPackage(paket)
                if (start != null) return starte(start)
            }
            if (suchwort.isNotBlank()) {
                for (kategorie in listOf(Intent.CATEGORY_LEANBACK_LAUNCHER, Intent.CATEGORY_LAUNCHER)) {
                    val suche = Intent(Intent.ACTION_MAIN).addCategory(kategorie)
                    val treffer = pm.queryIntentActivities(suche, 0).firstOrNull {
                        it.loadLabel(pm).toString().contains(suchwort, ignoreCase = true) &&
                            it.activityInfo.packageName != packageName
                    }
                    if (treffer != null) {
                        val start = Intent(Intent.ACTION_MAIN).addCategory(kategorie)
                            .setClassName(treffer.activityInfo.packageName, treffer.activityInfo.name)
                        return starte(start)
                    }
                }
            }
            return false
        }

        @JavascriptInterface
        fun oeffneVideo(videoId: String): Boolean {
            val versuche = listOf(
                Intent(Intent.ACTION_VIEW, Uri.parse("vnd.youtube:$videoId"))
                    .setPackage("com.google.android.youtube.tv"),
                Intent(Intent.ACTION_VIEW, Uri.parse("vnd.youtube:$videoId")),
                Intent(Intent.ACTION_VIEW, Uri.parse("https://www.youtube.com/watch?v=$videoId")),
            )
            return versuche.any { starte(it) }
        }

        @JavascriptInterface
        fun vorlesen(text: String) {
            if (!vorleserBereit) return
            vorleser?.speak(text, TextToSpeech.QUEUE_FLUSH, null, "info")
        }

        @JavascriptInterface
        fun stopVorlesen() {
            vorleser?.stop()
        }

        @JavascriptInterface
        fun liestVor(): Boolean = vorleser?.isSpeaking == true

        @JavascriptInterface
        fun kannVorlesen(): Boolean = vorleserBereit

        private fun starte(intent: Intent): Boolean = try {
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            startActivity(intent)
            true
        } catch (e: ActivityNotFoundException) {
            false
        } catch (e: SecurityException) {
            false
        }
    }

    companion object {
        private const val PLAYER = 1
    }
}
