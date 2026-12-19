"""Session persistence for Stellar Text.

Sublime-style "hot exit": the state of all open tabs — including unsaved
buffers — is written to a JSON file periodically and on exit, and restored
when the editor starts again. Quitting never prompts to discard changes,
because they are persisted here.
"""

import json
import os
import tempfile

APP_ID = "stellar-text"
# Version 2 lets tab entries carry a "pane" index (which side of a split
# window the tab lives in); version-1 files are flat single-pane sessions
# and still load unchanged (the version field is informational — load()
# never checked it, and still doesn't).
SESSION_VERSION = 2


def default_session_path() -> str:
    """Where the session file lives (XDG data home, overridable for tests)."""
    override = os.environ.get("STELLAR_SESSION_FILE")
    if override:
        return os.path.expanduser(override)
    data_home = os.environ.get("XDG_DATA_HOME") or \
        os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(data_home, APP_ID, "session.json")


class SessionStore:
    """Reads and writes the editor session file."""

    def __init__(self, path: str = None):
        self.path = path or default_session_path()

    def save(self, state: dict) -> bool:
        """Atomically write the session state. Returns False on failure."""
        payload = {"version": SESSION_VERSION, **state}
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            # Write to a temp file in the same directory, then rename, so a
            # crash mid-write can never leave a truncated session behind.
            fd, tmp_path = tempfile.mkstemp(
                dir=os.path.dirname(self.path), prefix=".session-",
                suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(payload, f)
                os.replace(tmp_path, self.path)
            except BaseException:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise
            return True
        except OSError:
            # A failing session save must never take the editor down.
            return False

    def load(self) -> dict:
        """Return the saved state, or None if there is no valid session."""
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                state = json.load(f)
        except (OSError, ValueError):
            return None
        if not isinstance(state, dict) or not isinstance(state.get("tabs"), list):
            return None
        return state

    def clear(self) -> None:
        try:
            os.unlink(self.path)
        except OSError:
            pass