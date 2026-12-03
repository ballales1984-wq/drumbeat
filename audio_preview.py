import wave
import struct
import os
import threading
import winsound

from midi_writer import PPQN, NOTE_VALUES, DRUM_CHANNEL

SAMPLE_RATE = 44100

SAMPLES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "samples")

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

SAMPLE_FILES = {
    "kick":     "kick.wav",
    "snare":    "snare.wav",
    "hihat":    "hihat.wav",
    "ride":     "ride.wav",
    "crash":    "crash.wav",
    "tom_high": "kick.wav",
    "tom_mid":  "kick.wav",
    "tom_low":  "kick.wav",
}


def _load_wav(path):
    """Legge un file WAV mono e restituisce la lista di campioni normalizzati [-1, 1]."""
    samples = []
    with wave.open(path, 'rb') as wf:
        n_frames = wf.getnframes()
        sampwidth = wf.getsampwidth()
        n_channels = wf.getnchannels()
        raw = wf.readframes(n_frames)
    for i in range(0, len(raw), sampwidth * n_channels):
        frame = raw[i:i + sampwidth * n_channels]
        if sampwidth == 2:
            val = struct.unpack('<h', frame[:2])[0]
        elif sampwidth == 1:
            val = struct.unpack('B', frame[:1])[0] - 128
            val *= 256
        else:
            val = 0
        samples.append(val / 32768.0)
    return samples


_sound_cache = {}


def _get_sound(inst):
    if inst in _sound_cache:
        return _sound_cache[inst]
    fname = SAMPLE_FILES.get(inst)
    if fname is None:
        _sound_cache[inst] = []
        return []
    path = os.path.join(SAMPLES_DIR, fname)
    if not os.path.exists(path):
        _sound_cache[inst] = []
        return []
    samples = _load_wav(path)
    _sound_cache[inst] = samples
    return samples


def render_preview_audio(pattern, bpm):
    """
    Renderisce l'anteprima audio del pattern usando i sample WAV reali.
    Restituisce il path del file WAV temporaneo.
    """
    sub_tick = NOTE_VALUES[pattern.subdivision]
    tick_sec = 60.0 / (bpm * PPQN)
    total_ticks = pattern.spb * pattern.bars * sub_tick
    duration_sec = total_ticks * tick_sec + 1.0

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

    n_samples = int(SAMPLE_RATE * duration_sec)
    buffer = [0.0] * n_samples

    for tick, inst in events:
        start_sample = int(tick * tick_sec * SAMPLE_RATE)
        snd = _get_sound(inst)
        if not snd:
            continue
        vel = 1.0
        for j, v in enumerate(snd):
            idx = start_sample + j
            if idx < n_samples:
                buffer[idx] += v * vel

    for i in range(len(buffer)):
        if buffer[i] > 1.0:
            buffer[i] = 1.0
        if buffer[i] < -1.0:
            buffer[i] = -1.0

    import tempfile
    fd, path = tempfile.mkstemp(suffix=".wav", prefix="drumbeat_preview_")
    os.close(fd)

    with wave.open(path, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.setnframes(len(buffer))
        wf.setcomptype("NONE", "not compressed")
        for s in buffer:
            wf.writeframes(struct.pack('<h', int(s * 32767)))

    return path


class AudioPlayer:
    def __init__(self):
        self._playing = False
        self._path = None

    def play(self, path):
        self.stop()
        self._playing = True
        self._path = path
        try:
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
        except Exception:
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
