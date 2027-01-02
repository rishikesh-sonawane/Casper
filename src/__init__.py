"""Casper."""

import os

# onnxruntime sends usage data to Microsoft by default, and on macOS that uploader can abort the
# process at exit (microsoft/onnxruntime#33251). Must be set before it is first imported.
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
