"""Small environment check used by the one-click Windows launchers."""
import importlib.metadata
import sys
from pathlib import Path
import tkinter as tk

assert sys.version_info >= (3, 10) and sys.maxsize > 2**32
root = tk.Tk()
root.withdraw()
root.destroy()
if len(sys.argv) > 1 and sys.argv[1] == "dependencies":
    for line in Path(__file__).with_name("requirements.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, version = line.split("==")
        assert importlib.metadata.version(name) == version
