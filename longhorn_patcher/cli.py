"""Command-line interface for LonghornPatcher."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .patcher import LonghornPatcherEngine, PatchOptions
from .paths import ProjectPaths
from .textmode_inf import find_inf_directories, is_textmode_driver_present
from .tools import CancelledError, ToolExecutionError, is_admin


def _print_banner() -> None:
    print("=" * 64)
    print(f"  LonghornPatcher CLI v{__version__}  (ACPI + AHCI + Chipset ISO Patcher)")
    print("=" * 64)


def _print_status(paths: ProjectPaths) -> None:
    print(f"Root directory : {paths.root}")
    print(f"Admin elevated : {'Yes' if is_admin() else 'No (DISM WIM servicing needs Admin)'}")
    print(
        f"acpi.sys       : {'FOUND' if paths.acpi_sys.is_file() else 'MISSING'} ({paths.acpi_sys})"
    )

    ahci_present = is_textmode_driver_present(paths.drivers_ahci)
    ahci_oems = list(paths.drivers_ahci.rglob("txtsetup.oem")) if paths.drivers_ahci.is_dir() else []
    print(
        f"drivers/ahci   : {'READY' if ahci_present else 'EMPTY'} "
        f"(txtsetup.oem: {len(ahci_oems)}, inf dirs: {len(find_inf_directories(paths.drivers_ahci))})"
    )

    chipset_dirs = find_inf_directories(paths.drivers_chipset)
    print(f"drivers/chipset: {'READY' if chipset_dirs else 'EMPTY'} ({len(chipset_dirs)} .inf folder(s))")

    print("\nTools in resources/ & Windows:")
    print(f"  7z.exe        : {'OK' if paths.seven_zip.is_file() else 'MISSING'} ({paths.seven_zip})")
    print(f"  7z.dll        : {'OK' if paths.seven_zip_dll.is_file() else 'MISSING'} ({paths.seven_zip_dll})")
    print(f"  oscdimg.exe   : {'OK' if paths.oscdimg.is_file() else 'MISSING'} ({paths.oscdimg})")
    print(f"  boot.bin      : {'OK' if paths.boot_bin.is_file() else 'OPTIONAL/MISSING'} ({paths.boot_bin})")
    print(f"  wimlib-imagex : {paths.wimlib_imagex or 'Not found (optional)'}")
    print(f"  dism.exe      : {paths.dism or 'Not found'}")
    print(f"  makecab.exe   : {paths.makecab or 'Not found'}")

    isos = paths.list_input_isos()
    print(f"\nInput ISOs ({len(isos)} found in {paths.input_isos}):")
    if not isos:
        print("  (none - place unpatched Longhorn .iso files in input-isos/)")
    for iso in isos:
        size_mb = iso.stat().st_size / (1024 * 1024)
        print(f"  - {iso.name} ({size_mb:,.1f} MB)")


def _resolve_target_isos(paths: ProjectPaths, requested: list[str] | None) -> list[Path]:
    if not requested:
        return paths.list_input_isos()

    resolved: list[Path] = []
    for item in requested:
        candidate = Path(item)
        if candidate.is_file():
            resolved.append(candidate.resolve())
            continue
        in_input = paths.input_isos / item
        if in_input.is_file():
            resolved.append(in_input.resolve())
            continue
        raise FileNotFoundError(f"ISO not found: {item} (checked directly and in {paths.input_isos})")
    return resolved


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="LonghornPatcherCLI",
        description="Patch Windows Longhorn ISOs with modified acpi.sys, AHCI, and chipset drivers.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Override LonghornPatcher root directory (defaults to executable/repo root).",
    )
    parser.add_argument(
        "-l",
        "--list",
        action="store_true",
        help="Show detected ISOs, drivers, acpi.sys, and tool availability, then exit.",
    )
    parser.add_argument(
        "-i",
        "--iso",
        action="append",
        dest="isos",
        metavar="PATH_OR_NAME",
        help="Specific ISO path or filename in input-isos/ (repeatable). Defaults to all ISOs in input-isos/.",
    )
    parser.add_argument(
        "--no-acpi",
        action="store_true",
        help="Skip patching root acpi.sys into the ISO.",
    )
    parser.add_argument(
        "--no-ahci",
        action="store_true",
        help="Skip injecting drivers/ahci/ text-mode SATA/RAID drivers.",
    )
    parser.add_argument(
        "--no-chipset",
        action="store_true",
        help="Skip injecting drivers/chipset/ PnP drivers.",
    )
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Keep extracted files in resources/temp/ after completion.",
    )
    parser.add_argument(
        "--clean-temp",
        action="store_true",
        help="Wipe resources/temp/ and exit.",
    )
    parser.add_argument(
        "--suffix",
        default="_patched",
        help="Filename suffix for rebuilt ISOs in output-isos/ (default: _patched).",
    )
    parser.add_argument(
        "--label",
        default=None,
        help="Custom ISO volume label (defaults to original ISO volume label).",
    )
    parser.add_argument(
        "--wim-index",
        action="append",
        type=int,
        dest="wim_indexes",
        help="Specific WIM image index to patch (repeatable). Defaults to all indexes.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    paths = ProjectPaths.discover(args.root)
    paths.ensure_directories()

    _print_banner()

    if args.clean_temp:
        paths.wipe_temp()
        print(f"Wiped temporary scratch folder: {paths.resources_temp}")
        return 0

    if args.list:
        _print_status(paths)
        return 0

    options = PatchOptions(
        patch_acpi=not args.no_acpi,
        inject_ahci=not args.no_ahci,
        inject_chipset=not args.no_chipset,
        wipe_temp=not args.keep_temp,
        output_suffix=args.suffix,
        volume_label=args.label,
        wim_indexes=args.wim_indexes,
    )

    engine = LonghornPatcherEngine(paths)
    env_errors = engine.validate_environment(options)
    if env_errors:
        print("\n[ERROR] Missing required resources:")
        for err in env_errors:
            print(f"  * {err}")
        print("\nRun with --list to inspect folder paths and requirements.")
        return 2

    try:
        targets = _resolve_target_isos(paths, args.isos)
    except FileNotFoundError as exc:
        print(f"\n[ERROR] {exc}")
        return 2

    if not targets:
        print(f"\n[INFO] No .iso files found in {paths.input_isos}")
        print("Drop one or more Longhorn ISOs into input-isos/ or pass --iso <path>.")
        return 1

    print(f"\nQueued {len(targets)} ISO(s) for patching:")
    for idx, iso in enumerate(targets, start=1):
        print(f"  {idx}. {iso.name}")

    failures = 0
    for idx, iso in enumerate(targets, start=1):
        print(f"\n--- [{idx}/{len(targets)}] Patching {iso.name} ---")
        try:
            result = engine.patch_iso(
                iso,
                options,
                log=lambda line: print(f"  {line}"),
                progress=lambda pct, msg: print(f"  [{pct:3d}%] {msg}"),
            )
            print(f"\n[SUCCESS] Output: {result.output_iso}")
            print(f"          Layout: {result.layout.label}")
            print(f"          ACPI targets: {len(result.acpi_patched_targets)}")
            print(f"          AHCI entries: {result.ahci_drivers_injected}")
            print(f"          Chipset sets: {result.chipset_drivers_injected}")
            if result.warnings:
                print("          Warnings:")
                for w in result.warnings:
                    print(f"            - {w}")
        except CancelledError:
            print("\n[CANCELLED] Patching aborted.")
            return 130
        except (ToolExecutionError, OSError) as exc:
            failures += 1
            print(f"\n[FAILED] {iso.name}: {exc}")

    print("\nAll queued tasks finished.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
