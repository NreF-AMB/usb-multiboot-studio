"""Build plan generator and safety validator for freely combinable USB features."""

from __future__ import annotations

import platform
from pathlib import Path

from .models import (
    BuildConfig,
    BuildPlan,
    FileSystemType,
    WindowsPortableMode,
    format_bytes,
)
from .secure_boot import MOK_STEPS_ZH
from .usb_detector import extract_windows_phydrive_number
from .ventoy import VENTOY_BACKEND_RELEASES_URL, build_ventoy_cli_command, build_ventoy_json


def _estimate_required_bytes(config: BuildConfig) -> int:
    total = 64 * 1024**2 if config.uses_ventoy else 16 * 1024**2
    if config.is_wtg_mode:
        total = 260 * 1024**2 + 20 * 1024**3  # ESP + baseline Windows footprint
    for img in config.images:
        if config.is_wtg_mode and "win" in img.name.lower():
            continue  # Windows ISO is extracted into WTG partition rather than copied raw
        size = img.size_bytes
        if size <= 0 and img.path and Path(img.path).is_file():
            try:
                size = Path(img.path).stat().st_size
            except OSError:
                size = 0
        total += size
    if config.features.portable and config.persistence.enabled:
        total += max(0, config.persistence.size_mb) * 1024**2
    if (
        config.features.portable
        and config.windows_portable.mode == WindowsPortableMode.VHD_VENTOY
    ):
        total += max(0, config.windows_portable.vhd_size_gb) * 1024**3
    if config.uses_ventoy:
        total += max(0, config.ventoy.reserve_space_mb) * 1024**2
    return total


def generate_build_plan(config: BuildConfig, host_os: str | None = None) -> BuildPlan:
    os_name = host_os or platform.system()
    dev = config.device
    vs = config.ventoy
    feat = config.features

    errors: list[str] = []
    warnings: list[str] = []
    steps: list[str] = []
    commands: list[str] = []
    folder_layout: list[str] = []

    # 1. Feature combination validation
    if not feat.any_selected:
        errors.append("请至少勾选一项功能：多系统安装 / 随身系统 / 日常纯资料。")

    if feat.multiboot and feat.portable and config.windows_portable.mode == WindowsPortableMode.WTG_DIRECT:
        errors.append(
            "功能冲突：Windows To Go 会独占整块磁盘并覆盖引导分区，无法与【多系统安装】共存！"
            "请改选“Ventoy + VHD/VHDX 虚拟硬盘”，或取消勾选【多系统安装】。"
        )

    # 2. Hard safety checks
    if dev.is_system_disk:
        errors.append(f"安全阻止：{dev.name} ({dev.device_id}) 被识别为系统/引导盘，严禁对其写入！")
    if not (dev.is_usb or dev.is_removable) and not vs.allow_non_usb:
        errors.append(
            f"安全阻止：{dev.name} ({dev.device_id}) 不是 USB / 可移动设备。"
            "如确需操作，请在高级版勾选“允许非 USB 磁盘”。"
        )
    if dev.is_demo and not config.dry_run:
        warnings.append("当前选择的是【演示设备】，将自动以演练模式生成方案与配置文件，不会修改任何磁盘。")

    # 3. Space & filesystem checks
    estimated = _estimate_required_bytes(config)
    free_after = dev.size_bytes - estimated
    if dev.size_bytes > 0 and estimated > dev.size_bytes:
        errors.append(
            f"空间不足：当前配置预计需要 {format_bytes(estimated)}，但目标设备仅 {format_bytes(dev.size_bytes)}。"
        )

    if vs.filesystem == FileSystemType.FAT32:
        for img in config.images:
            size = img.size_bytes or (Path(img.path).stat().st_size if Path(img.path).is_file() else 0)
            if size >= 4 * 1024**3:
                errors.append(
                    f"文件系统限制：FAT32 不支持大于 4GB 的单个文件（{img.name}），请改用 exFAT 或 NTFS。"
                )
        if feat.portable and config.persistence.enabled and config.persistence.size_mb >= 4096:
            errors.append("文件系统限制：FAT32 不支持 >=4GB 的持久化镜像文件，请改用 exFAT 或 NTFS。")

    # 4. Feature-specific warnings
    if feat.is_storage_only:
        if config.images:
            warnings.append("当前仅勾选【日常纯资料】，不会写入引导分区；已选文件将作为普通文件放入资料目录。")
        warnings.append(f"破坏性操作提醒：格式化操作会清空 {dev.name} 上的现有数据，请提前备份！")
    elif config.is_wtg_mode:
        if dev.size_bytes < 64 * 1024**3:
            warnings.append("随身运行 Windows 建议至少使用 64GB 以上容量，并强烈推荐使用移动固态硬盘 (PSSD)。")
        else:
            warnings.append("性能提示：直接运行 Windows 请优先使用 USB 3.2 Gen2 移动固态硬盘，普通 U 盘会明显卡顿。")
        if feat.storage:
            warnings.append("已同时勾选【日常纯资料】：Windows To Go 独立盘将在系统盘根目录创建 /MyFiles/ 文件夹供日常存放资料。")
        warnings.append(f"破坏性操作提醒：Windows To Go 会清空 {dev.name} 上的全部数据！")
    else:
        if feat.portable:
            if config.windows_portable.mode == WindowsPortableMode.VHD_VENTOY:
                if dev.size_bytes < 64 * 1024**3:
                    warnings.append("随身运行 Windows 建议至少使用 64GB 以上容量，并强烈推荐使用移动固态硬盘 (PSSD)。")
                else:
                    warnings.append("性能提示：直接运行 Windows 请优先使用 USB 3.2 Gen2 移动固态硬盘，普通 U 盘会明显卡顿。")
            if config.persistence.enabled and os_name.lower().startswith("win"):
                warnings.append(
                    f"Windows 原生无法直接创建 ext4 持久化镜像，建议从 Ventoy 官方下载预制镜像：{VENTOY_BACKEND_RELEASES_URL}"
                )
            if not config.persistence.enabled and config.windows_portable.mode == WindowsPortableMode.NONE:
                warnings.append("已勾选【随身系统】，但未开启 Linux 持久化也未启用 Windows 随身运行；请至少勾选其一。")
        if not feat.multiboot and feat.portable and config.persistence.enabled:
            warnings.append("提示：Linux 持久化随身系统仍需在 /ISO/ 中放置对应的 Live ISO 镜像才能引导。")
        if not vs.update_only and not vs.non_destructive:
            warnings.append(f"破坏性操作提醒：首次安装 Ventoy 会格式化并清空 {dev.name} 上的全部数据！")
        if vs.non_destructive:
            warnings.append("已开启无损安装模式：仍建议操作前备份 U 盘重要资料。")

        if vs.secure_boot_enabled:
            warnings.append(
                "安全启动 (Secure Boot) 提示：若目标电脑开启了 Secure Boot，首次从 U 盘启动时按屏幕提示导入 "
                "VTOYEFI 分区内的 ENROLL_THIS_KEY_IN_MOKMANAGER.cer 证书即可（只需一次）。"
            )
        else:
            warnings.append("已关闭 Secure Boot 支持：启动前可能需要在目标电脑 BIOS 中手动关闭 Secure Boot。")

    # 5. Build steps, commands & folder layout
    ventoy_json: dict = {}
    sdir = vs.storage_dir_name.strip().strip("/") or "MyFiles"
    label = vs.volume_label.strip() or "USBStudio"

    if feat.is_storage_only:
        steps = [
            f"校验目标磁盘安全属性（{dev.name}, {dev.device_id}）",
            f"初始化并格式化整个 U 盘为 {vs.filesystem.value}（分区表：{vs.partition_style.value}，卷标：{label}）",
            f"创建日常资料目录 /{sdir}/ 与使用说明",
        ]
        if config.images:
            steps.append(f"复制 {len(config.images)} 个已选文件到 /{sdir}/")
        if os_name.lower().startswith("win"):
            disk_num = extract_windows_phydrive_number(dev.device_id)
            fs_ps = "exFAT" if vs.filesystem == FileSystemType.EXFAT else vs.filesystem.value
            commands.append(
                f"Clear-Disk -Number {disk_num if disk_num is not None else '<N>'} -RemoveData -Confirm:$false; "
                f"Initialize-Disk -Number {disk_num if disk_num is not None else '<N>'} -PartitionStyle {vs.partition_style.value}; "
                f"New-Partition -DiskNumber {disk_num if disk_num is not None else '<N>'} -UseMaximumSize -AssignDriveLetter | "
                f"Format-Volume -FileSystem {fs_ps} -NewFileSystemLabel '{label}' -Confirm:$false"
            )
        else:
            mkfs_map = {
                FileSystemType.EXFAT: "mkfs.exfat",
                FileSystemType.NTFS: "mkfs.ntfs -f",
                FileSystemType.FAT32: "mkfs.vfat -F 32",
                FileSystemType.EXT4: "mkfs.ext4 -F",
            }
            commands.append(f"sudo parted -s {dev.device_id} mklabel {vs.partition_style.value.lower()} mkpart primary 1MiB 100%")
            commands.append(f"sudo {mkfs_map.get(vs.filesystem, 'mkfs.exfat')} {dev.device_id}1")

        folder_layout = [
            f"{label} (整盘全部空间, {vs.filesystem.value} · 无隐藏引导分区)/",
            f"  └── {sdir}/  （日常文档 / 照片 / 软件）",
        ]
        for img in config.images:
            folder_layout.append(f"        └── {Path(img.path).name}")
        secure_boot_note = "纯日常资料盘不包含系统引导，不受 Secure Boot 限制，也无需导入证书。"
    elif config.is_wtg_mode:
        disk_num = extract_windows_phydrive_number(dev.device_id)
        steps = [
            f"校验目标磁盘安全属性（{dev.name}, {dev.device_id}）",
            "生成 Windows To Go (WTG) 独立执行脚本（需管理员权限运行）",
            "创建 GPT 分区：260MB FAT32 ESP 引导分区 + 剩余 NTFS Windows 系统分区",
            "使用 DISM 释放 install.wim / install.esd 到 U 盘系统分区",
            "使用 bcdboot 写入 UEFI 启动引导",
        ]
        if feat.storage:
            steps.append(f"在系统盘根目录预留日常资料目录 /{sdir}/")
        if vs.copy_secure_boot_guide:
            steps.append("生成《安全启动与启动指南》")

        commands.append(
            f"powershell -ExecutionPolicy Bypass -File scripts\\create_wtg.ps1 -IsoPath <WinISO> -DiskNumber {disk_num if disk_num is not None else '<N>'}"
        )
        folder_layout = [
            "ESP (260 MB, FAT32, SYSTEM)/EFI/Boot/bootx64.efi",
            "WindowsToGo (剩余全部空间, NTFS)/Windows/",
            "WindowsToGo/Users/",
        ]
        if feat.storage:
            folder_layout.append(f"WindowsToGo/{sdir}/  （日常文档 / 照片 / 软件）")
        secure_boot_note = "Windows To Go 使用微软官方 UEFI 引导文件，一般可直接通过 Secure Boot 启动。"
    else:
        ventoy_json = build_ventoy_json(config)
        ventoy_cmd = build_ventoy_cli_command(config, host_os=os_name)
        commands.append(" ".join(ventoy_cmd))
        steps.append(f"校验目标磁盘安全属性（{dev.name}, {dev.device_id}）")
        if vs.auto_download_ventoy and not vs.ventoy_dir:
            steps.append("检查或自动下载官方最新 Ventoy 工具包（支持 UEFI CA 2023）")
        steps.append(
            "无损升级 Ventoy 引导"
            if vs.update_only
            else ("无损安装 Ventoy 引导" if vs.non_destructive else "安装 Ventoy 双分区（隐藏 VTOYEFI 引导分区 + 数据大分区）")
        )
        if vs.filesystem != FileSystemType.EXFAT and not vs.update_only:
            steps.append(f"将第一数据分区格式化为 {vs.filesystem.value}（卷标：{label}）")
            if os_name.lower().startswith("win"):
                commands.append(f"format <VentoyDrive>: /FS:{vs.filesystem.value} /Q /V:{label}")
            else:
                mkfs_map = {
                    FileSystemType.NTFS: "mkfs.ntfs -f",
                    FileSystemType.FAT32: "mkfs.vfat -F 32",
                    FileSystemType.EXT4: "mkfs.ext4 -F",
                }
                commands.append(f"sudo {mkfs_map.get(vs.filesystem, 'mkfs.exfat')} {dev.device_id}1")

        search_dir = vs.search_root.strip().strip("/") or "ISO"
        folder_layout = [
            "VTOYEFI (32 MB, 隐藏引导分区)/EFI/BOOT/",
        ]
        if vs.secure_boot_enabled:
            folder_layout.append("VTOYEFI/ENROLL_THIS_KEY_IN_MOKMANAGER.cer  ← 首次安全启动需导入")

        folder_layout.append(f"{label} (剩余空间, {vs.filesystem.value})/")
        if feat.multiboot or (feat.portable and config.persistence.enabled):
            folder_layout.append(f"  ├── {search_dir}/  （存放系统 ISO 镜像）")
            for img in config.images:
                folder_layout.append(f"  │     └── {Path(img.path).name}")

        if config.images:
            steps.append(
                f"复制 {len(config.images)} 个系统镜像到 /{search_dir}/"
                + ("（并校验 SHA-256）" if vs.verify_sha256_before_copy else "")
            )

        if feat.portable and config.persistence.enabled:
            steps.append(
                f"准备 Linux 持久化镜像 /persistence/{config.persistence.image_filename} "
                f"({config.persistence.size_mb} MB, {config.persistence.filesystem}, 卷标 {config.persistence.effective_label})"
            )
            folder_layout.append("  ├── persistence/")
            folder_layout.append(f"  │     └── {config.persistence.image_filename} ({config.persistence.size_mb} MB)")

        if feat.portable and config.windows_portable.mode == WindowsPortableMode.VHD_VENTOY:
            steps.append(
                f"生成 Windows VHDX 创建脚本与指引（/VHD/{config.windows_portable.vhd_filename}, {config.windows_portable.vhd_size_gb} GB）"
            )
            folder_layout.append("  ├── VHD/")
            folder_layout.append(f"  │     └── {config.windows_portable.vhd_filename} (需配合 ventoy_vhdboot.img)")

        if feat.storage and vs.create_storage_dir:
            steps.append(f"创建日常资料目录 /{sdir}/ 与使用说明")
            folder_layout.append(f"  ├── {sdir}/  （日常文档 / 照片 / 软件，与启动镜像互不干扰）")

        steps.append("写入 /ventoy/ventoy.json 个性化与插件配置")
        folder_layout.append("  ├── ventoy/ventoy.json")
        if vs.copy_secure_boot_guide:
            steps.append("写入《安全启动证书导入说明.txt》到 U 盘根目录")
            folder_layout.append("  └── 安全启动证书导入说明.txt")

        secure_boot_note = (
            f"共 {len(MOK_STEPS_ZH)} 步：开机遇 Security Violation -> Enter -> Enroll key from disk -> VTOYEFI -> "
            "ENROLL_THIS_KEY_IN_MOKMANAGER.cer -> Continue -> Yes -> Reboot。"
            if vs.secure_boot_enabled
            else "已关闭 Secure Boot 支持；请在目标电脑 BIOS 中关闭 Secure Boot。"
        )

    return BuildPlan(
        steps=steps,
        commands=commands,
        warnings=warnings,
        errors=errors,
        estimated_bytes=estimated,
        free_after_bytes=free_after,
        ventoy_config=ventoy_json,
        folder_layout=folder_layout,
        secure_boot_note=secure_boot_note,
        is_valid=len(errors) == 0,
        uses_ventoy=config.uses_ventoy,
    )
