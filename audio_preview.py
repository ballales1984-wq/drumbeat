import wave
import struct
import math
import os
import tempfile
import threading
import winsound

from midi_writer import PPQN, NOTE_VALUES, DRUM_CHANNEL

NOTES = {
    "kick":     36,
    "snare":    38,
    "hihat":    42,
    "ride":     51,
    "crash":    49,
    "tom_high": 50,
    "tom_mid":  48,
    "tom_low":  41,
}

SAMPLE_RATE = 44100


def _sine(freq, duration_sec, volume=0.5, decay=1.0):
    n_samples = int(SAMPLE_RATE * duration_sec)
    samples = []
    for i in range(n_samples):
        t = i / SAMPLE_RATE
        env = math.exp(-decay * t) if decay > 0 else 1.0
        val = volume * env * math.sin(2 * math.pi * freq * t)
        samples.append(val)
    return samples


def _mix(tracks):
    max_len = max(len(t) for t in tracks) if tracks else 0
    mixed = [0.0] * max_len
    for t in tracks:
        for i, v in enumerate(t):
            mixed[i] += v
    # clamp
    for i in range(len(mixed)):
        if mixed[i] > 1.0:
            mixed[i] = 1.0
        if mixed[i] < -1.0:
            mixed[i] = -1.0
    return mixed


def _write_wav(path, samples):
    n_channels = 1
    sampwidth = 2
    n_frames = len(samples)
    comptype = "NONE"
    compname = "not compressed"

    with wave.open(path, 'wb') as wf:
        wf.setnchannels(n_channels)
        wf.setsampwidth(sampwidth)
        wf.setframerate(SAMPLE_RATE)
        wf.setnframes(n_frames)
        wf.setcomptype(comptype, compname)
        for s in samples:
            wf.writeframes(struct.pack('<h', int(s * 32767)))


def kick_sound(duration=0.4, volume=0.9):
    # Kick: frequenza bassa che scende (pitch envelope)
    n = int(SAMPLE_RATE * duration)
    samples = []
    for i in range(n):
        t = i / SAMPLE_RATE
        freq = 150 * math.exp(-8 * t) + 40
        env = math.exp(-6 * t)
        samples.append(volume * env * math.sin(2 * math.pi * freq * t))
    return samples


def snare_sound(duration=0.3, volume=0.8):
    # Snare: noise + breve tono
    n = int(SAMPLE_RATE * duration)
    samples = []
    for i in range(n):
        t = i / SAMPLE_RATE
        noise = (math.sin(1000 * t) * 0.3 + math.sin(3000 * t) * 0.7)  # pseudo-noise semplificato
        tone = math.sin(2 * math.pi * 200 * t)
        env = math.exp(-12 * t)
        samples.append(volume * env * (0.7 * noise + 0.3 * tone))
    return samples


def hihat_sound(duration=0.15, volume=0.5, open_hat=False):
    # Hihat: noise ad alta frequenza, breve
    n = int(SAMPLE_RATE * duration)
    samples = []
    decay = 40 if not open_hat else 8
    for i in range(n):
        t = i / SAMPLE_RATE
        noise = math.sin(12000 * t) * math.sin(8000 * t)
        env = math.exp(-decay * t)
        samples.append(volume * env * noise)
    return samples


def crash_sound(duration=0.6, volume=0.7):
    n = int(SAMPLE_RATE * duration)
    samples = []
    for i in range(n):
        t = i / SAMPLE_RATE
        noise = math.sin(6000 * t) * math.sin(9000 * t) * math.sin(3000 * t)
        env = math.exp(-3 * t)
        samples.append(volume * env * noise)
    return samples


def ride_sound(duration=0.5, volume=0.6):
    n = int(SAMPLE_RATE * duration)
    samples = []
    for i in range(n):
        t = i / SAMPLE_RATE
        tone = math.sin(2 * math.pi * 800 * t)
        noise = math.sin(10000 * t) * math.sin(7000 * t)
        env = math.exp(-4 * t)
        samples.append(volume * env * (0.6 * tone + 0.4 * noise))
    return samples


SOUND_FUNCS = {
    "kick":   kick_sound,
    "snare":  snare_sound,
    "hihat":  lambda d, v: hihat_sound(d, v, open_hat=False),
    "ride":   ride_sound,
    "crash":  crash_sound,
}


def render_preview_audio(pattern, bpm):
    """
    Renderisce l'anteprima audio del pattern in un file WAV temporaneo.
    Restituisce il path del file.
    """
    sub_tick = NOTE_VALUES[pattern.subdivision]
    tick_sec = 60.0 / (bpm * PPQN)  # secondi per tick
    total_ticks = pattern.spb * pattern.bars * sub_tick
    duration_sec = total_ticks * tick_sec + 1.0

    # Traccia campioni per ogni istante
    events = []
    for bar in range(pattern.bars):
        bar_offset_ticks = bar * pattern.spb * sub_tick
        for inst in NOTES:
            for i in range(pattern.spb):
                dur = pattern.grid[inst][i + bar * pattern.spb]
                if dur is None:
                    continue
                tick = bar_offset_ticks + i * sub_tick
                events.append((tick, inst))

    # Crea buffer audio vuoto
    n_samples = int(SAMPLE_RATE * duration_sec)
    buffer = [0.0] * n_samples

    for tick, inst in events:
        start_sample = int(tick * tick_sec * SAMPLE_RATE)
        sound_func = SOUND_FUNCS.get(inst)
        if sound_func is None:
            continue
        # Velocità default
        vel = 1.0
        snd = sound_func(0.5, vel)
        # Sovrapponi
        for j, v in enumerate(snd):
            idx = start_sample + j
            if idx < n_samples:
                buffer[idx] += v

    # Clamp finale
    for i in range(len(buffer)):
        if buffer[i] > 1.0:
            buffer[i] = 1.0
        if buffer[i] < -1.0:
            buffer[i] = -1.0

    fd, path = tempfile.mkstemp(suffix=".wav", prefix="drumbeat_preview_")
    os.close(fd)
    _write_wav(path, buffer)
    return path


class AudioPlayer:
    def __init__(self):
        self._playing = False
        self._thread = None
        self._path = None

    def play(self, path):
        self.stop()
        self._path = path
        self._playing = True
        self._thread = threading.Thread(target=self._play_loop, args=(path,), daemon=True)
        self._thread.start()

    def _play_loop(self, path):
        try:
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            # Winsound SND_ASYNC torna subito, aspettiamo che finisca
            # Per semplicità, riproduciamo una volta e segniamo come finito
            while self._playing:
                # winsound non ha un modo facile per sapere se sta suonando con ASYNC
                # usiamo SND_SYNC in un loop o attendiamo durata stimata
                break
        except Exception:
            pass
        finally:
            self._playing = False

    def stop(self):
        self._playing = False
        try:
            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass
        self._path = None

    def is_playing(self):
        return self._playing
