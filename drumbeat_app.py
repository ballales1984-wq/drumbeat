"""DrumBeat desktop app: Tkinter grid editor for drum loop patterns.

Lets the user edit a drum grid (instruments x steps), preview audio,
import MIDI files into a library, and export patterns as MIDI.
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import os
from time import monotonic

from constants import NOTES, NOTE_LABELS_UI, VELOCITY, DRUM_CHANNEL
from midi_writer import (
    PPQN,
    TICK_PER_QUARTER,
    NOTE_VALUES,
    NOTE_LABELS,
    NOTE_COLORS,
    TIME_SIGNATURES,
    DEFAULT_SUBDIVISION,
    CYCLE_ORDER,
    note_on_msg,
    note_off_msg,
    save_midi,
)
from library import load_library, save_library, import_midi_file
from audio_preview import (
    render_preview_audio,
    render_preview_audio_humanized,
    AudioPlayer,
    set_kit,
    get_kit_names,
)
from humanizer import create_humanizer
import drum_rag

GHOST_THRESHOLD = 45

BARS_DEFAULT = 4
BPM_DEFAULT = 120


def ticks_per_bar(num, den):
    return num * (TICK_PER_QUARTER * 4 // den)


def steps_per_bar(num, den, subdivision):
    return ticks_per_bar(num, den) // NOTE_VALUES[subdivision]


class Pattern:
    def __init__(self, num, den, subdivision, bars):
        self.num = num
        self.den = den
        self.subdivision = subdivision
        self.bars = bars
        self.spb = steps_per_bar(num, den, subdivision)
        total = self.spb * bars
        self.grid = {inst: [None] * total for inst in NOTES}
        self.vel = {inst: [None] * total for inst in NOTES}

    @classmethod
    def from_dict(cls, data):
        num, den = data["time_signature"]
        p = cls(num, den, data.get("subdivision", "semicroma"), data.get("bars", 1))
        total = p.spb * p.bars
        src = data.get("grid", {})
        vsrc = data.get("velocities", {})
        for inst in NOTES:
            row = (list(src.get(inst, [])) + [None] * total)[:total]
            vrow = (list(vsrc.get(inst, [])) + [None] * total)[:total]
            p.grid[inst] = row
            p.vel[inst] = vrow
        return p

    def cell(self, inst, index):
        return self.grid[inst][index]

    def set_cell(self, inst, index, value):
        self.grid[inst][index] = value

    def next_cell(self, inst, index):
        current = self.grid[inst][index]
        if current is None:
            return CYCLE_ORDER[0]
        if current not in CYCLE_ORDER:
            return CYCLE_ORDER[0]
        i = CYCLE_ORDER.index(current)
        nxt = CYCLE_ORDER[(i + 1) % len(CYCLE_ORDER)]
        if (i + 1) % len(CYCLE_ORDER) == 0:
            return None
        return nxt

    def events(self):
        sub_tick = NOTE_VALUES[self.subdivision]
        events = []
        for bar in range(self.bars):
            bar_offset = bar * self.spb * sub_tick
            for inst in NOTES:
                for i in range(self.spb):
                    gi = i + bar * self.spb
                    dur = self.grid[inst][gi]
                    if dur is None:
                        continue
                    vel = self.vel[inst][gi] or VELOCITY[inst]
                    tick = bar_offset + i * sub_tick
                    events.append((tick, note_on_msg(DRUM_CHANNEL, NOTES[inst], vel)))
                    events.append(
                        (
                            tick + NOTE_VALUES[dur],
                            note_off_msg(DRUM_CHANNEL, NOTES[inst], 0),
                        )
                    )
        events.sort(key=lambda e: e[0])
        return events

    def events_by_instrument(self):
        sub_tick = NOTE_VALUES[self.subdivision]
        by_inst = {}
        for inst in NOTES:
            inst_events = []
            for bar in range(self.bars):
                bar_offset = bar * self.spb * sub_tick
                for i in range(self.spb):
                    gi = i + bar * self.spb
                    dur = self.grid[inst][gi]
                    if dur is None:
                        continue
                    vel = self.vel[inst][gi] or VELOCITY[inst]
                    tick = bar_offset + i * sub_tick
                    inst_events.append(
                        (tick, note_on_msg(DRUM_CHANNEL, NOTES[inst], vel))
                    )
                    inst_events.append(
                        (
                            tick + NOTE_VALUES[dur],
                            note_off_msg(DRUM_CHANNEL, NOTES[inst], 0),
                        )
                    )
            inst_events.sort(key=lambda e: e[0])
            by_inst[inst] = inst_events
        return by_inst


class DrumBeatApp:
    def __init__(self, root):
        self.root = root
        root.title("DrumBeat - Generatore Loop Batteria")
        root.geometry("1100x720")

        self.library = load_library()
        self.pattern = Pattern(4, 4, "semicroma", BARS_DEFAULT)
        self.audio_player = AudioPlayer()

        # Humanizer state
        self.humanizer_style = "human"
        self.humanized_events = None
        self.preview_humanized = tk.BooleanVar(value=False)
        self.export_humanized = tk.BooleanVar(value=False)

        # Undo/Redo stack
        self.undo_stack = []
        self.redo_stack = []
        self.max_undo = 50

        # Current cell selection for keyboard navigation
        self.selected_inst = "kick"
        self.selected_idx = 0

        # Pattern chain / arrangement
        self.pattern_chain = []  # List of (pattern_name, repeat_count)
        self.chain_playing = False
        self.chain_current_index = 0
        self._preview_loop_duration = 0.0
        self._preview_start_mono = 0.0
        self.clipboard_pattern = None
        self._chain_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "pattern_chain.json"
        )
        root.protocol("WM_DELETE_WINDOW", self._on_close)

        top = ttk.Frame(root)
        top.pack(pady=8, fill=tk.X, padx=10)

        ttk.Label(top, text="Libreria:").pack(side=tk.LEFT)
        self.lib_var = tk.StringVar(value="")
        self.lib_combo = ttk.Combobox(
            top,
            textvariable=self.lib_var,
            values=list(self.library.keys()),
            state="readonly",
            width=28,
        )
        self.lib_combo.pack(side=tk.LEFT, padx=5)
        self.lib_combo.bind("<<ComboboxSelected>>", self.on_library_select)
        ttk.Button(top, text="Importa MIDI...", command=lambda: None).pack(
            side=tk.LEFT, padx=5
        )
        ttk.Button(top, text="Salva in libreria", command=self.save_to_library).pack(
            side=tk.LEFT, padx=5
        )

        top2 = ttk.Frame(root)
        top2.pack(pady=4, fill=tk.X, padx=10)

        ttk.Label(top2, text="Time signature:").pack(side=tk.LEFT)
        self.ts_var = tk.StringVar(value="4/4")
        self.ts_combo = ttk.Combobox(
            top2,
            textvariable=self.ts_var,
            values=list(TIME_SIGNATURES.keys()),
            state="readonly",
            width=6,
        )
        self.ts_combo.pack(side=tk.LEFT, padx=5)
        self.ts_combo.bind("<<ComboboxSelected>>", self.on_ts_change)

        ttk.Label(top2, text="Subdivision:").pack(side=tk.LEFT, padx=(15, 0))
        self.sub_var = tk.StringVar(value="semicroma")
        self.sub_combo = ttk.Combobox(
            top2,
            textvariable=self.sub_var,
            values=[
                "biscroma",
                "semicroma",
                "croma",
                "semiminima",
                "minima",
                "semibreve",
            ],
            state="readonly",
            width=12,
        )
        self.sub_combo.pack(side=tk.LEFT, padx=5)
        self.sub_combo.bind("<<ComboboxSelected>>", self.on_sub_change)

        ttk.Label(top2, text="Battute:").pack(side=tk.LEFT, padx=(15, 0))
        self.bars_var = tk.IntVar(value=BARS_DEFAULT)
        ttk.Spinbox(top2, from_=1, to=32, textvariable=self.bars_var, width=5).pack(
            side=tk.LEFT, padx=5
        )

        ttk.Label(top2, text="BPM:").pack(side=tk.LEFT, padx=(15, 0))
        self.bpm_var = tk.IntVar(value=BPM_DEFAULT)
        ttk.Spinbox(top2, from_=40, to=300, textvariable=self.bpm_var, width=5).pack(
            side=tk.LEFT, padx=5
        )

        ttk.Label(top2, text="Kit:").pack(side=tk.LEFT, padx=(15, 0))
        self.kit_var = tk.StringVar(value="acoustic")
        self.kit_combo = ttk.Combobox(
            top2,
            textvariable=self.kit_var,
            values=get_kit_names(),
            state="readonly",
            width=14,
        )
        self.kit_combo.pack(side=tk.LEFT, padx=5)
        self.kit_combo.bind("<<ComboboxSelected>>", self.on_kit_change)

        # Humanizer controls frame
        humanizer_frame = ttk.Frame(root)
        humanizer_frame.pack(pady=4, fill=tk.X, padx=10)

        ttk.Label(humanizer_frame, text="Humanize:").pack(side=tk.LEFT)
        self.humanize_style_var = tk.StringVar(value="human")
        self.humanize_style_combo = ttk.Combobox(
            humanizer_frame,
            textvariable=self.humanize_style_var,
            values=[
                "none",
                "tight",
                "human",
                "loose",
                "dilla",
                "hiphop",
                "jazz",
                "funk",
                "afrobeat",
            ],
            state="readonly",
            width=12,
        )
        self.humanize_style_combo.pack(side=tk.LEFT, padx=5)
        self.humanize_style_combo.bind(
            "<<ComboboxSelected>>", self.on_humanize_style_change
        )

        ttk.Button(
            humanizer_frame, text="Apply Humanize", command=self.apply_humanize
        ).pack(side=tk.LEFT, padx=5)

        ttk.Checkbutton(
            humanizer_frame,
            text="Preview humanizzato",
            variable=self.preview_humanized,
            command=self.update_preview,
        ).pack(side=tk.LEFT, padx=10)
        ttk.Checkbutton(
            humanizer_frame,
            text="Export MIDI humanizzato",
            variable=self.export_humanized,
        ).pack(side=tk.LEFT, padx=5)

        # RAG frame
        rag_frame = ttk.Frame(root)
        rag_frame.pack(pady=4, fill=tk.X, padx=10)

        ttk.Label(rag_frame, text="RAG:").pack(side=tk.LEFT)
        self.rag_query_var = tk.StringVar(value="")
        self.rag_entry = ttk.Entry(rag_frame, textvariable=self.rag_query_var, width=30)
        self.rag_entry.pack(side=tk.LEFT, padx=5)
        self.rag_compose_btn = ttk.Button(
            rag_frame, text="Componi dal RAG", command=self.compose_rag_pattern
        )
        self.rag_compose_btn.pack(side=tk.LEFT, padx=5)
        self.rag_like_btn = ttk.Button(
            rag_frame, text="Mi piace", command=lambda: self.rag_feedback(True)
        )
        self.rag_like_btn.pack(side=tk.LEFT, padx=5)
        self.rag_dislike_btn = ttk.Button(
            rag_frame, text="Non mi piace", command=lambda: self.rag_feedback(False)
        )
        self.rag_dislike_btn.pack(side=tk.LEFT, padx=5)
        self.rag_last_name = tk.StringVar(value="")

        # MIDI Input frame
        midi_frame = ttk.Frame(root)
        midi_frame.pack(pady=4, fill=tk.X, padx=10)

        ttk.Label(midi_frame, text="MIDI In:").pack(side=tk.LEFT)
        self.midi_in_var = tk.StringVar(value="")
        self.midi_in_combo = ttk.Combobox(
            midi_frame,
            textvariable=self.midi_in_var,
            values=self.get_midi_inputs(),
            state="readonly",
            width=28,
        )
        self.midi_in_combo.pack(side=tk.LEFT, padx=5)
        ttk.Button(
            midi_frame, text="⟳ Refresh", command=self.refresh_midi_inputs, width=10
        ).pack(side=tk.LEFT, padx=2)

        self.midi_record_mode = tk.StringVar(value="step")
        ttk.Radiobutton(
            midi_frame, text="Step Record", variable=self.midi_record_mode, value="step"
        ).pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(
            midi_frame, text="Live Record", variable=self.midi_record_mode, value="live"
        ).pack(side=tk.LEFT, padx=5)

        self.midi_recording = tk.BooleanVar(value=False)
        self.midi_record_btn = ttk.Button(
            midi_frame, text="● Record", command=self.toggle_midi_record, width=12
        )
        self.midi_record_btn.pack(side=tk.LEFT, padx=10)

        ttk.Label(midi_frame, text="Quantize:").pack(side=tk.LEFT, padx=(10, 0))
        self.midi_quantize_var = tk.StringVar(value="semicroma")
        self.midi_quantize_combo = ttk.Combobox(
            midi_frame,
            textvariable=self.midi_quantize_var,
            values=["biscroma", "semicroma", "croma", "semiminima"],
            state="readonly",
            width=10,
        )
        self.midi_quantize_combo.pack(side=tk.LEFT, padx=5)

        # Main content area with grid and chain sidebar
        main_frame = ttk.Frame(root)
        main_frame.pack(pady=10, fill=tk.BOTH, expand=True, padx=10)

        # Grid frame (left)
        self.grid_frame = ttk.Frame(main_frame)
        self.grid_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Pattern Chain sidebar (right)
        self.build_chain_sidebar(main_frame)
        self._load_chain()

        self.preview = tk.Text(root, height=10, width=90, font=("Consolas", 10))
        self.preview.pack(pady=8, padx=10, fill=tk.X)

        btn = ttk.Frame(root)
        btn.pack(pady=12)
        ttk.Button(btn, text="Ridisegna griglia", command=self.rebuild_grid).pack(
            side=tk.LEFT, padx=5
        )
        ttk.Button(btn, text="Salva MIDI...", command=self.save_midi).pack(
            side=tk.LEFT, padx=5
        )
        ttk.Button(btn, text="Play anteprima", command=self.play_preview).pack(
            side=tk.LEFT, padx=5
        )
        ttk.Button(btn, text="Stop", command=self.stop_preview).pack(
            side=tk.LEFT, padx=5
        )

        self.buttons = {}
        self.rebuild_grid()
        self.update_preview()

        # Keyboard bindings
        self.root.bind("<space>", lambda e: self.toggle_play())
        self.root.bind("<Left>", lambda e: self.navigate_step(-1))
        self.root.bind("<Right>", lambda e: self.navigate_step(1))
        self.root.bind("<Control-z>", lambda e: self.undo())
        self.root.bind("<Control-y>", lambda e: self.redo())
        self.root.bind("<Control-Z>", lambda e: self.redo())  # Shift+Ctrl+Z
        self.root.bind("<Control-c>", lambda e: self.copy_pattern())
        self.root.bind("<Control-v>", lambda e: self.paste_pattern())
        # Focus the root to receive key events
        self.root.focus_set()

    def on_library_select(self, _e=None):
        name = self.lib_var.get()
        data = self.library.get(name)
        if not data:
            return
        self.pattern = Pattern.from_dict(data)
        self.ts_var.set(f"{self.pattern.num}/{self.pattern.den}")
        self.sub_var.set(self.pattern.subdivision)
        self.bars_var.set(self.pattern.bars)
        self.bpm_var.set(data.get("bpm", BPM_DEFAULT))
        self.rebuild_grid()
        self.update_preview()

    def save_to_library(self):
        """Save current pattern into the library (drum_patterns.json)."""
        name = self.lib_var.get().strip()
        if not name:
            name = "pattern_" + self._default_filename().split(os.sep)[-1].replace(
                ".mid", ""
            )
        # Ask for a name if empty/new
        from tkinter import simpledialog

        key = simpledialog.askstring(
            "Salva in libreria",
            "Nome del pattern:",
            initialvalue=name,
            parent=self.root,
        )
        if not key:
            return
        key = key.strip()
        if not key:
            return
        bpm = self.bpm_var.get()
        data = {
            "time_signature": [self.pattern.num, self.pattern.den],
            "subdivision": self.pattern.subdivision,
            "bars": self.pattern.bars,
            "bpm": bpm,
            "grid": {inst: list(self.pattern.grid[inst]) for inst in NOTES},
            "velocities": {inst: list(self.pattern.vel[inst]) for inst in NOTES},
        }
        self.library[key] = data
        save_library(self.library)
        self.lib_combo["values"] = list(self.library.keys())
        self.lib_var.set(key)
        messagebox.showinfo("DrumBeat", f"Pattern salvato in libreria:\n{key}")
        path = filedialog.askopenfilename(
            filetypes=[("MIDI file", "*.mid")],
            title="Importa un ritmo MIDI nella libreria",
        )
        if not path:
            return
        key = import_midi_file(path, self.library)
        if not key:
            messagebox.showwarning(
                "DrumBeat", "Nessuna nota di batteria trovata nel file."
            )
            return
        save_library(self.library)
        self.lib_combo["values"] = list(self.library.keys())
        self.lib_var.set(key)
        self.on_library_select()
        messagebox.showinfo("DrumBeat", f"Ritmo importato in libreria:\n{key}")

    def _reset_grid_data(self, total):
        for inst in NOTES:
            self.pattern.grid[inst] = [None] * total
            self.pattern.vel[inst] = [None] * total

    def on_ts_change(self, _e=None):
        num, den = TIME_SIGNATURES[self.ts_var.get()]
        self.pattern.num = num
        self.pattern.den = den
        self.pattern.subdivision = DEFAULT_SUBDIVISION[(num, den)]
        self.sub_var.set(self.pattern.subdivision)
        self.pattern.bars = self.bars_var.get()
        self.pattern.spb = steps_per_bar(num, den, self.pattern.subdivision)
        self._reset_grid_data(self.pattern.spb * self.pattern.bars)
        self.rebuild_grid()
        self.update_preview()

    def on_sub_change(self, _e=None):
        self.pattern.subdivision = self.sub_var.get()
        num, den = TIME_SIGNATURES[self.ts_var.get()]
        self.pattern.spb = steps_per_bar(num, den, self.pattern.subdivision)
        self._reset_grid_data(self.pattern.spb * self.pattern.bars)
        self.rebuild_grid()
        self.update_preview()

    def on_kit_change(self, _e=None):
        set_kit(self.kit_var.get())

    def on_humanize_style_change(self, _e=None):
        self.humanizer_style = self.humanize_style_var.get()
        self.humanized_events = None  # Reset cached humanized events

    def apply_humanize(self):
        """Apply humanization to the current pattern and cache the events."""
        if self.humanizer_style == "none":
            self.humanized_events = None
            messagebox.showinfo("DrumBeat", "Humanizzazione disabilitata (style=none)")
            return

        self.save_state()
        time_sig = (self.pattern.num, self.pattern.den)
        humanizer = create_humanizer(self.humanizer_style)
        self.humanized_events = humanizer.humanize_pattern(self.pattern, time_sig)
        self.update_preview()
        messagebox.showinfo(
            "DrumBeat", f"Humanizzazione applicata: {self.humanizer_style}"
        )

    def compose_rag_pattern(self):
        query = self.rag_query_var.get().strip()
        if not query:
            return
        engine = drum_rag.get_engine()
        result = engine.compose(query)
        if result is None:
            messagebox.showwarning("RAG", f"Nessun pattern trovato per: {query!r}")
            return
        data, name = result
        pattern = Pattern.from_dict(data)
        self.pattern = pattern
        self.ts_var.set(f"{pattern.num}/{pattern.den}")
        self.sub_var.set(pattern.subdivision)
        self.bars_var.set(pattern.bars)
        if data.get("bpm"):
            self.bpm_var.set(data["bpm"])
        self.rag_last_name.set(name)
        self.rebuild_grid()
        self.update_preview()
        messagebox.showinfo("RAG", f"Pattern RAG '{name}' caricato nella griglia.")

    def rag_feedback(self, like):
        name = self.rag_last_name.get()
        if not name:
            return
        engine = drum_rag.get_engine()
        engine.rate(name, like)
        messagebox.showinfo("RAG", f"Feedback registrato per '{name}'")

    def save_state(self):
        """Save current pattern state for undo."""
        import copy

        state = {
            "grid": copy.deepcopy(self.pattern.grid),
            "vel": copy.deepcopy(self.pattern.vel),
        }
        self.undo_stack.append(state)
        if len(self.undo_stack) > self.max_undo:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def undo(self):
        """Undo last action."""
        if not self.undo_stack:
            return
        import copy

        # Save current state to redo stack
        current_state = {
            "grid": copy.deepcopy(self.pattern.grid),
            "vel": copy.deepcopy(self.pattern.vel),
        }
        self.redo_stack.append(current_state)

        # Restore previous state
        prev_state = self.undo_stack.pop()
        self.pattern.grid = copy.deepcopy(prev_state["grid"])
        self.pattern.vel = copy.deepcopy(prev_state["vel"])
        self.humanized_events = None
        self.rebuild_grid()
        self.update_preview()

    def redo(self):
        """Redo last undone action."""
        if not self.redo_stack:
            return
        import copy

        # Save current state to undo stack
        current_state = {
            "grid": copy.deepcopy(self.pattern.grid),
            "vel": copy.deepcopy(self.pattern.vel),
        }
        self.undo_stack.append(current_state)

        # Restore next state
        next_state = self.redo_stack.pop()
        self.pattern.grid = copy.deepcopy(next_state["grid"])
        self.pattern.vel = copy.deepcopy(next_state["vel"])
        self.humanized_events = None
        self.rebuild_grid()
        self.update_preview()

    def copy_pattern(self):
        """Copy current pattern grid+velocities to internal clipboard."""
        import copy

        self.clipboard_pattern = {
            "num": self.pattern.num,
            "den": self.pattern.den,
            "subdivision": self.pattern.subdivision,
            "bars": self.pattern.bars,
            "grid": copy.deepcopy(self.pattern.grid),
            "vel": copy.deepcopy(self.pattern.vel),
        }

    def paste_pattern(self):
        """Paste clipboard pattern, adapting dimensions if needed."""
        if not hasattr(self, "clipboard_pattern") or not self.clipboard_pattern:
            return
        cb = self.clipboard_pattern
        self.save_state()
        # Apply time signature / subdivision / bars from clipboard
        self.pattern.num = cb["num"]
        self.pattern.den = cb["den"]
        self.pattern.subdivision = cb["subdivision"]
        self.pattern.bars = cb["bars"]
        self.pattern.spb = steps_per_bar(
            self.pattern.num, self.pattern.den, self.pattern.subdivision
        )
        total = self.pattern.spb * self.pattern.bars
        for inst in NOTES:
            src_g = cb["grid"].get(inst, [])
            src_v = cb["vel"].get(inst, [])
            self.pattern.grid[inst] = (list(src_g) + [None] * total)[:total]
            self.pattern.vel[inst] = (list(src_v) + [None] * total)[:total]
        self.ts_var.set(f"{self.pattern.num}/{self.pattern.den}")
        self.sub_var.set(self.pattern.subdivision)
        self.bars_var.set(self.pattern.bars)
        self.humanized_events = None
        self.rebuild_grid()
        self.update_preview()
        """Toggle play/stop preview."""
        if self.audio_player.is_playing():
            self.stop_preview()
        else:
            self.play_preview()

    def navigate_step(self, direction):
        """Navigate to previous/next step with keyboard."""
        total = self.pattern.spb * self.pattern.bars
        inst_list = list(NOTES.keys())

        # Find current position
        try:
            inst_idx = inst_list.index(self.selected_inst)
        except ValueError:
            inst_idx = 0

        # Move step
        new_idx = self.selected_idx + direction
        if new_idx < 0:
            # Go to previous instrument
            if inst_idx > 0:
                inst_idx -= 1
                self.selected_inst = inst_list[inst_idx]
                self.selected_idx = self.pattern.spb * self.pattern.bars - 1
            else:
                self.selected_idx = 0
        elif new_idx >= total:
            # Go to next instrument
            if inst_idx < len(inst_list) - 1:
                inst_idx += 1
                self.selected_inst = inst_list[inst_idx]
                self.selected_idx = 0
            else:
                self.selected_idx = total - 1
        else:
            self.selected_idx = new_idx

        # Highlight the selected cell (visual feedback)
        self.highlight_selected_cell()

    def highlight_selected_cell(self):
        """Highlight the currently selected cell."""
        # Reset all buttons to normal
        for (inst, idx), btn in self.buttons.items():
            val = self.pattern.grid[inst][idx]
            if val is None:
                btn.config(relief=tk.FLAT)
            else:
                btn.config(relief=tk.RAISED)

        # Highlight selected cell
        if (self.selected_inst, self.selected_idx) in self.buttons:
            btn = self.buttons[(self.selected_inst, self.selected_idx)]
            btn.config(relief=tk.SUNKEN)
            # Scroll to make it visible if needed
            btn.focus_set()

    def rebuild_grid(self):
        for w in self.grid_frame.winfo_children():
            w.destroy()
        self.buttons = {}

        num, den = TIME_SIGNATURES[self.ts_var.get()]
        self.pattern.num = num
        self.pattern.den = den
        self.pattern.bars = self.bars_var.get()
        self.pattern.spb = steps_per_bar(num, den, self.pattern.subdivision)
        total = self.pattern.spb * self.pattern.bars

        col_headers = ttk.Frame(self.grid_frame)
        col_headers.pack(fill=tk.X)
        ttk.Label(col_headers, text="", width=10).pack(side=tk.LEFT)
        for b in range(self.pattern.bars):
            for i in range(self.pattern.spb):
                lbl = ttk.Label(col_headers, text=str(i + 1), width=3, anchor=tk.CENTER)
                lbl.pack(side=tk.LEFT)
            if b < self.pattern.bars - 1:
                ttk.Label(col_headers, text="|", width=2).pack(side=tk.LEFT)

        for inst in NOTES:
            row = ttk.Frame(self.grid_frame)
            row.pack(fill=tk.X, pady=1)
            ttk.Label(row, text=NOTE_LABELS_UI[inst], width=10, anchor=tk.E).pack(
                side=tk.LEFT
            )
            for idx in range(total):
                val = self.pattern.grid[inst][idx]
                vel = self.pattern.vel[inst][idx]
                txt = NOTE_LABELS[val] if val else "."
                bg = NOTE_COLORS.get(val, "#ffffff")
                if val is None:
                    fg = "#888888"
                elif vel is not None:
                    if vel < GHOST_THRESHOLD:
                        fg = "#9e9e9e"  # ghost - light gray
                    elif vel > 110:
                        fg = "#1a1a1a"  # accent - very dark
                    else:
                        fg = "#000000"  # normal - black
                else:
                    fg = "#000000"
                b = tk.Button(
                    row,
                    text=txt,
                    width=3,
                    bg=bg,
                    fg=fg,
                    relief=tk.RAISED if val else tk.FLAT,
                    command=lambda i=inst, ix=idx: self.toggle_cell(i, ix),
                )
                b.bind(
                    "<Button-3>",
                    lambda e, i=inst, ix=idx: self.show_velocity_slider(i, ix),
                )
                b.pack(side=tk.LEFT, padx=0.5)
                self.buttons[(inst, idx)] = b
            if self.pattern.bars > 1:
                ttk.Label(row, text="|", width=2).pack(side=tk.LEFT, padx=4)

    def build_chain_sidebar(self, parent):
        """Build the pattern chain sidebar on the right."""
        chain_frame = ttk.LabelFrame(parent, text="Pattern Chain / Arrangiamento")
        chain_frame.pack(side=tk.RIGHT, fill=tk.Y, padx=(10, 0), pady=0)
        chain_frame.configure(width=250)
        chain_frame.pack_propagate(False)

        # Toolbar
        toolbar = ttk.Frame(chain_frame)
        toolbar.pack(fill=tk.X, pady=5, padx=5)
        ttk.Button(
            toolbar, text="+ Aggiungi", command=self.chain_add_current, width=12
        ).pack(side=tk.LEFT, padx=2)
        ttk.Button(
            toolbar, text="Rimuovi", command=self.chain_remove_selected, width=10
        ).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Svuota", command=self.chain_clear, width=8).pack(
            side=tk.LEFT, padx=2
        )

        # Chain listbox with drag-and-drop
        list_frame = ttk.Frame(chain_frame)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        self.chain_listbox = tk.Listbox(
            list_frame, selectmode=tk.SINGLE, height=15, font=("Consolas", 9)
        )
        self.chain_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        scrollbar = ttk.Scrollbar(
            list_frame, orient=tk.VERTICAL, command=self.chain_listbox.yview
        )
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.chain_listbox.config(yscrollcommand=scrollbar.set)

        # Drag and drop bindings
        self.chain_drag_index = None
        self.chain_listbox.bind("<Button-1>", self.chain_on_drag_start)
        self.chain_listbox.bind("<B1-Motion>", self.chain_on_drag_motion)
        self.chain_listbox.bind("<ButtonRelease-1>", self.chain_on_drag_release)
        self.chain_listbox.bind("<Double-Button-1>", self.chain_on_double_click)

        # Right-click context menu for repeat count
        self.chain_listbox.bind("<Button-3>", self.chain_show_context_menu)
        self.chain_context_menu = tk.Menu(self.root, tearoff=0)
        self.chain_context_menu.add_command(
            label="Ripetizioni: 1", command=lambda: self.chain_set_repeat(1)
        )
        self.chain_context_menu.add_command(
            label="Ripetizioni: 2", command=lambda: self.chain_set_repeat(2)
        )
        self.chain_context_menu.add_command(
            label="Ripetizioni: 4", command=lambda: self.chain_set_repeat(4)
        )
        self.chain_context_menu.add_command(
            label="Ripetizioni: 8", command=lambda: self.chain_set_repeat(8)
        )
        self.chain_context_menu.add_separator()
        self.chain_context_menu.add_command(
            label="Imposta ripetizioni...", command=self.chain_set_repeat_custom
        )

        # Play/Export chain buttons
        chain_btn_frame = ttk.Frame(chain_frame)
        chain_btn_frame.pack(fill=tk.X, pady=5, padx=5)
        ttk.Button(chain_btn_frame, text="▶ Play Catena", command=self.chain_play).pack(
            side=tk.LEFT, padx=2, fill=tk.X, expand=True
        )
        ttk.Button(chain_btn_frame, text="⏹ Stop", command=self.chain_stop).pack(
            side=tk.LEFT, padx=2, fill=tk.X, expand=True
        )
        ttk.Button(
            chain_btn_frame, text="💾 Export MIDI", command=self.chain_export_midi
        ).pack(side=tk.LEFT, padx=2, fill=tk.X, expand=True)

    def _load_chain(self):
        import json

        if os.path.exists(self._chain_path):
            try:
                with open(self._chain_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.pattern_chain = [tuple(x) for x in data]
            except Exception:
                self.pattern_chain = []
        self.chain_refresh_list()

    def _save_chain(self):
        import json

        try:
            with open(self._chain_path, "w", encoding="utf-8") as f:
                json.dump(self.pattern_chain, f, ensure_ascii=False)
        except Exception:
            pass

    def _on_close(self):
        self._save_chain()
        self.root.destroy()

    def chain_add_current(self):
        """Add current pattern to chain."""
        name = self.lib_var.get().strip() if self.lib_var.get() else "Current Pattern"
        # Check if already in chain
        for i, (n, r) in enumerate(self.pattern_chain):
            if n == name:
                # Increment repeat count
                self.pattern_chain[i] = (n, r + 1)
                self.chain_refresh_list()
                return
        self.pattern_chain.append((name, 1))
        self.chain_refresh_list()

    def chain_remove_selected(self):
        """Remove selected pattern from chain."""
        sel = self.chain_listbox.curselection()
        if sel:
            idx = sel[0]
            del self.pattern_chain[idx]
            self.chain_refresh_list()

    def chain_clear(self):
        """Clear the entire chain."""
        self.pattern_chain.clear()
        self.chain_refresh_list()

    def chain_refresh_list(self):
        """Refresh the chain listbox display."""
        self.chain_listbox.delete(0, tk.END)
        for i, (name, repeat) in enumerate(self.pattern_chain):
            self.chain_listbox.insert(tk.END, f"{i + 1}. {name}  (×{repeat})")
        self._save_chain()

    def chain_on_drag_start(self, event):
        """Start drag operation."""
        self.chain_drag_index = self.chain_listbox.nearest(event.y)
        self.chain_listbox.selection_clear(0, tk.END)
        self.chain_listbox.selection_set(self.chain_drag_index)

    def chain_on_drag_motion(self, event):
        """Handle drag motion."""
        if self.chain_drag_index is None:
            return
        new_index = self.chain_listbox.nearest(event.y)
        if new_index != self.chain_drag_index and 0 <= new_index < len(
            self.pattern_chain
        ):
            # Swap items
            self.pattern_chain[self.chain_drag_index], self.pattern_chain[new_index] = (
                self.pattern_chain[new_index],
                self.pattern_chain[self.chain_drag_index],
            )
            self.chain_drag_index = new_index
            self.chain_refresh_list()
            self.chain_listbox.selection_set(self.chain_drag_index)

    def chain_on_drag_release(self, event):
        """End drag operation."""
        self.chain_drag_index = None

    def chain_on_double_click(self, event):
        """Load pattern on double-click."""
        sel = self.chain_listbox.curselection()
        if sel:
            idx = sel[0]
            name, repeat = self.pattern_chain[idx]
            if name in self.library:
                self.lib_var.set(name)
                self.on_library_select()

    def chain_show_context_menu(self, event):
        """Show context menu for repeat count."""
        idx = self.chain_listbox.nearest(event.y)
        if 0 <= idx < len(self.pattern_chain):
            self.chain_listbox.selection_clear(0, tk.END)
            self.chain_listbox.selection_set(idx)
            self.chain_context_selected = idx
            try:
                self.chain_context_menu.tk_popup(event.x_root, event.y_root)
            finally:
                self.chain_context_menu.grab_release()

    def chain_set_repeat(self, repeat):
        """Set repeat count for selected chain item."""
        if (
            hasattr(self, "chain_context_selected")
            and self.chain_context_selected is not None
        ):
            idx = self.chain_context_selected
            if 0 <= idx < len(self.pattern_chain):
                name, _ = self.pattern_chain[idx]
                self.pattern_chain[idx] = (name, repeat)
                self.chain_refresh_list()

    def chain_set_repeat_custom(self):
        """Set custom repeat count."""
        if (
            hasattr(self, "chain_context_selected")
            and self.chain_context_selected is not None
        ):
            idx = self.chain_context_selected
            if 0 <= idx < len(self.pattern_chain):
                name, current = self.pattern_chain[idx]
                dialog = tk.Toplevel(self.root)
                dialog.title("Imposta ripetizioni")
                dialog.geometry("250x100")
                dialog.transient(self.root)
                dialog.grab_set()

                ttk.Label(dialog, text=f"Pattern: {name}").pack(pady=10)
                ttk.Label(dialog, text="Ripetizioni:").pack()
                repeat_var = tk.IntVar(value=current)
                spin = ttk.Spinbox(
                    dialog, from_=1, to=99, textvariable=repeat_var, width=10
                )
                spin.pack(pady=5)

                def apply():
                    self.pattern_chain[idx] = (name, repeat_var.get())
                    self.chain_refresh_list()
                    dialog.destroy()

                ttk.Button(dialog, text="OK", command=apply).pack(pady=5)

    def chain_play(self):
        """Play the entire pattern chain."""
        if not self.pattern_chain:
            messagebox.showinfo(
                "DrumBeat", "La catena è vuota. Aggiungi pattern prima."
            )
            return

        self.chain_playing = True
        self.chain_current_index = 0
        self._play_chain_next()

    def _play_chain_next(self):
        """Play next pattern in chain."""
        if not self.chain_playing or self.chain_current_index >= len(
            self.pattern_chain
        ):
            self.chain_playing = False
            return

        name, repeat = self.pattern_chain[self.chain_current_index]
        if name in self.library:
            # Load pattern
            data = self.library[name]
            self.pattern = Pattern.from_dict(data)
            self.ts_var.set(f"{self.pattern.num}/{self.pattern.den}")
            self.sub_var.set(self.pattern.subdivision)
            self.bars_var.set(self.pattern.bars)
            self.bpm_var.set(data.get("bpm", BPM_DEFAULT))
            self.rebuild_grid()
            self.update_preview()

            # Highlight current in listbox
            self.chain_listbox.selection_clear(0, tk.END)
            self.chain_listbox.selection_set(self.chain_current_index)
            self.chain_listbox.see(self.chain_current_index)

            # Play with repeat count
            self._play_chain_repeat(repeat, 0)
        else:
            # Pattern not found, skip
            self.chain_current_index += 1
            self.root.after(100, self._play_chain_next)

    def _play_chain_repeat(self, repeat, count):
        """Play current pattern with repeat count."""
        if not self.chain_playing:
            return
        if count >= repeat:
            self.chain_current_index += 1
            self.root.after(100, self._play_chain_next)
            return

        # Play preview
        bpm = self.bpm_var.get()
        try:
            if self.preview_humanized.get() and self.humanized_events is not None:
                path = render_preview_audio_humanized(
                    self.pattern, bpm, self.humanized_events
                )
            else:
                path = render_preview_audio(self.pattern, bpm)
            self.audio_player.play(path)

            # Calculate duration and schedule next repeat
            # Approximate: bars * 4 beats * 60/bpm seconds per beat
            duration_sec = (self.pattern.bars * 4 * 60.0 / bpm) * 1000  # ms
            self.root.after(
                int(duration_sec), lambda: self._play_chain_repeat(repeat, count + 1)
            )
        except Exception as exc:
            messagebox.showerror("Errore catena", f"Impossibile riprodurre: {exc}")
            self.chain_playing = False

    def chain_stop(self):
        """Stop chain playback."""
        self.chain_playing = False
        self.stop_preview()

    def chain_export_midi(self):
        """Export the entire pattern chain as a single type 1 MIDI file."""
        if not self.pattern_chain:
            messagebox.showinfo("DrumBeat", "La catena è vuota.")
            return

        # Merge all chain entries (with repeats) into per-instrument event lists,
        # offsetting each entry by its cumulative tick position.
        merged_by_inst = {inst: [] for inst in NOTES}
        cumulative_tick = 0
        first_pattern = None
        for name, repeat in self.pattern_chain:
            data = self.library.get(name)
            if not data:
                continue
            pat = Pattern.from_dict(data)
            if first_pattern is None:
                first_pattern = pat
            sub_tick = NOTE_VALUES[pat.subdivision]
            by_inst = pat.events_by_instrument()
            for r in range(repeat):
                for inst in NOTES:
                    for tick, msg in by_inst[inst]:
                        merged_by_inst[inst].append((tick + cumulative_tick, msg))
                cumulative_tick += pat.spb * pat.bars * sub_tick

        if first_pattern is None:
            messagebox.showwarning("DrumBeat", "Nessun pattern valido nella catena.")
            return

        for inst in NOTES:
            merged_by_inst[inst].sort(key=lambda e: e[0])

        bpm = self.bpm_var.get()
        instrument_events = [
            (NOTE_LABELS_UI[inst], merged_by_inst[inst]) for inst in NOTES
        ]

        default_path = self._default_filename()
        path = filedialog.asksaveasfilename(
            defaultextension=".mid",
            filetypes=[("MIDI file", "*.mid")],
            title="Salva catena MIDI",
            initialfile=os.path.basename(default_path),
            initialdir=os.path.dirname(default_path),
        )
        if not path:
            return
        save_midi(
            path,
            bpm,
            first_pattern.num,
            first_pattern.den,
            instrument_events,
            PPQN,
            format_type=1,
        )
        messagebox.showinfo("DrumBeat", f"Catena esportata: {path}")

    # ===== MIDI Input Methods =====
    def get_midi_inputs(self):
        """Get list of available MIDI input ports."""
        try:
            import mido

            return mido.get_input_names()
        except Exception:
            return []

    def refresh_midi_inputs(self):
        """Refresh MIDI input list."""
        inputs = self.get_midi_inputs()
        self.midi_in_combo["values"] = inputs
        if inputs and not self.midi_in_var.get():
            self.midi_in_var.set(inputs[0])

    def toggle_midi_record(self):
        """Start/stop MIDI recording."""
        if not self.midi_recording.get():
            self.start_midi_record()
        else:
            self.stop_midi_record()

    def start_midi_record(self):
        """Start MIDI recording."""
        port_name = self.midi_in_var.get()
        if not port_name:
            messagebox.showwarning("DrumBeat", "Seleziona una porta MIDI input.")
            return

        try:
            import mido

            self.midi_in_port = mido.open_input(port_name)
            self.midi_recording.set(True)
            self.midi_record_btn.config(text="■ Stop Record")
            self.midi_record_step_pos = 0  # For step recording
            self.root.after(10, self.midi_poll_input)
            messagebox.showinfo(
                "DrumBeat",
                f"Registrazione MIDI avviata su {port_name}\nModalità: {self.midi_record_mode.get()}",
            )
        except Exception as exc:
            messagebox.showerror(
                "Errore MIDI", f"Impossibile aprire porta MIDI:\n{exc}"
            )

    def stop_midi_record(self):
        """Stop MIDI recording."""
        self.midi_recording.set(False)
        self.midi_record_btn.config(text="● Record")
        if hasattr(self, "midi_in_port"):
            try:
                self.midi_in_port.close()
            except Exception:
                pass
            del self.midi_in_port

    def midi_poll_input(self):
        """Poll MIDI input for messages."""
        if not self.midi_recording.get() or not hasattr(self, "midi_in_port"):
            return

        try:

            msg = self.midi_in_port.poll()
            while msg:
                if (
                    msg.type == "note_on" and msg.velocity > 0 and msg.channel == 9
                ):  # Drum channel
                    self.handle_midi_note(msg.note, msg.velocity)
                msg = self.midi_in_port.poll()
        except Exception as exc:
            import traceback

            print("MIDI poll error:", repr(exc))
            traceback.print_exc()

        # Continue polling
        if self.midi_recording.get():
            self.root.after(10, self.midi_poll_input)

    def handle_midi_note(self, note, velocity):
        """Handle incoming MIDI note on drum channel."""
        # Map GM drum note to instrument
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

        inst = GM_MAP.get(note)
        if not inst:
            return

        if self.midi_record_mode.get() == "step":
            # Step recording: place note at current step position
            total = self.pattern.spb * self.pattern.bars
            if self.midi_record_step_pos >= total:
                self.midi_record_step_pos = 0  # Wrap around

            self.save_state()
            # Set note with current quantization
            quant = self.midi_quantize_var.get()
            self.pattern.grid[inst][self.midi_record_step_pos] = quant
            self.pattern.vel[inst][self.midi_record_step_pos] = velocity
            self.refresh_cell(inst, self.midi_record_step_pos)
            self.update_preview()

            # Advance to next step
            self.midi_record_step_pos += 1

        else:
            # Live recording: quantize the incoming note to the grid step that
            # matches the current playback position. If the preview is not
            # playing, fall back to the sequential step position.
            quant = self.midi_quantize_var.get()
            total = self.pattern.spb * self.pattern.bars
            if self.audio_player.is_playing():
                sub_tick = NOTE_VALUES[self.pattern.subdivision]
                play_tick = self._playback_tick()
                idx = int(play_tick // sub_tick) % total
            else:
                idx = self.midi_record_step_pos % total

            self.save_state()
            self.pattern.grid[inst][idx] = quant
            self.pattern.vel[inst][idx] = velocity
            self.refresh_cell(inst, idx)
            self.update_preview()
            self.midi_record_step_pos = (idx + 1) % total

    def toggle_cell(self, inst, idx):
        self.save_state()
        new_val = self.pattern.next_cell(inst, idx)
        self.pattern.set_cell(inst, idx, new_val)
        if new_val is None:
            self.pattern.vel[inst][idx] = None
        self.refresh_cell(inst, idx)
        self.update_preview()

    def refresh_cell(self, inst, idx):
        b = self.buttons[(inst, idx)]
        val = self.pattern.grid[inst][idx]
        vel = self.pattern.vel[inst][idx]
        if val is None:
            b.config(text=".", bg="#ffffff", fg="#888888", relief=tk.FLAT)
        else:
            # Color coding based on velocity: ghost=light gray, accent=dark, normal=black
            if vel is not None:
                if vel < GHOST_THRESHOLD:
                    fg = "#9e9e9e"  # ghost - light gray
                elif vel > 110:
                    fg = "#1a1a1a"  # accent - very dark
                else:
                    fg = "#000000"  # normal - black
            else:
                fg = "#000000"
            b.config(
                text=NOTE_LABELS[val], bg=NOTE_COLORS[val], fg=fg, relief=tk.RAISED
            )

    def show_velocity_slider(self, inst, idx):
        """Show a velocity slider dialog for the given cell."""
        if self.pattern.grid[inst][idx] is None:
            return  # No note to edit velocity for

        current_vel = self.pattern.vel[inst][idx] or VELOCITY.get(inst, 100)

        # Create a small dialog window
        dialog = tk.Toplevel(self.root)
        dialog.title(f"Velocity - {NOTE_LABELS_UI[inst]} step {idx + 1}")
        dialog.geometry("300x120")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        # Center the dialog
        dialog.update_idletasks()
        x = self.root.winfo_x() + (self.root.winfo_width() // 2) - 150
        y = self.root.winfo_y() + (self.root.winfo_height() // 2) - 60
        dialog.geometry(f"+{x}+{y}")

        ttk.Label(dialog, text=f"{NOTE_LABELS_UI[inst]} - Step {idx + 1}").pack(pady=10)

        vel_var = tk.IntVar(value=current_vel)

        def on_slider_change(val):
            vel_var.set(int(float(val)))
            vel_label.config(text=f"Velocity: {vel_var.get()}")

        slider = ttk.Scale(
            dialog,
            from_=1,
            to=127,
            orient=tk.HORIZONTAL,
            variable=vel_var,
            command=on_slider_change,
            length=250,
        )
        slider.pack(pady=5, padx=20)

        vel_label = ttk.Label(dialog, text=f"Velocity: {current_vel}")
        vel_label.pack()

        btn_frame = ttk.Frame(dialog)
        btn_frame.pack(pady=10)

        def apply_velocity():
            self.save_state()
            self.pattern.vel[inst][idx] = vel_var.get()
            self.refresh_cell(inst, idx)
            self.update_preview()
            # Invalidate cached humanized events
            self.humanized_events = None
            dialog.destroy()

        def set_ghost():
            vel_var.set(GHOST_THRESHOLD - 5)
            on_slider_change(GHOST_THRESHOLD - 5)

        def set_accent():
            vel_var.set(120)
            on_slider_change(120)

        ttk.Button(btn_frame, text="Ghost", command=set_ghost, width=8).pack(
            side=tk.LEFT, padx=5
        )
        ttk.Button(btn_frame, text="Accent", command=set_accent, width=8).pack(
            side=tk.LEFT, padx=5
        )
        ttk.Button(btn_frame, text="Applica", command=apply_velocity, width=8).pack(
            side=tk.LEFT, padx=5
        )
        ttk.Button(btn_frame, text="Annulla", command=dialog.destroy, width=8).pack(
            side=tk.LEFT, padx=5
        )

    def update_preview(self):
        num, den = TIME_SIGNATURES[self.ts_var.get()]
        self.preview.delete("1.0", tk.END)
        lines = []
        for inst in NOTES:
            parts = []
            for idx in range(self.pattern.spb * self.pattern.bars):
                val = self.pattern.grid[inst][idx]
                vel = self.pattern.vel[inst][idx]
                if not val:
                    parts.append("·")
                    continue
                    lab = NOTE_LABELS[val]
                if vel is not None and vel < GHOST_THRESHOLD:
                    lab = lab.lower()
                parts.append(lab)
            grouped = " ".join(
                "".join(parts[i : i + self.pattern.spb])
                for i in range(0, len(parts), self.pattern.spb)
            )
            lines.append(f"{NOTE_LABELS_UI[inst]:7} {grouped}")
        self.preview.insert(tk.END, "\n".join(lines))
        self.preview.insert(
            tk.END,
            f"\n\n{num}/{den}  subdivision={self.pattern.subdivision}  bars={self.pattern.bars}  BPM={self.bpm_var.get()}  (ghost = minuscolo)",
        )

    def _default_filename(self):
        bpm = self.bpm_var.get()
        num, den = self.pattern.num, self.pattern.den
        name = self.lib_var.get().strip() if self.lib_var.get() else "loop"
        safe = "".join(c if c.isalnum() or c in " _-" else "_" for c in name)
        base = f"{safe}_{bpm}bpm_{num}-{den}"
        export_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "export")
        os.makedirs(export_dir, exist_ok=True)
        i = 1
        while True:
            candidate = os.path.join(export_dir, f"{base}_{i:02d}.mid")
            if not os.path.exists(candidate):
                return candidate
            i += 1

    def play_preview(self):
        bpm = self.bpm_var.get()
        try:
            if self.preview_humanized.get() and self.humanized_events is not None:
                path = render_preview_audio_humanized(
                    self.pattern, bpm, self.humanized_events
                )
            else:
                path = render_preview_audio(self.pattern, bpm)
            self._preview_loop_duration = self._pattern_duration_sec(bpm)
            self._preview_start_mono = monotonic()
            self.audio_player.play(
                path, loop=True, loop_duration=self._preview_loop_duration
            )
        except Exception as exc:
            messagebox.showerror(
                "Errore anteprima", f"Impossibile riprodurre l'anteprima:\n{exc}"
            )

    def _pattern_duration_sec(self, bpm):
        sub_tick = NOTE_VALUES[self.pattern.subdivision]
        total_ticks = self.pattern.spb * self.pattern.bars * sub_tick
        return total_ticks * (60.0 / (bpm * PPQN))

    def _playback_tick(self):
        """Current playback position in ticks, based on the audio preview clock."""
        if not self.audio_player.is_playing():
            return 0
        elapsed = self.audio_player.position()
        bpm = self.bpm_var.get()
        ticks_per_sec = bpm * PPQN / 60.0
        return int(elapsed * ticks_per_sec)

    def stop_preview(self):
        self.audio_player.stop()

    def save_midi(self):
        bpm = self.bpm_var.get()

        if self.export_humanized.get() and self.humanized_events is not None:
            # Use humanized events for export
            instrument_events = []
            for inst in NOTES:
                events = self.humanized_events.get(inst, [])
                # Convert (tick, velocity) to (tick, midi_message)
                midi_events = []
                for tick, vel in events:
                    midi_events.append(
                        (tick, note_on_msg(DRUM_CHANNEL, NOTES[inst], vel))
                    )
                    # Note off at next subdivision (simplified)
                    midi_events.append(
                        (
                            tick + NOTE_VALUES[self.pattern.subdivision],
                            note_off_msg(DRUM_CHANNEL, NOTES[inst], 0),
                        )
                    )
                midi_events.sort(key=lambda e: e[0])
                instrument_events.append((NOTE_LABELS_UI[inst], midi_events))
        else:
            # Use regular pattern events
            by_inst = self.pattern.events_by_instrument()
            instrument_events = []
            for inst in NOTES:
                events = by_inst[inst]
                instrument_events.append((NOTE_LABELS_UI[inst], events))

        default_path = self._default_filename()
        path = filedialog.asksaveasfilename(
            defaultextension=".mid",
            filetypes=[("MIDI file", "*.mid")],
            title="Salva loop batteria",
            initialfile=os.path.basename(default_path),
            initialdir=os.path.dirname(default_path),
        )
        if not path:
            return
        save_midi(
            path,
            bpm,
            self.pattern.num,
            self.pattern.den,
            instrument_events,
            PPQN,
            format_type=0,
        )
        messagebox.showinfo("DrumBeat", f"File salvato: {path}")


if __name__ == "__main__":
    root = tk.Tk()
    app = DrumBeatApp(root)
    root.mainloop()
