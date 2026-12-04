"""Shared constants for DrumBeat: instrument maps, velocities, drum map."""

DRUM_CHANNEL = 9

NOTES = {
    "kick": 36,
    "snare": 38,
    "hihat": 42,
    "ride": 51,
    "crash": 49,
    "tom_high": 50,
    "tom_mid": 48,
    "tom_low": 41,
}

NOTE_LABELS_UI = {
    "kick": "Kick",
    "snare": "Snare",
    "hihat": "Hat",
    "ride": "Ride",
    "crash": "Crash",
    "tom_high": "Tom Hi",
    "tom_mid": "Tom Mid",
    "tom_low": "Tom Lo",
}

VELOCITY = {
    "kick": 100,
    "snare": 95,
    "hihat": 70,
    "ride": 75,
    "crash": 90,
    "tom_high": 95,
    "tom_mid": 95,
    "tom_low": 100,
}

INSTRUMENTS = [
    "kick",
    "snare",
    "hihat",
    "ride",
    "crash",
    "tom_high",
    "tom_mid",
    "tom_low",
]

GM_MAP = {
    35: "kick",
    36: "kick",
    37: "snare",
    38: "snare",
    39: "snare",
    40: "snare",
    42: "hihat",
    44: "hihat",
    46: "hihat",
    54: "hihat",
    51: "ride",
    53: "ride",
    59: "ride",
    49: "crash",
    52: "crash",
    55: "crash",
    57: "crash",
    50: "tom_high",
    48: "tom_mid",
    47: "tom_mid",
    45: "tom_low",
    41: "tom_low",
    43: "tom_low",
}
