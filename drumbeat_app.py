"""DrumBeat desktop app: Tkinter grid editor for drum loop patterns.

Lets the user edit a drum grid (instruments x steps), preview audio,
import MIDI files into a library, and export patterns as MIDI.
"""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import os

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
from audio_preview import render_preview_audio, AudioPlayer, set_kit, get_kit_names
from humanizer import create_humanizer, apply_humanization_to_pattern, VELOCITY

DRUM_CHANNEL = 9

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

NOTE_LABELS_UI = {
    "kick":     "Kick",
    "snare":    "Snare",
    "hihat":    "Hat",
    "ride":     "Ride",
    "crash":    "Crash",
    "tom_high": "Tom Hi",
    "tom_mid":  "Tom Mid",
    "tom_low":  "Tom Lo",
}

VELOCITY = {
    "kick":     100,
    "snare":    95,
    "hihat":    70,
    "ride":     75,
    "crash":    90,
    "tom_high": 95,
    "tom_mid":  95,
    "tom_low":  100,
}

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
        return CYCLE_ORDER[(i + 1) % len(CYCLE_ORDER)]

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
                    events.append((tick + NOTE_VALUES[dur], note_off_msg(DRUM_CHANNEL, NOTES[inst], 0)))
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
                    inst_events.append((tick, note_on_msg(DRUM_CHANNEL, NOTES[inst], vel)))
                    inst_events.append((tick + NOTE_VALUES[dur], note_off_msg(DRUM_CHANNEL, NOTES[inst], 0)))
            inst_events.sort(key=lambda e: e[0])
            by_inst[inst] = inst_events
        return by_inst


class DrumBeatApp:
    def __init__(self, root):
        self.root = root
        root.title("DrumBeat - Generatore Loop Batteria")
        root.geometry("820x680")

        self.library = load_library()
        self.pattern = Pattern(4, 4, "semicroma", BARS_DEFAULT)
        self.audio_player = AudioPlayer()
        
        # Humanizer state
        self.humanizer_style = "human"
        self.humanized_events = None
        self.preview_humanized = tk.BooleanVar(value=False)
        self.export_humanized = tk.BooleanVar(value=False)

        top = ttk.Frame(root)
        top.pack(pady=8, fill=tk.X, padx=10)

        ttk.Label(top, text="Libreria:").pack(side=tk.LEFT)
        self.lib_var = tk.StringVar(value="")
        self.lib_combo = ttk.Combobox(
            top, textvariable=self.lib_var,
            values=list(self.library.keys()), state="readonly", width=28,
        )
        self.lib_combo.pack(side=tk.LEFT, padx=5)
        self.lib_combo.bind("<<ComboboxSelected>>", self.on_library_select)
        ttk.Button(top, text="Importa MIDI...", command=self.import_midi).pack(side=tk.LEFT, padx=5)

        top2 = ttk.Frame(root)
        top2.pack(pady=4, fill=tk.X, padx=10)

        ttk.Label(top2, text="Time signature:").pack(side=tk.LEFT)
        self.ts_var = tk.StringVar(value="4/4")
        self.ts_combo = ttk.Combobox(
            top2, textvariable=self.ts_var,
            values=list(TIME_SIGNATURES.keys()), state="readonly", width=6,
        )
        self.ts_combo.pack(side=tk.LEFT, padx=5)
        self.ts_combo.bind("<<ComboboxSelected>>", self.on_ts_change)

        ttk.Label(top2, text="Subdivision:").pack(side=tk.LEFT, padx=(15, 0))
        self.sub_var = tk.StringVar(value="semicroma")
        self.sub_combo = ttk.Combobox(
            top2, textvariable=self.sub_var,
            values=["biscroma", "semicroma", "croma", "semiminima", "minima", "semibreve"],
            state="readonly", width=12,
        )
        self.sub_combo.pack(side=tk.LEFT, padx=5)
        self.sub_combo.bind("<<ComboboxSelected>>", self.on_sub_change)

        ttk.Label(top2, text="Battute:").pack(side=tk.LEFT, padx=(15, 0))
        self.bars_var = tk.IntVar(value=BARS_DEFAULT)
        ttk.Spinbox(top2, from_=1, to=32, textvariable=self.bars_var, width=5).pack(side=tk.LEFT, padx=5)

        ttk.Label(top2, text="BPM:").pack(side=tk.LEFT, padx=(15, 0))
        self.bpm_var = tk.IntVar(value=BPM_DEFAULT)
        ttk.Spinbox(top2, from_=40, to=300, textvariable=self.bpm_var, width=5).pack(side=tk.LEFT, padx=5)

        ttk.Label(top2, text="Kit:").pack(side=tk.LEFT, padx=(15, 0))
        self.kit_var = tk.StringVar(value="acoustic")
        self.kit_combo = ttk.Combobox(
            top2, textvariable=self.kit_var,
            values=get_kit_names(), state="readonly", width=14,
        )
        self.kit_combo.pack(side=tk.LEFT, padx=5)
        self.kit_combo.bind("<<ComboboxSelected>>", self.on_kit_change)

        # Humanizer controls frame
        humanizer_frame = ttk.Frame(root)
        humanizer_frame.pack(pady=4, fill=tk.X, padx=10)
        
        ttk.Label(humanizer_frame, text="Humanize:").pack(side=tk.LEFT)
        self.humanize_style_var = tk.StringVar(value="human")
        self.humanize_style_combo = ttk.Combobox(
            humanizer_frame, textvariable=self.humanize_style_var,
            values=["none", "tight", "human", "loose", "dilla", "hiphop", "jazz", "funk", "afrobeat"],
            state="readonly", width=12,
        )
        self.humanize_style_combo.pack(side=tk.LEFT, padx=5)
        self.humanize_style_combo.bind("<<ComboboxSelected>>", self.on_humanize_style_change)
        
        ttk.Button(humanizer_frame, text="Apply Humanize", command=self.apply_humanize).pack(side=tk.LEFT, padx=5)
        
        ttk.Checkbutton(humanizer_frame, text="Preview humanizzato", variable=self.preview_humanized, command=self.update_preview).pack(side=tk.LEFT, padx=10)
        ttk.Checkbutton(humanizer_frame, text="Export MIDI humanizzato", variable=self.export_humanized).pack(side=tk.LEFT, padx=5)

        self.grid_frame = ttk.Frame(root)
        self.grid_frame.pack(pady=10, fill=tk.BOTH, expand=True, padx=10)

        self.preview = tk.Text(root, height=10, width=90, font=("Consolas", 10))
        self.preview.pack(pady=8, padx=10, fill=tk.X)

        btn = ttk.Frame(root)
        btn.pack(pady=12)
        ttk.Button(btn, text="Ridisegna griglia", command=self.rebuild_grid).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn, text="Salva MIDI...", command=self.save_midi).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn, text="Play anteprima", command=self.play_preview).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn, text="Stop", command=self.stop_preview).pack(side=tk.LEFT, padx=5)

        self.buttons = {}
        self.rebuild_grid()
        self.update_preview()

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

    def import_midi(self):
        path = filedialog.askopenfilename(
            filetypes=[("MIDI file", "*.mid")],
            title="Importa un ritmo MIDI nella libreria",
        )
        if not path:
            return
        key = import_midi_file(path, self.library)
        if not key:
            messagebox.showwarning("DrumBeat", "Nessuna nota di batteria trovata nel file.")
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
            ttk.Label(row, text=NOTE_LABELS_UI[inst], width=10, anchor=tk.E).pack(side=tk.LEFT)
            for idx in range(total):
                val = self.pattern.grid[inst][idx]
                vel = self.pattern.vel[inst][idx]
                txt = NOTE_LABELS[val] if val else "."
                bg = NOTE_COLORS.get(val, "#ffffff")
                if val and vel is not None and vel < GHOST_THRESHOLD:
                    fg = "#9e9e9e"
                else:
                    fg = "#000000" if val else "#888888"
                b = tk.Button(
                    row, text=txt, width=3, bg=bg, fg=fg,
                    relief=tk.RAISED if val else tk.FLAT,
                    command=lambda i=inst, ix=idx: self.toggle_cell(i, ix),
                )
                b.pack(side=tk.LEFT, padx=0.5)
                self.buttons[(inst, idx)] = b
            if self.pattern.bars > 1:
                ttk.Label(row, text="|", width=2).pack(side=tk.LEFT, padx=4)

    def toggle_cell(self, inst, idx):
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
            fg = "#9e9e9e" if (vel is not None and vel < GHOST_THRESHOLD) else "#000000"
            b.config(text=NOTE_LABELS[val], bg=NOTE_COLORS[val], fg=fg, relief=tk.RAISED)

    def update_preview(self):
        num, den = TIME_SIGNATURES[self.ts_var.get()]
        self.preview.delete("1.0", tk.END)
        lines = []
        for inst in NOTES:
            parts = []
            for idx in range(self.pattern.spb * self.pattern.bars):
                val = self.pattern.grid[inst][idx]
                if not val:
                    parts.append("·")
                    continue
                vel = self.pattern.vel[inst][idx]
                lab = NOTE_LABELS[val]
                if vel is not None and vel < GHOST_THRESHOLD:
                    lab = lab.lower()
                parts.append(lab)
            grouped = " ".join("".join(parts[i:i + self.pattern.spb]) for i in range(0, len(parts), self.pattern.spb))
            lines.append(f"{NOTE_LABELS_UI[inst]:7} {grouped}")
        self.preview.insert(tk.END, "\n".join(lines))
        self.preview.insert(tk.END, f"\n\n{num}/{den}  subdivision={self.pattern.subdivision}  bars={self.pattern.bars}  BPM={self.bpm_var.get()}  (ghost = minuscolo)")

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
            path = render_preview_audio(self.pattern, bpm)
            self.audio_player.play(path)
        except Exception as exc:
            messagebox.showerror("Errore anteprima", f"Impossibile riprodurre l'anteprima:\n{exc}")

    def stop_preview(self):
        self.audio_player.stop()

    def save_midi(self):
        bpm = self.bpm_var.get()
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
        save_midi(path, bpm, self.pattern.num, self.pattern.den, instrument_events, PPQN, format_type=0)
        messagebox.showinfo("DrumBeat", f"File salvato: {path}")


if __name__ == "__main__":
    root = tk.Tk()
    app = DrumBeatApp(root)
    root.mainloop()