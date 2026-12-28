"""Data models and enums for USB MultiBoot Studio."""

from __future__ import annotations

import sys
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


def get_app_dir() -> Path:
    """Return portable base directory (next to .exe when frozen, cwd/project otherwise)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


class PartitionStyle(str, Enum):
    GPT = "GPT"
    MBR = "MBR"


class FileSystemType(str, Enum):
    EXFAT = "exFAT"
    NTFS = "NTFS"
    FAT32 = "FAT32"
    EXT4 = "EXT4"


class WindowsPortableMode(str, Enum):
    NONE = "none"
    VHD_VENTOY = "vhd_ventoy"
    WTG_DIRECT = "wtg_direct"

    @property
    def label_zh(self) -> str:
        return {
            self.NONE: "不启用 Windows 随身运行",
            self.VHD_VENTOY: "Ventoy + VHD/VHDX 虚拟硬盘（可与多系统、资料共存）",
            self.WTG_DIRECT: "Windows To Go 独立系统盘（整盘专用，不与多系统共存）",
        }[self]


class PersistencePreset(str, Enum):
    UBUNTU = "ubuntu"
    DEBIAN_KALI = "debian_kali"
    MX_LINUX = "mx_linux"
    ARCH = "arch"
    FEDORA = "fedora"
    CUSTOM = "custom"

    @property
    def label_name(self) -> str:
        return {
            self.UBUNTU: "casper-rw",
            self.DEBIAN_KALI: "persistence",
            self.MX_LINUX: "MX-Persist",
            self.ARCH: "cow",
            self.FEDORA: "LIVE",
            self.CUSTOM: "casper-rw",
        }[self]

    @property
    def display_zh(self) -> str:
        return {
            self.UBUNTU: "Ubuntu / Linux Mint (casper-rw)",
            self.DEBIAN_KALI: "Debian / Kali (persistence)",
            self.MX_LINUX: "MX Linux (MX-Persist)",
            self.ARCH: "Arch / Manjaro (cow)",
            self.FEDORA: "Fedora (LIVE)",
            self.CUSTOM: "自定义卷标",
        }[self]


@dataclass
class FeatureSelection:
    """Three freely combinable USB features toggled via checkboxes."""

    multiboot: bool = True
    portable: bool = False
    storage: bool = True

    @property
    def any_selected(self) -> bool:
        return self.multiboot or self.portable or self.storage

    @property
    def is_storage_only(self) -> bool:
        return self.storage and not self.multiboot and not self.portable

    @property
    def labels_zh(self) -> list[str]:
        out: list[str] = []
        if self.multiboot:
            out.append("多系统安装")
        if self.portable:
            out.append("随身系统")
        if self.storage:
            out.append("日常纯资料")
        return out

    @property
    def summary_zh(self) -> str:
        return " + ".join(self.labels_zh) if self.labels_zh else "未选择任何功能"


@dataclass
class PartitionInfo:
    name: str
    size_bytes: int = 0
    filesystem: str = ""
    label: str = ""
    mountpoint: str = ""


@dataclass
class USBDevice:
    device_id: str  # e.g. "/dev/sdb" on Linux, "PhysicalDrive1" on Windows
    name: str
    size_bytes: int
    bus_type: str = "USB"
    is_removable: bool = True
    is_system_disk: bool = False
    is_usb: bool = True
    partition_style: str = ""
    vendor: str = ""
    model: str = ""
    serial: str = ""
    drive_letters: list[str] = field(default_factory=list)
    mountpoints: list[str] = field(default_factory=list)
    partitions: list[PartitionInfo] = field(default_factory=list)
    has_ventoy: bool = False
    has_mok_cert: bool = False
    is_demo: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def size_gb(self) -> float:
        return round(self.size_bytes / (1024**3), 1)

    @property
    def primary_mount(self) -> str:
        if self.drive_letters:
            return self.drive_letters[0]
        if self.mountpoints:
            return self.mountpoints[0]
        return ""

    @property
    def display_name(self) -> str:
        tag = "[演示]" if self.is_demo else ("[系统盘-禁止]" if self.is_system_disk else f"[{self.bus_type}]")
        ventoy_tag = " · 已装Ventoy" if self.has_ventoy else ""
        mount_tag = f" ({self.primary_mount})" if self.primary_mount else ""
        return f"{tag} {self.name} — {self.size_gb:.1f} GB{mount_tag}{ventoy_tag}"

    @property
    def is_safe_target(self) -> bool:
        return not self.is_system_disk and (self.is_usb or self.is_removable)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CatalogItem:
    id: str
    name: str
    family: str  # "linux", "windows", "rescue"
    version: str
    arch: str
    approx_size_gb: float
    description_zh: str
    official_page: str
    direct_url: str | None = None
    resolver: str | None = None
    sha256_url: str | None = None
    supports_persistence: bool = False
    persistence_preset: PersistencePreset = PersistencePreset.UBUNTU
    recommended_easy: bool = False
    filename_hint: str = ""
    download_note_zh: str = ""


@dataclass
class ImageEntry:
    path: str
    name: str
    kind: str = "iso"  # "iso", "vhd", "vhdx", "wim", "img"
    size_bytes: int = 0
    sha256: str = ""
    supports_persistence: bool = False
    persistence_preset: PersistencePreset = PersistencePreset.UBUNTU
    alias: str = ""
    source_url: str = ""


@dataclass
class PersistenceConfig:
    enabled: bool = False
    size_mb: int = 4096
    filesystem: str = "ext4"  # ext4 / xfs
    preset: PersistencePreset = PersistencePreset.UBUNTU
    custom_label: str = ""
    autosel: int = 1
    target_iso_name: str = ""
    image_filename: str = "persistence.dat"

    @property
    def effective_label(self) -> str:
        if self.preset == PersistencePreset.CUSTOM and self.custom_label.strip():
            return self.custom_label.strip()
        return self.preset.label_name


@dataclass
class WindowsPortableConfig:
    mode: WindowsPortableMode = WindowsPortableMode.NONE
    vhd_size_gb: int = 64
    vhd_dynamic: bool = True
    vhd_filename: str = "WindowsPortable.vhdx"
    image_index: int = 1
    bypass_win11_checks: bool = True
    bypass_nro: bool = True


@dataclass
class VentoySettings:
    partition_style: PartitionStyle = PartitionStyle.GPT
    filesystem: FileSystemType = FileSystemType.EXFAT
    volume_label: str = "USBStudio"
    reserve_space_mb: int = 0
    secure_boot_enabled: bool = True
    non_destructive: bool = False
    update_only: bool = False
    allow_non_usb: bool = False
    menu_language: str = "zh_CN"
    tree_view_mode: bool = False
    search_root: str = "/ISO"
    create_storage_dir: bool = True
    storage_dir_name: str = "MyFiles"
    auto_download_ventoy: bool = True
    ventoy_dir: str = ""
    copy_secure_boot_guide: bool = True
    filter_macos_dot_files: bool = True
    max_search_depth: str = "max"
    menu_timeout_sec: int = 0
    verify_sha256_before_copy: bool = False


@dataclass
class BuildConfig:
    device: USBDevice
    features: FeatureSelection = field(default_factory=FeatureSelection)
    images: list[ImageEntry] = field(default_factory=list)
    ventoy: VentoySettings = field(default_factory=VentoySettings)
    persistence: PersistenceConfig = field(default_factory=PersistenceConfig)
    windows_portable: WindowsPortableConfig = field(default_factory=WindowsPortableConfig)
    dry_run: bool = False
    output_dir: str = ""
    confirm_erase_token: str = ""

    @property
    def is_wtg_mode(self) -> bool:
        return self.features.portable and self.windows_portable.mode == WindowsPortableMode.WTG_DIRECT

    @property
    def uses_ventoy(self) -> bool:
        return (self.features.multiboot or self.features.portable) and not self.is_wtg_mode


@dataclass
class BuildPlan:
    steps: list[str]
    commands: list[str]
    warnings: list[str]
    errors: list[str]
    estimated_bytes: int
    free_after_bytes: int
    ventoy_config: dict[str, Any]
    folder_layout: list[str]
    secure_boot_note: str
    is_valid: bool
    uses_ventoy: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BuildResult:
    success: bool
    dry_run: bool
    summary: str
    logs: list[str] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    mok_cert_found: bool = False
    mok_cert_path: str = ""
    uses_ventoy: bool = True


def format_bytes(num_bytes: int) -> str:
    """Human-readable binary size string."""
    if num_bytes < 0:
        return f"-{format_bytes(-num_bytes)}"
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(num_bytes)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} TB"
