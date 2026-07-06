Scaffold a new ClipForge pipeline stage following the established conventions.

Ask the user (if not already stated in $ARGUMENTS):
1. Stage number — where does it run in the pipeline (between which existing stages)?
2. Stage name — short snake_case name (e.g. `thumbnail`, `subtitles`, `upload`)
3. What it does — one sentence
4. Input — which existing model(s) does it receive? (SourceVideo, Transcript, ClipCandidate, RenderedClip, ClipBundle, or a new model)
5. Output — what model does it return? (existing or new)
6. Is it cacheable? (does it produce a file that can be skipped if it exists?)

Then create or modify the following files. Show a full diff before writing anything, and ask for confirmation.

**`src/clipforge/pipeline/{name}.py`** — follow this exact structure:
```python
"""Stage N — {one-line description}.

{fuller explanation of what it does and why}
"""
from __future__ import annotations

import logging
from pathlib import Path

from clipforge.config import Settings
from clipforge.models import InputModel, OutputModel

log = logging.getLogger(__name__)


def {name}(
    input: InputModel,
    settings: Settings,
) -> OutputModel:
    """Stage N — {description}.

    Caches output to data/work/{slug}_{name}.{ext}.
    """
    slug = f"{input.source_id}_{...}"  # adapt as needed
    out_path = settings.work_dir / f"{slug}_{name}.mp4"  # adapt extension

    if out_path.exists():
        log.info("  {name} cache hit: %s", out_path.name)
        return OutputModel(path=out_path, ...)

    settings.work_dir.mkdir(parents=True, exist_ok=True)
    log.info("{Name}: %s → %s", input, out_path.name)

    # ... implementation ...

    log.info("  → %s (%.1f MB)", out_path.name, out_path.stat().st_size / 1_048_576)
    return OutputModel(path=out_path, ...)
```

Rules to enforce:
- Use `run_ffmpeg()` from `clipforge.ffmpeg` for any ffmpeg calls — never `subprocess.run` directly
- Never instantiate Settings at module level
- Always check cache before doing work
- Log with `log = logging.getLogger(__name__)`

**`src/clipforge/models.py`** — add any new Pydantic models needed.

**`src/clipforge/cli.py`** — add a `@app.command()` for the new stage. Load Settings lazily inside the function body (see existing commands for the pattern).

**`src/clipforge/pipeline/orchestrator.py`** — insert the stage call in the correct position.

After writing all files, show a brief summary of what was created and what the CLI command looks like.
