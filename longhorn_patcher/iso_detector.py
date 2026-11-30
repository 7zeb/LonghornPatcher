"""ISO structure detection and boot-sector discovery for Windows Longhorn builds."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class IsoLayout(str, Enum):
    """Detected Windows / Longhorn installation media layout."""

    CLASSIC_I386 = "classic_i386"
    LONGHORN_M6_M7 = "longhorn_m6_m7"
    VISTA_WIM = "vista_wim"
    UNKNOWN = "unknown"

    @property
    def label(self) -> str:
        labels = {
            IsoLayout.CLASSIC_I386: "Classic I386 Setup (M3-M5 / XP-2003)",
            IsoLayout.LONGHORN_M6_M7: "Longhorn M6/M7 Hybrid (I386 + SOURCES/INSTALL.WIM)",
            IsoLayout.VISTA_WIM: "Post-Reset WIM Setup (BOOT.WIM + INSTALL.WIM)",
            IsoLayout.UNKNOWN: "Unknown ISO Layout",
        }
        return labels[self]


@dataclass(frozen=True)
class DetectedIsoInfo:
    """Metadata discovered inside an extracted ISO directory."""

    layout: IsoLayout
    i386_dir: Path | None
    amd64_dir: Path | None
    sources_dir: Path | None
    install_wim: Path | None
    boot_wim: Path | None
    boot_sector: Path | None
    is_extracted_boot_sector: bool
    has_txtsetup_sif: bool
    has_dosnet_inf: bool
    winpe_drivers_dir: Path | None


def _find_case_insensitive_child(parent: Path, name: str, *, is_dir: bool) -> Path | None:
    """Return a child matching *name* case-insensitively, or None."""
    if not parent.is_dir():
        return None
    target = name.lower()
    for entry in parent.iterdir():
        if entry.name.lower() == target:
            if is_dir and entry.is_dir():
                return entry
            if not is_dir and entry.is_file():
                return entry
    return None


def find_case_insensitive_path(base: Path, *parts: str) -> Path | None:
    """Resolve a multi-segment path case-insensitively under *base*."""
    current = base
    for index, part in enumerate(parts):
        is_last = index == len(parts) - 1
        if not current.is_dir():
            return None
        target = part.lower()
        matched: Path | None = None
        for entry in current.iterdir():
            if entry.name.lower() == target:
                matched = entry
                break
        if matched is None:
            return None
        if not is_last and not matched.is_dir():
            return None
        current = matched
    return current


def detect_boot_sector(extracted_root: Path, fallback_boot_bin: Path | None = None) -> tuple[Path | None, bool]:
    """Locate the El Torito boot sector extracted from the ISO, or fallback ``boot.bin``.

    7-Zip extracts El Torito boot images into ``[BOOT]/Boot-NoEmul.img`` (or similar
    ``[BOOT]/*.img``). Vista/Longhorn 5048+ ISOs also ship ``boot/etfsboot.com``.
    Returns ``(path, is_from_iso)``.
    """
    boot_meta_dir = _find_case_insensitive_child(extracted_root, "[BOOT]", is_dir=True)
    if boot_meta_dir is not None:
        # Prefer explicit NoEmul image if multiple exist
        candidates = sorted(
            (p for p in boot_meta_dir.iterdir() if p.is_file()),
            key=lambda p: (0 if "noemul" in p.name.lower() else 1, p.name.lower()),
        )
        if candidates:
            return candidates[0], True

    etfsboot = find_case_insensitive_path(extracted_root, "boot", "etfsboot.com")
    if etfsboot is not None and etfsboot.is_file():
        return etfsboot, True

    if fallback_boot_bin is not None and fallback_boot_bin.is_file():
        return fallback_boot_bin, False

    return None, False


def detect_iso_layout(extracted_root: Path, fallback_boot_bin: Path | None = None) -> DetectedIsoInfo:
    """Inspect *extracted_root* and classify the Longhorn/Windows ISO layout."""
    i386_dir = _find_case_insensitive_child(extracted_root, "I386", is_dir=True)
    amd64_dir = _find_case_insensitive_child(extracted_root, "AMD64", is_dir=True)
    sources_dir = _find_case_insensitive_child(extracted_root, "SOURCES", is_dir=True)

    install_wim = (
        _find_case_insensitive_child(sources_dir, "INSTALL.WIM", is_dir=False)
        if sources_dir is not None
        else None
    )
    boot_wim = (
        _find_case_insensitive_child(sources_dir, "BOOT.WIM", is_dir=False)
        if sources_dir is not None
        else None
    )

    txtsetup_sif = (
        _find_case_insensitive_child(i386_dir, "TXTSETUP.SIF", is_dir=False)
        if i386_dir is not None
        else None
    )
    dosnet_inf = (
        _find_case_insensitive_child(i386_dir, "DOSNET.INF", is_dir=False)
        if i386_dir is not None
        else None
    )

    winpe_drivers_dir = (
        find_case_insensitive_path(i386_dir, "SYSTEM32", "DRIVERS")
        if i386_dir is not None
        else None
    )

    boot_sector, is_from_iso = detect_boot_sector(extracted_root, fallback_boot_bin)

    if i386_dir is not None and install_wim is not None:
        layout = IsoLayout.LONGHORN_M6_M7
    elif boot_wim is not None and install_wim is not None:
        layout = IsoLayout.VISTA_WIM
    elif i386_dir is not None and (txtsetup_sif is not None or dosnet_inf is not None):
        layout = IsoLayout.CLASSIC_I386
    elif i386_dir is not None:
        layout = IsoLayout.CLASSIC_I386
    elif install_wim is not None:
        layout = IsoLayout.VISTA_WIM
    else:
        layout = IsoLayout.UNKNOWN

    return DetectedIsoInfo(
        layout=layout,
        i386_dir=i386_dir,
        amd64_dir=amd64_dir,
        sources_dir=sources_dir,
        install_wim=install_wim,
        boot_wim=boot_wim,
        boot_sector=boot_sector,
        is_extracted_boot_sector=is_from_iso,
        has_txtsetup_sif=txtsetup_sif is not None,
        has_dosnet_inf=dosnet_inf is not None,
        winpe_drivers_dir=winpe_drivers_dir,
    )
