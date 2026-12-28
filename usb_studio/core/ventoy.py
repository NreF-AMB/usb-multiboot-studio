"""Ventoy CLI command builders, ventoy.json generator, and persistence helpers."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .models import BuildConfig, PartitionStyle, PersistenceConfig, WindowsPortableMode
from .usb_detector import extract_windows_phydrive_number

VENTOY_BACKEND_RELEASES_URL = "https://github.com/ventoy/backend/releases"


def build_ventoy_json(config: BuildConfig) -> dict[str, Any]:
    """Generate a Ventoy-compatible UTF-8 ventoy.json configuration (no comments)."""
    vs = config.ventoy
    control: list[dict[str, str]] = [
        {"VTOY_MENU_LANGUAGE": vs.menu_language},
        {"VTOY_DEFAULT_MENU_MODE": "1" if vs.tree_view_mode else "0"},
        {"VTOY_FILT_DOT_UNDERSCORE_FILE": "1" if vs.filter_macos_dot_files else "0"},
        {"VTOY_MAX_SEARCH_LEVEL": str(vs.max_search_depth)},
    ]

    if vs.search_root and vs.search_root.strip():
        root = "/" + vs.search_root.strip().strip("/")
        control.append({"VTOY_DEFAULT_SEARCH_ROOT": root})

    if config.windows_portable.bypass_win11_checks:
        control.append({"VTOY_WIN11_BYPASS_CHECK": "1"})
    if config.windows_portable.bypass_nro:
        control.append({"VTOY_WIN11_BYPASS_NRO": "1"})

    if vs.menu_timeout_sec > 0:
        control.append({"VTOY_MENU_TIMEOUT": str(vs.menu_timeout_sec)})

    data: dict[str, Any] = {"control": control}

    # Menu aliases for prettier display names
    aliases: list[dict[str, str]] = []
    search_prefix = "/" + vs.search_root.strip().strip("/") if vs.search_root.strip() else ""
    for img in config.images:
        if img.alias:
            folder = "/VHD" if img.kind in {"vhd", "vhdx"} else (search_prefix or "")
            aliases.append({"image": f"{folder}/{Path(img.path).name}", "alias": img.alias})
    if aliases:
        data["menu_alias"] = aliases

    # Persistence plugin configuration for Live Linux
    if config.features.portable and config.persistence.enabled:
        target_iso = config.persistence.target_iso_name.strip()
        if not target_iso:
            for img in config.images:
                if img.kind == "iso" and (img.supports_persistence or "ubuntu" in img.name.lower() or "mint" in img.name.lower() or "debian" in img.name.lower()):
                    target_iso = Path(img.path).name
                    break
        if target_iso:
            iso_path = f"{search_prefix}/{target_iso}" if search_prefix else f"/{target_iso}"
            data["persistence"] = [
                {
                    "image": iso_path,
                    "backend": f"/persistence/{config.persistence.image_filename}",
                    "autosel": int(config.persistence.autosel),
                }
            ]

    return data


def dump_ventoy_json(data: dict[str, Any]) -> str:
    """Serialize ventoy.json in UTF-8 without trailing comments."""
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def build_ventoy_cli_command(config: BuildConfig, host_os: str | None = None) -> list[str]:
    """Build exact official Ventoy CLI command for Windows or Linux."""
    os_name = (host_os or platform.system()).lower()
    vs = config.ventoy
    dev = config.device

    if os_name.startswith("win"):
        exe = str(Path(vs.ventoy_dir) / "Ventoy2Disk.exe") if vs.ventoy_dir else "Ventoy2Disk.exe"
        cmd = [exe, "VTOYCLI"]
        cmd.append("/U" if vs.update_only else "/I")

        phy = extract_windows_phydrive_number(dev.device_id)
        if phy is not None:
            cmd.append(f"/PhyDrive:{phy}")
        elif dev.drive_letters:
            cmd.append(f"/Drive:{dev.drive_letters[0]}")
        else:
            cmd.append(f"/PhyDrive:{dev.device_id}")

        if not vs.update_only:
            if vs.partition_style == PartitionStyle.GPT:
                cmd.append("/GPT")
            if vs.reserve_space_mb > 0:
                cmd.append(f"/R:{vs.reserve_space_mb}")
            if vs.non_destructive:
                cmd.append("/NonDest")
        if not vs.secure_boot_enabled:
            cmd.append("/NOSB")
        if vs.allow_non_usb:
            cmd.append("/NOUSBCheck")
        return cmd

    # Linux Ventoy2Disk.sh
    script = str(Path(vs.ventoy_dir) / "Ventoy2Disk.sh") if vs.ventoy_dir else "Ventoy2Disk.sh"
    cmd = ["sudo", "bash", script]
    if vs.update_only:
        cmd.append("-u")
    else:
        cmd.append("-I" if vs.non_destructive else "-i")
        if vs.partition_style == PartitionStyle.GPT:
            cmd.append("-g")
        if vs.reserve_space_mb > 0:
            cmd.extend(["-r", str(vs.reserve_space_mb)])
        if vs.volume_label.strip():
            cmd.extend(["-L", vs.volume_label.strip()])
    cmd.append("-s" if vs.secure_boot_enabled else "-S")
    cmd.append(dev.device_id)
    return cmd


def create_persistence_image_linux(
    output_path: str | Path,
    config: PersistenceConfig,
    *,
    dry_run: bool = False,
) -> list[str]:
    """Create a real ext4/xfs persistence .dat file on Linux using truncate + mkfs."""
    out = Path(output_path)
    label = config.effective_label
    fs = config.filesystem.lower()
    size_mb = max(64, int(config.size_mb))

    cmds = [
        f"truncate -s {size_mb}M '{out}'",
        (
            f"mkfs.ext4 -F -L '{label}' '{out}'"
            if fs == "ext4"
            else f"mkfs.xfs -f -L '{label}' '{out}'"
        ),
    ]
    if dry_run:
        return cmds

    if os.name == "nt":
        raise RuntimeError(
            "Windows 原生不支持直接格式化 ext4 持久化镜像。\n"
            f"请下载 Ventoy 官方预制镜像：{VENTOY_BACKEND_RELEASES_URL}，"
            "或在 WSL / Linux 环境下生成。"
        )

    mkfs_bin = "mkfs.ext4" if fs == "ext4" else "mkfs.xfs"
    if not shutil.which(mkfs_bin):
        raise RuntimeError(f"未找到 {mkfs_bin}，请先安装 e2fsprogs（ext4）或 xfsprogs（xfs）。")

    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "wb") as f:
        f.truncate(size_mb * 1024 * 1024)

    if fs == "ext4":
        proc = subprocess.run([mkfs_bin, "-F", "-L", label, str(out)], capture_output=True, text=True, check=False)
    else:
        proc = subprocess.run([mkfs_bin, "-f", "-L", label, str(out)], capture_output=True, text=True, check=False)

    if proc.returncode != 0:
        raise RuntimeError(f"格式化持久化镜像失败：{proc.stderr or proc.stdout}")

    return cmds


def should_include_windows_vhd_note(config: BuildConfig) -> bool:
    return (
        config.features.portable
        and config.windows_portable.mode == WindowsPortableMode.VHD_VENTOY
    )
