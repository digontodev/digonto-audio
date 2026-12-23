package dev.digonto.audio

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.MediaRecorder
import android.os.Build
import android.os.IBinder
import android.os.SystemClock
import java.io.File

/** records in the background (screen off, other apps open) with a notification; the screen reads its state */
class RecordService : Service() {

    companion object {
        private const val CHANNEL = "recording"
        @Volatile var recording = false
        @Volatile var paused = false
        @Volatile var file: File? = null
        private var recorder: MediaRecorder? = null
        private var startedAt = 0L
        private var pausedFor = 0L
        private var pauseStart = 0L

        fun elapsed(): Long = if (!recording) 0 else
            (if (paused) pauseStart else SystemClock.elapsedRealtime()) - startedAt - pausedFor

        /** 0..1 how loud it is right now */
        fun level(): Float = try { ((recorder?.maxAmplitude ?: 0) / 32767f).coerceIn(0f, 1f) } catch (_: Exception) { 0f }

        fun start(ctx: Context) = ctx.startForegroundService(Intent(ctx, RecordService::class.java).setAction("start"))
        fun stop(ctx: Context) = ctx.startService(Intent(ctx, RecordService::class.java).setAction("stop"))

        fun pauseResume() {
            val r = recorder ?: return
            if (paused) { r.resume(); pausedFor += SystemClock.elapsedRealtime() - pauseStart; paused = false }
            else { r.pause(); pauseStart = SystemClock.elapsedRealtime(); paused = true }
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            "start" -> begin()
            "stop" -> { end(); stopSelf() }
        }
        return START_NOT_STICKY
    }

    private fun notification(): Notification {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "Recording", NotificationManager.IMPORTANCE_LOW))
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(this, 1, Intent(this, RecordService::class.java).setAction("stop"), PendingIntent.FLAG_IMMUTABLE)
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentTitle("Digonto Audio is recording")
            .setContentText("Tap to open")
            .setOngoing(true)
            .setContentIntent(open)
            .addAction(Notification.Action.Builder(null, "Stop", stop).build())
            .build()
    }

    private fun begin() {
        if (recording) return
        val n = notification()
        if (Build.VERSION.SDK_INT >= 30) startForeground(7, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE) else startForeground(7, n)
        val f = Rec.newFile(this)
        val r = (if (Build.VERSION.SDK_INT >= 31) MediaRecorder(this) else @Suppress("DEPRECATION") MediaRecorder()).apply {
            setAudioSource(MediaRecorder.AudioSource.MIC)
            setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
            setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
            setAudioSamplingRate(44100)
            setAudioEncodingBitRate(128_000)
            setAudioChannels(1)
            setOutputFile(f.absolutePath)
        }
        try {
            r.prepare()
            r.start()
        } catch (e: Exception) {
            r.release()
            f.delete()
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
            return
        }
        recorder = r
        file = f
        startedAt = SystemClock.elapsedRealtime()
        pausedFor = 0
        paused = false
        recording = true
    }

    private fun end() {
        val r = recorder ?: return
        try { r.stop() } catch (_: Exception) { file?.delete() }   // stopped right away: nothing was recorded
        r.release()
        recorder = null
        recording = false
        paused = false
        stopForeground(STOP_FOREGROUND_REMOVE)
    }

    override fun onDestroy() {
        end()
        super.onDestroy()
    }
}
