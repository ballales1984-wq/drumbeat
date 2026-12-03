"""Minimal Standard MIDI File (SMF) reader.

Only what DrumBeat needs: tempo, time signature and drum-channel note onsets.
Supports format 0 and 1, running status and all channel voice messages.
"""

"""Minimal Standard MIDI File (SMF) reader.

Only what DrumBeat needs: tempo, time signature and drum-channel note onsets.
Supports format 0 and 1, running status and all channel voice messages.
"""
import struct

DRUM_CHANNEL = 9


def _read_vlq(data, pos):
    value = 0
    while True:
        byte = data[pos]
        pos += 1
        value = (value << 7) | (byte & 0x7F)
        if not (byte & 0x80):
            break
    return value, pos


def _parse_track(data):
    """Yield (abs_tick, status, data_bytes) for every channel event."""
    pos = 0
    tick = 0
    running = None
    end = len(data)
    while pos < end:
        delta, pos = _read_vlq(data, pos)
        tick += delta
        status = data[pos]
        if status & 0x80:
            pos += 1
            if status < 0xF0:
                running = status
        else:
            status = running
        if status is None:
            raise ValueError("running status without prior status byte")
        if status == 0xFF:
            mtype = data[pos]
            pos += 1
            length, pos = _read_vlq(data, pos)
            payload = data[pos:pos + length]
            pos += length
            yield tick, status, mtype, payload
            running = None
        elif status in (0xF0, 0xF7):
            length, pos = _read_vlq(data, pos)
            pos += length
            running = None
        else:
            hi = status & 0xF0
            nbytes = 1 if hi in (0xC0, 0xD0) else 2
            payload = data[pos:pos + nbytes]
            pos += nbytes
            yield tick, status, hi, payload


def read_midi(path):
    with open(path, "rb") as f:
        blob = f.read()

    if blob[:4] != b"MThd":
        raise ValueError("not a MIDI file (missing MThd)")
    hlen = struct.unpack(">I", blob[4:8])[0]
    fmt, ntrks, division = struct.unpack(">HHH", blob[8:14])
    pos = 8 + hlen

    tempo_us = 500000
    time_sig = (4, 4)
    notes = []

    for _ in range(ntrks):
        if blob[pos:pos + 4] != b"MTrk":
            pos += 1
            continue
        tlen = struct.unpack(">I", blob[pos + 4:pos + 8])[0]
        track = blob[pos + 8:pos + 8 + tlen]
        pos += 8 + tlen
        for tick, status, hi, payload in _parse_track(track):
            if status == 0xFF:
                if hi == 0x51 and len(payload) == 3:
                    tempo_us = (payload[0] << 16) | (payload[1] << 8) | payload[2]
                elif hi == 0x58 and len(payload) >= 2:
                    time_sig = (payload[0], 2 ** payload[1])
            elif status is not None and (status & 0x0F) == DRUM_CHANNEL:
                if hi == 0x90 and payload[1] > 0:
                    notes.append((tick, payload[0], payload[1]))

    notes.sort(key=lambda n: n[0])
    bpm = round(60_000_000 / tempo_us) if tempo_us else 120
    return {
        "format": fmt,
        "division": division,
        "bpm": bpm,
        "time_signature": time_sig,
        "notes": notes,
    }


if __name__ == "__main__":
    import sys
    info = read_midi(sys.argv[1])
    print(f"fmt={info['format']} div={info['division']} bpm={info['bpm']} "
          f"ts={info['time_signature'][0]}/{info['time_signature'][1]} "
          f"notes={len(info['notes'])}")
    for tick, note, vel in info["notes"][:16]:
        print(f"  tick={tick:5d} note={note} vel={vel}")