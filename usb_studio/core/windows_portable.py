"""PowerShell script generators for Windows portable systems (VHD/VHDX & Windows To Go)."""

from __future__ import annotations

from pathlib import Path

from .models import BuildConfig, WindowsPortableMode


def generate_windows_vhd_script(config: BuildConfig, iso_path: str = "", target_dir: str = "F:\\VHD") -> str:
    """Generate a PowerShell script to create a Windows VHDX on the Ventoy USB drive using DISM."""
    wp = config.windows_portable
    vhd_size_mb = max(20, int(wp.vhd_size_gb)) * 1024
    vhd_type = "expandable" if wp.vhd_dynamic else "fixed"
    vhd_full = f"{target_dir.rstrip(chr(92))}\\{wp.vhd_filename}"
    iso_hint = iso_path or "C:\\path\\to\\Win11_x64.iso"

    return f"""#requires -RunAsAdministrator
<#
  USB MultiBoot Studio — Windows VHD/VHDX 随身系统制作脚本 (配合 Ventoy 使用)
  用法：右键以管理员身份打开 PowerShell，运行：
    .\\create_windows_vhd.ps1 -IsoPath "{iso_hint}" -VhdPath "{vhd_full}"
#>
param(
    [Parameter(Mandatory = $true)][string]$IsoPath,
    [string]$VhdPath = "{vhd_full}",
    [int]$SizeMB = {vhd_size_mb},
    [int]$ImageIndex = {int(wp.image_index)},
    [string]$VhdType = "{vhd_type}"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $IsoPath)) {{
    throw "找不到 Windows ISO 文件: $IsoPath"
}}

$vhdDir = Split-Path -Parent $VhdPath
if (-not (Test-Path $vhdDir)) {{
    New-Item -ItemType Directory -Path $vhdDir -Force | Out-Null
}}

Write-Host "[1/5] 挂载 Windows ISO..." -ForegroundColor Cyan
$mount = Mount-DiskImage -ImagePath $IsoPath -PassThru
$isoDrive = ($mount | Get-Volume).DriveLetter
try {{
    $wimPath = "${{isoDrive}}:\\sources\\install.wim"
    if (-not (Test-Path $wimPath)) {{
        $wimPath = "${{isoDrive}}:\\sources\\install.esd"
    }}
    if (-not (Test-Path $wimPath)) {{
        throw "ISO 中未找到 install.wim 或 install.esd"
    }}

    Write-Host "[2/5] 创建并挂载 VHDX 虚拟磁盘 ($VhdPath, $SizeMB MB, $VhdType)..." -ForegroundColor Cyan
    $dpCreate = @"
create vdisk file="$VhdPath" maximum=$SizeMB type=$VhdType
select vdisk file="$VhdPath"
attach vdisk
convert gpt
create partition primary
format fs=ntfs quick label="WinPortable"
assign letter=W
exit
"@
    $dpFile = Join-Path $env:TEMP "usb_studio_vhd_create.txt"
    $dpCreate | Set-Content -Path $dpFile -Encoding ASCII
    diskpart /s $dpFile | Out-Host
    Remove-Item $dpFile -Force -ErrorAction SilentlyContinue

    Write-Host "[3/5] 使用 DISM 释放 Windows 镜像 (Index=$ImageIndex)..." -ForegroundColor Cyan
    dism /Apply-Image /ImageFile:"$wimPath" /Index:$ImageIndex /ApplyDir:W:\\ | Out-Host

    Write-Host "[4/5] 提示：请确保 U 盘 /ventoy/ 目录下已放置 ventoy_vhdboot.img 插件！" -ForegroundColor Yellow
    Write-Host "      下载地址：https://github.com/ventoy/vhdisk/releases" -ForegroundColor Yellow

    Write-Host "[5/5] 卸载 VHDX 与 ISO..." -ForegroundColor Cyan
    $dpDetach = @"
select vdisk file="$VhdPath"
detach vdisk
exit
"@
    $dpDetachFile = Join-Path $env:TEMP "usb_studio_vhd_detach.txt"
    $dpDetach | Set-Content -Path $dpDetachFile -Encoding ASCII
    diskpart /s $dpDetachFile | Out-Host
    Remove-Item $dpDetachFile -Force -ErrorAction SilentlyContinue

    Write-Host "完成！重启后在 Ventoy 菜单中选择 $VhdPath 即可直接运行随身 Windows。" -ForegroundColor Green
}} finally {{
    Dismount-DiskImage -ImagePath $IsoPath | Out-Null
}}
"""


def generate_windows_wtg_script(config: BuildConfig, iso_path: str = "", disk_number: int | None = None) -> str:
    """Generate a PowerShell script for native Windows To Go (WTG) USB creation."""
    wp = config.windows_portable
    disk_arg = str(disk_number) if disk_number is not None else "<USB磁盘编号>"
    iso_hint = iso_path or "C:\\path\\to\\Win11_x64.iso"

    return f"""#requires -RunAsAdministrator
<#
  USB MultiBoot Studio — Windows To Go (WTG) 独立随身系统制作脚本
  警告：此操作会清空指定编号的整块 USB 磁盘！请先运行 Get-Disk 核对编号与容量。
  用法：
    .\\create_wtg.ps1 -IsoPath "{iso_hint}" -DiskNumber {disk_arg}
#>
param(
    [Parameter(Mandatory = $true)][string]$IsoPath,
    [Parameter(Mandatory = $true)][int]$DiskNumber,
    [int]$ImageIndex = {int(wp.image_index)}
)

$ErrorActionPreference = "Stop"

$disk = Get-Disk -Number $DiskNumber
if ($disk.IsBoot -or $disk.IsSystem) {{
    throw "安全阻止：磁盘 #$DiskNumber 是当前系统/引导盘，严禁操作！"
}}
if ($disk.BusType -ne "USB") {{
    throw "安全阻止：磁盘 #$DiskNumber 不是 USB 设备 (BusType=$($disk.BusType))。"
}}

Write-Host "即将清空磁盘 #$DiskNumber : $($disk.FriendlyName) ($([math]::Round($disk.Size / 1GB, 1)) GB)" -ForegroundColor Red
$confirm = Read-Host "确认请输入 ERASE-$DiskNumber"
if ($confirm -ne "ERASE-$DiskNumber") {{
    Write-Host "已取消操作。" -ForegroundColor Yellow
    exit 1
}}

$mount = Mount-DiskImage -ImagePath $IsoPath -PassThru
$isoDrive = ($mount | Get-Volume).DriveLetter
try {{
    $wimPath = "${{isoDrive}}:\\sources\\install.wim"
    if (-not (Test-Path $wimPath)) {{
        $wimPath = "${{isoDrive}}:\\sources\\install.esd"
    }}
    if (-not (Test-Path $wimPath)) {{
        throw "ISO 中未找到 install.wim 或 install.esd"
    }}

    Write-Host "[1/3] 初始化 GPT 分区 (ESP + NTFS Windows)..." -ForegroundColor Cyan
    $dpScript = @"
select disk $DiskNumber
clean
convert gpt
create partition efi size=260
format quick fs=fat32 label="SYSTEM"
assign letter=S
create partition primary
format quick fs=ntfs label="WindowsToGo"
assign letter=W
exit
"@
    $dpFile = Join-Path $env:TEMP "usb_studio_wtg.txt"
    $dpScript | Set-Content -Path $dpFile -Encoding ASCII
    diskpart /s $dpFile | Out-Host
    Remove-Item $dpFile -Force -ErrorAction SilentlyContinue

    Write-Host "[2/3] 释放 Windows 系统镜像 (Index=$ImageIndex)..." -ForegroundColor Cyan
    dism /Apply-Image /ImageFile:"$wimPath" /Index:$ImageIndex /ApplyDir:W:\\ | Out-Host

    Write-Host "[3/3] 写入 UEFI 启动引导..." -ForegroundColor Cyan
    bcdboot W:\\Windows /s S: /f UEFI | Out-Host

    Write-Host "Windows To Go 制作完成！重启选择 UEFI USB 即可直接进入随身 Windows。" -ForegroundColor Green
}} finally {{
    Dismount-DiskImage -ImagePath $IsoPath | Out-Null
}}
"""


def write_windows_portable_scripts(config: BuildConfig, out_dir: str | Path) -> list[Path]:
    """Write applicable Windows portable helper scripts to out_dir."""
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    iso_path = ""
    for img in config.images:
        if "win" in img.name.lower() or "win" in Path(img.path).name.lower():
            iso_path = img.path
            break

    if config.windows_portable.mode == WindowsPortableMode.VHD_VENTOY:
        p = root / "create_windows_vhd.ps1"
        p.write_text(generate_windows_vhd_script(config, iso_path=iso_path), encoding="utf-8")
        written.append(p)
    elif config.windows_portable.mode == WindowsPortableMode.WTG_DIRECT:
        p = root / "create_wtg.ps1"
        p.write_text(generate_windows_wtg_script(config, iso_path=iso_path), encoding="utf-8")
        written.append(p)
    return written
