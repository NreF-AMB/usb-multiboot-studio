"""Secure Boot / MOK certificate enrollment guide and inspection helpers."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from .models import USBDevice

CERT_FILENAME = "ENROLL_THIS_KEY_IN_MOKMANAGER.cer"

BIOS_HOTKEYS: list[tuple[str, str, str]] = [
    ("Lenovo / ThinkPad", "F12（启动菜单） / F1 or F2（BIOS）", "部分笔记本侧边有 Novo 小孔"),
    ("Dell 戴尔", "F12（启动菜单） / F2（BIOS）", "在 Boot Sequence 中选 UEFI USB"),
    ("HP 惠普", "F9（启动菜单） / F10（BIOS）", "ESC 可打开启动选项总菜单"),
    ("ASUS 华硕", "F8 或 ESC（启动菜单） / Del 或 F2（BIOS）", "ROG/主板多为 F8"),
    ("Acer 宏碁", "F12（启动菜单） / F2（BIOS）", "需在 BIOS 先开启 F12 Boot Menu"),
    ("MSI 微星", "F11（启动菜单） / Del（BIOS）", "选 UEFI: USB 设备"),
    ("Gigabyte 技嘉", "F12（启动菜单） / Del（BIOS）", "主板统一快捷键"),
    ("Huawei 华为 / Honor 荣耀", "F12（启动菜单） / F2（BIOS）", "按住电源开机后连按"),
    ("Apple / Surface", "Surface：按住音量下 + 电源键", "Surface 安全启动菜单在 UEFI 中管理"),
]

MOK_STEPS_ZH: list[tuple[str, str]] = [
    (
        "第 1 步：开机选择从 U 盘启动",
        "插好制作完成的 U 盘，重启电脑并连按对应品牌的“启动菜单”快捷键（见下方对照表），选择带有 UEFI 前缀的 U 盘。",
    ),
    (
        "第 2 步：遇到蓝屏安全提示不要慌",
        "如果目标电脑开启了 Secure Boot（安全启动），屏幕会出现蓝底白字提示：\n"
        "\"Verification failed: (0x1A) Security Violation\"。\n"
        "这是正常现象！直接按回车键（OK）。",
    ),
    (
        "第 3 步：进入 Shim UEFI Key Management",
        "随后会出现 \"Press any key to perform MOK management\"，在倒计时结束前按任意键进入蓝色菜单。",
    ),
    (
        "第 4 步：从磁盘导入证书",
        "使用键盘方向键选择 \"Enroll key from disk\"（从磁盘导入密钥）并回车。",
    ),
    (
        "第 5 步：选择 VTOYEFI 分区与证书文件",
        "选择名为 \"VTOYEFI\" 的分区，找到并选中文件：\n"
        "ENROLL_THIS_KEY_IN_MOKMANAGER.cer\n"
        "按回车确认。",
    ),
    (
        "第 6 步：确认并重启",
        "依次选择 \"Continue\" -> \"Yes\" 完成导入，最后选择 \"Reboot\" 重启电脑。\n"
        "之后这台电脑再插这个 U 盘就可以直接启动，无需重复操作！（每台电脑通常只需导入一次）",
    ),
]

ALTERNATIVE_TIP_ZH = (
    "备选方案（如果不想导入证书，或极少数主板不兼容 MOK Manager）：\n"
    "1. 重启进入 BIOS，找到 Security / Boot / Authentication 中的 \"Secure Boot\"，临时设为 Disabled。\n"
    "2. 装完系统或使用完随身系统后，再进 BIOS 重新开启 Secure Boot 即可。\n"
    "3. 建议始终使用最新 Ventoy 1.1.x+ 版本，以更好兼容 2023+ 新版 UEFI CA 证书主板。"
)


@dataclass
class CertInspectionResult:
    found: bool
    cert_path: str = ""
    sha256: str = ""
    message_zh: str = ""


def inspect_mok_certificate(device: USBDevice | None = None, custom_dir: str = "") -> CertInspectionResult:
    """Look for ENROLL_THIS_KEY_IN_MOKMANAGER.cer on mounted partitions or a given folder."""
    search_roots: list[Path] = []
    if custom_dir:
        search_roots.append(Path(custom_dir))
    if device:
        for mp in device.mountpoints:
            if mp:
                search_roots.append(Path(mp))
        for p in device.partitions:
            if p.mountpoint:
                search_roots.append(Path(p.mountpoint))

    for root in search_roots:
        for candidate in (root / CERT_FILENAME, root / "EFI" / CERT_FILENAME):
            try:
                if candidate.is_file():
                    digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
                    return CertInspectionResult(
                        found=True,
                        cert_path=str(candidate),
                        sha256=digest,
                        message_zh=f"已检测到安全启动证书：{candidate}",
                    )
            except OSError:
                continue

    if device and device.has_mok_cert:
        return CertInspectionResult(
            found=True,
            cert_path=f"VTOYEFI:/{CERT_FILENAME}",
            message_zh="已检测到该设备包含 Ventoy 安全启动证书（位于隐藏分区 VTOYEFI 内）。",
        )

    return CertInspectionResult(
        found=False,
        message_zh=(
            "未在当前可见挂载目录找到证书文件（这是正常的：Windows 通常会隐藏 VTOYEFI 小分区，"
            "开机引导时 MokManager 可以直接读取它）。"
        ),
    )


def render_secure_boot_guide_text(secure_boot_enabled: bool = True, device_name: str = "") -> str:
    """Generate a standalone UTF-8 text guide (also copied to the USB drive)."""
    lines = [
        "============================================================",
        "  USB MultiBoot Studio — 安全启动 (Secure Boot) 证书导入指南",
        "============================================================",
        "",
    ]
    if device_name:
        lines.append(f"制作目标设备：{device_name}")
    lines.append(f"Secure Boot 支持状态：{'已开启（推荐）' if secure_boot_enabled else '已关闭（需在 BIOS 关闭 Secure Boot）'}")
    lines.append("")
    if not secure_boot_enabled:
        lines.extend([
            "你制作时关闭了 Secure Boot 支持。",
            "如果开机时无法识别此 U 盘，请进入主板 BIOS 将 Secure Boot 设为 Disabled。",
            "",
        ])
    else:
        lines.append("为什么第一次在新电脑上启动可能看到蓝色报错框？")
        lines.append("因为现代电脑默认开启 UEFI 安全启动，只信任预装证书。只需导入一次 Ventoy 证书即可永久放行。")
        lines.append("")
        for title, body in MOK_STEPS_ZH:
            lines.append(f"【{title}】")
            lines.append(body)
            lines.append("")
    lines.append("------------------------------------------------------------")
    lines.append(ALTERNATIVE_TIP_ZH)
    lines.append("")
    lines.append("常见电脑品牌启动菜单 / BIOS 快捷键：")
    for brand, keys, tip in BIOS_HOTKEYS:
        lines.append(f"  - {brand:<22} | {keys} | {tip}")
    lines.append("")
    lines.append("提示：日常只需把此文档留在 U 盘资料区，重启遇到蓝屏提示时可用手机拍照对照操作。")
    return "\n".join(lines) + "\n"
