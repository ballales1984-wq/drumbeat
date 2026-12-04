"""Humanizer: automatic drum humanization for velocity, timing, and groove.

Provides functions to make programmed drum patterns sound more natural by:
- Velocity humanization: per-hit velocity variation, ghost notes, accents
- Timing humanization: micro-timing shifts (push/pull, late/early hits)
- Groove/swing: applying swing feel to straight patterns
- Round-robin: alternating sample variations per hit
"""

import random
from typing import Dict, List, Optional, Tuple, Any

from midi_writer import NOTE_VALUES, PPQN


# Default velocity ranges per instrument (min, max, accent_threshold)
VELOCITY_PROFILES = {
    "kick": {"base": 100, "range": 15, "ghost": 40, "accent": 115, "accent_prob": 0.15},
    "snare": {"base": 95, "range": 20, "ghost": 35, "accent": 110, "accent_prob": 0.20},
    "hihat": {"base": 70, "range": 25, "ghost": 30, "accent": 100, "accent_prob": 0.25},
    "ride": {"base": 75, "range": 20, "ghost": 40, "accent": 95, "accent_prob": 0.15},
    "crash": {"base": 90, "range": 15, "ghost": 60, "accent": 110, "accent_prob": 0.10},
    "tom_high": {
        "base": 95,
        "range": 15,
        "ghost": 50,
        "accent": 110,
        "accent_prob": 0.15,
    },
    "tom_mid": {
        "base": 95,
        "range": 15,
        "ghost": 50,
        "accent": 110,
        "accent_prob": 0.15,
    },
    "tom_low": {
        "base": 100,
        "range": 15,
        "ghost": 50,
        "accent": 110,
        "accent_prob": 0.15,
    },
}

# Groove templates: (swing_ratio, description)
# swing_ratio: 0.5 = straight, >0.5 = swing (triplet feel)
GROOVE_TEMPLATES = {
    "straight": (0.50, "Straight 8ths/16ths"),
    "light_swing": (0.55, "Light swing"),
    "medium_swing": (0.60, "Medium swing"),
    "hard_swing": (0.66, "Hard swing (triplet)"),
    "shuffle": (0.66, "Shuffle feel"),
    "hiphop_swing": (0.58, "Hip-hop swing"),
    "drill_swing": (0.53, "Drill slight swing"),
    "afrobeat_push": (0.52, "Afrobeat push feel"),
}

# Micro-timing profiles (in ticks, relative to PPQN=480)
TIMING_PROFILES = {
    "tight": {"stddev": 2, "push_pull": 0},  # Very tight, quantized
    "human": {"stddev": 6, "push_pull": 1},  # Natural human feel
    "loose": {"stddev": 12, "push_pull": 2},  # Loose, laid back
    "dilla": {"stddev": 8, "push_pull": 3},  # Dilla-style off-grid
    "rushed": {"stddev": 5, "push_pull": -3},  # Pushing the beat
    "dragged": {"stddev": 5, "push_pull": 3},  # Dragging behind beat
}


class Humanizer:
    """Applies humanization to a drum pattern."""

    def __init__(
        self,
        seed: Optional[int] = None,
        velocity_profile: str = "human",
        timing_profile: str = "human",
        groove: str = "straight",
        ghost_probability: float = 0.1,
        accent_probability: float = 0.15,
    ):
        """Initialize humanizer with settings.

        Args:
            seed: Random seed for reproducibility
            velocity_profile: "tight", "human", "loose", or "none"
            timing_profile: "tight", "human", "loose", "dilla", "rushed", "dragged"
            groove: One of GROOVE_TEMPLATES keys
            ghost_probability: Probability of ghost notes (0-1)
            accent_probability: Probability of accented notes (0-1)
        """
        self.rng = random.Random(seed)
        self.velocity_profile = velocity_profile
        self.timing_profile = timing_profile
        self.groove = groove
        self.ghost_probability = ghost_probability
        self.accent_probability = accent_probability

        # State for round-robin and context-aware humanization
        self._hit_counts: Dict[str, int] = {}
        self._prev_velocities: Dict[str, List[int]] = {}

    def humanize_velocity(
        self,
        instrument: str,
        base_velocity: int,
        position: float,  # 0.0 to 1.0 within bar
        is_downbeat: bool = False,
        is_backbeat: bool = False,
    ) -> int:
        """Calculate humanized velocity for a single hit.

        Args:
            instrument: Drum instrument name
            base_velocity: Base velocity from pattern
            position: Position in bar (0.0 = downbeat, 0.5 = half bar)
            is_downbeat: Whether this is a downbeat (beat 1)
            is_backbeat: Whether this is a backbeat (beats 2 and 4 in 4/4)

        Returns:
            Humanized velocity (1-127)
        """
        if self.velocity_profile == "none":
            return base_velocity

        profile = VELOCITY_PROFILES.get(instrument, VELOCITY_PROFILES["kick"])

        # Start with base velocity
        vel = base_velocity

        # Apply profile range
        range_factor = {"tight": 0.3, "human": 1.0, "loose": 1.5}.get(
            self.velocity_profile, 1.0
        )
        variation = self.rng.uniform(-profile["range"], profile["range"]) * range_factor
        vel += variation

        # Downbeat emphasis
        if is_downbeat:
            vel += self.rng.uniform(5, 15)

        # Backbeat emphasis (snare on 2 and 4)
        if is_backbeat and instrument == "snare":
            vel += self.rng.uniform(5, 20)

        # Ghost notes
        if self.rng.random() < self.ghost_probability * (
            1.5 if instrument == "snare" else 1.0
        ):
            vel = self.rng.randint(profile["ghost"], profile["ghost"] + 15)

        # Accents
        if self.rng.random() < self.accent_probability:
            vel = min(127, vel + self.rng.uniform(10, 25))

        # Context-aware: avoid repeating same velocity
        prev_vels = self._prev_velocities.get(instrument, [])
        if len(prev_vels) >= 2:
            avg_prev = sum(prev_vels[-2:]) / 2
            # Push away from previous average
            if abs(vel - avg_prev) < 10:
                vel += self.rng.choice([-1, 1]) * self.rng.uniform(5, 15)

        # Clamp and store
        vel = max(1, min(127, int(vel)))
        self._prev_velocities.setdefault(instrument, []).append(vel)
        if len(self._prev_velocities[instrument]) > 4:
            self._prev_velocities[instrument].pop(0)

        return vel

    def humanize_timing(
        self,
        instrument: str,
        tick: int,
        subdivision: str,
        position_in_bar: float,
        is_downbeat: bool = False,
    ) -> int:
        """Calculate humanized timing offset for a hit.

        Args:
            instrument: Drum instrument name
            tick: Original tick position
            subdivision: Note subdivision name
            position_in_bar: Position in bar (0.0 to 1.0)
            is_downbeat: Whether this is a downbeat

        Returns:
            Timing offset in ticks (can be negative or positive)
        """
        if self.timing_profile == "tight" or self.timing_profile == "none":
            return 0

        profile = TIMING_PROFILES.get(self.timing_profile, TIMING_PROFILES["human"])
        stddev = profile["stddev"]
        push_pull = profile["push_pull"]

        # Base random variation
        offset = self.rng.gauss(0, stddev)

        # Systematic push/pull
        offset += push_pull

        # Downbeats tend to be more precise (less variation)
        if is_downbeat:
            offset *= 0.5

        # Hi-hats/ride often slightly ahead (push) for groove
        if instrument in ("hihat", "ride") and not is_downbeat:
            offset -= 1 * {"human": 1, "loose": 2, "dilla": 3}.get(
                self.timing_profile, 1
            )

        # Kick drum sometimes slightly behind for "pocket"
        if instrument == "kick" and not is_downbeat:
            offset += 1 * {"human": 1, "loose": 2}.get(self.timing_profile, 1)

        # Subdivision-based scaling: finer subdivisions get less absolute variation
        sub_tick = NOTE_VALUES.get(subdivision, NOTE_VALUES["semicroma"])
        scale = max(0.5, sub_tick / NOTE_VALUES["semicroma"])
        offset *= scale

        return int(round(offset))

    def apply_groove(
        self,
        tick: int,
        subdivision: str,
        position_in_bar: float,
    ) -> int:
        """Apply swing/groove offset to a tick position.

        Args:
            tick: Original tick position
            subdivision: Note subdivision
            position_in_bar: Position in bar (0.0 to 1.0)

        Returns:
            Groove offset in ticks
        """
        if self.groove == "straight":
            return 0

        swing_ratio, _ = GROOVE_TEMPLATES.get(self.groove, (0.5, ""))
        if swing_ratio == 0.5:
            return 0

        # Only apply swing to even subdivisions (8ths, 16ths)
        sub_tick = NOTE_VALUES.get(subdivision, NOTE_VALUES["semicroma"])
        quarter_tick = PPQN

        # Determine if this is an "off-beat" position for swing
        # Swing affects every other subdivision (the "and" of the beat)

        # Apply swing to off-beats (positions around 0.25, 0.75, etc.)
        # This is a simplified swing implementation
        if sub_tick <= quarter_tick // 2:  # 8th notes or finer
            beat_pos = (tick / sub_tick) % 2
            if beat_pos >= 1.0:  # Off-beat
                # Delay the off-beat by swing amount
                swing_amount = (swing_ratio - 0.5) * sub_tick * 2
                return int(round(swing_amount))

        return 0

    def humanize_pattern(
        self,
        pattern: Any,  # Pattern object from drumbeat_app
        time_signature: Tuple[int, int],
    ) -> Dict[str, List[Tuple[int, int]]]:
        """Apply full humanization to a pattern.

        Returns:
            Dict mapping instrument -> list of (tick, velocity) for each hit
        """
        num, den = time_signature
        sub_tick = NOTE_VALUES[pattern.subdivision]
        ticks_per_bar = num * (PPQN * 4 // den)
        steps_per_bar = pattern.spb

        humanized_events = {inst: [] for inst in pattern.grid}

        for inst in pattern.grid:
            self._hit_counts[inst] = 0
            self._prev_velocities[inst] = []

            for bar in range(pattern.bars):
                bar_offset = bar * steps_per_bar * sub_tick
                for i in range(steps_per_bar):
                    gi = i + bar * steps_per_bar
                    dur = pattern.grid[inst][gi]
                    if dur is None:
                        continue

                    # Original tick
                    tick = bar_offset + i * sub_tick

                    # Position in bar (0.0 to 1.0)
                    pos_in_bar = (i * sub_tick) / ticks_per_bar

                    # Check if downbeat or backbeat
                    beat_num = (tick // PPQN) % num + 1
                    is_downbeat = beat_num == 1 and i == 0
                    is_backbeat = num == 4 and beat_num in (2, 4) and i == 0

                    # Base velocity
                    base_vel = pattern.vel[inst][gi] or VELOCITY_PROFILES.get(
                        inst, {}
                    ).get("base", 100)

                    # Humanize velocity
                    vel = self.humanize_velocity(
                        inst, base_vel, pos_in_bar, is_downbeat, is_backbeat
                    )

                    # Humanize timing
                    timing_offset = self.humanize_timing(
                        inst, tick, pattern.subdivision, pos_in_bar, is_downbeat
                    )

                    # Apply groove
                    groove_offset = self.apply_groove(
                        tick, pattern.subdivision, pos_in_bar
                    )

                    # Final tick
                    final_tick = tick + timing_offset + groove_offset
                    final_tick = max(0, final_tick)

                    humanized_events[inst].append((final_tick, vel))
                    self._hit_counts[inst] += 1

        return humanized_events

    def get_round_robin_index(self, instrument: str) -> int:
        """Get next round-robin index for an instrument."""
        count = self._hit_counts.get(instrument, 0)
        self._hit_counts[instrument] = count + 1
        return count


def create_humanizer(
    style: str = "human",
    seed: Optional[int] = None,
) -> Humanizer:
    """Factory function to create a humanizer with preset styles.

    Styles:
        - "tight": Quantized, minimal variation
        - "human": Natural human feel (default)
        - "loose": Laid back, loose feel
        - "dilla": J Dilla style off-grid
        - "hiphop": Hip-hop swing feel
        - "jazz": Jazz ride pattern with swing
        - "funk": Funk ghost notes and accents
        - "none": No humanization
    """
    presets = {
        "tight": {
            "velocity_profile": "tight",
            "timing_profile": "tight",
            "groove": "straight",
            "ghost_probability": 0.02,
            "accent_probability": 0.05,
        },
        "human": {
            "velocity_profile": "human",
            "timing_profile": "human",
            "groove": "straight",
            "ghost_probability": 0.10,
            "accent_probability": 0.15,
        },
        "loose": {
            "velocity_profile": "loose",
            "timing_profile": "loose",
            "groove": "straight",
            "ghost_probability": 0.15,
            "accent_probability": 0.20,
        },
        "dilla": {
            "velocity_profile": "human",
            "timing_profile": "dilla",
            "groove": "hiphop_swing",
            "ghost_probability": 0.12,
            "accent_probability": 0.18,
        },
        "hiphop": {
            "velocity_profile": "human",
            "timing_profile": "human",
            "groove": "hiphop_swing",
            "ghost_probability": 0.08,
            "accent_probability": 0.15,
        },
        "jazz": {
            "velocity_profile": "human",
            "timing_profile": "human",
            "groove": "medium_swing",
            "ghost_probability": 0.15,
            "accent_probability": 0.20,
        },
        "funk": {
            "velocity_profile": "loose",
            "timing_profile": "human",
            "groove": "light_swing",
            "ghost_probability": 0.25,
            "accent_probability": 0.25,
        },
        "afrobeat": {
            "velocity_profile": "human",
            "timing_profile": "human",
            "groove": "afrobeat_push",
            "ghost_probability": 0.10,
            "accent_probability": 0.15,
        },
        "none": {
            "velocity_profile": "none",
            "timing_profile": "tight",
            "groove": "straight",
            "ghost_probability": 0.0,
            "accent_probability": 0.0,
        },
    }

    config = presets.get(style, presets["human"])
    return Humanizer(seed=seed, **config)


# Integration helper for drumbeat_app
def apply_humanization_to_pattern(pattern, time_signature, style="human", seed=None):
    """Apply humanization and return events ready for MIDI/audio export."""
    humanizer = create_humanizer(style, seed)
    return humanizer.humanize_pattern(pattern, time_signature)


# Default velocity constants for backward compatibility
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
