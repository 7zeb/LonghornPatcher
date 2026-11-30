"""External and Windows built-in tool wrappers for LonghornPatcher."""

from __future__ import annotations

import ctypes
import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Callable

from .iso_detector import IsoLayout
from .paths import ProjectPaths

LogCallback = Callable[[str], None]


class ToolExecutionError(RuntimeError):
    """Raised when an external command fails."""


class CancelledError(RuntimeError):
    """Raised when a patching operation is cancelled by the user."""


def is_admin() -> bool:
    """Return True if the current Windows process has Administrator privileges."""
    if not hasattr(ctypes, "windll"):
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _run_process(
    cmd: list[str],
    *,
    log: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
    cwd: Path | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Execute *cmd*, streaming output lines to *log* and checking *cancel_event*."""
    creationflags = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        creationflags = subprocess.CREATE_NO_WINDOW

    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    )

    lines: list[str] = []
    assert proc.stdout is not None
    for raw_line in proc.stdout:
        if cancel_event is not None and cancel_event.is_set():
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            raise CancelledError("Operation cancelled by user.")
        line = raw_line.rstrip()
        if line:
            lines.append(line)
            if log is not None:
                log(line)

    returncode = proc.wait()
    if cancel_event is not None and cancel_event.is_set():
        raise CancelledError("Operation cancelled by user.")

    output = "\n".join(lines)
    if check and returncode != 0:
        raise ToolExecutionError(
            f"Command failed (exit {returncode}): {' '.join(cmd)}\n{output}"
        )

    return subprocess.CompletedProcess(cmd, returncode, stdout=output, stderr="")


def get_iso_volume_label(
    paths: ProjectPaths,
    iso_path: Path,
    *,
    fallback: str = "LONGHORN",
) -> str:
    """Attempt to read the ISO volume label via ``7z l -slt``; sanitize for oscdimg."""
    if not paths.seven_zip.is_file():
        return _sanitize_volume_label(fallback)

    try:
        res = _run_process([str(paths.seven_zip), "l", "-slt", str(iso_path)], check=False)
        for line in res.stdout.splitlines():
            if line.lower().startswith("volume name ="):
                label = line.split("=", 1)[1].strip()
                if label:
                    return _sanitize_volume_label(label)
    except Exception:
        pass
    return _sanitize_volume_label(fallback)


def _sanitize_volume_label(label: str) -> str:
    """Keep volume label valid for ISO9660/UDF ``oscdimg -l`` (<= 32 chars)."""
    cleaned = re.sub(r"[^A-Za-z0-9_\-]", "_", label).strip("_")
    if not cleaned:
        cleaned = "LONGHORN"
    return cleaned[:32]


def extract_iso(
    paths: ProjectPaths,
    iso_path: Path,
    dest_dir: Path,
    *,
    log: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Extract an ISO image into *dest_dir* using ``resources/7z.exe``."""
    if not paths.seven_zip.is_file():
        raise ToolExecutionError(f"7z.exe not found at {paths.seven_zip}")

    dest_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(paths.seven_zip),
        "x",
        "-y",
        f"-o{dest_dir}",
        str(iso_path),
    ]
    _run_process(cmd, log=log, cancel_event=cancel_event)


def extract_cab(
    paths: ProjectPaths,
    cab_path: Path,
    dest_dir: Path,
    *,
    log: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Extract a ``.cab`` archive into *dest_dir* using 7z.exe or expand.exe."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    if paths.seven_zip.is_file():
        cmd = [str(paths.seven_zip), "x", "-y", f"-o{dest_dir}", str(cab_path)]
        _run_process(cmd, log=log, cancel_event=cancel_event)
        return

    if paths.expand is not None and paths.expand.is_file():
        cmd = [str(paths.expand), "-F:*", str(cab_path), str(dest_dir)]
        _run_process(cmd, log=log, cancel_event=cancel_event)
        return

    raise ToolExecutionError("Neither 7z.exe nor expand.exe is available to extract CAB archives.")


def list_cab_entries(paths: ProjectPaths, cab_path: Path) -> list[str]:
    """List file entries inside a CAB file using 7z.exe."""
    if not paths.seven_zip.is_file():
        return []
    res = _run_process([str(paths.seven_zip), "l", "-slt", str(cab_path)], check=False)
    entries: list[str] = []
    for line in res.stdout.splitlines():
        if line.startswith("Path = ") and line != f"Path = {cab_path}":
            entries.append(line[len("Path = "):].strip())
    return entries


def compress_to_cab(
    paths: ProjectPaths,
    source_file: Path,
    dest_compressed_file: Path,
    *,
    log: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """Compress a single file (e.g. ``acpi.sys`` -> ``ACPI.SY_``) using ``makecab.exe``."""
    dest_compressed_file.parent.mkdir(parents=True, exist_ok=True)
    if paths.makecab is None or not paths.makecab.is_file():
        raise ToolExecutionError(
            "makecab.exe was not found on this system; cannot compress single-file CABs."
        )

    cmd = [
        str(paths.makecab),
        "/D",
        "CompressionType=LZX",
        "/D",
        "CompressionMemory=21",
        str(source_file),
        str(dest_compressed_file),
    ]
    res = _run_process(cmd, log=log, cancel_event=cancel_event, check=False)
    if res.returncode != 0:
        # Retry with default MSZIP in case LZX fails on older setups
        cmd_fallback = [str(paths.makecab), str(source_file), str(dest_compressed_file)]
        _run_process(cmd_fallback, log=log, cancel_event=cancel_event, check=True)
    return dest_compressed_file


def get_wim_image_indexes(
    paths: ProjectPaths,
    wim_path: Path,
    *,
    cancel_event: threading.Event | None = None,
) -> list[int]:
    """Return all image indexes stored inside a ``.wim`` file."""
    if paths.wimlib_imagex is not None and paths.wimlib_imagex.is_file():
        res = _run_process(
            [str(paths.wimlib_imagex), "info", str(wim_path)],
            cancel_event=cancel_event,
            check=False,
        )
        indexes = [int(m) for m in re.findall(r"^Index:\s*(\d+)", res.stdout, re.MULTILINE)]
        if indexes:
            return indexes

    if paths.dism is not None and paths.dism.is_file():
        res = _run_process(
            [str(paths.dism), "/English", "/Get-WimInfo", f"/WimFile:{wim_path}"],
            cancel_event=cancel_event,
            check=False,
        )
        indexes = [int(m) for m in re.findall(r"Index\s*:\s*(\d+)", res.stdout, re.IGNORECASE)]
        if indexes:
            return indexes

    return [1]


def wimlib_replace_file(
    paths: ProjectPaths,
    wim_path: Path,
    index: int,
    local_file: Path,
    wim_internal_path: str,
    *,
    log: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> bool:
    """Replace or add a file inside a WIM image using ``wimlib-imagex.exe`` (no admin needed)."""
    if paths.wimlib_imagex is None or not paths.wimlib_imagex.is_file():
        return False

    norm_dest = "/" + wim_internal_path.replace("\\", "/").lstrip("/")
    cmd_script = f"add {shlex_quote_win(str(local_file))} {norm_dest}\n"
    creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    proc = subprocess.run(
        [str(paths.wimlib_imagex), "update", str(wim_path), str(index)],
        input=cmd_script,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    )
    if cancel_event is not None and cancel_event.is_set():
        raise CancelledError("Operation cancelled by user.")
    if log is not None and proc.stdout:
        for line in proc.stdout.splitlines():
            if line.strip():
                log(line.strip())
    return proc.returncode == 0


def shlex_quote_win(value: str) -> str:
    """Quote a path for wimlib update script input."""
    escaped = value.replace('"', '\\"')
    return f'"{escaped}"'


def dism_mount_wim(
    paths: ProjectPaths,
    wim_path: Path,
    index: int,
    mount_dir: Path,
    *,
    log: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Mount a WIM image using ``dism.exe``."""
    if paths.dism is None or not paths.dism.is_file():
        raise ToolExecutionError("dism.exe is not available on this system.")

    mount_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(paths.dism),
        "/English",
        "/Mount-Wim",
        f"/WimFile:{wim_path}",
        f"/Index:{index}",
        f"/MountDir:{mount_dir}",
    ]
    _run_process(cmd, log=log, cancel_event=cancel_event, check=True)


def dism_unmount_wim(
    paths: ProjectPaths,
    mount_dir: Path,
    *,
    commit: bool = True,
    log: LogCallback | None = None,
) -> None:
    """Unmount a DISM-mounted WIM image, committing or discarding changes."""
    if paths.dism is None or not paths.dism.is_file():
        return
    action = "/Commit" if commit else "/Discard"
    cmd = [
        str(paths.dism),
        "/English",
        "/Unmount-Wim",
        f"/MountDir:{mount_dir}",
        action,
    ]
    _run_process(cmd, log=log, check=commit)


def dism_add_drivers(
    paths: ProjectPaths,
    mount_dir: Path,
    driver_dir: Path,
    *,
    log: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> bool:
    """Attempt offline driver injection via ``dism /Add-Driver``.

    Returns True if DISM succeeded, False if the mounted image does not support
    DISM offline driver servicing (e.g., pre-reset Longhorn M6/M7 XP/2003 images).
    """
    if paths.dism is None or not paths.dism.is_file():
        return False

    cmd = [
        str(paths.dism),
        "/English",
        f"/Image:{mount_dir}",
        "/Add-Driver",
        f"/Driver:{driver_dir}",
        "/Recurse",
        "/ForceUnsigned",
    ]
    res = _run_process(cmd, log=log, cancel_event=cancel_event, check=False)
    return res.returncode == 0


def build_bootable_iso(
    paths: ProjectPaths,
    source_dir: Path,
    output_iso: Path,
    *,
    boot_sector: Path | None,
    volume_label: str,
    layout: IsoLayout,
    log: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """Rebuild a bootable El Torito ISO using ``resources/oscdimg.exe``."""
    if not paths.oscdimg.is_file():
        raise ToolExecutionError(f"oscdimg.exe not found at {paths.oscdimg}")

    output_iso.parent.mkdir(parents=True, exist_ok=True)
    safe_label = _sanitize_volume_label(volume_label)

    # Move [BOOT] folder out of source_dir so 7z's metadata directory isn't duplicated inside ISO
    boot_meta = source_dir / "[BOOT]"
    preserved_boot_sector = boot_sector
    if boot_meta.exists() and boot_meta.is_dir():
        stashed_boot_dir = source_dir.parent / "_boot_sector_cache"
        if stashed_boot_dir.exists():
            shutil.rmtree(stashed_boot_dir, ignore_errors=True)
        shutil.move(str(boot_meta), str(stashed_boot_dir))
        if preserved_boot_sector is not None:
            try:
                rel = preserved_boot_sector.relative_to(boot_meta)
                preserved_boot_sector = stashed_boot_dir / rel
            except ValueError:
                pass

    cmd: list[str] = [str(paths.oscdimg)]
    if layout == IsoLayout.CLASSIC_I386:
        # Classic XP/2003/Longhorn M3-M5 Joliet + ISO9660 layout
        cmd.extend(["-h", "-n", "-d", "-m", "-o"])
    else:
        # Longhorn M6/M7 & Vista WIM layout (UDF 1.02 handles large WIMs & long names)
        cmd.extend(["-h", "-m", "-o", "-u2", "-udfver102"])

    cmd.append(f"-l{safe_label}")

    if preserved_boot_sector is not None and preserved_boot_sector.is_file():
        cmd.append(f"-b{preserved_boot_sector}")
    elif paths.boot_bin.is_file():
        cmd.append(f"-b{paths.boot_bin}")

    cmd.extend([str(source_dir), str(output_iso)])
    _run_process(cmd, log=log, cancel_event=cancel_event, check=True)
    return output_iso
