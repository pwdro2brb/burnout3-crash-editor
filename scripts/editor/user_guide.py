"""The illustrated user guide (docs/user-guide.md). The Help buttons open it in the browser: the live
editor at its start, the disc window at the part about the tab that is open."""
from __future__ import annotations

import webbrowser

URL = "https://github.com/pwdro2brb/burnout3-crash-editor/blob/main/docs/user-guide.md"
DISC = "editing-levels-on-the-disc"
# Tab of the disc window -> anchor of the guide's heading about it (test_user_guide checks both sides).
DISC_TABS = {"Traffic waves": "traffic-waves", "Models": "models", "Goals, car and time": "goals-car-and-time",
             "Start and pickups": "start-and-pickups"}


def address(section: str = "") -> str:
    """The guide's web address, at ``section`` (the anchor of one of its headings) when given."""
    return f"{URL}#{section}" if section else URL


def open_guide(section: str = "") -> bool:
    """Open the guide in the default browser; False when no browser could be started."""
    try:
        return bool(webbrowser.open(address(section)))
    except (webbrowser.Error, OSError):
        return False
