"""Core orchestration engine for LonghornPatcher."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .iso_detector import (
    DetectedIsoInfo,
    IsoLayout,
    detect_iso_layout,
    find_case_insensitive_path,
)
from .paths import ProjectPaths
from .textmode_inf import (
    find_file_case_insensitive,
    find_inf_directories,
    inject_ahci_into_dosnet_inf,
    inject_ahci_into_txtsetup_sif,
    is_textmode_driver_present,
    parse_txtsetup_oem,
    resolve_driver_file,
    update_winnt_sif_driver_paths,
)
from .tools import (
    CancelledError,
    LogCallback,
    ToolExecutionError,
    build_bootable_iso,
    compress_to_cab,
    dism_add_drivers,
    dism_mount_wim,
    dism_unmount_wim,
    extract_iso,
    get_iso_volume_label,
    get_wim_image_indexes,
    is_admin,
    wimlib_replace_file,
)

ProgressCallback = Callable[[int, str], None]


@dataclass
class PatchOptions:
    """Configuration options controlling a single or batch ISO patch run."""

    patch_acpi: bool = True
    inject_ahci: bool = True
    inject_chipset: bool = True
    wipe_temp: bool = True
    output_suffix: str = "_patched"
    volume_label: str | None = None
    wim_indexes: list[int] | None = None


@dataclass
class PatchResult:
    """Summary of a completed ISO patch job."""

    input_iso: Path
    output_iso: Path
    layout: IsoLayout
    acpi_patched_targets: list[str] = field(default_factory=list)
    ahci_drivers_injected: int = 0
    chipset_drivers_injected: int = 0
    warnings: list[str] = field(default_factory=list)
    elapsed_seconds: float = 0.0


class LonghornPatcherEngine:
    """Coordinates ISO extraction, ACPI patching, driver injection, and ISO rebuilding."""

    def __init__(self, paths: ProjectPaths | None = None) -> None:
        self.paths = paths or ProjectPaths.discover()

    def validate_environment(self, options: PatchOptions) -> list[str]:
        """Return blocking errors preventing patching from starting."""
        errors = self.paths.validate_required_tools()
        if options.patch_acpi and not self.paths.acpi_sys.is_file():
            errors.append(
                f"Patched acpi.sys not found in root folder: {self.paths.acpi_sys}"
            )
        return errors

    def patch_iso(
        self,
        iso_path: Path,
        options: PatchOptions | None = None,
        *,
        log: LogCallback | None = None,
        progress: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> PatchResult:
        """Patch a single *iso_path* and write the rebuilt ISO to ``output-isos/``."""
        opts = options or PatchOptions()
        start_time = time.monotonic()

        def emit(msg: str) -> None:
            if log is not None:
                log(msg)

        def step(pct: int, label: str) -> None:
            if progress is not None:
                progress(pct, label)

        def check_cancel() -> None:
            if cancel_event is not None and cancel_event.is_set():
                raise CancelledError("Operation cancelled by user.")

        self.paths.ensure_directories()
        errors = self.validate_environment(opts)
        if errors:
            raise ToolExecutionError("\n".join(errors))

        if not iso_path.is_file():
            raise FileNotFoundError(f"Input ISO not found: {iso_path}")

        job_id = f"job_{uuid.uuid4().hex[:8]}"
        job_dir = self.paths.resources_temp / job_id
        extract_dir = job_dir / "iso"
        mount_dir = job_dir / "wim_mount"

        suffix = opts.output_suffix if opts.output_suffix is not None else "_patched"
        output_iso = self.paths.output_isos / f"{iso_path.stem}{suffix}.iso"
        warnings: list[str] = []
        acpi_targets: list[str] = []
        ahci_count = 0
        chipset_count = 0

        try:
            step(5, "Preparing scratch workspace...")
            job_dir.mkdir(parents=True, exist_ok=True)
            extract_dir.mkdir(parents=True, exist_ok=True)

            volume_label = opts.volume_label or get_iso_volume_label(
                self.paths, iso_path, fallback=iso_path.stem
            )
            emit(f"[INFO] Input ISO: {iso_path.name} (Volume Label: {volume_label})")

            check_cancel()
            step(15, f"Extracting {iso_path.name} with 7z...")
            emit(f"[STEP] Extracting ISO to {extract_dir} ...")
            extract_iso(
                self.paths,
                iso_path,
                extract_dir,
                log=emit,
                cancel_event=cancel_event,
            )

            check_cancel()
            step(30, "Detecting Longhorn ISO layout...")
            iso_info = detect_iso_layout(extract_dir, fallback_boot_bin=self.paths.boot_bin)
            emit(f"[INFO] Detected layout: {iso_info.layout.label}")
            if iso_info.boot_sector:
                src_note = "extracted from ISO" if iso_info.is_extracted_boot_sector else "fallback boot.bin"
                emit(f"[INFO] Boot sector ({src_note}): {iso_info.boot_sector.name}")
            else:
                warnings.append("No El Torito boot sector found; rebuilt ISO may not boot.")
                emit("[WARN] No El Torito boot sector or resources/boot.bin found.")

            # 1. Patch acpi.sys on I386/WinPE structures
            if opts.patch_acpi:
                check_cancel()
                step(42, "Patching acpi.sys...")
                acpi_targets.extend(
                    self._patch_acpi_i386(iso_info, emit, cancel_event)
                )

            # 2. Inject AHCI / Text-mode drivers on I386
            if opts.inject_ahci:
                check_cancel()
                step(54, "Injecting AHCI / text-mode drivers...")
                if is_textmode_driver_present(self.paths.drivers_ahci):
                    ahci_count += self._inject_ahci_i386(
                        extract_dir, iso_info, warnings, emit, cancel_event
                    )
                else:
                    emit("[INFO] drivers/ahci/ is empty; skipping text-mode AHCI injection.")

            # 3. Inject PnP Chipset drivers via $OEM$ + WINNT.SIF on I386 / M6-M7
            chipset_dirs = find_inf_directories(self.paths.drivers_chipset) if opts.inject_chipset else []
            if opts.inject_chipset:
                check_cancel()
                step(64, "Staging chipset PnP drivers...")
                if chipset_dirs and iso_info.i386_dir is not None:
                    chipset_count += self._stage_chipset_oem(
                        extract_dir, iso_info, chipset_dirs, emit
                    )
                elif not chipset_dirs:
                    emit("[INFO] drivers/chipset/ has no .inf files; skipping chipset injection.")

            # 4. Patch WIM images (BOOT.WIM / INSTALL.WIM) if present
            wim_files: list[tuple[str, Path]] = []
            if iso_info.boot_wim is not None:
                wim_files.append(("BOOT.WIM", iso_info.boot_wim))
            if iso_info.install_wim is not None:
                wim_files.append(("INSTALL.WIM", iso_info.install_wim))

            if wim_files and (opts.patch_acpi or opts.inject_ahci or chipset_dirs):
                check_cancel()
                step(74, "Patching WIM image(s)...")
                wim_acpi, wim_ahci, wim_chipset = self._patch_wims(
                    wim_files=wim_files,
                    mount_dir=mount_dir,
                    options=opts,
                    chipset_dirs=chipset_dirs,
                    warnings=warnings,
                    log=emit,
                    cancel_event=cancel_event,
                )
                acpi_targets.extend(wim_acpi)
                ahci_count += wim_ahci
                chipset_count += wim_chipset

            # 5. Rebuild bootable ISO
            check_cancel()
            step(88, f"Rebuilding bootable ISO ({output_iso.name})...")
            emit(f"[STEP] Building bootable ISO -> {output_iso}")
            build_bootable_iso(
                self.paths,
                extract_dir,
                output_iso,
                boot_sector=iso_info.boot_sector,
                volume_label=volume_label,
                layout=iso_info.layout,
                log=emit,
                cancel_event=cancel_event,
            )

            step(98, "Cleaning temporary scratch files...")
            elapsed = time.monotonic() - start_time
            emit(f"[DONE] Created {output_iso} in {elapsed:.1f}s")
            return PatchResult(
                input_iso=iso_path,
                output_iso=output_iso,
                layout=iso_info.layout,
                acpi_patched_targets=acpi_targets,
                ahci_drivers_injected=ahci_count,
                chipset_drivers_injected=chipset_count,
                warnings=warnings,
                elapsed_seconds=elapsed,
            )
        finally:
            if opts.wipe_temp:
                self.paths.wipe_temp()
                step(100, "Complete (temp wiped)")
            else:
                step(100, "Complete (temp preserved)")

    def _patch_acpi_i386(
        self,
        iso_info: DetectedIsoInfo,
        log: LogCallback,
        cancel_event: threading.Event | None,
    ) -> list[str]:
        """Patch ``acpi.sys`` / ``ACPI.SY_`` inside ``I386/`` and WinPE driver paths."""
        patched: list[str] = []
        if iso_info.i386_dir is None:
            return patched

        i386 = iso_info.i386_dir
        src_acpi = self.paths.acpi_sys

        # Compressed I386\ACPI.SY_
        existing_sy_ = find_file_case_insensitive(i386, "ACPI.SY_")
        target_sy_ = existing_sy_ or (i386 / "ACPI.SY_")
        if existing_sy_ is not None or iso_info.has_txtsetup_sif:
            if self.paths.makecab is not None and self.paths.makecab.is_file():
                log(f"[ACPI] Compressing {src_acpi.name} -> {target_sy_.relative_to(i386.parent)}")
                compress_to_cab(
                    self.paths,
                    src_acpi,
                    target_sy_,
                    log=log,
                    cancel_event=cancel_event,
                )
                patched.append(str(target_sy_.relative_to(i386.parent)))
            else:
                # Fallback: copy uncompressed acpi.sys if makecab unavailable
                fallback_sys = find_file_case_insensitive(i386, "acpi.sys") or (i386 / "acpi.sys")
                shutil.copy2(src_acpi, fallback_sys)
                if existing_sy_ is not None:
                    existing_sy_.unlink()
                log("[WARN] makecab.exe unavailable; placed uncompressed acpi.sys in I386/")
                patched.append(str(fallback_sys.relative_to(i386.parent)))

        # Uncompressed I386\acpi.sys (if already present)
        existing_sys = find_file_case_insensitive(i386, "acpi.sys")
        if existing_sys is not None:
            shutil.copy2(src_acpi, existing_sys)
            log(f"[ACPI] Replaced {existing_sys.relative_to(i386.parent)}")
            patched.append(str(existing_sys.relative_to(i386.parent)))

        # Longhorn M6/M7 WinPE path: I386\SYSTEM32\DRIVERS\acpi.sys
        if iso_info.winpe_drivers_dir is not None:
            winpe_acpi = find_file_case_insensitive(iso_info.winpe_drivers_dir, "acpi.sys")
            if winpe_acpi is not None:
                shutil.copy2(src_acpi, winpe_acpi)
                rel = winpe_acpi.relative_to(i386.parent)
                log(f"[ACPI] Replaced WinPE driver {rel}")
                patched.append(str(rel))

        return patched

    def _inject_ahci_i386(
        self,
        extract_dir: Path,
        iso_info: DetectedIsoInfo,
        warnings: list[str],
        log: LogCallback,
        cancel_event: threading.Event | None,
    ) -> int:
        """Inject ``drivers/ahci/`` text-mode drivers into ``I386/`` & ``$OEM$/TEXTMODE/``."""
        if iso_info.i386_dir is None:
            return 0

        i386 = iso_info.i386_dir
        oem_files = sorted(self.paths.drivers_ahci.rglob("*txtsetup.oem"), key=lambda p: str(p).lower())
        # Case-insensitive fallback search
        if not oem_files:
            oem_files = sorted(
                (p for p in self.paths.drivers_ahci.rglob("*") if p.is_file() and p.name.lower() == "txtsetup.oem"),
                key=lambda p: str(p).lower(),
            )

        if not oem_files:
            warnings.append(
                "drivers/ahci/ has driver files but no txtsetup.oem; text-mode I386 injection skipped."
            )
            log("[WARN] No txtsetup.oem found in drivers/ahci/; skipping text-mode SIF patching.")
            return 0

        all_entries = []
        for oem_path in oem_files:
            parsed = parse_txtsetup_oem(oem_path)
            log(f"[AHCI] Parsed {oem_path.name}: {len(parsed)} controller entry(ies)")
            all_entries.extend(parsed)

        if not all_entries:
            warnings.append("txtsetup.oem found in drivers/ahci/ contained no [SCSI] driver entries.")
            return 0

        # Copy driver files into I386/ (compressed .sy_ + uncompressed .inf/.cat) and WinPE drivers
        copied_sys: list[str] = []
        for entry in all_entries:
            for sys_name in entry.sys_files:
                src = resolve_driver_file(entry.source_dir, sys_name) or resolve_driver_file(
                    self.paths.drivers_ahci, sys_name
                )
                if src is None:
                    warnings.append(f"Referenced AHCI driver file not found: {sys_name}")
                    continue

                copied_sys.append(src.name)
                if self.paths.makecab is not None and self.paths.makecab.is_file():
                    cab_name = src.stem + ".sy_"
                    compress_to_cab(
                        self.paths,
                        src,
                        i386 / cab_name,
                        log=log,
                        cancel_event=cancel_event,
                    )
                else:
                    shutil.copy2(src, i386 / src.name)

                if iso_info.winpe_drivers_dir is not None:
                    shutil.copy2(src, iso_info.winpe_drivers_dir / src.name)

            for extra_name in entry.inf_files + entry.cat_files:
                src = resolve_driver_file(entry.source_dir, extra_name) or resolve_driver_file(
                    self.paths.drivers_ahci, extra_name
                )
                if src is not None:
                    shutil.copy2(src, i386 / src.name)
                    if iso_info.winpe_drivers_dir is not None:
                        winpe_inf = find_case_insensitive_path(i386, "INF")
                        if winpe_inf is not None and src.suffix.lower() == ".inf":
                            shutil.copy2(src, winpe_inf / src.name)

        # Stage raw AHCI folder in $OEM$/TEXTMODE as well
        textmode_dest = extract_dir / "$OEM$" / "TEXTMODE"
        textmode_dest.mkdir(parents=True, exist_ok=True)
        for item in self.paths.drivers_ahci.rglob("*"):
            if item.is_file() and item.name != ".gitkeep":
                shutil.copy2(item, textmode_dest / item.name)

        # Patch TXTSETUP.SIF and DOSNET.INF
        txtsetup_sif = find_file_case_insensitive(i386, "TXTSETUP.SIF")
        if txtsetup_sif is not None:
            injected = inject_ahci_into_txtsetup_sif(txtsetup_sif, all_entries)
            log(f"[AHCI] Updated {txtsetup_sif.name} with {injected} controller entry(ies)")

        dosnet_inf = find_file_case_insensitive(i386, "DOSNET.INF")
        if dosnet_inf is not None and copied_sys:
            inject_ahci_into_dosnet_inf(dosnet_inf, copied_sys)
            log(f"[AHCI] Updated {dosnet_inf.name} with {len(set(copied_sys))} driver file(s)")

        return len(all_entries)

    def _stage_chipset_oem(
        self,
        extract_dir: Path,
        iso_info: DetectedIsoInfo,
        chipset_dirs: list[Path],
        log: LogCallback,
    ) -> int:
        """Copy ``drivers/chipset/`` to ``$OEM$/$1/Drivers/Chipset`` and update ``WINNT.SIF``."""
        if iso_info.i386_dir is None:
            return 0

        oem_chipset_root = extract_dir / "$OEM$" / "$1" / "Drivers" / "Chipset"
        oem_chipset_root.mkdir(parents=True, exist_ok=True)

        pnp_paths: list[str] = []
        for inf_dir in chipset_dirs:
            rel = inf_dir.relative_to(self.paths.drivers_chipset)
            dest_dir = oem_chipset_root / rel if str(rel) != "." else oem_chipset_root
            dest_dir.mkdir(parents=True, exist_ok=True)
            for item in inf_dir.iterdir():
                if item.is_file() and item.name != ".gitkeep":
                    shutil.copy2(item, dest_dir / item.name)
            winnt_rel = Path("Drivers") / "Chipset"
            if str(rel) != ".":
                winnt_rel = winnt_rel / rel
            pnp_paths.append(str(winnt_rel).replace("/", "\\"))

        winnt_sif = find_file_case_insensitive(iso_info.i386_dir, "WINNT.SIF") or (
            iso_info.i386_dir / "WINNT.SIF"
        )
        update_winnt_sif_driver_paths(winnt_sif, pnp_paths)
        log(
            f"[CHIPSET] Staged {len(chipset_dirs)} driver folder(s) into $OEM$/$1/Drivers/Chipset "
            f"and updated {winnt_sif.name}"
        )
        return len(chipset_dirs)

    def _patch_wims(
        self,
        *,
        wim_files: list[tuple[str, Path]],
        mount_dir: Path,
        options: PatchOptions,
        chipset_dirs: list[Path],
        warnings: list[str],
        log: LogCallback,
        cancel_event: threading.Event | None,
    ) -> tuple[list[str], int, int]:
        """Patch ``BOOT.WIM`` / ``INSTALL.WIM`` via ``wimlib-imagex`` or ``dism.exe``."""
        acpi_targets: list[str] = []
        ahci_count = 0
        chipset_count = 0

        has_wimlib = self.paths.wimlib_imagex is not None and self.paths.wimlib_imagex.is_file()
        has_dism = self.paths.dism is not None and self.paths.dism.is_file()
        admin = is_admin()

        if not has_wimlib and (not has_dism or not admin):
            msg = (
                "WIM image(s) detected, but DISM WIM mounting requires Administrator privileges "
                "(or place wimlib-imagex.exe in resources/). Skipping WIM modifications."
            )
            warnings.append(msg)
            log(f"[WARN] {msg}")
            return acpi_targets, ahci_count, chipset_count

        ahci_has_infs = options.inject_ahci and bool(find_inf_directories(self.paths.drivers_ahci))
        chipset_has_infs = options.inject_chipset and bool(chipset_dirs)

        for wim_label, wim_path in wim_files:
            indexes = options.wim_indexes or get_wim_image_indexes(
                self.paths, wim_path, cancel_event=cancel_event
            )
            log(f"[WIM] Processing {wim_label} (indexes: {indexes})")

            for idx in indexes:
                if cancel_event is not None and cancel_event.is_set():
                    raise CancelledError("Operation cancelled by user.")

                # Fast path for acpi.sys only when wimlib is present and no INF driver injection needed
                if has_wimlib and not (has_dism and admin and (ahci_has_infs or chipset_has_infs)):
                    if options.patch_acpi:
                        ok = wimlib_replace_file(
                            self.paths,
                            wim_path,
                            idx,
                            self.paths.acpi_sys,
                            "Windows/System32/drivers/acpi.sys",
                            log=log,
                            cancel_event=cancel_event,
                        )
                        if ok:
                            target = f"{wim_label}[{idx}]:Windows/System32/drivers/acpi.sys"
                            acpi_targets.append(target)
                            log(f"[ACPI] Replaced {target} via wimlib-imagex")
                    continue

                # DISM mount path
                idx_mount = mount_dir / f"{wim_path.stem}_{idx}"
                if idx_mount.exists():
                    shutil.rmtree(idx_mount, ignore_errors=True)
                idx_mount.mkdir(parents=True, exist_ok=True)

                mounted = False
                commit = False
                try:
                    log(f"[WIM] Mounting {wim_label} index {idx}...")
                    dism_mount_wim(
                        self.paths,
                        wim_path,
                        idx,
                        idx_mount,
                        log=log,
                        cancel_event=cancel_event,
                    )
                    mounted = True

                    if options.patch_acpi:
                        replaced = self._replace_acpi_in_mounted_wim(idx_mount, wim_label, idx, log)
                        acpi_targets.extend(replaced)
                        if replaced:
                            commit = True

                    if ahci_has_infs:
                        if dism_add_drivers(
                            self.paths,
                            idx_mount,
                            self.paths.drivers_ahci,
                            log=log,
                            cancel_event=cancel_event,
                        ):
                            ahci_count += 1
                            commit = True
                            log(f"[AHCI] Injected AHCI drivers into {wim_label}[{idx}] via DISM")
                        else:
                            copied = self._fallback_copy_drivers_into_wim(
                                idx_mount, self.paths.drivers_ahci, "AHCI", log
                            )
                            if copied:
                                ahci_count += copied
                                commit = True

                    if chipset_has_infs and wim_label.upper() == "INSTALL.WIM":
                        if dism_add_drivers(
                            self.paths,
                            idx_mount,
                            self.paths.drivers_chipset,
                            log=log,
                            cancel_event=cancel_event,
                        ):
                            chipset_count += 1
                            commit = True
                            log(f"[CHIPSET] Injected chipset drivers into {wim_label}[{idx}] via DISM")
                        else:
                            copied = self._fallback_copy_drivers_into_wim(
                                idx_mount, self.paths.drivers_chipset, "Chipset", log
                            )
                            if copied:
                                chipset_count += copied
                                commit = True
                except ToolExecutionError as exc:
                    warnings.append(
                        f"Could not mount/service {wim_label}[{idx}] with DISM: {exc}"
                    )
                    log(f"[WARN] DISM failed on {wim_label}[{idx}]; skipping WIM index.")
                finally:
                    if mounted:
                        log(
                            f"[WIM] Unmounting {wim_label}[{idx}] "
                            f"({'Commit' if commit else 'Discard'})..."
                        )
                        dism_unmount_wim(self.paths, idx_mount, commit=commit, log=log)
                    shutil.rmtree(idx_mount, ignore_errors=True)

        return acpi_targets, ahci_count, chipset_count

    def _replace_acpi_in_mounted_wim(
        self,
        mount_dir: Path,
        wim_label: str,
        index: int,
        log: LogCallback,
    ) -> list[str]:
        """Replace ``Windows\\System32\\drivers\\acpi.sys`` inside a mounted WIM."""
        replaced: list[str] = []
        drivers_dir = find_case_insensitive_path(mount_dir, "Windows", "System32", "drivers")
        if drivers_dir is not None:
            target = find_file_case_insensitive(drivers_dir, "acpi.sys") or (drivers_dir / "acpi.sys")
            shutil.copy2(self.paths.acpi_sys, target)
            label = f"{wim_label}[{index}]:Windows/System32/drivers/acpi.sys"
            replaced.append(label)
            log(f"[ACPI] Replaced {label}")

        # Vista+ DriverStore acpi.inf_* copies if present
        file_repo = find_case_insensitive_path(
            mount_dir, "Windows", "System32", "DriverStore", "FileRepository"
        )
        if file_repo is not None:
            for folder in file_repo.iterdir():
                if folder.is_dir() and folder.name.lower().startswith("acpi.inf_"):
                    ds_acpi = find_file_case_insensitive(folder, "acpi.sys")
                    if ds_acpi is not None:
                        shutil.copy2(self.paths.acpi_sys, ds_acpi)
                        label = f"{wim_label}[{index}]:DriverStore/{folder.name}/acpi.sys"
                        replaced.append(label)
                        log(f"[ACPI] Replaced {label}")
        return replaced

    def _fallback_copy_drivers_into_wim(
        self,
        mount_dir: Path,
        source_root: Path,
        category: str,
        log: LogCallback,
    ) -> int:
        """Fallback for pre-Vista Longhorn M6/M7 WIMs where DISM /Add-Driver isn't supported.

        Copies ``.sys`` into ``Windows\\System32\\drivers`` (for AHCI) and all driver
        files into ``Windows\\Drivers\\<category>``, updating the offline ``SOFTWARE``
        registry hive ``DevicePath`` if ``reg.exe`` is available.
        """
        win_dir = find_case_insensitive_path(mount_dir, "Windows")
        if win_dir is None:
            return 0

        dest_base = win_dir / "Drivers" / category
        dest_base.mkdir(parents=True, exist_ok=True)
        sys_dir = find_case_insensitive_path(win_dir, "System32", "drivers")

        copied_folders: list[str] = []
        for inf_dir in find_inf_directories(source_root):
            rel = inf_dir.relative_to(source_root)
            dest = dest_base / rel if str(rel) != "." else dest_base
            dest.mkdir(parents=True, exist_ok=True)
            for item in inf_dir.iterdir():
                if item.is_file() and item.name != ".gitkeep":
                    shutil.copy2(item, dest / item.name)
                    if category == "AHCI" and item.suffix.lower() == ".sys" and sys_dir is not None:
                        shutil.copy2(item, sys_dir / item.name)
            rel_str = rf"%SystemRoot%\Drivers\{category}"
            if str(rel) != ".":
                rel_str = rf"{rel_str}\{rel}".replace("/", "\\")
            copied_folders.append(rel_str)

        if copied_folders and self.paths.reg_exe is not None:
            software_hive = find_case_insensitive_path(win_dir, "System32", "config", "SOFTWARE")
            if software_hive is not None:
                self._append_offline_device_path(software_hive, copied_folders, log)

        log(
            f"[{category.upper()}] Staged {len(copied_folders)} folder(s) into WIM "
            f"Windows\\Drivers\\{category} (M6/M7 fallback)"
        )
        return len(copied_folders)

    def _append_offline_device_path(
        self,
        software_hive: Path,
        new_paths: list[str],
        log: LogCallback,
    ) -> None:
        """Load offline SOFTWARE hive briefly to append driver paths to ``DevicePath``."""
        if self.paths.reg_exe is None:
            return
        temp_key = r"HKLM\LH_PATCH_TEMP_SW"
        reg = str(self.paths.reg_exe)
        creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0

        load_res = subprocess.run(
            [reg, "load", temp_key, str(software_hive)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=creationflags,
        )
        if load_res.returncode != 0:
            return

        try:
            cv_key = rf"{temp_key}\Microsoft\Windows\CurrentVersion"
            q_res = subprocess.run(
                [reg, "query", cv_key, "/v", "DevicePath"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=creationflags,
            )
            existing = r"%SystemRoot%\inf"
            for line in q_res.stdout.splitlines():
                if "DevicePath" in line and "REG_" in line:
                    parts = line.split(None, 2)
                    if len(parts) >= 3:
                        existing = parts[2].strip()
                        break

            existing_items = [p.strip() for p in existing.split(";") if p.strip()]
            merged = list(dict.fromkeys(existing_items + new_paths))
            subprocess.run(
                [reg, "add", cv_key, "/v", "DevicePath", "/t", "REG_EXPAND_SZ", "/d", ";".join(merged), "/f"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=creationflags,
            )
            log("[REG] Updated offline SOFTWARE\\...\\DevicePath")
        finally:
            subprocess.run(
                [reg, "unload", temp_key],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=creationflags,
            )
