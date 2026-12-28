"""Cross-platform USB storage device detection with strict safety guardrails."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .models import PartitionInfo, USBDevice

SYSTEM_MOUNTS_LINUX = {"/", "/boot", "/boot/efi", "/home", "/usr", "/var", "/opt", "/etc"}


def hidden_subprocess_kwargs() -> dict[str, Any]:
    """Return kwargs that prevent console windows from flashing on Windows."""
    if platform.system() != "Windows":
        return {}
    kwargs: dict[str, Any] = {}
    create_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    kwargs["creationflags"] = create_no_window
    startupinfo_cls = getattr(subprocess, "STARTUPINFO", None)
    if startupinfo_cls is not None:
        si = startupinfo_cls()
        si.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0x00000001)
        si.wShowWindow = 0  # SW_HIDE
        kwargs["startupinfo"] = si
    return kwargs


def get_demo_devices(include_non_usb: bool = False) -> list[USBDevice]:
    """Return realistic simulated USB drives for safe testing & preview."""
    devices = [
        USBDevice(
            device_id="DEMO-USB-1",
            name="SanDisk Extreme Pro USB 3.2",
            size_bytes=128 * 1024**3,
            bus_type="USB",
            is_removable=True,
            is_system_disk=False,
            is_usb=True,
            partition_style="GPT",
            vendor="SanDisk",
            model="Extreme Pro 128GB",
            serial="DEMO-SDX-001",
            drive_letters=["E:"] if platform.system() == "Windows" else [],
            mountpoints=[] if platform.system() == "Windows" else ["/media/demo/USB128"],
            partitions=[PartitionInfo(name="part1", size_bytes=128 * 1024**3, filesystem="exFAT", label="DATA")],
            has_ventoy=False,
            has_mok_cert=False,
            is_demo=True,
            notes=["演示设备：高速固态 U 盘，适合制作多系统安装盘或 Linux 随身系统"],
        ),
        USBDevice(
            device_id="DEMO-SSD-2",
            name="Samsung T7 Shield Portable SSD",
            size_bytes=512 * 1024**3,
            bus_type="USB",
            is_removable=False,
            is_system_disk=False,
            is_usb=True,
            partition_style="GPT",
            vendor="Samsung",
            model="T7 Shield 512GB",
            serial="DEMO-T7S-002",
            drive_letters=["F:"] if platform.system() == "Windows" else [],
            mountpoints=[] if platform.system() == "Windows" else ["/media/demo/Ventoy"],
            partitions=[
                PartitionInfo(name="part1", size_bytes=512 * 1024**3 - 34 * 1024**2, filesystem="exFAT", label="Ventoy"),
                PartitionInfo(name="part2", size_bytes=32 * 1024**2, filesystem="FAT16", label="VTOYEFI"),
            ],
            has_ventoy=True,
            has_mok_cert=True,
            is_demo=True,
            notes=["演示设备：移动固态硬盘 (PSSD)，非常适合随身运行 Windows / Linux 且保留大空间存资料"],
        ),
    ]
    if include_non_usb:
        devices.append(
            USBDevice(
                device_id="DEMO-SYS-0",
                name="WD Black SN850X NVMe (系统盘)",
                size_bytes=1024 * 1024**3,
                bus_type="NVMe",
                is_removable=False,
                is_system_disk=True,
                is_usb=False,
                partition_style="GPT",
                vendor="WD",
                model="SN850X 1TB",
                serial="DEMO-SYS-999",
                drive_letters=["C:"] if platform.system() == "Windows" else [],
                mountpoints=[] if platform.system() == "Windows" else ["/"],
                partitions=[PartitionInfo(name="sys", size_bytes=1024 * 1024**3, filesystem="NTFS", label="OS")],
                has_ventoy=False,
                is_demo=True,
                notes=["演示系统盘：始终被安全锁禁止写入"],
            )
        )
    return devices


def parse_lsblk_json(data: dict[str, Any], include_non_usb: bool = False) -> list[USBDevice]:
    """Parse Linux `lsblk -J -b` output into USBDevice objects."""
    devices: list[USBDevice] = []
    blockdevices = data.get("blockdevices") or []
    for disk in blockdevices:
        dev_type = str(disk.get("type") or "").lower()
        if dev_type != "disk":
            continue
        name = str(disk.get("name") or "")
        if not name or name.startswith(("loop", "ram", "zram", "sr")):
            continue

        tran = str(disk.get("tran") or "").upper()
        rm_raw = disk.get("rm")
        is_removable = bool(rm_raw) if isinstance(rm_raw, bool) else str(rm_raw) in {"1", "true", "True"}
        hotplug_raw = disk.get("hotplug")
        is_hotplug = bool(hotplug_raw) if isinstance(hotplug_raw, bool) else str(hotplug_raw) in {"1", "true", "True"}
        is_usb = tran == "USB" or (is_hotplug and is_removable)

        size_bytes = int(disk.get("size") or 0)
        vendor = str(disk.get("vendor") or "").strip()
        model = str(disk.get("model") or "").strip()
        display_model = " ".join(part for part in [vendor, model] if part) or name
        serial = str(disk.get("serial") or "").strip()
        pttype = str(disk.get("pttype") or "").upper()

        partitions: list[PartitionInfo] = []
        mountpoints: list[str] = []
        is_system = False
        has_ventoy = False
        has_mok_cert = False

        disk_mp = str(disk.get("mountpoint") or "").strip()
        if disk_mp:
            mountpoints.append(disk_mp)
            if disk_mp in SYSTEM_MOUNTS_LINUX:
                is_system = True

        for child in disk.get("children") or []:
            c_name = str(child.get("name") or "")
            c_size = int(child.get("size") or 0)
            c_fs = str(child.get("fstype") or "").upper()
            c_label = str(child.get("label") or "").strip()
            c_mp = str(child.get("mountpoint") or "").strip()
            if c_mp:
                mountpoints.append(c_mp)
                if c_mp in SYSTEM_MOUNTS_LINUX or c_mp.startswith("/boot"):
                    is_system = True
                if (Path(c_mp) / "ENROLL_THIS_KEY_IN_MOKMANAGER.cer").exists():
                    has_mok_cert = True
                    has_ventoy = True
                if (Path(c_mp) / "ventoy" / "ventoy.json").exists():
                    has_ventoy = True
            if c_label.upper() == "VTOYEFI":
                has_ventoy = True
            partitions.append(
                PartitionInfo(
                    name=c_name,
                    size_bytes=c_size,
                    filesystem=c_fs,
                    label=c_label,
                    mountpoint=c_mp,
                )
            )

        if not include_non_usb and not (is_usb or is_removable):
            continue

        notes: list[str] = []
        if is_system:
            notes.append("检测到系统挂载点，已启用安全保护禁止写入")
        elif size_bytes and size_bytes < 8 * 1024**3:
            notes.append("容量小于 8GB，建议至少使用 16GB 以上 U 盘")
        elif size_bytes and size_bytes >= 64 * 1024**3 and not is_removable:
            notes.append("疑似 USB 外接硬盘 / PSSD，适合随身系统与大容量资料")

        devices.append(
            USBDevice(
                device_id=f"/dev/{name}",
                name=display_model,
                size_bytes=size_bytes,
                bus_type=tran or ("USB" if is_usb else "DISK"),
                is_removable=is_removable,
                is_system_disk=is_system,
                is_usb=is_usb,
                partition_style=pttype,
                vendor=vendor,
                model=model,
                serial=serial,
                mountpoints=mountpoints,
                partitions=partitions,
                has_ventoy=has_ventoy,
                has_mok_cert=has_mok_cert,
                notes=notes,
            )
        )
    return devices


def parse_windows_disks_json(raw_disks: Any, include_non_usb: bool = False) -> list[USBDevice]:
    """Parse PowerShell Get-Disk/Partition/Volume JSON payload into USBDevice objects."""
    if raw_disks is None:
        return []
    disk_list = raw_disks if isinstance(raw_disks, list) else [raw_disks]
    devices: list[USBDevice] = []
    for disk in disk_list:
        number = disk.get("Number")
        if number is None:
            continue
        bus_type = str(disk.get("BusType") or "").upper()
        is_boot = bool(disk.get("IsBoot"))
        is_system = bool(disk.get("IsSystem")) or is_boot
        is_usb = bus_type == "USB"
        is_removable = bool(disk.get("IsRemovable")) or is_usb
        size_bytes = int(disk.get("Size") or 0)
        friendly = str(disk.get("FriendlyName") or f"Disk {number}").strip()
        serial = str(disk.get("SerialNumber") or "").strip()
        pt_style = str(disk.get("PartitionStyle") or "").upper()

        drive_letters: list[str] = []
        partitions: list[PartitionInfo] = []
        has_ventoy = False
        has_mok_cert = False

        raw_parts = disk.get("Partitions") or []
        if isinstance(raw_parts, dict):
            raw_parts = [raw_parts]
        for p in raw_parts:
            dl = str(p.get("DriveLetter") or "").strip().rstrip("\\")
            if dl and not dl.endswith(":"):
                dl = f"{dl}:"
            if dl and dl not in drive_letters:
                drive_letters.append(dl)
            if dl.upper() == "C:":
                is_system = True
            label = str(p.get("FileSystemLabel") or "").strip()
            fs = str(p.get("FileSystem") or "").upper()
            p_size = int(p.get("Size") or 0)
            p_num = p.get("PartitionNumber", "")
            if label.upper() == "VTOYEFI":
                has_ventoy = True
            if dl:
                root = f"{dl}\\"
                try:
                    if os.path.exists(os.path.join(root, "ENROLL_THIS_KEY_IN_MOKMANAGER.cer")):
                        has_mok_cert = True
                        has_ventoy = True
                    if os.path.exists(os.path.join(root, "ventoy", "ventoy.json")):
                        has_ventoy = True
                except OSError:
                    pass
            partitions.append(
                PartitionInfo(
                    name=f"Partition{p_num}",
                    size_bytes=p_size,
                    filesystem=fs,
                    label=label,
                    mountpoint=dl,
                )
            )

        if not include_non_usb and not (is_usb or is_removable):
            continue

        notes: list[str] = []
        if is_system:
            notes.append("系统/引导磁盘，已启用安全保护禁止写入")
        elif bus_type == "USB" and size_bytes >= 64 * 1024**3:
            notes.append("USB 大容量存储，若为移动固态硬盘 (PSSD) 可流畅运行随身 Windows")

        devices.append(
            USBDevice(
                device_id=f"PhysicalDrive{number}",
                name=friendly,
                size_bytes=size_bytes,
                bus_type=bus_type or "UNKNOWN",
                is_removable=is_removable,
                is_system_disk=is_system,
                is_usb=is_usb,
                partition_style=pt_style,
                model=friendly,
                serial=serial,
                drive_letters=drive_letters,
                mountpoints=list(drive_letters),
                partitions=partitions,
                has_ventoy=has_ventoy,
                has_mok_cert=has_mok_cert,
                notes=notes,
            )
        )
    return devices


def detect_linux_usb_devices(include_non_usb: bool = False) -> list[USBDevice]:
    if not shutil.which("lsblk"):
        return []
    cmd = [
        "lsblk",
        "-J",
        "-b",
        "-o",
        "NAME,SIZE,TYPE,TRAN,RM,HOTPLUG,MODEL,VENDOR,SERIAL,MOUNTPOINT,FSTYPE,LABEL,PTTYPE",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=10)
    if proc.returncode != 0 or not proc.stdout.strip():
        return []
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return []
    return parse_lsblk_json(payload, include_non_usb=include_non_usb)


def detect_windows_usb_devices(include_non_usb: bool = False) -> list[USBDevice]:
    ps_bin = shutil.which("powershell") or shutil.which("pwsh")
    if not ps_bin:
        return []
    script = r"""
$ErrorActionPreference = 'SilentlyContinue'
$disks = Get-Disk | Sort-Object Number
$result = foreach ($d in $disks) {
    $parts = Get-Partition -DiskNumber $d.Number | ForEach-Object {
        $vol = $_ | Get-Volume
        [PSCustomObject]@{
            PartitionNumber = $_.PartitionNumber
            DriveLetter     = if ($_.DriveLetter) { "$($_.DriveLetter):" } else { "" }
            Size            = [int64]$_.Size
            FileSystem      = if ($vol) { "$($vol.FileSystem)" } else { "" }
            FileSystemLabel = if ($vol) { "$($vol.FileSystemLabel)" } else { "" }
        }
    }
    [PSCustomObject]@{
        Number         = $d.Number
        FriendlyName   = $d.FriendlyName
        SerialNumber   = $d.SerialNumber
        BusType        = "$($d.BusType)"
        PartitionStyle = "$($d.PartitionStyle)"
        Size           = [int64]$d.Size
        IsBoot         = [bool]$d.IsBoot
        IsSystem       = [bool]$d.IsSystem
        IsRemovable    = [bool]$d.IsRemovable
        Partitions     = @($parts)
    }
}
@($result) | ConvertTo-Json -Depth 5 -Compress
"""
    proc = subprocess.run(
        [ps_bin, "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
        **hidden_subprocess_kwargs(),
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return []
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return []
    return parse_windows_disks_json(payload, include_non_usb=include_non_usb)


def detect_usb_devices(include_non_usb: bool = False, demo: bool = False) -> list[USBDevice]:
    """Detect connected USB storage devices on the current OS."""
    if demo:
        return get_demo_devices(include_non_usb=include_non_usb)
    sys_name = platform.system()
    if sys_name == "Windows":
        return detect_windows_usb_devices(include_non_usb=include_non_usb)
    if sys_name == "Linux":
        return detect_linux_usb_devices(include_non_usb=include_non_usb)
    return []


def extract_windows_phydrive_number(device_id: str) -> int | None:
    """Extract numeric disk index from 'PhysicalDrive1' or '1'."""
    text = device_id.strip()
    if text.lower().startswith("physicaldrive"):
        suffix = text[len("physicaldrive") :]
        return int(suffix) if suffix.isdigit() else None
    return int(text) if text.isdigit() else None
