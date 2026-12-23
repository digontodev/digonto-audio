package dev.digonto.audio

import org.junit.Assert.assertEquals
import org.junit.Test

class FmtTest {
    @Test fun times() {
        assertEquals("0:00", Fmt.time(0))
        assertEquals("0:05", Fmt.time(5_400))
        assertEquals("1:05", Fmt.time(65_000))
        assertEquals("1:01:01", Fmt.time(3_661_000))
    }

    @Test fun sizes() {
        assertEquals("512 B", Fmt.size(512))
        assertEquals("2 KB", Fmt.size(2048))
        assertEquals("1.5 MB", Fmt.size(1_572_864))
    }

    @Test fun names() {
        assertEquals("a b", Fmt.safeName("a/b"))
        assertEquals("Recording", Fmt.safeName("..."))
    }
}
