package de.familie.mamatv

import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.TypedValue
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.TextView
import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView
import org.json.JSONArray

/**
 * Vollbild-Fernsehen. Bedienung wie beim normalen Fernseher:
 *   Pfeil hoch / Programm +  -> nächster Sender
 *   Pfeil runter / Programm - -> vorheriger Sender
 *   Zifferntasten            -> Sender Nummer X
 *   OK                       -> Sendername einblenden
 *   Zurück                   -> zur Senderliste
 */
class PlayerActivity : Activity() {

    private var player: ExoPlayer? = null
    private lateinit var ansicht: PlayerView
    private lateinit var schild: TextView
    private lateinit var hinweis: TextView

    private val namen = mutableListOf<String>()
    private val adressen = mutableListOf<String>()
    private var index = 0

    private val handler = Handler(Looper.getMainLooper())
    private val schildAus = Runnable { schild.visibility = View.GONE }
    private var ziffern = ""
    private val ziffernFertig = Runnable { springeZuNummer() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        val liste = JSONArray(intent.getStringExtra(EXTRA_SENDER) ?: "[]")
        for (i in 0 until liste.length()) {
            val s = liste.getJSONObject(i)
            namen += s.optString("name")
            adressen += s.optString("url")
        }
        index = intent.getIntExtra(EXTRA_INDEX, 0).coerceIn(0, maxOf(0, namen.size - 1))

        val rahmen = FrameLayout(this).apply { setBackgroundColor(Color.BLACK) }
        ansicht = PlayerView(this).apply {
            useController = false
            keepScreenOn = true
        }
        schild = grosserText(34f).apply {
            background = GradientDrawable().apply {
                setColor(0xE60D3B66.toInt())
                cornerRadius = dp(18f)
            }
            setPadding(dp(36f).toInt(), dp(18f).toInt(), dp(36f).toInt(), dp(18f).toInt())
        }
        hinweis = grosserText(26f).apply {
            setBackgroundColor(0xCC000000.toInt())
            setPadding(dp(40f).toInt(), dp(30f).toInt(), dp(40f).toInt(), dp(30f).toInt())
            visibility = View.GONE
        }
        rahmen.addView(ansicht, FrameLayout.LayoutParams(-1, -1))
        rahmen.addView(schild, FrameLayout.LayoutParams(-2, -2, Gravity.TOP or Gravity.START).apply {
            setMargins(dp(40f).toInt(), dp(30f).toInt(), 0, 0)
        })
        rahmen.addView(hinweis, FrameLayout.LayoutParams(-2, -2, Gravity.CENTER))
        setContentView(rahmen)
    }

    override fun onStart() {
        super.onStart()
        player = ExoPlayer.Builder(this).build().also { p ->
            ansicht.player = p
            p.addListener(object : Player.Listener {
                override fun onPlayerError(error: PlaybackException) {
                    zeigeHinweis(
                        "${namen.getOrElse(index) { "Dieser Sender" }} ist gerade nicht erreichbar.\n" +
                            "Bitte mit Pfeil hoch oder runter einen anderen Sender wählen."
                    )
                }

                override fun onPlaybackStateChanged(state: Int) {
                    if (state == Player.STATE_BUFFERING) zeigeHinweis("Einen Moment bitte …")
                    if (state == Player.STATE_READY) hinweis.visibility = View.GONE
                }
            })
        }
        spiele()
    }

    override fun onResume() {
        super.onResume()
        @Suppress("DEPRECATION")
        window.decorView.systemUiVisibility = (View.SYSTEM_UI_FLAG_FULLSCREEN
            or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
            or View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY)
    }

    override fun onStop() {
        player?.release()
        player = null
        super.onStop()
    }

    private fun spiele() {
        val p = player ?: return
        if (adressen.isEmpty()) {
            zeigeHinweis("Keine Sender eingerichtet.")
            return
        }
        val item = MediaItem.Builder()
            .setUri(adressen[index])
            .setMimeType(if (adressen[index].contains(".m3u8")) MimeTypes.APPLICATION_M3U8 else null)
            .build()
        p.setMediaItem(item)
        p.prepare()
        p.playWhenReady = true
        zeigeSchild()
    }

    private fun wechsle(schritt: Int) {
        if (namen.isEmpty()) return
        index = (index + schritt + namen.size) % namen.size
        spiele()
    }

    private fun springeZuNummer() {
        val nummer = ziffern.toIntOrNull()
        ziffern = ""
        if (nummer != null && nummer in 1..namen.size) {
            index = nummer - 1
            spiele()
        } else {
            zeigeSchild()
        }
    }

    private fun zeigeSchild(text: String? = null) {
        schild.text = text ?: "${index + 1}   ${namen.getOrElse(index) { "" }}"
        schild.visibility = View.VISIBLE
        handler.removeCallbacks(schildAus)
        handler.postDelayed(schildAus, 5000)
    }

    private fun zeigeHinweis(text: String) {
        hinweis.text = text
        hinweis.visibility = View.VISIBLE
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        when (keyCode) {
            KeyEvent.KEYCODE_DPAD_UP, KeyEvent.KEYCODE_CHANNEL_UP, KeyEvent.KEYCODE_PAGE_UP -> wechsle(+1)
            KeyEvent.KEYCODE_DPAD_DOWN, KeyEvent.KEYCODE_CHANNEL_DOWN, KeyEvent.KEYCODE_PAGE_DOWN -> wechsle(-1)
            KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_ENTER, KeyEvent.KEYCODE_INFO,
            KeyEvent.KEYCODE_DPAD_LEFT, KeyEvent.KEYCODE_DPAD_RIGHT -> zeigeSchild()
            in KeyEvent.KEYCODE_0..KeyEvent.KEYCODE_9 -> {
                ziffern += (keyCode - KeyEvent.KEYCODE_0).toString()
                zeigeSchild("${ziffern}_")
                handler.removeCallbacks(ziffernFertig)
                handler.postDelayed(ziffernFertig, 1500)
            }
            KeyEvent.KEYCODE_BACK, KeyEvent.KEYCODE_ESCAPE -> {
                setResult(RESULT_OK, Intent().putExtra(EXTRA_INDEX, index))
                finish()
            }
            else -> return super.onKeyDown(keyCode, event)
        }
        return true
    }

    private fun grosserText(sp: Float) = TextView(this).apply {
        setTextColor(Color.WHITE)
        setTextSize(TypedValue.COMPLEX_UNIT_SP, sp)
        typeface = Typeface.DEFAULT_BOLD
        gravity = Gravity.CENTER
    }

    private fun dp(wert: Float) =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, wert, resources.displayMetrics)

    companion object {
        const val EXTRA_SENDER = "sender"
        const val EXTRA_INDEX = "index"
    }
}
