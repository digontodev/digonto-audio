"""Result tests for Digonto Audio's sound tools (do they do what their name says?)."""
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from akit import aio, dsp  # noqa: E402

R = []


def ck(n, ok, x=""):
    R.append((n, bool(ok)))
    print(("PASS " if ok else "FAIL ") + n + (f"  ({x})" if x != "" else ""))


sr = 44100
t = np.arange(sr * 2) / sr


def st(m):
    return np.stack([m, m], axis=1).astype(np.float32)


def band_db(x, f, sr=sr):
    m = x[:, 0] if x.ndim == 2 else x
    S = np.abs(np.fft.rfft(m * np.hanning(len(m))))
    fr = np.fft.rfftfreq(len(m), 1 / sr)
    k = np.argmin(abs(fr - f))
    return 20 * np.log10(S[max(0, k - 3):k + 4].max() + 1e-12)


s1k = st(0.25 * np.sin(2 * np.pi * 1000 * t))
mix = st(0.25 * np.sin(2 * np.pi * 1000 * t) + 0.25 * np.sin(2 * np.pi * 100 * t))

y = dsp.gain(s1k, 6.0)
ck("gain +6 dB doubles the level", abs(dsp.peak(y) / dsp.peak(s1k) - 1.995) < 0.02, round(dsp.peak(y) / dsp.peak(s1k), 3))
y = dsp.normalize(s1k, peak_db=-1.0)
ck("normalize to -1 dB", abs(20 * np.log10(dsp.peak(y)) + 1.0) < 0.05, round(20 * np.log10(dsp.peak(y)), 2))
y = dsp.fade(s1k, "in")
ck("fade in starts silent, ends full", abs(y[0, 0]) < 1e-4 and abs(dsp.peak(y[-2000:]) - 0.25) < 0.02)
y = dsp.fade(s1k, "out")
ck("fade out ends silent", dsp.peak(y[-50:]) < 0.01)
ck("reverse", np.allclose(dsp.reverse(mix)[::-1], mix))
ck("invert", np.allclose(dsp.invert(mix), -mix))
m = dsp.to_mono(mix)
ck("make mono", (m.ndim == 1 or m.shape[1] == 1) and len(m) == len(mix))
y = dsp.pass_filter(mix, sr, "low", 400)
ck("low-pass 400 Hz cuts 1 kHz", band_db(mix, 1000) - band_db(y, 1000) > 20 and band_db(mix, 100) - band_db(y, 100) < 1.5,
   (round(band_db(mix, 1000) - band_db(y, 1000), 1), round(band_db(mix, 100) - band_db(y, 100), 1)))
y = dsp.pass_filter(mix, sr, "high", 400)
ck("high-pass 400 Hz cuts 100 Hz", band_db(mix, 100) - band_db(y, 100) > 20 and band_db(mix, 1000) - band_db(y, 1000) < 1.5)
y = dsp.eq_peak(mix, sr, 1000, 6.0, 1.0)
ck("bell EQ +6 dB at 1 kHz", abs((band_db(y, 1000) - band_db(mix, 1000)) - 6) < 1.0 and abs(band_db(y, 100) - band_db(mix, 100)) < 1.0,
   round(band_db(y, 1000) - band_db(mix, 1000), 2))
y = dsp.eq_shelf(mix, sr, 300, -9.0, high=False)
ck("bass shelf -9 dB", band_db(mix, 100) - band_db(y, 100) > 6 and abs(band_db(y, 1000) - band_db(mix, 1000)) < 1.5)
imp = np.zeros((sr, 2), np.float32)
imp[1000] = 0.8
y = dsp.echo(imp, sr, delay_ms=200, feedback=0.4, mix=0.5)
d = int(0.2 * sr)
ck("echo repeats after 200 ms", abs(y[1000 + d, 0]) > 0.05 and abs(y[1000 + d // 2, 0]) < 0.01, round(float(y[1000 + d, 0]), 3))
y = dsp.reverb(imp, sr, room=0.6, wet=0.4)
ck("reverb adds a tail", dsp.rms(y[3000:20000]) > 1e-3)
loud = st(0.9 * np.sin(2 * np.pi * 220 * t))
y = dsp.compress(loud, sr, thresh_db=-20, ratio=4)
ck("compressor: -20 dB, 4:1 settles at about -15 dB", abs(20 * np.log10(dsp.peak(y[sr // 2:])) + 15.1) < 0.6, round(20 * np.log10(dsp.peak(y[sr // 2:])), 2))
y = dsp.limiter(st(1.5 * np.sin(2 * np.pi * 220 * t)), sr, ceiling_db=-1.0)
ck("limiter keeps peaks under -1 dB", dsp.peak(y) <= 10 ** (-1 / 20) + 0.01, round(20 * np.log10(dsp.peak(y)), 2))
quiet = st(0.003 * np.sin(2 * np.pi * 220 * t))
y = dsp.gate(np.concatenate([quiet, loud]), sr, thresh_db=-40)
ck("noise gate silences quiet part", dsp.rms(y[:sr]) < dsp.rms(quiet) * 0.3)
rng = np.random.default_rng(1)
noise = st(0.05 * rng.standard_normal(len(t)))
noisy = s1k + noise
y = dsp.noise_reduce(noisy, sr, profile=dsp.noise_profile(noise[:, 0]), reduction_db=18)
hiss_before = dsp.rms(dsp.pass_filter(noisy, sr, "high", 4000))
hiss_after = dsp.rms(dsp.pass_filter(y, sr, "high", 4000))
ck("noise remover lowers hiss, keeps the tone", hiss_after < hiss_before * 0.4 and abs(band_db(y, 1000) - band_db(noisy, 1000)) < 2,
   (round(20 * np.log10(hiss_after / hiss_before), 1), round(band_db(y, 1000) - band_db(noisy, 1000), 2)))
hum = s1k + st(0.2 * np.sin(2 * np.pi * 50 * t))
y = dsp.hum_remove(hum, sr, base=50)
ck("hum remover takes out 50 Hz", band_db(hum, 50) - band_db(y, 50) > 15 and abs(band_db(y, 1000) - band_db(hum, 1000)) < 1,
   round(band_db(hum, 50) - band_db(y, 50), 1))
y = dsp.time_stretch(s1k, sr, 0.5)
ck("time stretch 0.5x: twice as long, same level", abs(len(y) / len(s1k) - 2) < 0.05 and abs(20 * np.log10(dsp.rms(y) / dsp.rms(s1k))) < 0.5, round(20 * np.log10(dsp.rms(y) / dsp.rms(s1k)), 2))
y = dsp.pitch_shift(s1k, sr, 12)
ck("pitch +12 semitones: 1 kHz -> 2 kHz, same length", band_db(y, 2000) > band_db(y, 1000) + 15 and abs(len(y) - len(s1k)) < 2048)
L = 0.3 * np.sin(2 * np.pi * 300 * t)
Rr = 0.3 * np.sin(2 * np.pi * 700 * t)
voice = 0.3 * np.sin(2 * np.pi * 1000 * t)
st_mix = np.stack([L + voice, Rr + voice], 1).astype(np.float32)
y = dsp.remove_center(st_mix, sr)
ck("voice remover (centre) lowers the voice", band_db(st_mix, 1000) - band_db(y, 1000) > 12, round(band_db(st_mix, 1000) - band_db(y, 1000), 1))
# files: export and load back in every format
with tempfile.TemporaryDirectory() as d:
    for fmt in ("WAV (PCM 16-bit)", "MP3", "FLAC (lossless)", "OGG Vorbis", "M4A (AAC)", "Opus"):
        ext = aio.FORMATS[fmt][0] if hasattr(aio, "FORMATS") else None
        ext = ext or {"MP3": ".mp3", "FLAC (lossless)": ".flac", "OGG Vorbis": ".ogg", "M4A (AAC)": ".m4a", "Opus": ".opus"}.get(fmt, ".wav")
        p = os.path.join(d, "x" + ext)
        try:
            aio.export(p, s1k, sr, fmt)
            back = aio.load(p)
            x2, sr2 = back[0], back[1]
            ok = abs(len(x2) / sr2 - 2.0) < 0.1 and band_db(np.asarray(x2), 1000, sr2) > band_db(np.asarray(x2), 3000, sr2) + 20
            ck(f"export + open {fmt}", ok, f"{len(x2) / sr2:.2f}s")
        except Exception as e:  # noqa: BLE001
            ck(f"export + open {fmt}", False, e)
print(f"\n{sum(o for _, o in R)}/{len(R)} passed")
sys.exit(0 if all(o for _, o in R) else 1)
