> **Disclaimer:** Windows Longhorn ISOs and files are owned by Microsoft. Use at your own risk; this program is NOT responsible for anything that happens while using it. This program does NOT provide Windows Longhorn ISOs, drivers, or Microsoft binaries, and does NOT attempt to decompile the Windows operating system. This project's creators are NOT affiliated with Microsoft.

# LonghornPatcher

A Python GUI (styled after **Windows Longhorn Milestone 6 / early Milestone 7 Plex**) and CLI tool that automatically:

1. Patches your modified `acpi.sys` into Windows Longhorn setup images
2. Injects text-mode SATA/RAID/AHCI drivers (`drivers/ahci/`) and Plug-and-Play chipset drivers (`drivers/chipset/`)
3. Auto-detects the Longhorn ISO layout (`I386` classic M3–M5, `I386 + SOURCES/INSTALL.WIM` hybrid M6/M7, or `BOOT.WIM + INSTALL.WIM` post-reset 5048+)
4. Rebuilds bootable El Torito ISOs into `output-isos/` using `oscdimg.exe` and wipes `resources/temp/` automatically

---

## Folder Structure

```text
LonghornPatcher/
├── LonghornPatcher.py / .exe     # Longhorn M6/M7 Plex GUI launcher
├── LonghornPatcherCLI.py / .exe  # Command-line launcher
├── acpi.sys                      # Place your patched ACPI driver here for easy swapping
├── input-isos/                   # Drop unpatched Longhorn .iso files here
├── output-isos/                  # Rebuilt bootable *_patched.iso files appear here
├── drivers/
│   ├── ahci/                     # Text-mode SATA/RAID drivers (+ txtsetup.oem / .inf / .sys)
│   └── chipset/                  # Plug-and-Play chipset drivers (.inf / .sys / .cat)
└── resources/
    ├── 7z.exe & 7z.dll           # Required: extracts source ISOs
    ├── oscdimg.exe               # Required: rebuilds bootable El Torito ISOs
    ├── boot.bin                  # Optional fallback XP/2003 El Torito boot sector
    ├── gui/                      # Plex GUI icons/themes (optional custom overrides)
    └── temp/                     # Scratch extraction folder (auto-wiped after builds)
```

---

## Quick Start (Step-by-Step)

### 1. Place Required Files
Before running a patch job, add your own copies of:
- **`resources/7z.exe` & `resources/7z.dll`** (from 7-Zip)
- **`resources/oscdimg.exe`** (from the Windows ADK / WAIK)
- **`resources/boot.bin`** *(optional fallback)* — if the input ISO already includes an El Torito boot image (`[BOOT]/Boot-NoEmul.img` or `boot/etfsboot.com`), LonghornPatcher automatically preserves and reuses it.
- **`resources/wimlib-imagex.exe`** *(optional)* — if included, WIM patching works even without Administrator elevation. Otherwise Windows' built-in `dism.exe` is used (requires running as Administrator for `.wim` files).
- **`acpi.sys`** in the root folder (`LonghornPatcher/acpi.sys`)
- **Drivers** *(optional)*:
  - Put text-mode SATA/AHCI drivers (with `txtsetup.oem`, `.sys`, `.inf`, `.cat`) inside `drivers/ahci/`
  - Put PnP chipset drivers (folders containing `.inf`, `.sys`, `.cat`) inside `drivers/chipset/`
- **Unpatched ISO(s)**: Drop one or more `.iso` images into `input-isos/`

### 2. Install Python Dependencies (if running from `.py`) IGNORE THIS if you downloaded from Releases
```powershell
pip install -r requirements.txt
```

### 3. Run the GUI (Plex Theme)
```powershell
python LonghornPatcher.py
```
*(Or double-click `LonghornPatcher.exe` if compiled.)*
> We strongly recommend running the GUI version of the program as it let's you customize all the things you want to do (for example: if you have the patched acpi.sys but no drivers, then you can just select that) 

1. Check the left **Plex Task Pane** to verify `acpi.sys`, `drivers/`, and `resources/` show **READY**.
2. Check the ISOs you want to patch in **Input ISO Queue**.
3. Toggle any build options (`Patch acpi.sys`, `Inject AHCI`, `Inject Chipset`, `Auto-wipe temp/`).
4. Click **Start Patching** and grab your rebuilt ISO from `output-isos/`.

### 4. Run the CLI
```powershell
# Inspect detected ISOs, acpi.sys, drivers, and tools
python LonghornPatcherCLI.py --list

# Patch all ISOs in input-isos/
python LonghornPatcherCLI.py

# Patch a specific ISO with custom suffix and volume label
python LonghornPatcherCLI.py --iso Longhorn4074.iso --suffix _ahci --label LH4074_PATCHED

# Patch only acpi.sys (skip drivers)
python LonghornPatcherCLI.py --no-ahci --no-chipset
```

Run `python LonghornPatcherCLI.py --help` for all CLI flags.


> Launching the CLI from the .exe file will not let you customize any of the flags, it will just run and build the new ISO.

---

## How Patching Works by Longhorn Build

| Detected ISO Layout | Examples | How `acpi.sys` & Drivers Are Applied |
| :--- | :--- | :--- |
| **Classic I386 Setup** | Longhorn M3–M5 (`3683`–`3718`), XP/2003 | Compresses `acpi.sys` to `I386\ACPI.SY_` via `makecab.exe` (plus `I386\acpi.sys` if present). Injects `drivers/ahci/` into `TXTSETUP.SIF`, `DOSNET.INF`, `I386\`, and `$OEM$\TEXTMODE\`. Stages `drivers/chipset/` into `$OEM$\$1\Drivers\Chipset` and updates `I386\WINNT.SIF`. |
| **Longhorn M6/M7 Hybrid** | Longhorn `4008`–`4093` (`I386` + `INSTALL.WIM`) | Performs all `I386` + WinPE (`I386\SYSTEM32\DRIVERS\acpi.sys`) patching **and** updates `SOURCES\INSTALL.WIM` (`Windows\System32\drivers\acpi.sys` + driver staging / offline `DevicePath` or DISM). |
| **Post-Reset WIM Setup** | Longhorn `5048`+, Vista (`BOOT.WIM` + `INSTALL.WIM`) | Patches `Windows\System32\drivers\acpi.sys` (and `DriverStore`) inside `BOOT.WIM` and `INSTALL.WIM`, and injects AHCI + chipset drivers via `DISM /Add-Driver /ForceUnsigned`. |

> **Tip for `.wim` ISOs (4008+ / 5048+):** Windows `DISM /Mount-Wim` requires **Administrator** privileges. Either launch LonghornPatcher as Administrator, or drop `wimlib-imagex.exe` into `resources/`.

---

## Building Standalone `.exe` Launchers

To compile `LonghornPatcher.exe` and `LonghornPatcherCLI.exe` using PyInstaller:

```powershell
python build_exe.py --copy-to-root
```

This creates both `.exe` files in `dist/` and copies them into the `LonghornPatcher/` root folder alongside `acpi.sys`, `input-isos/`, `output-isos/`, `drivers/`, and `resources/`.

---

## Customizing the Plex GUI (`resources/gui/`)

You can customize the Milestone 6/7 Plex look without editing Python code by placing optional files in `resources/gui/`:
- `icon.ico` or `icon.png` — custom application/titlebar icon
- `sidebar_bg.png` or `wallpaper.png` — custom left Plex task pane background
- `plex_theme.qss` — extra Qt stylesheet rules appended on top of the built-in Plex theme
