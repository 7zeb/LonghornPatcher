"""Path resolution and workspace directory management for LonghornPatcher."""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path


def get_app_root() -> Path:
    """Return the application root directory.

    When bundled as a PyInstaller executable (``sys.frozen``), returns the
    directory containing the ``.exe`` so ``acpi.sys``, ``input-isos/``,
    ``output-isos/``, ``drivers/``, and ``resources/`` sit right beside it.
    Otherwise returns the repository root (parent of ``longhorn_patcher``).
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_bundled_data_root() -> Path:
    """Return PyInstaller's internal ``_MEIPASS`` dir when frozen, else app root."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return get_app_root()


def _find_windows_tool(exe_name: str, extra_dirs: list[Path] | None = None) -> Path | None:
    """Locate an executable in ``extra_dirs``, ``PATH``, or Windows ``System32``."""
    if extra_dirs:
        for directory in extra_dirs:
            candidate = directory / exe_name
            if candidate.is_file():
                return candidate

    found = shutil.which(exe_name)
    if found:
        return Path(found)

    system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    for subdir in ("System32", "SysWOW64", "Sysnative"):
        candidate = system_root / subdir / exe_name
        if candidate.is_file():
            return candidate
    return None


@dataclass(frozen=True)
class ProjectPaths:
    """Resolved paths matching the LonghornPatcher directory layout."""

    root: Path
    acpi_sys: Path
    input_isos: Path
    output_isos: Path
    drivers: Path
    drivers_ahci: Path
    drivers_chipset: Path
    resources: Path
    resources_gui: Path
    resources_temp: Path
    seven_zip: Path
    seven_zip_dll: Path
    oscdimg: Path
    boot_bin: Path
    wimlib_imagex: Path | None
    dism: Path | None
    makecab: Path | None
    expand: Path | None
    reg_exe: Path | None

    @classmethod
    def discover(cls, root: Path | None = None) -> "ProjectPaths":
        """Discover all project folders and tool executables from *root*."""
        base = (root or get_app_root()).resolve()
        resources = base / "resources"
        search_dirs = [resources, base]

        wimlib = _find_windows_tool("wimlib-imagex.exe", search_dirs)
        dism = _find_windows_tool("dism.exe", search_dirs)
        makecab = _find_windows_tool("makecab.exe", search_dirs)
        expand = _find_windows_tool("expand.exe", search_dirs)
        reg_exe = _find_windows_tool("reg.exe", search_dirs)

        return cls(
            root=base,
            acpi_sys=base / "acpi.sys",
            input_isos=base / "input-isos",
            output_isos=base / "output-isos",
            drivers=base / "drivers",
            drivers_ahci=base / "drivers" / "ahci",
            drivers_chipset=base / "drivers" / "chipset",
            resources=resources,
            resources_gui=resources / "gui",
            resources_temp=resources / "temp",
            seven_zip=resources / "7z.exe",
            seven_zip_dll=resources / "7z.dll",
            oscdimg=resources / "oscdimg.exe",
            boot_bin=resources / "boot.bin",
            wimlib_imagex=wimlib,
            dism=dism,
            makecab=makecab,
            expand=expand,
            reg_exe=reg_exe,
        )

    def ensure_directories(self) -> None:
        """Create standard LonghornPatcher folders if they do not exist."""
        for folder in (
            self.input_isos,
            self.output_isos,
            self.drivers_ahci,
            self.drivers_chipset,
            self.resources,
            self.resources_gui,
            self.resources_temp,
        ):
            folder.mkdir(parents=True, exist_ok=True)

    def wipe_temp(self) -> None:
        """Remove all extracted scratch files from ``resources/temp/``."""
        if not self.resources_temp.exists():
            self.resources_temp.mkdir(parents=True, exist_ok=True)
            return

        for entry in self.resources_temp.iterdir():
            if entry.name == ".gitkeep":
                continue
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                try:
                    entry.unlink()
                except OSError:
                    pass

    def list_input_isos(self) -> list[Path]:
        """Return sorted ``.iso`` files inside ``input-isos/``."""
        if not self.input_isos.is_dir():
            return []
        return sorted(
            (p for p in self.input_isos.iterdir() if p.is_file() and p.suffix.lower() == ".iso"),
            key=lambda p: p.name.lower(),
        )

    def validate_required_tools(self) -> list[str]:
        """Return human-readable error strings for missing required binaries."""
        errors: list[str] = []
        if not self.seven_zip.is_file():
            errors.append(f"Missing 7z.exe at {self.seven_zip}")
        if not self.oscdimg.is_file():
            errors.append(f"Missing oscdimg.exe at {self.oscdimg}")
        return errors
