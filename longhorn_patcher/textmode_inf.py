"""Text-mode (txtsetup.oem / TXTSETUP.SIF / DOSNET.INF) and PnP (WINNT.SIF) INF helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ScsiDriverEntry:
    """Represents one controller driver entry parsed from ``txtsetup.oem``."""

    driver_id: str
    description: str
    sys_files: list[str] = field(default_factory=list)
    inf_files: list[str] = field(default_factory=list)
    cat_files: list[str] = field(default_factory=list)
    hardware_ids: list[str] = field(default_factory=list)
    source_dir: Path = Path(".")


def _read_text_preserve_encoding(path: Path) -> tuple[str, str]:
    """Read a setup INF/SIF file, returning ``(content, encoding)``."""
    raw = path.read_bytes()
    if raw.startswith(b"\xff\xfe"):
        return raw.decode("utf-16-le"), "utf-16-le"
    if raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16-be"), "utf-16-be"
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig"), "utf-8-sig"
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace"), "cp1252"


def _write_text_preserve_encoding(path: Path, text: str, encoding: str) -> None:
    """Write *text* back with CRLF line endings using *encoding*."""
    normalized = text.replace("\r\n", "\n").replace("\n", "\r\n")
    path.write_bytes(normalized.encode(encoding, errors="replace"))


def _strip_comment(line: str) -> str:
    """Strip semicolon comments outside double quotes."""
    in_quotes = False
    for idx, ch in enumerate(line):
        if ch == '"':
            in_quotes = not in_quotes
        elif ch == ";" and not in_quotes:
            return line[:idx]
    return line


def _parse_sections(text: str) -> dict[str, list[str]]:
    """Parse an INF/SIF file into ``{section_name_lower: [raw_lines]}``."""
    sections: dict[str, list[str]] = {}
    current = ""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and "]" in stripped:
            header = stripped[1:stripped.index("]")].strip().lower()
            current = header
            sections.setdefault(current, [])
        elif current:
            sections[current].append(line)
    return sections


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    return value


def parse_txtsetup_oem(oem_path: Path) -> list[ScsiDriverEntry]:
    """Parse a ``txtsetup.oem`` file into structured ``ScsiDriverEntry`` items."""
    text, _ = _read_text_preserve_encoding(oem_path)
    sections = _parse_sections(text)

    scsi_section = sections.get("scsi", [])
    entries: list[ScsiDriverEntry] = []

    for raw in scsi_section:
        clean = _strip_comment(raw).strip()
        if not clean or "=" not in clean:
            continue
        driver_id, desc = [part.strip() for part in clean.split("=", 1)]
        driver_id = _unquote(driver_id)
        desc = _unquote(desc)
        entry = ScsiDriverEntry(
            driver_id=driver_id,
            description=desc,
            source_dir=oem_path.parent,
        )

        # Parse [Files.scsi.<id>]
        files_sec = sections.get(f"files.scsi.{driver_id.lower()}", [])
        for fraw in files_sec:
            fclean = _strip_comment(fraw).strip()
            if not fclean or "=" not in fclean:
                continue
            file_kind, rhs = [p.strip() for p in fclean.split("=", 1)]
            parts = [_unquote(p) for p in rhs.split(",")]
            if len(parts) >= 2:
                filename = parts[1].strip()
            else:
                filename = parts[0].strip()
            if not filename:
                continue
            kind_lower = file_kind.lower()
            if kind_lower == "driver" or filename.lower().endswith(".sys"):
                if filename not in entry.sys_files:
                    entry.sys_files.append(filename)
            elif kind_lower == "inf" or filename.lower().endswith(".inf"):
                if filename not in entry.inf_files:
                    entry.inf_files.append(filename)
            elif kind_lower == "catalog" or filename.lower().endswith(".cat"):
                if filename not in entry.cat_files:
                    entry.cat_files.append(filename)

        # Parse [HardwareIds.scsi.<id>]
        hw_sec = sections.get(f"hardwareids.scsi.{driver_id.lower()}", [])
        for hraw in hw_sec:
            hclean = _strip_comment(hraw).strip()
            if not hclean or "=" not in hclean:
                continue
            _, rhs = hclean.split("=", 1)
            # Format: id = "PCI\VEN_XXXX&DEV_YYYY...", "serviceName"
            parts = [_unquote(p) for p in rhs.split(",")]
            if parts and parts[0]:
                hwid = parts[0].strip()
                if hwid not in entry.hardware_ids:
                    entry.hardware_ids.append(hwid)

        if entry.sys_files or entry.hardware_ids:
            entries.append(entry)

    return entries


def _insert_lines_into_section(
    lines: list[str],
    section_name: str,
    new_entries: list[str],
) -> list[str]:
    """Insert *new_entries* at the end of ``[section_name]``, creating the section if missing."""
    if not new_entries:
        return lines

    target_header = f"[{section_name.lower()}]"
    section_start: int | None = None
    section_end: int | None = None

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and "]" in stripped:
            hdr = stripped[: stripped.index("]") + 1].lower()
            if section_start is None and hdr == target_header:
                section_start = idx
            elif section_start is not None:
                section_end = idx
                break

    if section_start is None:
        result = list(lines)
        if result and result[-1].strip():
            result.append("")
        result.append(f"[{section_name}]")
        result.extend(new_entries)
        return result

    if section_end is None:
        section_end = len(lines)

    # Trim trailing blank lines inside section before appending
    insert_at = section_end
    while insert_at > section_start + 1 and not lines[insert_at - 1].strip():
        insert_at -= 1

    existing_keys = {
        _strip_comment(l).split("=", 1)[0].strip().lower()
        for l in lines[section_start + 1 : section_end]
        if "=" in _strip_comment(l)
    }
    existing_raw = {
        _strip_comment(l).strip().lower()
        for l in lines[section_start + 1 : section_end]
        if _strip_comment(l).strip()
    }

    filtered: list[str] = []
    for item in new_entries:
        item_clean = _strip_comment(item).strip()
        if "=" in item_clean:
            key = item_clean.split("=", 1)[0].strip().lower()
            if key in existing_keys:
                continue
            existing_keys.add(key)
        else:
            if item_clean.lower() in existing_raw:
                continue
            existing_raw.add(item_clean.lower())
        filtered.append(item)

    if not filtered:
        return lines

    return lines[:insert_at] + filtered + lines[insert_at:]


def inject_ahci_into_txtsetup_sif(
    txtsetup_sif: Path,
    entries: list[ScsiDriverEntry],
) -> int:
    """Update ``TXTSETUP.SIF`` with text-mode SCSI/AHCI driver entries.

    Returns the number of driver entries processed.
    """
    if not txtsetup_sif.is_file() or not entries:
        return 0

    text, encoding = _read_text_preserve_encoding(txtsetup_sif)
    lines = text.splitlines()

    source_disk_lines: list[str] = []
    hw_id_lines: list[str] = []
    scsi_load_lines: list[str] = []
    scsi_desc_lines: list[str] = []

    processed = 0
    for entry in entries:
        if not entry.sys_files:
            continue
        primary_sys = entry.sys_files[0]
        service_name = Path(primary_sys).stem
        processed += 1

        for sys_file in entry.sys_files:
            source_disk_lines.append(f"{sys_file} = 1,,,,,,4_,4,1,,,1,4")
        for inf_file in entry.inf_files:
            source_disk_lines.append(f"{inf_file} = 1,,,,,,,20,0,0")
        for cat_file in entry.cat_files:
            source_disk_lines.append(f"{cat_file} = 1,,,,,,_x,20,0,0")

        for hwid in entry.hardware_ids:
            hw_id_lines.append(f'{hwid} = "{service_name}"')

        scsi_load_lines.append(f"{service_name} = {primary_sys},4")
        scsi_desc_lines.append(f'{service_name} = "{entry.description}"')

    if processed == 0:
        return 0

    lines = _insert_lines_into_section(lines, "SourceDisksFiles", source_disk_lines)
    lines = _insert_lines_into_section(lines, "HardwareIdsDatabase", hw_id_lines)
    lines = _insert_lines_into_section(lines, "SCSI.Load", scsi_load_lines)
    lines = _insert_lines_into_section(lines, "SCSI", scsi_desc_lines)

    _write_text_preserve_encoding(txtsetup_sif, "\n".join(lines) + "\n", encoding)
    return processed


def inject_ahci_into_dosnet_inf(
    dosnet_inf: Path,
    sys_filenames: list[str],
) -> int:
    """Add ``d1,<driver>.sys`` to ``[FloppyFiles.1]`` and ``[Files]`` in ``DOSNET.INF``."""
    if not dosnet_inf.is_file() or not sys_filenames:
        return 0

    text, encoding = _read_text_preserve_encoding(dosnet_inf)
    lines = text.splitlines()

    new_entries = [f"d1,{name}" for name in dict.fromkeys(sys_filenames)]
    lines = _insert_lines_into_section(lines, "FloppyFiles.1", new_entries)
    lines = _insert_lines_into_section(lines, "Files", new_entries)

    _write_text_preserve_encoding(dosnet_inf, "\n".join(lines) + "\n", encoding)
    return len(new_entries)


def update_winnt_sif_driver_paths(
    winnt_sif: Path,
    relative_driver_paths: list[str],
) -> None:
    """Create or update ``I386/WINNT.SIF`` with ``OemPreinstall=Yes`` and ``OemPnPDriversPath``."""
    if not relative_driver_paths:
        return

    normalized_paths = [p.replace("/", "\\").strip("\\") for p in relative_driver_paths if p.strip()]
    if not normalized_paths:
        return

    if winnt_sif.is_file():
        text, encoding = _read_text_preserve_encoding(winnt_sif)
        lines = text.splitlines()
    else:
        encoding = "cp1252"
        lines = ["[Data]", '    AutoPartition = 0', '    MsDosInitiated = "0"', '    UnattendedInstall = "Yes"', "", "[Unattended]"]

    # Locate [Unattended] section
    sec_start: int | None = None
    sec_end: int | None = None
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and "]" in stripped:
            hdr = stripped[: stripped.index("]") + 1].lower()
            if sec_start is None and hdr == "[unattended]":
                sec_start = idx
            elif sec_start is not None:
                sec_end = idx
                break

    if sec_start is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append("[Unattended]")
        sec_start = len(lines) - 1
        sec_end = len(lines)
    elif sec_end is None:
        sec_end = len(lines)

    oem_preinstall_idx: int | None = None
    pnp_path_idx: int | None = None
    existing_pnp_paths: list[str] = []

    for idx in range(sec_start + 1, sec_end):
        clean = _strip_comment(lines[idx]).strip()
        if "=" not in clean:
            continue
        key, val = [p.strip() for p in clean.split("=", 1)]
        key_l = key.lower()
        if key_l == "oempreinstall":
            oem_preinstall_idx = idx
        elif key_l == "oempnpdriverspath":
            pnp_path_idx = idx
            raw_val = _unquote(val)
            existing_pnp_paths = [p.strip() for p in raw_val.split(";") if p.strip()]

    merged_paths = list(dict.fromkeys(existing_pnp_paths + normalized_paths))
    joined_paths = ";".join(merged_paths)

    if oem_preinstall_idx is not None:
        lines[oem_preinstall_idx] = "    OemPreinstall = Yes"
    else:
        lines.insert(sec_start + 1, "    OemPreinstall = Yes")
        sec_end += 1
        if pnp_path_idx is not None and pnp_path_idx > sec_start:
            pnp_path_idx += 1

    pnp_line = f'    OemPnPDriversPath = "{joined_paths}"'
    if pnp_path_idx is not None:
        lines[pnp_path_idx] = pnp_line
    else:
        insert_pos = sec_end
        while insert_pos > sec_start + 1 and not lines[insert_pos - 1].strip():
            insert_pos -= 1
        lines.insert(insert_pos, pnp_line)

    _write_text_preserve_encoding(winnt_sif, "\n".join(lines) + "\n", encoding)


def find_inf_directories(root_dir: Path) -> list[Path]:
    """Return sorted directories under *root_dir* containing at least one ``.inf`` file."""
    if not root_dir.is_dir():
        return []
    dirs: set[Path] = set()
    for inf in root_dir.rglob("*.inf"):
        if inf.is_file():
            dirs.add(inf.parent)
    return sorted(dirs, key=lambda p: str(p).lower())


def is_textmode_driver_present(ahci_dir: Path) -> bool:
    """Return True if ``drivers/ahci`` contains any ``txtsetup.oem`` or ``.inf``/`.sys`` files."""
    if not ahci_dir.is_dir():
        return False
    return any(
        p.is_file() and p.suffix.lower() in {".oem", ".inf", ".sys"}
        for p in ahci_dir.rglob("*")
    )


def find_file_case_insensitive(directory: Path, filename: str) -> Path | None:
    """Find *filename* inside *directory* (direct child) case-insensitively."""
    if not directory.is_dir():
        return None
    target = filename.lower()
    for entry in directory.iterdir():
        if entry.is_file() and entry.name.lower() == target:
            return entry
    return None


def resolve_driver_file(base_dir: Path, filename: str) -> Path | None:
    """Resolve a driver filename inside *base_dir* or any immediate/nested subfolder."""
    direct = find_file_case_insensitive(base_dir, filename)
    if direct is not None:
        return direct
    target = filename.lower()
    for candidate in base_dir.rglob("*"):
        if candidate.is_file() and candidate.name.lower() == target:
            return candidate
    return None
