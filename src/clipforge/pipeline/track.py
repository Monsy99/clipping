from clipforge.config import Settings
from clipforge.models import ClipBundle


def track(bundle: ClipBundle, settings: Settings) -> None:
    """Stage 9 — persist the bundle to SQLite for tracking views and earnings.

    Creates the database and schema on first run (idempotent).
    Inserts one PostRecord row per platform entry in bundle.metadata.
    """
    raise NotImplementedError("track: not yet implemented — coming in Prompt 08")
