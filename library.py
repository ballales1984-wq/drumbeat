"""DrumBeat library: load/save the pattern library and import MIDI files.

A "pattern" is the dict format used by drum_patterns.json:
    {
      "time_signature": [num, den],
      "subdivision": "semicroma",
      "bars": int,
      "bpm": int,
      "grid": {inst: [value|null, ...], ...},
      "velocities": {inst: [int|null, ...], ...}   # optional, per-hit velocity
    }
"""

import json
import os

from midi_reader import read_midi
from midi_writer import NOTE_VALUES

LIBRARY_PATH = os.path.join(os.path.dirname(__file__), "drum_patterns.json")

INSTRUMENTS = ["kick", "snare", "hihat", "ride", "crash", "tom_high", "tom_mid", "tom_low"]

# General MIDI drum map -> DrumBeat instrument
GM_MAP = {
    35: "kick", 36: "kick",
    37: "snare", 38: "snare", 39: "snare", 40: "snare",
    42: "hihat", 44: "hihat", 46: "hihat", 54: "hihat",
    51: "ride", 53: "ride", 59: "ride",
    49: "crash", 52: "crash", 55: "crash", 57: "crash",
    50: "tom_high", 48: "tom_mid", 47: "tom_mid",
    45: "tom_low", 41: "tom_low", 43: "tom_low",
}

# candidate subdivisions, coarsest first
_SUBDIVISIONS = ["semiminima", "croma", "semicroma", "biscroma"]


def load_library(path=LIBRARY_PATH):
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_library(library, path=LIBRARY_PATH):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(library, f, indent=2, ensure_ascii=False)


def _ticks_per_bar(num, den, division):
    return num * (division * 4 // den)


def _choose_subdivision(onsets, ticks_per_bar, division):
    tol = max(1, division // 32)
    for name in _SUBDIVISIONS:
        step = NOTE_VALUES[name] * division // 480  # scale to file division
        if step <= 0:
            continue
        ok = True
        for t in onsets:
            r = t % ticks_per_bar
            if min(r % step, step - (r % step)) > tol:
                ok = False
                break
        if ok:
            return name, step
    return "biscroma", max(1, division // 8)


def midi_to_pattern(path, name=None):
    info = read_midi(path)
    division = info["division"] or 480
    num, den = info["time_signature"]
    ticks_per_bar = _ticks_per_bar(num, den, division)

    notes = info["notes"]
    if not notes:
        return None

    onsets = sorted({t for t, _, _ in notes})
    max_tick = onsets[-1]
    bars = max(1, max_tick // ticks_per_bar + (1 if max_tick % ticks_per_bar else 0))

    sub, step = _choose_subdivision(onsets, ticks_per_bar, division)
    spb = max(1, ticks_per_bar // step)
    total = spb * bars

    grid = {inst: [None] * total for inst in INSTRUMENTS}
    vel_grid = {inst: [None] * total for inst in INSTRUMENTS}
    for tick, note, vel in notes:
        inst = GM_MAP.get(note)
        if inst is None:
            continue
        idx = round(tick / step)
        if 0 <= idx < total and grid[inst][idx] is None:
            grid[inst][idx] = sub
            vel_grid[inst][idx] = vel

    if name is None:
        name = os.path.splitext(os.path.basename(path))[0]

    return {
        "time_signature": [num, den],
        "subdivision": sub,
        "bars": bars,
        "bpm": info["bpm"],
        "grid": grid,
        "velocities": vel_grid,
    }, name


def import_midi_file(path, library=None, name=None):
    if library is None:
        library = load_library()
    result = midi_to_pattern(path, name)
    if result is None:
        return None
    pattern, key = result
    library[key] = pattern
    return key


def import_directory(directory, library=None):
    if library is None:
        library = load_library()
    imported = []
    for root, _dirs, files in os.walk(directory):
        for fn in sorted(files):
            if fn.lower().endswith(".mid"):
                key = import_midi_file(os.path.join(root, fn), library)
                if key:
                    imported.append(key)
    return imported, library


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]):
        keys, lib = import_directory(sys.argv[1])
        save_library(lib)
        print(f"imported {len(keys)} patterns; library now {len(lib)}")
    elif len(sys.argv) > 1:
        key = import_midi_file(sys.argv[1])
        if key:
            save_library()
            print(f"imported '{key}'")
    else:
        lib = load_library()
        print(f"library has {len(lib)} patterns")