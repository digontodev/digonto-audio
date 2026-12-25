package dev.digonto.audio

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.media.MediaPlayer
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import java.io.File

/** record (big button, timer, level), then play, trim, rename, share or save each recording */
class MainActivity : AppCompatActivity() {

    private lateinit var recBtn: TextView
    private lateinit var pauseBtn: TextView
    private lateinit var timer: TextView
    private lateinit var meter: Meter
    private lateinit var list: LinearLayout
    private val ui = Handler(Looper.getMainLooper())
    private var player: MediaPlayer? = null
    private var playing: File? = null
    private var wasRecording = false

    private val askMic = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { res ->
        if (res[Manifest.permission.RECORD_AUDIO] == true) startRec()
        else Toast.makeText(this, tr("Digonto Audio needs the microphone to record"), Toast.LENGTH_LONG).show()
    }

    private val tick = object : Runnable {
        override fun run() {
            val rec = RecordService.recording
            if (rec) {
                timer.text = Fmt.time(RecordService.elapsed())
                meter.push(if (RecordService.paused) 0f else RecordService.level())
            }
            if (rec != wasRecording) { wasRecording = rec; drawState(); if (!rec) fill() }
            ui.postDelayed(this, 80)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(Dg.PAPER) }
        root.addView(header(tr("Digonto Audio"), "Record, trim and share - offline", null))

        val top = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(18), dp(20), dp(18), dp(12))
        }
        timer = TextView(this).apply { text = "0:00"; textSize = 44f; setTextColor(Dg.INK); typeface = Typeface.create("sans-serif-light", Typeface.NORMAL) }
        top.addView(timer)
        meter = Meter(this)
        top.addView(meter, LinearLayout.LayoutParams(MATCH, dp(56)).apply { topMargin = dp(6); bottomMargin = dp(16) })
        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        recBtn = TextView(this).apply {
            gravity = Gravity.CENTER
            textSize = 17f
            setTypeface(typeface, Typeface.BOLD)
            setOnClickListener { if (RecordService.recording) RecordService.stop(this@MainActivity) else askAndRecord() }
        }
        row.addView(recBtn, LinearLayout.LayoutParams(dp(120), dp(120)))
        pauseBtn = TextView(this).apply {
            text = tr("Pause")
            gravity = Gravity.CENTER
            textSize = 15f
            setTextColor(Dg.INK)
            background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(Dg.CARD); setStroke(dp(1), Dg.LINE) }
            setOnClickListener { RecordService.pauseResume(); drawState() }
        }
        row.addView(pauseBtn, LinearLayout.LayoutParams(dp(76), dp(76)).apply { marginStart = dp(20) })
        top.addView(row)
        root.addView(top)

        root.addView(TextView(this).apply {
            text = tr("Recordings")
            textSize = 15f
            setTextColor(Dg.INK)
            setTypeface(typeface, Typeface.BOLD)
            setPadding(dp(20), dp(10), 0, dp(6))
        })
        val scroll = ScrollView(this)
        list = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(16), 0, dp(16), dp(24)) }
        scroll.addView(list)
        root.addView(scroll, LinearLayout.LayoutParams(MATCH, 0, 1f))
        setContentView(root)
        if (savedInstanceState == null) Splash.show(this, tr("Digonto Audio"))
        drawState()
    }

    override fun onResume() {
        super.onResume()
        wasRecording = RecordService.recording
        drawState()
        fill()
        ui.post(tick)
    }

    override fun onPause() {
        super.onPause()
        ui.removeCallbacks(tick)
    }

    override fun onDestroy() {
        super.onDestroy()
        player?.release()
    }

    private fun askAndRecord() {
        val need = mutableListOf(Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= 33) need.add(Manifest.permission.POST_NOTIFICATIONS)
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) startRec()
        else askMic.launch(need.toTypedArray())
    }

    private fun startRec() {
        stopPlaying()
        meter.clear()
        RecordService.start(this)
        ui.postDelayed({ drawState() }, 300)
    }

    private fun drawState() {
        val rec = RecordService.recording
        recBtn.text = if (rec) "■  Stop" else "●  Record"
        recBtn.setTextColor(if (rec) Color.WHITE else Dg.DEEP)
        recBtn.background = if (rec) GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(Dg.ACCENT) }
                            else GradientDrawable(GradientDrawable.Orientation.TL_BR, intArrayOf(Dg.ROSE, Dg.AMBER)).apply { shape = GradientDrawable.OVAL }
        pauseBtn.visibility = if (rec) View.VISIBLE else View.GONE
        pauseBtn.text = if (RecordService.paused) "Go on" else "Pause"
        if (!rec) timer.text = "0:00"
    }

    private fun fill() {
        list.removeAllViews()
        val files = Rec.all(this).filter { it != RecordService.file || !RecordService.recording }
        if (files.isEmpty()) {
            list.addView(TextView(this).apply {
                text = tr("Your recordings show up here. Recording goes on with the screen off.")
                textSize = 14f
                setTextColor(Dg.SOFT)
                setPadding(dp(4), dp(6), 0, 0)
            })
            return
        }
        for (f in files) list.addView(rowFor(f), LinearLayout.LayoutParams(MATCH, WRAP).apply { bottomMargin = dp(8) })
    }

    private fun rowFor(f: File): View {
        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(12), dp(10), dp(8), dp(10))
            background = GradientDrawable().apply { cornerRadius = dpf(14f); setColor(Dg.CARD); setStroke(dp(1), Dg.LINE) }
        }
        row.addView(TextView(this).apply {
            text = if (playing == f) "❚❚" else "▶"
            textSize = 18f
            gravity = Gravity.CENTER
            setTextColor(Dg.ACCENT)
            setOnClickListener { togglePlay(f) }
        }, LinearLayout.LayoutParams(dp(44), dp(44)))
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(8), 0, 0, 0) }
        col.addView(TextView(this).apply {
            text = f.nameWithoutExtension
            textSize = 15f
            setTextColor(Dg.INK)
            maxLines = 1
            ellipsize = android.text.TextUtils.TruncateAt.END
        })
        col.addView(TextView(this).apply {
            text = Fmt.time(Rec.duration(f)) + " · " + Fmt.size(f.length())
            textSize = 12f
            setTextColor(Dg.SOFT)
        })
        row.addView(col, LinearLayout.LayoutParams(0, WRAP, 1f))
        row.addView(TextView(this).apply {
            text = "⋯"
            textSize = 22f
            gravity = Gravity.CENTER
            setTextColor(Dg.INK)
            setOnClickListener { menu(f) }
        }, LinearLayout.LayoutParams(dp(44), dp(44)))
        row.setOnClickListener { togglePlay(f) }
        return row
    }

    private fun togglePlay(f: File) {
        if (playing == f) { stopPlaying(); fill(); return }
        stopPlaying()
        try {
            player = MediaPlayer().apply {
                setDataSource(f.absolutePath)
                setOnCompletionListener { stopPlaying(); fill() }
                prepare()
                start()
            }
            playing = f
        } catch (e: Exception) {
            Toast.makeText(this, tr("Could not play it"), Toast.LENGTH_SHORT).show()
        }
        fill()
    }

    private fun stopPlaying() {
        player?.release()
        player = null
        playing = null
    }

    private fun menu(f: File) {
        val items = arrayOf("Trim …", "Rename …", "Share", "Save to Music", "Delete")
        AlertDialog.Builder(this).setTitle(f.nameWithoutExtension).setItems(items) { _, i ->
            when (i) {
                0 -> { stopPlaying(); startActivity(Intent(this, TrimActivity::class.java).putExtra("path", f.absolutePath)) }
                1 -> rename(f)
                2 -> share(f)
                3 -> Toast.makeText(this, if (Rec.saveToMusic(this, f) != null) "Saved in Music › Digonto Audio" else "Could not save", Toast.LENGTH_LONG).show()
                4 -> AlertDialog.Builder(this).setMessage("Delete \"${f.nameWithoutExtension}\"?")
                    .setPositiveButton(tr("Delete")) { _, _ -> if (playing == f) stopPlaying(); f.delete(); fill() }
                    .setNegativeButton(tr("Cancel"), null).show()
            }
        }.show()
    }

    private fun rename(f: File) {
        val e = EditText(this).apply { setText(f.nameWithoutExtension); setSingleLine(); selectAll() }
        AlertDialog.Builder(this).setTitle(tr("Rename")).setView(e)
            .setPositiveButton(tr("OK")) { _, _ ->
                if (Rec.rename(f, e.text.toString()) == null) Toast.makeText(this, tr("That name is taken"), Toast.LENGTH_SHORT).show()
                fill()
            }.setNegativeButton(tr("Cancel"), null).show()
    }

    private fun share(f: File) {
        val uri = FileProvider.getUriForFile(this, "dev.digonto.audio.files", f)
        startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("audio/mp4")
            .putExtra(Intent.EXTRA_STREAM, uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), "Share the recording"))
    }

    /** the moving level bars while recording */
    class Meter(ctx: android.content.Context) : View(ctx) {
        private val values = ArrayDeque<Float>()
        private val p = Paint(Paint.ANTI_ALIAS_FLAG)
        fun push(v: Float) { values.addLast(v); while (values.size > 60) values.removeFirst(); invalidate() }
        fun clear() { values.clear(); invalidate() }
        override fun onDraw(c: Canvas) {
            val n = 60
            val w = width / n.toFloat()
            val mid = height / 2f
            values.forEachIndexed { i, v ->
                val h = (Math.sqrt(v.toDouble()).toFloat() * height * 0.9f).coerceAtLeast(height * 0.04f)
                p.color = if (i > values.size - 4) Dg.ACCENT else Dg.ROSE
                val x = (n - values.size + i) * w
                c.drawRoundRect(x + w * 0.2f, mid - h / 2, x + w * 0.8f, mid + h / 2, w * 0.3f, w * 0.3f, p)
            }
        }
    }
}
