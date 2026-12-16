"""The steps back of a project: the colour of every face, the palette and the method before each change. They live in the
project's folder, so closing the app does not lose them."""

from __future__ import annotations

import json
import os
from collections import deque
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np

LIMIT = 20
State = tuple[np.ndarray, Optional[list[dict[str, Any]]], str]


class UndoStack:
    def __init__(self, folder: Optional[Path] = None, palette: Optional[Callable[[], tuple[list[dict[str, Any]], str]]] = None):
        self.folder = folder
        self._palette = palette
        self._memory: deque[State] = deque(maxlen=LIMIT)

    def _files(self) -> list[Path]:
        return sorted(self.folder.glob("*.npz")) if self.folder is not None and self.folder.is_dir() else []

    def __len__(self) -> int:
        return len(self._files()) if self.folder is not None else len(self._memory)

    def append(self, entry) -> None:
        """``entry``: the labels, or ``(labels, palette, method)``. Without a palette it keeps the one on disk now."""
        if not isinstance(entry, tuple):
            entry = (entry, *(self._palette() if self._palette else (None, "")))
        labels, palette, method = entry
        if self.folder is None:
            self._memory.append((labels, palette, method))
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        files = self._files()
        number = int(files[-1].stem) + 1 if files else 1
        staged = self.folder / f"{number:08d}.part"
        with open(staged, "wb") as fh:
            np.savez_compressed(fh, labels=labels, state=json.dumps({"palette": palette, "method": method}))
        os.replace(staged, self.folder / f"{number:08d}.npz")
        for old in files[: max(len(files) + 1 - LIMIT, 0)]:
            old.unlink(missing_ok=True)

    def pop(self) -> State:
        if self.folder is None:
            return self._memory.pop()
        path = self._files()[-1]
        with np.load(path) as z:
            state = json.loads(z["state"].item())
            out = z["labels"], state["palette"], state["method"]
        path.unlink()
        return out
