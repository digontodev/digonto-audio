package dev.digonto.audio

import android.content.ContentValues
import android.content.Context
import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMetadataRetriever
import android.media.MediaMuxer
import android.net.Uri
import android.os.Environment
import android.provider.MediaStore
import java.io.File
import java.nio.ByteBuffer

/** times as the screen shows them (plain Kotlin: unit-tested) */
object Fmt {
    fun time(ms: Long): String {
        val s = (ms / 1000).coerceAtLeast(0)
        val h = s / 3600
        val m = (s % 3600) / 60
        val sec = s % 60
        return if (h > 0) "%d:%02d:%02d".format(h, m, sec) else "%d:%02d".format(m, sec)
    }

    fun size(bytes: Long): String = when {
        bytes >= 1_048_576 -> "%.1f MB".format(bytes / 1_048_576.0)
        bytes >= 1024 -> "${bytes / 1024} KB"
        else -> "$bytes B"
    }

    /** a file name that is safe on every system, keeping the .m4a ending */
    fun safeName(name: String): String {
        val t = name.replace(Regex("[\\\\/:*?\"<>|\\u0000-\\u001f]"), " ").trim().trim('.').replace(Regex("\\s+"), " ")
        return t.take(80).ifEmpty { "Recording" }
    }
}

/** the recordings, kept in the app's own folder (Android › data › dev.digonto.audio › Recordings); "Save to Music" copies one out */
object Rec {
    fun dir(ctx: Context): File = File(ctx.getExternalFilesDir(null) ?: ctx.filesDir, "Recordings").apply { mkdirs() }

    fun all(ctx: Context): List<File> =
        dir(ctx).listFiles { f -> f.isFile && f.name.endsWith(".m4a") }?.sortedByDescending { it.lastModified() } ?: emptyList()

    fun newFile(ctx: Context): File {
        val stamp = java.text.SimpleDateFormat("yyyy-MM-dd HH.mm.ss", java.util.Locale.US).format(java.util.Date())
        return File(dir(ctx), "Recording $stamp.m4a")
    }

    fun duration(f: File): Long = try {
        MediaMetadataRetriever().use { r ->
            r.setDataSource(f.absolutePath)
            r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 0L
        }
    } catch (_: Exception) { 0L }

    fun rename(f: File, name: String): File? {
        val to = File(f.parentFile, Fmt.safeName(name) + ".m4a")
        if (to.exists()) return null
        return if (f.renameTo(to)) to else null
    }

    /** a copy in Music › Digonto Audio, where every music app finds it */
    fun saveToMusic(ctx: Context, f: File): Uri? {
        val v = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, f.name)
            put(MediaStore.MediaColumns.MIME_TYPE, "audio/mp4")
            put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_MUSIC + "/Digonto Audio")
        }
        val uri = ctx.contentResolver.insert(MediaStore.Audio.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY), v) ?: return null
        ctx.contentResolver.openOutputStream(uri)?.use { out -> f.inputStream().use { it.copyTo(out) } }
        return uri
    }

    /** cut a recording to [fromMs, toMs] without changing its sound (the AAC frames are copied, not encoded again) */
    fun trim(src: File, dst: File, fromMs: Long, toMs: Long) {
        val ex = MediaExtractor()
        ex.setDataSource(src.absolutePath)
        var track = -1
        var fmt: MediaFormat? = null
        for (i in 0 until ex.trackCount) {
            val f = ex.getTrackFormat(i)
            if ((f.getString(MediaFormat.KEY_MIME) ?: "").startsWith("audio/")) { track = i; fmt = f; break }
        }
        require(track >= 0 && fmt != null) { "no sound in this file" }
        ex.selectTrack(track)
        val mux = MediaMuxer(dst.absolutePath, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
        val out = mux.addTrack(fmt)
        mux.start()
        val buf = ByteBuffer.allocate(if (fmt.containsKey(MediaFormat.KEY_MAX_INPUT_SIZE)) fmt.getInteger(MediaFormat.KEY_MAX_INPUT_SIZE) else 256 * 1024)
        val info = MediaCodec.BufferInfo()
        ex.seekTo(fromMs * 1000, MediaExtractor.SEEK_TO_PREVIOUS_SYNC)
        val startUs = ex.sampleTime.coerceAtLeast(0)
        try {
            while (true) {
                info.size = ex.readSampleData(buf, 0)
                if (info.size < 0) break
                val t = ex.sampleTime
                if (t > toMs * 1000) break
                info.offset = 0
                info.presentationTimeUs = t - startUs
                @Suppress("WrongConstant")
                info.flags = if (ex.sampleFlags and MediaExtractor.SAMPLE_FLAG_SYNC != 0) MediaCodec.BUFFER_FLAG_KEY_FRAME else 0
                mux.writeSampleData(out, buf, info)
                ex.advance()
            }
        } finally {
            try { mux.stop() } catch (_: Exception) { }
            mux.release()
            ex.release()
        }
    }
}
