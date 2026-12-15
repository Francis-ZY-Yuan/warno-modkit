"""Whether the stock data an Operation's checks and build read is configured here."""
from __future__ import annotations

from modkit.core import paths


def setup_problem() -> str | None:
    """Why the gates and the pictures cannot be read here, or None when the extraction and the install are there."""
    try:
        for root, what in ((paths.extracted_root(), "stock extraction"), (paths.game_dir(), "WARNO game")):
            if not root.is_dir():
                return f"The {what} folder that is configured does not exist. Run the warno-setup skill."
    except paths.NotConfigured as exc:
        return str(exc)
    return None
