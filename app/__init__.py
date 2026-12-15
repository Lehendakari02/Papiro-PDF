"""Papiro PDF: free, offline PDF reader, study tool, form filler and signer."""

APP_NAME = "Papiro PDF"
__version__ = "1.3.1"

try:
    # Written by packaging/build.py when a Windows build is created.
    from app._build_info import BUILD_LABEL
except ImportError:
    BUILD_LABEL = ""
