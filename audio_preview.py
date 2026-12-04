"""Audio preview: render a drum pattern to a WAV using kit samples and play it.

Loads per-instrument WAV samples from the samples/ folder, mixes them into a
buffer according to pattern events, and plays the resulting file via winsound.
"""

import wave
import struct
import os
import threading
import winsound
from time import monotonic as _now

from constants import NOTES
from midi_writer import NOTE_VALUES, PPQN

SAMPLE_RATE = 44100

SAMPLES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "samples")

KITS = {
    "hard-trap": {
        "kick": ["hard-kick-01.wav", "hard-kick-02.wav", "hard-kick-03.wav"],
        "snare": ["hard-snare-01.wav", "hard-snare-02.wav", "hard-snare-03.wav"],
        "hihat": ["hi-hat-closed-01.wav", "ch.wav"],
        "ride": ["cy5075.wav", "fx-cymbal.wav"],
        "crash": ["fx-cymbal.wav"],
        "tom_high": ["perc-low-tom.wav"],
        "tom_mid": ["perc-low-tom.wav"],
        "tom_low": ["perc-low-tom.wav"],
    },
    "bounce": {
        "kick": ["bounce-kick-01.wav", "bounce-kick-02.wav", "bounce-kick-03.wav"],
        "snare": ["bounce-snare-01.wav", "bounce-snare-02.wav", "bounce-snare-03.wav"],
        "hihat": ["hi-hat-closed-01.wav"],
        "ride": ["fx-cymbal.wav"],
        "crash": ["fx-cymbal.wav"],
        "tom_high": ["bounce-kick-01.wav"],
        "tom_mid": ["bounce-kick-01.wav"],
        "tom_low": ["bounce-kick-01.wav"],
    },
    "soulful-vintage": {
        "kick": ["vintage-kick-01.wav", "vintage-kick-02.wav", "vintage-kick-03.wav"],
        "snare": [
            "vintage-snare-01.wav",
            "vintage-snare-02.wav",
            "vintage-snare-03.wav",
        ],
        "hihat": ["hi-hat-closed-01.wav", "ch-lofi.wav"],
        "ride": ["fx-cymbal.wav"],
        "crash": ["fx-cymbal.wav"],
        "tom_high": ["perc-high-tom.wav"],
        "tom_mid": ["ht00-lofi.wav"],
        "tom_low": ["lt00-lofi.wav"],
    },
    "acoustic": {
        "kick": ["kick.wav"],
        "snare": ["snare.wav"],
        "hihat": ["hihat.wav"],
        "ride": ["ride.wav"],
        "crash": ["crash.wav"],
        "tom_high": ["kick.wav"],
        "tom_mid": ["kick.wav"],
        "tom_low": ["kick.wav"],
    },
    "rock": {
        "kick": ["bounce-kick-01.wav", "bounce-kick-02.wav", "bounce-kick-03.wav"],
        "snare": ["bounce-snare-01.wav", "bounce-snare-02.wav", "bounce-snare-03.wav"],
        "hihat": ["hi-hat-closed-01.wav"],
        "ride": ["fx-cymbal.wav"],
        "crash": ["fx-cymbal.wav"],
        "tom_high": ["perc-high-tom.wav"],
        "tom_mid": ["lt25.wav"],
        "tom_low": ["perc-low-tom.wav"],
    },
    "jazz": {
        "kick": ["vintage-kick-01.wav", "vintage-kick-02.wav", "vintage-kick-03.wav"],
        "snare": [
            "vintage-snare-01.wav",
            "vintage-snare-02.wav",
            "vintage-snare-03.wav",
        ],
        "hihat": ["hi-hat-closed-01.wav", "ch-lofi.wav"],
        "ride": ["fx-cymbal.wav"],
        "crash": ["fx-cymbal.wav"],
        "tom_high": ["perc-high-tom.wav"],
        "tom_mid": ["ht00-lofi.wav"],
        "tom_low": ["lt00-lofi.wav"],
    },
    "tr808": {
        "kick": ["kick-01.wav", "kick-02.wav", "kick-03.wav"],
        "snare": ["snare-01.wav", "snare-02.wav", "snare-03.wav"],
        "hihat": ["hihat-closed.wav", "hihat-open.wav"],
        "ride": ["ride.wav"],
        "crash": ["crash-01.wav"],
        "tom_high": ["tom-high.wav"],
        "tom_mid": ["tom-mid.wav"],
        "tom_low": ["tom-low.wav"],
    },
}

_current_kit = "acoustic"


def set_kit(kit_name):
    global _current_kit
    if kit_name in KITS:
        _current_kit = kit_name
        _sound_cache.clear()
        _round_robin.clear()


def get_kit_names():
    return list(KITS.keys())


def _load_wav(path):
    samples = []
    with wave.open(path, "rb") as wf:
        n_frames = wf.getnframes()
        sampwidth = wf.getsampwidth()
        n_channels = wf.getnchannels()
        raw = wf.readframes(n_frames)
    for i in range(0, len(raw), sampwidth * n_channels):
        frame = raw[i : i + sampwidth * n_channels]
        if sampwidth == 2:
            val = struct.unpack("<h", frame[:2])[0]
        elif sampwidth == 1:
            val = struct.unpack("B", frame[:1])[0] - 128
            val *= 256
        else:
            val = 0
        samples.append(val / 32768.0)
    return samples


_sound_cache = {}
_round_robin = {}


def _get_sound(inst):
    kit = KITS.get(_current_kit, {})
    files = kit.get(inst, [])
    if not files:
        return []
    key = (_current_kit, inst)
    idx = _round_robin.get(key, 0)
    fname = files[idx % len(files)]
    _round_robin[key] = idx + 1
    cache_key = (_current_kit, fname)
    if cache_key in _sound_cache:
        return _sound_cache[cache_key]
    path = os.path.join(SAMPLES_DIR, _current_kit, fname)
    if not os.path.exists(path):
        _sound_cache[cache_key] = []
        return []
    samples = _load_wav(path)
    _sound_cache[cache_key] = samples
    return samples


def render_preview_audio(pattern, bpm):
    """Render the pattern preview audio using the current kit's WAV samples.

    Returns the path of the temporary WAV file.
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
                gi = i + bar * pattern.spb
                dur = pattern.grid[inst][gi]
                if dur is None:
                    continue
                tick = bar_offset_ticks + i * sub_tick
                vel = pattern.vel[inst][gi]
                vel_scale = (vel / 127.0) if vel else 1.0
                events.append((tick, inst, vel_scale))

    n_samples = int(SAMPLE_RATE * duration_sec)
    buffer = [0.0] * n_samples

    for tick, inst, vel_scale in events:
        start_sample = int(tick * tick_sec * SAMPLE_RATE)
        snd = _get_sound(inst)
        if not snd:
            continue
        for j, v in enumerate(snd):
            idx = start_sample + j
            if idx < n_samples:
                buffer[idx] += v * vel_scale

    for i in range(len(buffer)):
        if buffer[i] > 1.0:
            buffer[i] = 1.0
        if buffer[i] < -1.0:
            buffer[i] = -1.0

    import tempfile

    fd, path = tempfile.mkstemp(suffix=".wav", prefix="drumbeat_preview_")
    os.close(fd)

    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.setnframes(len(buffer))
        wf.setcomptype("NONE", "not compressed")
        for s in buffer:
            wf.writeframes(struct.pack("<h", int(s * 32767)))

    return path


def render_preview_audio_humanized(pattern, bpm, humanized_events):
    """Render preview audio using humanized events (with velocity and timing variations).

    Args:
        pattern: Pattern object
        bpm: Tempo in BPM
        humanized_events: Dict mapping instrument -> list of (tick, velocity)

    Returns:
        Path to temporary WAV file
    """
    sub_tick = NOTE_VALUES[pattern.subdivision]
    tick_sec = 60.0 / (bpm * PPQN)
    total_ticks = pattern.spb * pattern.bars * sub_tick
    duration_sec = total_ticks * tick_sec + 1.0

    n_samples = int(SAMPLE_RATE * duration_sec)
    buffer = [0.0] * n_samples

    for inst in NOTES:
        events = humanized_events.get(inst, [])
        if not events:
            continue
        snd = _get_sound(inst)
        if not snd:
            continue
        for tick, vel in events:
            start_sample = int(tick * tick_sec * SAMPLE_RATE)
            # Scale velocity from 1-127 to 0.0-1.0
            vel_scale = vel / 127.0
            for j, v in enumerate(snd):
                idx = start_sample + j
                if idx < n_samples:
                    buffer[idx] += v * vel_scale

    for i in range(len(buffer)):
        if buffer[i] > 1.0:
            buffer[i] = 1.0
        if buffer[i] < -1.0:
            buffer[i] = -1.0

    import tempfile

    fd, path = tempfile.mkstemp(suffix=".wav", prefix="drumbeat_preview_humanized_")
    os.close(fd)

    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.setnframes(len(buffer))
        wf.setcomptype("NONE", "not compressed")
        for s in buffer:
            wf.writeframes(struct.pack("<h", int(s * 32767)))

    return path


class AudioPlayer:
    def __init__(self):
        self._playing = False
        self._thread = None
        self._path = None
        self._loop = True
        self._start_time = 0.0
        self._loop_duration = 0.0

    def play(self, path, loop=True, loop_duration=None):
        self.stop()
        self._playing = True
        self._path = path
        self._loop = loop
        self._loop_duration = loop_duration or 0.0
        self._start_time = _now()
        self._thread = threading.Thread(
            target=self._play_loop, args=(path,), daemon=True
        )
        self._thread.start()

    def _play_loop(self, path):
        while self._playing:
            try:
                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_SYNC)
            except Exception:
                break
            if self._loop:
                self._start_time = _now()
                continue
            break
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

    def position(self):
        """Return current playback position in seconds (loops if loop_duration set)."""
        if not self._playing:
            return 0.0
        elapsed = _now() - self._start_time
        if self._loop_duration > 0:
            elapsed = elapsed % self._loop_duration
        return elapsed
