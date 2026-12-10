"""Auraloom Streaming Engine - contract package (Stage 3, Wave 1 B).

NOT production-integrated yet. Nothing in the product imports this package;
the first pass defines and freezes the interfaces (I-01..I-03) and contract
types only. See ``Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md``.

The package is numpy-only so both hosts can import it:

* GUI host  - PySide6 process; must never import torch/TTS/transformers.
* Engine host - ``tools/live_translate.py`` child process with the models.

Backend adapters (model-specific code) will live under
``auraloom_stream.backends`` in the engine host only, in a later phase.
"""

__all__: list[str] = []
