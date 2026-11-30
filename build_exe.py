"""Build standalone LonghornPatcher.exe (GUI) and LonghornPatcherCLI.exe (CLI) via PyInstaller."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _generate_ico(dest_ico: Path) -> Path | None:
    """Create a multi-size .ico from the Plex orb if PySide6 is available."""
    try:
        from PySide6.QtWidgets import QApplication
        from longhorn_patcher.gui.theme import create_longhorn_orb_pixmap

        _app = QApplication.instance() or QApplication([])
        pm = create_longhorn_orb_pixmap(128)
        dest_ico.parent.mkdir(parents=True, exist_ok=True)
        if pm.save(str(dest_ico), "ICO"):
            return dest_ico
    except Exception:
        pass
    return None


def build_executables(*, copy_to_root: bool = False) -> None:
    dist_dir = ROOT / "dist"
    work_dir = ROOT / "build" / "pyinstaller"
    spec_dir = ROOT / "build" / "specs"
    spec_dir.mkdir(parents=True, exist_ok=True)

    icon_path = ROOT / "resources" / "gui" / "icon.ico"
    if not icon_path.is_file():
        generated = _generate_ico(ROOT / "build" / "longhorn_orb.ico")
        if generated is not None:
            icon_path = generated

    icon_args = ["--icon", str(icon_path)] if icon_path.is_file() else []

    common = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(spec_dir),
    ]

    # 1. GUI executable: LonghornPatcher.exe
    gui_cmd = [
        *common,
        "--windowed",
        "--name",
        "LonghornPatcher",
        *icon_args,
        str(ROOT / "LonghornPatcher.py"),
    ]
    print("Building LonghornPatcher.exe (GUI)...")
    subprocess.run(gui_cmd, cwd=str(ROOT), check=True)

    # 2. CLI executable: LonghornPatcherCLI.exe (exclude Qt bloat for small CLI exe)
    cli_cmd = [
        *common,
        "--console",
        "--name",
        "LonghornPatcherCLI",
        "--exclude-module",
        "PySide6",
        "--exclude-module",
        "shiboken6",
        *icon_args,
        str(ROOT / "LonghornPatcherCLI.py"),
    ]
    print("Building LonghornPatcherCLI.exe (CLI)...")
    subprocess.run(cli_cmd, cwd=str(ROOT), check=True)

    if copy_to_root:
        for exe_name in ("LonghornPatcher.exe", "LonghornPatcherCLI.exe"):
            built = dist_dir / exe_name
            if built.is_file():
                shutil.copy2(built, ROOT / exe_name)
                print(f"Copied {exe_name} -> {ROOT / exe_name}")

    print(f"\nDone! Executables written to: {dist_dir}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build LonghornPatcher.exe and LonghornPatcherCLI.exe")
    parser.add_argument(
        "--copy-to-root",
        action="store_true",
        help="Copy built .exe files directly into the LonghornPatcher root folder.",
    )
    args = parser.parse_args()
    build_executables(copy_to_root=args.copy_to_root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
