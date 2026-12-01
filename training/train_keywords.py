
"""
Keyword-spotting trainer for the pirate car.

Combines:
  1. Google Speech Commands v0.02 (left, right, stop, go, forward, backward + "unknown" words + background noise)
  2. Your own recordings in training/custom_recordings/<word>/*.wav
     (16 kHz, 16-bit, mono, ~1 second each)

Setup:
  pip install -r requirements-training.txt
  Download and extract: http://download.tensorflow.org/data/speech_commands_v0.02.tar.gz
  into training/speech_commands_v0.02/.

Run:
  python train_keywords.py
Outputs:
  training/model_outputs/pirate_kws.keras,
  training/model_outputs/pirate_kws_int8.tflite, labels.txt

This is a standalone TensorFlow experiment and does not produce the Edge Impulse
Arduino library used by the ESP32 firmware.
"""
import argparse
import math
import pathlib
import random

import numpy as np
import tensorflow as tf
from scipy.io import wavfile
from tensorflow.keras import layers

# ---------------------------------------------------------------- config
SAMPLE_RATE = 16000
CLIP = SAMPLE_RATE  # every sample is exactly 1 second
TRAINING_DIR = pathlib.Path(__file__).resolve().parent
SPEECH_COMMANDS_DIR = TRAINING_DIR / "speech_commands_v0.02"
CUSTOM_RECORDINGS_DIR = TRAINING_DIR / "custom_recordings"
DEFAULT_OUTPUT_DIR = TRAINING_DIR / "model_outputs"

GOOGLE_KEEP = ["left", "right", "stop", "go", "forward", "backward"]

# Every folder in custom_recordings/ becomes a class (augment_audio.py creates them, ex. ahoy, hard_to_starboard)
CUSTOM_WORDS = (sorted(p.name for p in CUSTOM_RECORDINGS_DIR.iterdir() if p.is_dir()) if CUSTOM_RECORDINGS_DIR.exists()
                else ["ahoy", "hard_to_port", "hard_to_starboard"])
UNKNOWN_SOURCES = ["bed", "bird", "cat", "dog", "happy", "house", "tree", "wow",
                   "up", "down", "yes", "no", "on", "off", "marvin", "sheila"]

LABELS = ["_silence_", "_unknown_"] + GOOGLE_KEEP + CUSTOM_WORDS
UNKNOWN_LIMIT = {"train": 2500, "val": 300, "test": 300}
NOISE_COUNT = {"train": 400, "val": 50, "test": 50}
CUSTOM_MIN_PER_EPOCH = 400  # repeat small custom sets (augmentation makes each repeat different)
EPOCHS = 30
BATCH = 64


# ---------------------------------------------------------------- loading
def load_clip(path):
    sample_rate, data = wavfile.read(path)
    if sample_rate != SAMPLE_RATE:
        raise ValueError(f"{path}: expected 16 kHz, got {sample_rate}")
    if data.dtype != np.int16:
        raise ValueError(f"{path}: expected 16-bit PCM")
    if data.ndim > 1:
        data = data[:, 0]
    out = np.zeros(CLIP, np.int16)
    n = min(len(data), CLIP)
    out[:n] = data[:n]
    return out


def read_list(name):
    return set((SPEECH_COMMANDS_DIR / name).read_text().split())


def collect_google():
    val, test = read_list("validation_list.txt"), read_list("testing_list.txt")
    keep = {"train": [], "val": [], "test": []}
    unknown = {"train": [], "val": [], "test": []}
    for word in GOOGLE_KEEP + UNKNOWN_SOURCES:
        for f in (SPEECH_COMMANDS_DIR / word).glob("*.wav"):
            rel = f"{word}/{f.name}"
            split = "val" if rel in val else "test" if rel in test else "train"
            if word in GOOGLE_KEEP:
                keep[split].append((str(f), word))
            else:
                unknown[split].append((str(f), "_unknown_"))
    return keep, unknown


def collect_custom():
    """Split by ORIGINAL recording: augmented copies (name__augNNN.wav) stay with their source,
    so a near-copy of a training clip can never show up in validation or test."""
    items = {"train": [], "val": [], "test": []}
    for word in CUSTOM_WORDS:
        files = sorted((CUSTOM_RECORDINGS_DIR / word).glob("*.wav"))
        if not files:
            print(f"WARNING: no recordings found for '{word}'")
            continue
        groups = {}
        for f in files:
            groups.setdefault(f.stem.split("__aug")[0], []).append(f)
        keys = sorted(groups)
        random.shuffle(keys)
        if len(keys) >= 3:
            n_hold = max(1, round(len(keys) * 0.1))
            test_keys, val_keys = keys[:n_hold], keys[n_hold:2 * n_hold]
            train_keys = keys[2 * n_hold:]
        else:
            print(f"WARNING: '{word}' has only {len(keys)} original recording(s): all used for training, "
                  f"none held out, so its test accuracy is not measured. Record more people.")
            test_keys, val_keys, train_keys = [], [], keys
        items["val"] += [(str(f), word) for k in val_keys for f in groups[k]]
        items["test"] += [(str(f), word) for k in test_keys for f in groups[k]]
        train = [(str(f), word) for k in train_keys for f in groups[k]]
        repeat = max(1, math.ceil(CUSTOM_MIN_PER_EPOCH / max(1, len(train))))
        items["train"] += train * repeat
    return items


def load_noise_chunks():
    chunks = []
    for f in (SPEECH_COMMANDS_DIR / "_background_noise_").glob("*.wav"):
        sr, data = wavfile.read(f)
        if data.ndim > 1:
            data = data[:, 0]
        for i in range(0, len(data) - CLIP, CLIP):
            chunks.append(data[i:i + CLIP].astype(np.int16))
    if not chunks:
        raise FileNotFoundError(
            f"No background-noise clips found under "
            f"{SPEECH_COMMANDS_DIR / '_background_noise_'}"
        )
    return np.stack(chunks)


def make_silence_items(noise_chunks, n):
    X = []
    for _ in range(n):
        vol = 0.0 if random.random() < 0.1 else random.random()
        X.append((random.choice(noise_chunks) * vol).astype(np.int16))
    return np.stack(X), np.zeros(n, np.int64)


def to_arrays(items):
    X = np.stack([load_clip(p) for p, _ in items])
    y = np.array([LABELS.index(label) for _, label in items], np.int64)
    return X, y


# ---------------------------------------------------------------- features + augmentation
MEL = tf.signal.linear_to_mel_weight_matrix(40, 513, SAMPLE_RATE, 20.0, 7600.0)
NOISE = None  # set in main(): float tensor of background noise chunks


def features(wav):
    stft = tf.signal.stft(wav, frame_length=640, frame_step=320, fft_length=1024)  # -> (49, 513)
    mel = tf.tensordot(tf.abs(stft), MEL, 1)                                          # -> (49, 40)
    logmel = tf.math.log(mel + 1e-6)
    logmel = (logmel - tf.reduce_mean(logmel)) / (tf.math.reduce_std(logmel) + 1e-6)
    return logmel[..., tf.newaxis]


def prep(wav, label, train):
    wav = tf.cast(wav, tf.float32) / 32768.0
    if train:
        padded = tf.pad(wav, [[1600, 1600]])                       # random time shift, up to 100 ms
        start = tf.random.uniform([], 0, 3201, dtype=tf.int32)
        wav = padded[start:start + CLIP]
        idx = tf.random.uniform([], 0, tf.shape(NOISE)[0], dtype=tf.int32)
        use = tf.cast(tf.random.uniform([]) < 0.8, tf.float32)     # mix in background noise 80% of the time
        vol = tf.random.uniform([], 0.0, 0.15) * use
        wav = tf.clip_by_value(wav + vol * NOISE[idx], -1.0, 1.0)
    return features(wav), label


def make_ds(X, y, train):
    ds = tf.data.Dataset.from_tensor_slices((X, y))
    if train:
        ds = ds.shuffle(len(X))
    ds = ds.map(lambda w, l: prep(w, l, train), num_parallel_calls=tf.data.AUTOTUNE)
    return ds.batch(BATCH).prefetch(tf.data.AUTOTUNE)


# ---------------------------------------------------------------- model
def build_model(n_classes):
    inp = tf.keras.Input((49, 40, 1))
    x = inp
    for filters in (16, 32, 64):
        x = layers.Conv2D(filters, 3, padding="same", use_bias=False)(x)
        x = layers.BatchNormalization()(x)
        x = layers.ReLU()(x)
        if filters != 64:
            x = layers.MaxPool2D()(x)
    x = layers.GlobalAveragePooling2D()(x)
    x = layers.Dropout(0.3)(x)
    out = layers.Dense(n_classes, activation="softmax")(x)
    return tf.keras.Model(inp, out)


def export_tflite(model, X_train, output_path):
    def rep():
        sample_count = min(200, len(X_train))
        for i in np.random.choice(len(X_train), sample_count, replace=False):
            f, _ = prep(X_train[i], 0, False)
            yield [f[tf.newaxis].numpy()]

    conv = tf.lite.TFLiteConverter.from_keras_model(model)
    conv.optimizations = [tf.lite.Optimize.DEFAULT]
    conv.representative_dataset = rep
    conv.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
    conv.inference_input_type = tf.int8
    conv.inference_output_type = tf.int8
    output_path.write_bytes(conv.convert())


# ---------------------------------------------------------------- main
def main():
    global NOISE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=pathlib.Path, default=DEFAULT_OUTPUT_DIR,
                        help="directory for model_outputs (default: training/model_outputs)")
    args = parser.parse_args()

    if not SPEECH_COMMANDS_DIR.is_dir():
        raise FileNotFoundError(
            f"Speech Commands dataset not found at {SPEECH_COMMANDS_DIR}. "
            "Extract speech_commands_v0.02 into the training directory."
        )
    if not any(CUSTOM_RECORDINGS_DIR.glob("*/*.wav")):
        raise FileNotFoundError(
            f"No custom keyword recordings found under {CUSTOM_RECORDINGS_DIR}. "
            "Run augment_audio.py first."
        )

    random.seed(0)
    np.random.seed(0)
    tf.random.set_seed(0)

    google, unknown = collect_google()
    custom = collect_custom()
    noise_chunks = load_noise_chunks()
    NOISE = tf.constant(noise_chunks.astype(np.float32) / 32768.0)

    data = {}
    for s in ("train", "val", "test"):
        random.shuffle(unknown[s])
        items = google[s] + unknown[s][:UNKNOWN_LIMIT[s]] + custom[s]
        X, y = to_arrays(items)
        Xs, ys = make_silence_items(noise_chunks, NOISE_COUNT[s])
        data[s] = (np.concatenate([X, Xs]), np.concatenate([y, ys]))
        print(s, "clips:", len(data[s][1]))

    X_train, y_train = data["train"]
    counts = np.bincount(y_train, minlength=len(LABELS)).astype(float)
    weights = {i: len(y_train) / (len(LABELS) * max(c, 1)) for i, c in enumerate(counts)}

    model = build_model(len(LABELS))
    model.compile(optimizer=tf.keras.optimizers.Adam(1e-3),
                  loss="sparse_categorical_crossentropy", metrics=["accuracy"])
    model.fit(make_ds(X_train, y_train, True),
              validation_data=make_ds(*data["val"], False),
              epochs=EPOCHS, class_weight=weights,
              callbacks=[tf.keras.callbacks.EarlyStopping(patience=5, restore_best_weights=True)])

    # per-class recall on the held-out test set
    X_test, y_test = data["test"]
    pred = np.argmax(model.predict(make_ds(X_test, y_test, False)), axis=1)
    print("\nTest accuracy:", float(np.mean(pred == y_test)))
    for i, name in enumerate(LABELS):
        mask = y_test == i
        if mask.any():
            print(f"  {name:12s} recall {np.mean(pred[mask] == i):.2f}  (n={mask.sum()})")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    model.save(args.output_dir / "pirate_kws.keras")
    (args.output_dir / "labels.txt").write_text("\n".join(LABELS))
    export_tflite(model, X_train, args.output_dir / "pirate_kws_int8.tflite")
    print(f"Saved model outputs in {args.output_dir}")


if __name__ == "__main__":
    main()