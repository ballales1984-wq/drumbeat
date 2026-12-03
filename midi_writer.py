TICK_PER_QUARTER = 480

NOTE_VALUES = {
    "biscroma":   TICK_PER_QUARTER // 8,   # 1/32
    "semicroma":  TICK_PER_QUARTER // 4,   # 1/16
    "croma":      TICK_PER_QUARTER // 2,   # 1/8
    "semiminima": TICK_PER_QUARTER,        # 1/4
    "minima":     TICK_PER_QUARTER * 2,    # 1/2
    "semibreve":  TICK_PER_QUARTER * 4,    # 1/1
}

NOTE_LABELS = {
    "biscroma":   "32",
    "semicroma":  "16",
    "croma":      "8",
    "semiminima": "4",
    "minima":     "2",
    "semibreve":  "1",
}

NOTE_COLORS = {
    "biscroma":   "#e57373",
    "semicroma":  "#ffd54f",
    "croma":      "#81c784",
    "semiminima": "#64b5f6",
    "minima":     "#ba68c8",
    "semibreve":  "#4db6ac",
}

TIME_SIGNATURES = {
    "4/4": (4, 4),
    "6/8": (6, 8),
    "3/4": (3, 4),
    "2/4": (2, 4),
    "12/8": (12, 8),
}

DEFAULT_SUBDIVISION = {
    (4, 4): "semicroma",
    (6, 8): "croma",
    (3, 4): "semicroma",
    (2, 4): "semicroma",
    (12, 8): "croma",
}

CYCLE_ORDER = ["biscroma", "semicroma", "croma", "semiminima", "minima", "semibreve"]

PPQN = TICK_PER_QUARTER
DRUM_CHANNEL = 9

import mido
from mido import Message, MetaMessage, MidiFile, MidiTrack


def note_on_msg(channel, note, velocity):
    return bytes([0x90 | channel, note, velocity])


def note_off_msg(channel, note, velocity):
    return bytes([0x80 | channel, note, velocity])


def build_midi_type0(tempo_bpm, ts_num, ts_den, instrument_events, division=PPQN):
    """
    instrument_events: lista di (nome_traccia, lista di (tick, messaggio_Mido))
    Genera MIDI type 0: un'unica traccia con tutti gli eventi mescolati.
    """
    mid = MidiFile(type=0, ticks_per_beat=division)
    track = MidiTrack()
    track.append(MetaMessage('set_tempo', tempo=int(60_000_000 / tempo_bpm), time=0))
    track.append(MetaMessage('time_signature', numerator=ts_num, denominator=ts_den, time=0))
    track.append(MetaMessage('track_name', name='DrumLoop', time=0))
    track.append(Message('program_change', channel=DRUM_CHANNEL, program=0, time=0))

    # Unire tutti gli eventi e ordinarli per tick
    merged = []
    for inst_name, events in instrument_events:
        for tick, msg in events:
            merged.append((tick, msg))
    merged.sort(key=lambda x: x[0])

    prev_tick = 0
    for tick, msg in merged:
        delta = tick - prev_tick
        mido_msg = _to_mido_msg(msg, delta)
        track.append(mido_msg)
        prev_tick = tick

    track.append(MetaMessage('end_of_track', time=0))
    mid.tracks.append(track)
    return mid


def build_midi_type1(tempo_bpm, ts_num, ts_den, instrument_events, division=PPQN):
    """
    instrument_events: lista di (nome_traccia, lista di (tick, messaggio_Mido))
    Genera MIDI type 1: una traccia per strumento.
    """
    mid = MidiFile(type=1, ticks_per_beat=division)

    # Traccia 0: meta events (tempo, time signature)
    track0 = MidiTrack()
    track0.append(MetaMessage('set_tempo', tempo=int(60_000_000 / tempo_bpm), time=0))
    track0.append(MetaMessage('time_signature', numerator=ts_num, denominator=ts_den, time=0))
    track0.append(MetaMessage('track_name', name='TempoMap', time=0))
    track0.append(MetaMessage('end_of_track', time=0))
    mid.tracks.append(track0)

    # Tracce strumento
    for name, events in instrument_events:
        track = MidiTrack()
        track.append(MetaMessage('track_name', name=name, time=0))
        track.append(Message('program_change', channel=DRUM_CHANNEL, program=0, time=0))
        prev_tick = 0
        for tick, msg in events:
            delta = tick - prev_tick
            mido_msg = _to_mido_msg(msg, delta)
            track.append(mido_msg)
            prev_tick = tick
        track.append(MetaMessage('end_of_track', time=0))
        mid.tracks.append(track)

    return mid


def _to_mido_msg(raw_bytes, delta_time):
    """Converte una sequenza di byte MIDI grezzi in un oggetto mido.Message."""
    status = raw_bytes[0]
    channel = status & 0x0F
    msg_type = status & 0xF0

    if msg_type == 0x90:  # note_on
        return Message('note_on', channel=channel, note=raw_bytes[1], velocity=raw_bytes[2], time=delta_time)
    elif msg_type == 0x80:  # note_off
        return Message('note_off', channel=channel, note=raw_bytes[1], velocity=raw_bytes[2], time=delta_time)
    elif msg_type == 0xC0:  # program_change
        return Message('program_change', channel=channel, program=raw_bytes[1], time=delta_time)
    else:
        # Fallback: messaggio generico
        return Message('note_on', channel=channel, note=0, velocity=0, time=delta_time)


def save_midi(path, tempo_bpm, ts_num, ts_den, instrument_events, division=PPQN, format_type=0):
    if format_type == 1:
        mid = build_midi_type1(tempo_bpm, ts_num, ts_den, instrument_events, division)
    else:
        mid = build_midi_type0(tempo_bpm, ts_num, ts_den, instrument_events, division)
    mid.save(path)
