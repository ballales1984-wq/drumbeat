"""Smoke tests for DrumBeat core modules."""
import os
import tempfile

from drumbeat_app import Pattern, NOTES, NOTE_LABELS_UI
from midi_writer import save_midi, PPQN, NOTE_VALUES
from midi_reader import read_midi
from library import midi_to_pattern, import_midi_file
from constants import GM_MAP


def test_pattern_events_roundtrip():
    p = Pattern(4, 4, "semicroma", 1)
    p.grid["kick"][0] = "semicroma"
    p.vel["kick"][0] = 100
    ev = p.events_by_instrument()
    assert len(ev["kick"]) == 2  # note_on + note_off

    fd, path = tempfile.mkstemp(suffix=".mid")
    os.close(fd)
    instrument_events = [(NOTE_LABELS_UI[i], ev[i]) for i in NOTES]
    save_midi(path, 120, 4, 4, instrument_events, PPQN, format_type=1)
    assert os.path.getsize(path) > 0

    info = read_midi(path)
    assert info["bpm"] == 120
    assert info["time_signature"] == (4, 4)
    assert len(info["notes"]) >= 1
    os.remove(path)


def test_midi_import():
    p = Pattern(4, 4, "semicroma", 1)
    p.grid["kick"][0] = "semicroma"
    p.vel["kick"][0] = 90
    ev = p.events_by_instrument()
    fd, path = tempfile.mkstemp(suffix=".mid")
    os.close(fd)
    instrument_events = [(NOTE_LABELS_UI[i], ev[i]) for i in NOTES]
    save_midi(path, 110, 4, 4, instrument_events, PPQN, format_type=0)

    result = midi_to_pattern(path)
    assert result is not None
    pat, name = result
    assert pat["bpm"] == 110
    assert pat["grid"]["kick"][0] is not None
    os.remove(path)


def test_constants_consistency():
    assert set(NOTES.keys()) == set(NOTE_LABELS_UI.keys())
    assert all(n in NOTES for n in GM_MAP.values())
