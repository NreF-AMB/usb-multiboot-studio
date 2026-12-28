"""Safe USB build executor supporting Dry-Run artifacts, pure storage, WTG, and Ventoy builds."""

from __future__ import annotations

import json
import os
import platform
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .downloader import compute_sha256, fetch_and_extract_ventoy, verify_sha256
from .models import BuildConfig, BuildResult, FileSystemType, WindowsPortableMode, format_bytes, get_app_dir
from .planner import generate_build_plan
from .secure_boot import inspect_mok_certificate, render_secure_boot_guide_text
from .usb_detector import extract_windows_phydrive_number, hidden_subprocess_kwargs
from .ventoy import (
    build_ventoy_cli_command,
    create_persistence_image_linux,
    dump_ventoy_json,
)
from .windows_portable import write_windows_portable_scripts

LogCallback = Callable[[str], None]
ProgressPctCallback = Callable[[float, str], None]


def _copy_with_progress(
    src: Path,
    dst: Path,
    progress_cb: ProgressPctCallback | None = None,
    start_pct: float = 40.0,
    end_pct: float = 80.0,
    cancel_event: threading.Event | None = None,
) -> None:
    total = src.stat().st_size
    copied = 0
    chunk_size = 4 * 1024 * 1024
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        while True:
            if cancel_event and cancel_event.is_set():
                raise InterruptedError("用户已取消复制操作")
            buf = fin.read(chunk_size)
            if not buf:
                break
            fout.write(buf)
            copied += len(buf)
            if progress_cb and total > 0:
                frac = copied / total
                pct = start_pct + (end_pct - start_pct) * frac
                progress_cb(pct, f"复制 {src.name} ({format_bytes(copied)} / {format_bytes(total)})")


def _find_data_mountpoint(config: BuildConfig) -> Path | None:
    for letter in config.device.drive_letters:
        root = Path(f"{letter}\\")
        if root.exists():
            return root
    for mp in config.device.mountpoints:
        p = Path(mp)
        if p.exists():
            return p
    return None


def _run_ventoy_windows(
    cmd: list[str],
    ventoy_dir: Path,
    log: LogCallback,
    progress_cb: ProgressPctCallback | None,
) -> None:
    """Invoke Ventoy2Disk.exe VTOYCLI and poll cli_percent.txt / cli_done.txt."""
    for name in ("cli_log.txt", "cli_percent.txt", "cli_done.txt"):
        p = ventoy_dir / name
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass

    log(f"执行命令：{' '.join(cmd)}")
    proc = subprocess.Popen(cmd, cwd=str(ventoy_dir), **hidden_subprocess_kwargs())
    done_file = ventoy_dir / "cli_done.txt"
    pct_file = ventoy_dir / "cli_percent.txt"
    log_file = ventoy_dir / "cli_log.txt"

    while proc.poll() is None:
        if pct_file.exists():
            try:
                raw = pct_file.read_text(encoding="utf-8", errors="ignore").strip()
                if raw.isdigit() and progress_cb:
                    progress_cb(15.0 + int(raw) * 0.25, f"正在写入 Ventoy 引导 ({raw}%)...")
            except OSError:
                pass
        if done_file.exists():
            break
        time.sleep(0.4)

    result_code = done_file.read_text(encoding="utf-8", errors="ignore").strip() if done_file.exists() else str(proc.returncode)
    if log_file.exists():
        tail = log_file.read_text(encoding="utf-8", errors="ignore").splitlines()[-15:]
        for line in tail:
            log(f"  [Ventoy] {line}")

    if result_code != "0":
        raise RuntimeError(f"Ventoy 安装失败（返回码：{result_code}）。请确认已使用管理员权限运行，且没有杀毒软件拦截。")


def _generate_storage_format_ps1(config: BuildConfig) -> str:
    disk_num = extract_windows_phydrive_number(config.device.device_id)
    num_str = str(disk_num) if disk_num is not None else "<USB磁盘编号>"
    fs = "exFAT" if config.ventoy.filesystem == FileSystemType.EXFAT else config.ventoy.filesystem.value
    label = (config.ventoy.volume_label.strip() or "USBStudio").replace("'", "")
    pt = config.ventoy.partition_style.value
    sdir = (config.ventoy.storage_dir_name.strip().strip("/") or "MyFiles").replace("'", "")

    return f"""#requires -RunAsAdministrator
<#
  USB MultiBoot Studio — 日常纯资料盘安全格式化脚本
  注意：不会写入任何引导分区，清空磁盘后将其格式化为普通 {fs} 数据盘。
#>
param(
    [int]$DiskNumber = {num_str}
)
$ErrorActionPreference = "Stop"

$disk = Get-Disk -Number $DiskNumber
if ($disk.IsBoot -or $disk.IsSystem) {{
    throw "安全阻止：磁盘 #$DiskNumber 是系统/引导盘，严禁格式化！"
}}
if ($disk.BusType -ne "USB") {{
    throw "安全阻止：磁盘 #$DiskNumber 不是 USB 设备 (BusType=$($disk.BusType))。"
}}

Write-Host "即将格式化磁盘 #$DiskNumber : $($disk.FriendlyName) ($([math]::Round($disk.Size / 1GB, 1)) GB) -> {fs}" -ForegroundColor Red
$confirm = Read-Host "确认请输入 ERASE-$DiskNumber"
if ($confirm -ne "ERASE-$DiskNumber") {{
    Write-Host "已取消。" -ForegroundColor Yellow
    exit 1
}}

Clear-Disk -Number $DiskNumber -RemoveData -Confirm:$false
Initialize-Disk -Number $DiskNumber -PartitionStyle {pt}
$part = New-Partition -DiskNumber $DiskNumber -UseMaximumSize -AssignDriveLetter
Format-Volume -Partition $part -FileSystem {fs} -NewFileSystemLabel '{label}' -Confirm:$false | Out-Null

$drive = "$($part.DriveLetter):"
$myfiles = Join-Path $drive "{sdir}"
New-Item -ItemType Directory -Path $myfiles -Force | Out-Null
"日常资料目录（文档 / 照片 / 软件）" | Set-Content -Path (Join-Path $myfiles "README.txt") -Encoding UTF8
Write-Host "完成！日常资料盘已就绪：$drive" -ForegroundColor Green
"""


def execute_build(
    config: BuildConfig,
    *,
    log_cb: LogCallback | None = None,
    progress_cb: ProgressPctCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> BuildResult:
    logs: list[str] = []
    artifacts: list[str] = []
    feat = config.features

    def log(msg: str) -> None:
        logs.append(msg)
        if log_cb:
            log_cb(msg)

    def set_progress(pct: float, msg: str) -> None:
        if progress_cb:
            progress_cb(max(0.0, min(100.0, pct)), msg)

    is_dry = config.dry_run or config.device.is_demo
    plan = generate_build_plan(config)
    if not plan.is_valid:
        for err in plan.errors:
            log(f"[错误] {err}")
        return BuildResult(
            success=False,
            dry_run=is_dry,
            summary="构建计划未通过安全校验",
            logs=logs,
            errors=plan.errors,
            uses_ventoy=config.uses_ventoy,
        )

    for warn in plan.warnings:
        log(f"[提示] {warn}")

    # Dry-run or Demo mode
    if is_dry:
        set_progress(10.0, "正在生成演练输出文件...")
        base_out = (
            Path(config.output_dir)
            if config.output_dir
            else get_app_dir() / "usb_studio_output" / f"plan_{int(time.time())}"
        )
        base_out.mkdir(parents=True, exist_ok=True)
        log(f"[演练模式] 功能组合：{feat.summary_zh}")
        log(f"[演练模式] 不会修改任何磁盘，输出目录：{base_out}")

        sdir = config.ventoy.storage_dir_name.strip().strip("/") or "MyFiles"
        if feat.storage and (config.ventoy.create_storage_dir or feat.is_storage_only):
            myfiles = base_out / sdir
            myfiles.mkdir(exist_ok=True)
            readme = myfiles / "README.txt"
            readme.write_text(
                "这里是你日常保存文档、照片、软件的目录。\n"
                + (
                    "只要不删除 /ISO/ 和 /ventoy/ 文件夹，可像普通 U 盘一样自由增删文件。\n"
                    if config.uses_ventoy
                    else "这是普通数据盘，可自由存放各类个人资料。\n"
                ),
                encoding="utf-8",
            )
            artifacts.append(str(readme))

        if feat.is_storage_only:
            fmt_script = base_out / "scripts" / "format_storage_usb.ps1"
            fmt_script.parent.mkdir(parents=True, exist_ok=True)
            fmt_script.write_text(_generate_storage_format_ps1(config), encoding="utf-8")
            artifacts.append(str(fmt_script))
            log(f"已生成纯资料盘格式化脚本：{fmt_script}")
        elif config.is_wtg_mode:
            scripts = write_windows_portable_scripts(config, base_out / "scripts")
            for sp in scripts:
                artifacts.append(str(sp))
                log(f"已生成 Windows To Go 脚本：{sp}")
            if config.ventoy.copy_secure_boot_guide:
                guide = base_out / "安全启动证书导入说明.txt"
                guide.write_text(
                    "Windows To Go 使用微软官方 UEFI 引导，通常可直接通过 Secure Boot 启动。\n",
                    encoding="utf-8",
                )
                artifacts.append(str(guide))
        else:
            ventoy_dir = base_out / "ventoy"
            ventoy_dir.mkdir(exist_ok=True)
            vjson_path = ventoy_dir / "ventoy.json"
            vjson_path.write_text(dump_ventoy_json(plan.ventoy_config), encoding="utf-8")
            artifacts.append(str(vjson_path))
            log(f"已生成 Ventoy 配置：{vjson_path}")

            if feat.multiboot or (feat.portable and config.persistence.enabled):
                search_dir = config.ventoy.search_root.strip().strip("/") or "ISO"
                (base_out / search_dir).mkdir(exist_ok=True)

            if config.ventoy.copy_secure_boot_guide:
                guide = base_out / "安全启动证书导入说明.txt"
                guide.write_text(
                    render_secure_boot_guide_text(
                        secure_boot_enabled=config.ventoy.secure_boot_enabled,
                        device_name=config.device.display_name,
                    ),
                    encoding="utf-8",
                )
                artifacts.append(str(guide))
                log(f"已生成安全启动证书指南：{guide}")

            if feat.portable and config.persistence.enabled:
                pdir = base_out / "persistence"
                pdir.mkdir(exist_ok=True)
                p_cmds = create_persistence_image_linux(
                    pdir / config.persistence.image_filename,
                    config.persistence,
                    dry_run=True,
                )
                note = pdir / "CREATE_PERSISTENCE.txt"
                note.write_text(
                    "Linux 下创建持久化镜像的命令：\n"
                    + "\n".join(p_cmds)
                    + "\n\nWindows 下可直接从 Ventoy 官方下载预制镜像：\n"
                    "https://github.com/ventoy/backend/releases\n",
                    encoding="utf-8",
                )
                artifacts.append(str(note))

            if feat.portable and config.windows_portable.mode == WindowsPortableMode.VHD_VENTOY:
                scripts = write_windows_portable_scripts(config, base_out / "scripts")
                for sp in scripts:
                    artifacts.append(str(sp))
                    log(f"已生成 Windows VHDX 随身系统脚本：{sp}")

        plan_json = base_out / "build_plan.json"
        plan_json.write_text(json.dumps(plan.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        artifacts.append(str(plan_json))

        cmds_file = base_out / "commands.txt"
        cmds_file.write_text("\n".join(plan.commands) + "\n", encoding="utf-8")
        artifacts.append(str(cmds_file))

        set_progress(100.0, "演练方案生成完成！")
        return BuildResult(
            success=True,
            dry_run=True,
            summary=f"演练模式完成（{feat.summary_zh}）：已生成 {len(artifacts)} 个文件至 {base_out}",
            logs=logs,
            artifacts=artifacts,
            mok_cert_found=config.device.has_mok_cert,
            uses_ventoy=config.uses_ventoy,
        )

    # Real execution path
    try:
        # Pure storage mode -> generate safe PowerShell format script (Windows) or inform Linux
        if feat.is_storage_only:
            out_dir = Path(config.output_dir) if config.output_dir else get_app_dir() / "usb_studio_output" / "storage"
            out_dir.mkdir(parents=True, exist_ok=True)
            fmt_script = out_dir / "format_storage_usb.ps1"
            fmt_script.write_text(_generate_storage_format_ps1(config), encoding="utf-8")
            artifacts.append(str(fmt_script))
            log(f"已生成安全校验格式化脚本：{fmt_script}")
            set_progress(100.0, "已生成纯资料盘格式化脚本")
            return BuildResult(
                success=True,
                dry_run=False,
                summary="为确保数据安全，已生成带系统盘拦截的纯资料盘格式化脚本，请以管理员身份运行。",
                logs=logs,
                artifacts=artifacts,
                uses_ventoy=False,
            )

        # Windows To Go mode -> dedicated script
        if config.is_wtg_mode:
            out_dir = Path(config.output_dir) if config.output_dir else get_app_dir() / "usb_studio_output" / "wtg"
            scripts = write_windows_portable_scripts(config, out_dir)
            for sp in scripts:
                artifacts.append(str(sp))
                log(f"已生成 Windows To Go 执行脚本：{sp}")
            set_progress(100.0, "已生成 Windows To Go 制作脚本")
            return BuildResult(
                success=True,
                dry_run=False,
                summary="Windows To Go 需要管理员权限执行 DiskPart/DISM，已生成安全校验脚本。",
                logs=logs,
                artifacts=artifacts,
                uses_ventoy=False,
            )

        # Ventoy build path
        set_progress(5.0, "检查 Ventoy 工具...")
        ventoy_dir = Path(config.ventoy.ventoy_dir) if config.ventoy.ventoy_dir else None
        if not ventoy_dir or not ventoy_dir.exists():
            if not config.ventoy.auto_download_ventoy:
                raise RuntimeError("未指定 Ventoy 目录且已禁用自动下载。")
            cache_dir = get_app_dir() / "tools" / "ventoy"
            os_tag = "windows" if platform.system() == "Windows" else "linux"
            log(f"正在从 GitHub 下载最新版 Ventoy ({os_tag})...")
            ventoy_dir, version = fetch_and_extract_ventoy(cache_dir, target_os=os_tag, cancel_event=cancel_event)
            config.ventoy.ventoy_dir = str(ventoy_dir)
            log(f"已就绪：Ventoy {version} ({ventoy_dir})")

        set_progress(15.0, "正在安装/更新 Ventoy 引导分区...")
        cmd = build_ventoy_cli_command(config)
        if platform.system() == "Windows":
            _run_ventoy_windows(cmd, ventoy_dir, log, progress_cb)
        else:
            log(f"执行命令：{' '.join(cmd)}")
            proc = subprocess.run(cmd, input="y\ny\n", capture_output=True, text=True, check=False)
            if proc.stdout:
                for line in proc.stdout.splitlines()[-15:]:
                    log(f"  [Ventoy] {line}")
            if proc.returncode != 0:
                raise RuntimeError(f"Ventoy2Disk.sh 执行失败：{proc.stderr or proc.stdout}")

        set_progress(40.0, "正在等待数据分区挂载...")
        time.sleep(2.0)
        mount_root = _find_data_mountpoint(config)
        if not mount_root:
            log("警告：未能自动定位 Ventoy 新挂载的数据分区，请重新插拔 U 盘后手动拷入镜像与 /ventoy/ventoy.json。")
            out_dir = get_app_dir() / "usb_studio_output" / "post_install"
            out_dir.mkdir(parents=True, exist_ok=True)
            vjson = out_dir / "ventoy.json"
            vjson.write_text(dump_ventoy_json(plan.ventoy_config), encoding="utf-8")
            artifacts.append(str(vjson))
            return BuildResult(
                success=True,
                dry_run=False,
                summary="Ventoy 引导已写入，但数据分区尚未自动挂载；配置文件已保存到本地输出目录。",
                logs=logs,
                artifacts=artifacts,
                uses_ventoy=True,
            )

        # Copy images
        search_dir = config.ventoy.search_root.strip().strip("/") or "ISO"
        iso_dest_dir = mount_root / search_dir
        iso_dest_dir.mkdir(parents=True, exist_ok=True)
        n_imgs = max(1, len(config.images))
        for idx, img in enumerate(config.images):
            src = Path(img.path)
            if not src.is_file():
                log(f"[跳过] 本地镜像不存在：{src}")
                continue
            dst = iso_dest_dir / src.name
            start_p = 40.0 + (idx / n_imgs) * 40.0
            end_p = 40.0 + ((idx + 1) / n_imgs) * 40.0
            log(f"正在复制镜像：{src.name} -> {dst}")
            _copy_with_progress(src, dst, progress_cb=set_progress, start_pct=start_p, end_pct=end_p, cancel_event=cancel_event)
            if config.ventoy.verify_sha256_before_copy:
                set_progress(end_p, f"正在校验 {src.name} SHA-256...")
                if img.sha256:
                    ok, actual = verify_sha256(dst, img.sha256)
                    if not ok:
                        raise ValueError(f"镜像校验失败 ({src.name})：实际 {actual}")
                    log(f"SHA-256 校验通过：{actual[:16]}...")
                else:
                    log(f"已计算 SHA-256：{compute_sha256(dst)}")

        # Persistence
        if feat.portable and config.persistence.enabled:
            pdir = mount_root / "persistence"
            pdir.mkdir(exist_ok=True)
            p_path = pdir / config.persistence.image_filename
            if os.name == "nt":
                log("提示：Windows 环境请从 https://github.com/ventoy/backend/releases 下载预制 persistence.dat 放入 /persistence/。")
            else:
                set_progress(85.0, "正在创建 Linux 持久化数据镜像...")
                create_persistence_image_linux(p_path, config.persistence, dry_run=False)
                log(f"已创建持久化镜像：{p_path}")

        # Windows VHD helper script
        if feat.portable and config.windows_portable.mode == WindowsPortableMode.VHD_VENTOY:
            (mount_root / "VHD").mkdir(exist_ok=True)
            scripts = write_windows_portable_scripts(config, mount_root / "scripts")
            for sp in scripts:
                artifacts.append(str(sp))

        # Storage directory
        if feat.storage and config.ventoy.create_storage_dir:
            sdir = config.ventoy.storage_dir_name.strip().strip("/") or "MyFiles"
            myfiles = mount_root / sdir
            myfiles.mkdir(exist_ok=True)
            (myfiles / "README.txt").write_text(
                "这里是你日常存放资料的目录，和 /ISO/ 系统镜像互不干扰。\n",
                encoding="utf-8",
            )

        # Write ventoy.json
        set_progress(92.0, "正在写入 /ventoy/ventoy.json...")
        vdir = mount_root / "ventoy"
        vdir.mkdir(exist_ok=True)
        vjson_path = vdir / "ventoy.json"
        vjson_path.write_text(dump_ventoy_json(plan.ventoy_config), encoding="utf-8")
        artifacts.append(str(vjson_path))

        # Write Secure Boot guide
        if config.ventoy.copy_secure_boot_guide:
            guide_path = mount_root / "安全启动证书导入说明.txt"
            guide_path.write_text(
                render_secure_boot_guide_text(
                    secure_boot_enabled=config.ventoy.secure_boot_enabled,
                    device_name=config.device.display_name,
                ),
                encoding="utf-8",
            )
            artifacts.append(str(guide_path))

        cert_info = inspect_mok_certificate(config.device)
        set_progress(100.0, "制作完成！")
        return BuildResult(
            success=True,
            dry_run=False,
            summary=f"制作完成（{feat.summary_zh}）！已写入 {mount_root}。",
            logs=logs,
            artifacts=artifacts,
            mok_cert_found=cert_info.found,
            mok_cert_path=cert_info.cert_path,
            uses_ventoy=True,
        )
    except Exception as exc:
        log(f"[失败] {exc}")
        return BuildResult(
            success=False,
            dry_run=False,
            summary=f"制作失败：{exc}",
            logs=logs,
            artifacts=artifacts,
            errors=[str(exc)],
            uses_ventoy=config.uses_ventoy,
        )
