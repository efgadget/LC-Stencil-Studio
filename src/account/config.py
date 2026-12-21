"""The Windows distribution connects only to the official Stencil portal."""
import os
import sys

PORTAL_URL = "https://stencil-studio-vp1k.onrender.com"


def portal_settings(requested=""):
    """Return (URL, locked). Developers may redirect source builds for testing."""
    if getattr(sys, "frozen", False):
        return PORTAL_URL, True
    configured = os.getenv("STENCIL_PORTAL_URL", "").strip()
    return configured or requested or PORTAL_URL, bool(configured)
