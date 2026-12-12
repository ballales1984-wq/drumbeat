# DrumBeat - Generatore Loop Batteria

App standalone Python + Tkinter che genera loop di batteria pre-generati in formato MIDI, importabili in qualsiasi DAW (Reaper, Ableton, FL Studio, Logic, ecc.).

## Caratteristiche

- **Pattern reali**: libreria di partiture di batteria (Rock, Funk, Jazz, Reggae, Bossa Nova, Samba, Afro-Cuban 6/8, Metal, Blues Chicago/Texas, shuffle 12/8 e 6/8, boogie, jump blues, half-time, waltz 3/4 e train beat 2/4, ecc.)
- **Time signature**: 4/4, 6/8, 3/4, 2/4, 12/8
- **Durata note**: biscroma, semicroma, croma, semiminima, minima, semibreve
- **Strumenti**: Kick, Snare, Hi-hat, Ride, Crash, Tom Hi, Tom Mid, Tom Lo
- **Preascolto audio**: riproduzione sintetica del pattern prima dell'esportazione
- **Esportazione MIDI**: file `.mid` type 0 (unica traccia) con nome progressivo
- **Salvataggio/caricamento campioni JSON**

## Uso

```bash
python drumbeat_app.py
```

Oppure fai doppio click su `avvia_drumbeat.bat` (Windows).

## Struttura

- `drumbeat_app.py` — interfaccia grafica e logica principale
- `midi_writer.py` — scrittura file MIDI (tramite libreria `mido`)
- `audio_preview.py` — sintetizzatore audio per l'anteprima
- `drum_patterns.json` — libreria di pattern di batteria predefiniti
- `library.py`, `midi_reader.py` — gestione libreria e importazione MIDI
- `avvia_drumbeat.bat` — script di avvio Windows

## Requisiti

- Python 3.10+
- `mido` (per la scrittura MIDI)

```bash
pip install mido
```

## Sample Audio e Kit

I campioni WAV nella cartella `samples/` sono organizzati in 4 kit selezionabili dal menu **Kit**:

- **hard-trap** — 808 distorti, kick pesanti, snare croccanti (stile trap/drill)
- **bounce** — 808 round, kick stretti, clap snappy (stile West Coast)
- **soulful-vintage** — texture vinyl, kick/snare lo-fi (stile boom-bap/vintage)
- **acoustic** — kit acustico pulito (kick, snare, hihat, crash, ride)

I sample sono derivati dal repository [Boochi44/free-drum-samples](https://github.com/Boochi44/free-drum-samples), rilasciati sotto licenza CC0 1.0 (public domain). Puoi usarli, modificarli e ridistribuirli liberamente, anche per usi commerciali, senza attribuzione.

## Licenza

MIT
