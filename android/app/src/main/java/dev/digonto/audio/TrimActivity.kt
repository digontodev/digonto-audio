package dev.digonto.audio

import android.graphics.Color
import android.media.MediaPlayer
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.widget.LinearLayout
import android.widget.SeekBar
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/** keep only a part of a recording: choose start and end, listen, save as a new recording */
class TrimActivity : AppCompatActivity() {

    private lateinit var src: File
    private var length = 0L
    private var from = 0L
    private var to = 0L
    private lateinit var fromText: TextView
    private lateinit var toText: TextView
    private var player: MediaPlayer? = null
    private val ui = Handler(Looper.getMainLooper())

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        src = File(intent.getStringExtra("path") ?: run { finish(); return })
        length = Rec.duration(src)
        to = length
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(Dg.PAPER) }
        root.addView(header(tr("Trim"), src.nameWithoutExtension) { finish() })
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(20), dp(20), dp(20), dp(20)) }

        fromText = label()
        col.addView(fromText)
        col.addView(bar { p -> from = minOf(length * p / 1000, to - 500).coerceAtLeast(0); draw() }.apply { progress = 0 })
        toText = label()
        col.addView(toText)
        col.addView(bar { p -> to = maxOf(length * p / 1000, from + 500).coerceAtMost(length); draw() }.apply { progress = 1000 })

        col.addView(plainButton(tr("▶  Listen to the part")) { listen() }.lp(MATCH, WRAP).apply { (layoutParams as LinearLayout.LayoutParams).topMargin = dp(18) })
        col.addView(mainButton(tr("Save as a new recording")) { save() }.lp(MATCH, WRAP).apply { (layoutParams as LinearLayout.LayoutParams).topMargin = dp(10) })
        col.addView(TextView(this).apply {
            text = tr("The original stays as it is. The sound is copied, not changed.")
            textSize = 12f
            setTextColor(Dg.SOFT)
            setPadding(0, dp(12), 0, 0)
        })
        root.addView(col)
        setContentView(root)
        draw()
    }

    private fun label() = TextView(this).apply { textSize = 15f; setTextColor(Dg.INK); setPadding(0, dp(14), 0, dp(4)) }

    private fun bar(onMove: (Long) -> Unit) = SeekBar(this).apply {
        max = 1000
        progressTintList = android.content.res.ColorStateList.valueOf(Dg.ACCENT)
        thumbTintList = android.content.res.ColorStateList.valueOf(Dg.ACCENT)
        setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(s: SeekBar?, p: Int, user: Boolean) { if (user) onMove(p.toLong()) }
            override fun onStartTrackingTouch(s: SeekBar?) {}
            override fun onStopTrackingTouch(s: SeekBar?) {}
        })
    }

    private fun draw() {
        fromText.text = tr("Start  ") + Fmt.time(from)
        toText.text = tr("End  ") + Fmt.time(to) + "   (part: " + Fmt.time(to - from) + ")"
    }

    private fun listen() {
        player?.release()
        player = MediaPlayer().apply {
            setDataSource(src.absolutePath)
            prepare()
            seekTo(from.toInt())
            start()
        }
        ui.removeCallbacksAndMessages(null)
        ui.postDelayed({ player?.pause() }, to - from)
    }

    private fun save() {
        val dst = File(src.parentFile, Fmt.safeName(src.nameWithoutExtension + " (part)") + ".m4a").let {
            var f = it; var k = 2
            while (f.exists()) { f = File(src.parentFile, Fmt.safeName(src.nameWithoutExtension + " (part $k)") + ".m4a"); k++ }
            f
        }
        lifecycleScope.launch {
            val ok = withContext(Dispatchers.IO) {
                try { Rec.trim(src, dst, from, to); true } catch (_: Exception) { dst.delete(); false }
            }
            Toast.makeText(this@TrimActivity, if (ok) "Saved: ${dst.nameWithoutExtension}" else "Could not cut this recording", Toast.LENGTH_LONG).show()
            if (ok) finish()
        }
    }

    override fun onDestroy() {
        super.onDestroy()
        ui.removeCallbacksAndMessages(null)
        player?.release()
    }
}
