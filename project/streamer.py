"""Stream laptop mic audio (16 kHz, 16-bit mono) to the ESP32-S3 over UDP.

Usage:
  python streamer.py --list                 # show audio devices
  python streamer.py                        # default mic, gain 1.0
  python streamer.py --device 2 --gain 2.0  # pick device, boost volume

Connect your laptop to the ESP32's WiFi (SSID "robocar") first.
"""
import argparse
import socket
import time

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000   # must match the Edge Impulse project
BLOCK = 256           # samples per packet (512 bytes, 16 ms)

p = argparse.ArgumentParser()
p.add_argument("--ip", default="192.168.4.1")
p.add_argument("--port", type=int, default=4210)
p.add_argument("--device", type=int, default=None)
p.add_argument("--gain", type=float, default=1.0)
p.add_argument("--list", action="store_true")
args = p.parse_args()

if args.list:
    print(sd.query_devices())
    raise SystemExit

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
dest = (args.ip, args.port)
peak = 0


def callback(indata, frames, t, status):
    global peak
    x = indata[:, 0].astype(np.float32) * args.gain
    x = np.clip(x, -32768, 32767).astype(np.int16)
    peak = int(np.abs(x).max())
    sock.sendto(x.tobytes(), dest)


with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                    blocksize=BLOCK, device=args.device, latency="low",
                    callback=callback):
    print(f"Streaming to {dest}. Ctrl+C to stop.")
    print("Tip: speaking normally should peak around 8000-20000.")
    while True:
        time.sleep(0.2)
        bar = "#" * min(40, peak // 800)
        print(f"\rlevel {peak:6d} {bar:<40}", end="", flush=True)
