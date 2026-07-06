Run the complete ClipForge pipeline on a source video, stage by stage with checkpoints.

If a filename was provided in $ARGUMENTS use it; otherwise ask the user.

Run these stages in order. Show meaningful output after each before proceeding.

**Stage 1+2 — Transcribe**
Run: `clipforge transcribe {filename}`
(Uses cached transcript if already done — will be instant.)
Show: word count, duration, detected language, first 100 chars of transcript.

**Stage 3 — Select**
Run: `clipforge select {filename}`
(Uses cache if already done.)
Show: the selected candidates as a numbered table with score, time range, and hook.
Pause and ask: "Proceed with reframing all N clips? [y / n / enter numbers to skip some]"
If the user skips some, remove those candidates from the active set before continuing.

**Stage 4 — Reframe**
Run: `clipforge reframe {filename}`
Show progress per clip. This takes the longest (face tracking + encoding).

**Stage 5 — Caption**
Run: `clipforge caption {filename}`

**Stage 6 — Render**
Run: `clipforge render {filename}`
Show size of each rendered file.

**Stage 7+8 — Distribute**
Run: `clipforge distribute {filename}`
Show the bundle folders created.

**Done**
List the contents of data/out/bundles/ — folder names and their .mp4 files.
Ask: "Do you need to apply campaign copy to the post text files? If yes, share the campaign guidelines and I'll apply them."
