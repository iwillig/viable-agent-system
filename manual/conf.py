"""Sphinx configuration for the Viable Agent System user manual.

Authored in MyST Markdown (``myst_parser``); built with ``just manual``
into ``manual/build/html/``. Design documents stay in ``docs/`` (pandoc);
this manual is the user-facing surface and links into ``docs/`` for depth.
"""

from __future__ import annotations

project = "Viable Agent System"
author = "Ivan Willig"
copyright = "2026, Ivan Willig"
version = "0.1"
release = "0.1.0"

extensions = ["myst_parser"]

# The manual's root document.
root_doc = "index"

# Generated output is never committed (mirrors /docs/build/).
exclude_patterns = ["build"]

# Markdown links between manual pages become document references.
myst_linkify_fuzzy_links = False

html_title = "Viable Agent System — User Manual"
html_static_path: list[str] = []

# Fail loudly on broken references so the build stays honest.
nitpicky = False
report_missing_references = True