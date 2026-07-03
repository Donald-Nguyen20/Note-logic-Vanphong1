from __future__ import annotations

import shutil
from pathlib import Path
from typing import List

import PyInstaller.__main__


APP_NAME = "Notelogic"
ENTRY = "main.py"
ICON = "ico.ico"

ONEFILE = True
NOCONSOLE = True

BUNDLE_EXCEL = False
EXCEL_FILE = "Note_logic.xlsx"

# Exclude CHỈ đám nặng, KHÔNG động matplotlib/PIL lúc test cho ổn định
EXCLUDE_MODULES: List[str] = [
    # ML stack
    "torch", "torchvision", "torchaudio",
    "tensorflow", "keras",
    "transformers",
    "sklearn", "scikit_learn",
    "scipy",
    "numba", "llvmlite",
    "faiss", "faiss_cpu",

    # Jupyter stack
    "IPython", "jupyter", "notebook",
    "zmq", "pyzmq",
    "traitlets", "jedi", "parso", "pygments",

    # Tcl/Tk
    "tkinter", "_tkinter", "tcl", "tk",

    # Qt bindings khác
    "PyQt5", "PyQt6", "PySide2",

    # nếu không dùng
    "pygame",

    # test
    "pytest",
]


def clean_build_dirs() -> None:
    for d in ("build", "dist", f"{APP_NAME}.spec"):
        p = Path(d)
        if p.exists():
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            else:
                try:
                    p.unlink()
                except Exception:
                    pass


def build() -> None:
    args: List[str] = [
        "--clean",
        "--noconfirm",
        "--name", APP_NAME,
        "--icon", ICON,
    ]

    if ONEFILE:
        args.append("--onefile")
    if NOCONSOLE:
        args.append("--noconsole")

    # IMPORTANT: tạm để optimize=0 cho numpy ổn định khi test
    args += ["--optimize", "0"]

    # ===== numpy/pandas: ép collect đầy đủ để tránh lỗi multiarray/docstring =====
    args += ["--collect-all", "numpy"]
    args += ["--collect-all", "pandas"]

    # Một vài hidden-import hay thiếu khi onefile
    args += ["--hidden-import", "numpy.core._multiarray_umath"]
    args += ["--hidden-import", "numpy._core._multiarray_umath"]
    args += ["--hidden-import", "pandas._libs.tslibs.timedeltas"]

    for m in EXCLUDE_MODULES:
        args += ["--exclude-module", m]

    if BUNDLE_EXCEL:
        args += ["--add-data", f"{EXCEL_FILE};."]

    args.append(ENTRY)

    print("PyInstaller args:\n", " ".join(args))
    PyInstaller.__main__.run(args)


if __name__ == "__main__":
    clean_build_dirs()
    build()