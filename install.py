#!/usr/bin/env python3
"""
Install this extension: the tickets skill. Only the skill directory is
installed; the `tickets` CLI (`tickets-cli`) keeps its own setup.
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor" / "extension-installer"))
import installer

CONFIG = {
    "name": "tickets",
    "entries": [
        {"kind": "skill", "source": "."},
    ],
}

raise SystemExit(installer.main(extension_root=Path(__file__).resolve().parent, config=CONFIG))
