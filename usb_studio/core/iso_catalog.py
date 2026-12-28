"""Curated official OS ISO catalog and lightweight release URL resolvers."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from .models import CatalogItem, PersistencePreset

USER_AGENT = "USB-MultiBoot-Studio/1.0 (+https://github.com/NreF-AMB/usb-multiboot-studio)"


CATALOG: list[CatalogItem] = [
    CatalogItem(
        id="ubuntu-24.04-lts",
        name="Ubuntu Desktop 24.04 LTS",
        family="linux",
        version="24.04 LTS (Noble)",
        arch="x86_64",
        approx_size_gb=5.9,
        description_zh="最稳妥的入门与日常 Linux 桌面，原生支持 Live 试用与持久化随身运行。",
        official_page="https://releases.ubuntu.com/noble/",
        resolver="ubuntu_noble",
        sha256_url="https://releases.ubuntu.com/noble/SHA256SUMS",
        supports_persistence=True,
        persistence_preset=PersistencePreset.UBUNTU,
        recommended_easy=True,
        filename_hint="ubuntu-24.04-desktop-amd64.iso",
        download_note_zh="自动从 Ubuntu 官方目录解析最新小版本 ISO 直链。",
    ),
    CatalogItem(
        id="linux-mint-22",
        name="Linux Mint 22 Cinnamon",
        family="linux",
        version="22.x LTS",
        arch="x86_64",
        approx_size_gb=2.9,
        description_zh="界面接近 Windows，上手零门槛，支持 Live 持久化随身系统。",
        official_page="https://linuxmint.com/download.php",
        resolver="linuxmint_22",
        supports_persistence=True,
        persistence_preset=PersistencePreset.UBUNTU,
        recommended_easy=True,
        filename_hint="linuxmint-22-cinnamon-64bit.iso",
        download_note_zh="自动从 Linux Mint 官方镜像索引解析最新 Cinnamon 64-bit ISO。",
    ),
    CatalogItem(
        id="debian-12-live",
        name="Debian Live Standard / KDE",
        family="linux",
        version="Stable Live",
        arch="x86_64",
        approx_size_gb=3.2,
        description_zh="极度稳定的服务器/桌面通用发行版，支持 persistence 持久化卷标。",
        official_page="https://cdimage.debian.org/debian-cd/current-live/amd64/iso-hybrid/",
        resolver="debian_live_xfce",
        sha256_url="https://cdimage.debian.org/debian-cd/current-live/amd64/iso-hybrid/SHA256SUMS",
        supports_persistence=True,
        persistence_preset=PersistencePreset.DEBIAN_KALI,
        filename_hint="debian-live-amd64-xfce.iso",
        download_note_zh="自动从 Debian 官方 current-live 目录获取最新 Xfce Live ISO。",
    ),
    CatalogItem(
        id="fedora-workstation",
        name="Fedora Workstation Live",
        family="linux",
        version="Latest",
        arch="x86_64",
        approx_size_gb=2.5,
        description_zh="内核与桌面环境最新，适合新笔记本硬件与开发者。",
        official_page="https://fedoraproject.org/workstation/download/",
        resolver=None,
        supports_persistence=False,
        persistence_preset=PersistencePreset.FEDORA,
        filename_hint="Fedora-Workstation-Live-x86_64.iso",
        download_note_zh="打开官方下载页获取最新 Workstation x86_64 ISO，也可直接粘贴镜像直链。",
    ),
    CatalogItem(
        id="arch-linux",
        name="Arch Linux Live",
        family="linux",
        version="Rolling (Latest)",
        arch="x86_64",
        approx_size_gb=1.2,
        description_zh="轻量级滚动更新 Linux，极佳的系统救援与自定义安装盘。",
        official_page="https://archlinux.org/download/",
        direct_url="https://geo.mirror.pkgbuild.com/iso/latest/archlinux-x86_64.iso",
        sha256_url="https://geo.mirror.pkgbuild.com/iso/latest/sha256sums.txt",
        supports_persistence=False,
        persistence_preset=PersistencePreset.ARCH,
        filename_hint="archlinux-x86_64.iso",
        download_note_zh="使用 Arch 官方 geo 镜像直链下载最新月度 ISO。",
    ),
    CatalogItem(
        id="systemrescue",
        name="SystemRescue 救急工具盘",
        family="rescue",
        version="Latest",
        arch="x86_64",
        approx_size_gb=1.1,
        description_zh="分区修复、数据抢救、引导修复与硬件检测必备工具盘（体积小）。",
        official_page="https://www.system-rescue.org/Download/",
        resolver="systemrescue",
        supports_persistence=False,
        recommended_easy=True,
        filename_hint="systemrescue-amd64.iso",
        download_note_zh="自动从 SourceForge/官方页面解析最新版本 ISO。",
    ),
    CatalogItem(
        id="wepe-2.3",
        name="微PE工具箱 (WePE v2.3 x64)",
        family="rescue",
        version="V2.3 x64",
        arch="x86_64",
        approx_size_gb=0.23,
        description_zh="国内最纯净无广告的装机维护 WinPE（含 DiskGenius、CGI 备份还原、引导修复）。",
        official_page="https://www.wepe.com.cn/download.html",
        supports_persistence=False,
        recommended_easy=True,
        filename_hint="WePE_64_V2.3.iso",
        download_note_zh="官方提供安装器下载：运行后点击右下角“生成可启动 ISO”图标，导出到统一镜像目录即可。",
    ),
    CatalogItem(
        id="hirens-bootcd-pe",
        name="Hiren's BootCD PE (Win11 PE)",
        family="rescue",
        version="Latest x64",
        arch="x86_64",
        approx_size_gb=3.1,
        description_zh="国际经典的 Windows 11 PE 急救盘，内置分区、数据恢复、杀毒与硬件检测工具。",
        official_page="https://www.hirensbootcd.org/download/",
        supports_persistence=False,
        recommended_easy=False,
        filename_hint="HBCD_PE_x64.iso",
        download_note_zh="点击「去官网」下载官方 x64 ISO 至镜像目录即可。",
    ),
    CatalogItem(
        id="windows-11",
        name="Windows 11 x64 官方原版镜像",
        family="windows",
        version="Windows 11 (x64)",
        arch="x86_64",
        approx_size_gb=6.3,
        description_zh="用于安装 Windows 11，或制作 VHD/Windows To Go 随身 Windows 系统。",
        official_page="https://www.microsoft.com/en-us/software-download/windows11",
        recommended_easy=True,
        filename_hint="Win11_x64.iso",
        download_note_zh=(
            "微软官网使用临时会话下载链接，请点击“打开官网下载”选择语言与 64-bit 下载 ISO，"
            "下载后再点“添加本地镜像”导入（也可直接粘贴有效直链）。"
        ),
    ),
    CatalogItem(
        id="windows-10",
        name="Windows 10 x64 官方原版镜像",
        family="windows",
        version="Windows 10 (x64)",
        arch="x86_64",
        approx_size_gb=5.8,
        description_zh="适合老旧电脑安装 Windows 10 或制作轻量级 Windows To Go 随身盘。",
        official_page="https://www.microsoft.com/en-us/software-download/windows10iso",
        filename_hint="Win10_x64.iso",
        download_note_zh=(
            "微软官网使用临时会话链接（在 Windows 浏览器访问若只显示工具，可在开发者工具切换 UA 为非 Windows 下载 ISO）。"
        ),
    ),
]


def list_catalog(family: str | None = None, easy_only: bool = False) -> list[CatalogItem]:
    items = CATALOG
    if family:
        items = [i for i in items if i.family == family]
    if easy_only:
        items = [i for i in items if i.recommended_easy]
    return list(items)


def get_catalog_item(item_id: str) -> CatalogItem | None:
    for item in CATALOG:
        if item.id == item_id:
            return item
    return None


def _http_get_text(url: str, timeout: int = 12) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _resolve_ubuntu_noble() -> str | None:
    base = "https://releases.ubuntu.com/noble/"
    html = _http_get_text(base)
    matches = sorted(set(re.findall(r'href="(ubuntu-24\.04(?:\.\d+)?-desktop-amd64\.iso)"', html)))
    if not matches:
        return None
    return base + matches[-1]


def _resolve_debian_live_xfce() -> str | None:
    base = "https://cdimage.debian.org/debian-cd/current-live/amd64/iso-hybrid/"
    html = _http_get_text(base)
    matches = sorted(set(re.findall(r'href="(debian-live-[\d.]+-amd64-xfce\.iso)"', html)))
    if not matches:
        return None
    return base + matches[-1]


def _resolve_linuxmint_22() -> str | None:
    base = "https://mirrors.edge.kernel.org/linuxmint/stable/"
    html = _http_get_text(base)
    versions = sorted(set(re.findall(r'href="(22(?:\.\d+)?)/"', html)))
    if not versions:
        return None
    ver = versions[-1]
    ver_url = f"{base}{ver}/"
    sub_html = _http_get_text(ver_url)
    isos = sorted(set(re.findall(r'href="(linuxmint-[\d.]+-cinnamon-64bit\.iso)"', sub_html)))
    if not isos:
        return None
    return ver_url + isos[-1]


def _resolve_systemrescue() -> str | None:
    api = "https://www.system-rescue.org/Download/"
    html = _http_get_text(api)
    matches = re.findall(r'href="(https://[^"]*systemrescue-[\d.]+-amd64\.iso(?:/download)?)"', html)
    if matches:
        return matches[0]
    return None


RESOLVERS = {
    "ubuntu_noble": _resolve_ubuntu_noble,
    "debian_live_xfce": _resolve_debian_live_xfce,
    "linuxmint_22": _resolve_linuxmint_22,
    "systemrescue": _resolve_systemrescue,
}


def resolve_download_url(item: CatalogItem) -> str | None:
    """Return a direct downloadable ISO URL for a catalog item, or None if manual webpage is required."""
    if item.direct_url:
        return item.direct_url
    if not item.resolver:
        return None
    fn = RESOLVERS.get(item.resolver)
    if not fn:
        return None
    try:
        return fn()
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


def resolve_latest_ventoy_release(target_os: str = "windows") -> dict[str, str]:
    """Query GitHub API for the latest official ventoy/Ventoy release archive URL."""
    api_url = "https://api.github.com/repos/ventoy/Ventoy/releases/latest"
    text = _http_get_text(api_url, timeout=15)
    data = json.loads(text)
    tag = str(data.get("tag_name") or "").lstrip("v")
    assets = data.get("assets") or []

    suffix = "windows.zip" if target_os.lower().startswith("win") else "linux.tar.gz"
    asset_url = ""
    asset_name = ""
    sha256_url = ""
    for asset in assets:
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "")
        if name.endswith(suffix):
            asset_url = url
            asset_name = name
        elif "sha256" in name.lower():
            sha256_url = url

    return {
        "version": tag,
        "asset_name": asset_name,
        "asset_url": asset_url,
        "sha256_url": sha256_url,
        "release_page": str(data.get("html_url") or "https://github.com/ventoy/Ventoy/releases/latest"),
    }


def resolve_vhdboot_plugin_url() -> str:
    """Return latest ventoy_vhdboot.img release URL via GitHub API, fallback to releases page."""
    api_url = "https://api.github.com/repos/ventoy/vhdisk/releases/latest"
    try:
        text = _http_get_text(api_url, timeout=12)
        data = json.loads(text)
        for asset in data.get("assets") or []:
            name = str(asset.get("name") or "")
            if name.endswith(".zip") or name.endswith(".img"):
                return str(asset.get("browser_download_url") or "")
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        pass
    return "https://github.com/ventoy/vhdisk/releases"
