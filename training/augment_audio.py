"""
Turn a few recordings of each keyword into many varied training clips.

Input can be either layout:
  recordings/Ahoy.wav                       (file name = word)
  recordings/Hard to Starboard.wav
  recordings/port1.wav, port2.wav           (trailing numbers are ignored: both are "port")
or
  recordings/Ahoy/take1.wav, take2.wav      (one folder per word)

Output (what train_keywords.py reads):
  training/custom_recordings/ahoy/ahoy.wav           the cleaned original
  training/custom_recordings/ahoy/ahoy__aug000.wav   augmented copies
  training/custom_recordings/hard_to_starboard/...

Setup:   install the repository requirements (ffmpeg only for mp3/m4a/etc.)
Usage:   python training/augment_audio.py training/recordings -n 150
         python training/augment_audio.py training/recordings -n 150 --noise-dir training/speech_commands_v0.02/_background_noise_

Each copy randomly combines: speed/pitch change, time shift, microphone-style EQ,
room reverb, volume change, and background noise at a random loudness.
"""
import argparse
import math
import pathlib
import re
import shutil
import subprocess
import tempfile

import numpy as np
from scipy import signal
from scipy.io import wavfile

SR = 16000
TRAINING_DIR = pathlib.Path(__file__).resolve().parent
AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac", ".webm", ".mp4", ".aif", ".aiff"}


# ---------------------------------------------------------------- loading / cleanup
def to_float(data):
    if data.dtype == np.int16:
        x = data / 32768.0
    elif data.dtype == np.int32:
        x = data / 2147483648.0
    elif data.dtype == np.uint8:
        x = (data.astype(np.float32) - 128) / 128.0
    else:
        x = data.astype(np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    return x.astype(np.float32)


def resample(x, sr):
    if sr == SR:
        return x
    g = math.gcd(sr, SR)
    return signal.resample_poly(x, SR // g, sr // g).astype(np.float32)


def load_audio(path):
    if path.suffix.lower() == ".wav":
        try:
            sr, data = wavfile.read(path)
            return resample(to_float(data), sr)
        except ValueError:
            pass  # e.g. 24-bit wav: let ffmpeg handle it
    if shutil.which("ffmpeg") is None:
        raise RuntimeError(f"{path.name}: needs ffmpeg to read this format (or convert it to .wav)")
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d) / "x.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-ac", "1", "-ar", str(SR),
                        "-sample_fmt", "s16", str(tmp)], check=True)
        sr, data = wavfile.read(tmp)
    return to_float(data)


def trim_silence(x, gap=0.25, pad=0.05):
    """Keep only the highest-energy burst of sound (pauses under `gap` s stay joined)."""
    frame = int(0.01 * SR)
    n = len(x) // frame
    if n == 0:
        return x
    env = np.sqrt(np.mean(x[:n * frame].reshape(n, frame) ** 2, axis=1))
    peak = env.max()
    if peak < 1e-4:
        return x
    # threshold adapts to background noise, but never exceeds 30% of the peak
    thresh = min(max(3 * np.percentile(env, 20), 0.08 * peak), 0.3 * peak)
    idx = np.where(env > thresh)[0]
    groups = np.split(idx, np.where(np.diff(idx) > int(gap / 0.01))[0] + 1)
    best = max(groups, key=lambda g: np.sum(env[g] ** 2))
    start = max(0, best[0] * frame - int(pad * SR))
    end = min(len(x), (best[-1] + 1) * frame + int(pad * SR))
    return x[start:end]


def change_speed(x, factor):
    """factor > 1 = faster and higher pitched (shorter); factor < 1 = slower and lower."""
    if abs(factor - 1) < 1e-3:
        return x
    up, down = 1000, int(round(factor * 1000))
    g = math.gcd(up, down)
    return signal.resample_poly(x, up // g, down // g).astype(np.float32)


def prepare_base(x, name):
    """Isolate the word and fit it in 1 second. Returns None if it can't without cutting."""
    x = trim_silence(x)
    if len(x) > SR:
        ratio = len(x) / SR
        if ratio > 1.5:
            print(f"  WARNING: {name} has {ratio:.2f}s of continuous sound, skipping (re-record it)")
            return None
        print(f"  note: {name} is {ratio:.2f}s long, speeding up x{ratio:.2f} to fit 1 s")
        x = change_speed(x, ratio)[:SR]
    return x


def place(x, offset=0):
    """Put x inside a 1-second window, centered plus `offset` samples."""
    out = np.zeros(SR, np.float32)
    if len(x) >= SR:
        s = (len(x) - SR) // 2
        return x[s:s + SR].copy()
    s = int(np.clip((SR - len(x)) // 2 + offset, 0, SR - len(x)))
    out[s:s + len(x)] = x
    return out


# ---------------------------------------------------------------- effects
def rms(x):
    return float(np.sqrt(np.mean(x ** 2)) + 1e-9)


def random_eq(x, rng):
    hp = rng.uniform(60, 400)
    lp = rng.uniform(3000, 7500)
    sos = signal.butter(2, [hp, lp], btype="band", fs=SR, output="sos")
    return signal.sosfilt(sos, x).astype(np.float32)


def add_reverb(x, rng):
    rt60 = rng.uniform(0.15, 0.6)
    n = int(rt60 * SR)
    t = np.arange(n) / SR
    tail = rng.standard_normal(n) * np.exp(-6.9 * t / rt60)
    wet = signal.fftconvolve(x, tail)[:len(x)]
    wet *= rms(x) / rms(wet) * rng.uniform(0.1, 0.5)
    return (x + wet).astype(np.float32)


def synth_noise(n, rng):
    kind = rng.choice(["white", "pink", "brown", "hum"])
    w = rng.standard_normal(n)
    if kind == "hum":
        t = np.arange(n) / SR
        x = np.sin(2 * np.pi * 60 * t) + 0.5 * np.sin(2 * np.pi * 120 * t) + 0.3 * np.sin(2 * np.pi * 180 * t) + 0.3 * w
    elif kind == "white":
        x = w
    else:
        X = np.fft.rfft(w)
        f = np.arange(len(X), dtype=np.float64)
        f[0] = 1
        X /= np.sqrt(f) if kind == "pink" else f
        x = np.fft.irfft(X, n)
    return (x / rms(x)).astype(np.float32)


def file_noise(chunks, n, rng):
    x = chunks[rng.integers(len(chunks))]
    if len(x) < n:
        x = np.tile(x, math.ceil(n / len(x)))
    s = rng.integers(0, len(x) - n + 1)
    return x[s:s + n] / rms(x[s:s + n])


def mix_noise(x, noise, snr_db):
    active = np.abs(x) > 0.1 * np.abs(x).max()
    speech = rms(x[active]) if active.any() else rms(x)
    return (x + noise * speech / (10 ** (snr_db / 20))).astype(np.float32)


def augment(base, rng, noise_chunks):
    # 1. speed / pitch (never so slow that the word no longer fits in 1 s)
    lo = max(0.9, len(base) / SR * 1.001)
    f = rng.uniform(lo, max(lo, 1.1)) if rng.random() < 0.85 else 1.0
    f = max(f, len(base) / SR * 1.001) if len(base) / SR * 1.001 > 1.0 else f
    x = change_speed(base, f)
    # 2. time shift (up to ~150 ms either way)
    x = place(x, offset=int(rng.integers(-2400, 2401)))
    # 3. microphone coloration
    if rng.random() < 0.6:
        x = random_eq(x, rng)
    # 4. room reverb
    if rng.random() < 0.4:
        x = add_reverb(x, rng)
    # 5. volume
    peak = np.abs(x).max()
    if peak > 0:
        x = x * (10 ** (rng.uniform(-14, -2) / 20) / peak)
    # 6. background noise
    if rng.random() < 0.9:
        n = file_noise(noise_chunks, SR, rng) if noise_chunks and rng.random() < 0.6 else synth_noise(SR, rng)
        x = mix_noise(x, n, rng.uniform(5, 30))
    peak = np.abs(x).max()
    if peak > 0.99:
        x = x * (0.99 / peak)
    return x.astype(np.float32)


# ---------------------------------------------------------------- io helpers
def slug(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def save(path, x):
    wavfile.write(path, SR, np.clip(x * 32767, -32768, 32767).astype(np.int16))


def word_from_stem(stem):
    """Drop a trailing take number: port1, port_2, port-3, "port (4)" -> port."""
    return re.sub(r"[\s_-]*(\(\d+\)|\d+)$", "", stem) or stem


def find_sources(root):
    """Returns {word_slug: [(source_path, source_stem), ...]}"""
    found = {}
    for p in sorted(root.rglob("*")):
        if p.suffix.lower() not in AUDIO_EXTS:
            continue
        word = word_from_stem(p.stem) if p.parent == root else p.parent.name
        found.setdefault(slug(word), []).append(p)
    return found


def load_noise_chunks(noise_dir):
    chunks = []
    if noise_dir:
        for p in sorted(pathlib.Path(noise_dir).rglob("*.wav")):
            x = load_audio(p)
            if len(x) >= SR:
                chunks.append(x)
    print(f"Loaded {len(chunks)} background-noise files" if chunks else "No noise folder given: using synthetic noise only")
    return chunks


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input_dir", type=pathlib.Path)
    ap.add_argument("-o", "--output-dir", type=pathlib.Path,
                    default=TRAINING_DIR / "custom_recordings")
    ap.add_argument("-n", "--copies", type=int, default=100, help="augmented copies per source recording")
    ap.add_argument("--noise-dir", type=pathlib.Path,
                    help="folder of real background noise .wav files (e.g. Speech Commands _background_noise_)")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    rng = np.random.default_rng(args.seed)
    if args.copies < 0:
        ap.error("--copies must be zero or greater")
    noise_chunks = load_noise_chunks(args.noise_dir)
    sources = find_sources(args.input_dir)
    if not sources:
        raise SystemExit(f"No audio files found in {args.input_dir}")

    for word, files in sources.items():
        out_dir = args.output_dir / word
        out_dir.mkdir(parents=True, exist_ok=True)
        made = 0
        for p in files:
            x = load_audio(p)
            if rms(x) < 1e-4:
                print(f"  WARNING: {p.name} looks silent, skipping")
                continue
            base = prepare_base(x, p.name)
            if base is None:
                continue
            stem = slug(p.stem)
            save(out_dir / f"{stem}.wav", place(base))
            for i in range(args.copies):
                save(out_dir / f"{stem}__aug{i:03d}.wav", augment(base, rng, noise_chunks))
            made += args.copies + 1
        print(f"{word}: {len(files)} recording(s) -> {made} clips in {out_dir}")
    print("\nThe experimental TensorFlow trainer auto-detects these folders as classes.")


if __name__ == "__main__":
    main()