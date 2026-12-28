"""Comprehensive test suite for USB MultiBoot Studio (pure-GUI, combinable features)."""

from __future__ import annotations

import hashlib
import json
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from usb_studio.core.builder import execute_build
from usb_studio.core.downloader import (
    compute_sha256,
    download_file,
    parse_sha256_from_sums_text,
    verify_sha256,
)
from usb_studio.core.models import (
    BuildConfig,
    FeatureSelection,
    FileSystemType,
    ImageEntry,
    PartitionStyle,
    PersistenceConfig,
    PersistencePreset,
    USBDevice,
    VentoySettings,
    WindowsPortableConfig,
    WindowsPortableMode,
)
from usb_studio.core.planner import generate_build_plan
from usb_studio.core.secure_boot import (
    CERT_FILENAME,
    inspect_mok_certificate,
    render_secure_boot_guide_text,
)
from usb_studio.core.usb_detector import (
    extract_windows_phydrive_number,
    get_demo_devices,
    parse_lsblk_json,
    parse_windows_disks_json,
)
from usb_studio.core.ventoy import build_ventoy_cli_command, build_ventoy_json, dump_ventoy_json
from usb_studio.core.windows_portable import (
    generate_windows_vhd_script,
    generate_windows_wtg_script,
)


def test_parse_lsblk_filters_system_and_detects_usb(tmp_path: Path) -> None:
    fake_mp = tmp_path / "usb_efi"
    fake_mp.mkdir()
    (fake_mp / CERT_FILENAME).write_bytes(b"fake-cert")

    payload = {
        "blockdevices": [
            {
                "name": "nvme0n1",
                "size": 512 * 1024**3,
                "type": "disk",
                "tran": "nvme",
                "rm": False,
                "hotplug": False,
                "model": "NVMe SSD",
                "children": [
                    {"name": "nvme0n1p1", "size": 500 * 1024**3, "fstype": "ext4", "mountpoint": "/"},
                ],
            },
            {
                "name": "sdb",
                "size": 64 * 1024**3,
                "type": "disk",
                "tran": "usb",
                "rm": True,
                "hotplug": True,
                "vendor": "SanDisk",
                "model": "Ultra",
                "children": [
                    {"name": "sdb1", "size": 63 * 1024**3, "fstype": "exfat", "label": "Ventoy", "mountpoint": ""},
                    {"name": "sdb2", "size": 32 * 1024**2, "fstype": "vfat", "label": "VTOYEFI", "mountpoint": str(fake_mp)},
                ],
            },
        ]
    }
    usb_only = parse_lsblk_json(payload, include_non_usb=False)
    assert len(usb_only) == 1
    assert usb_only[0].device_id == "/dev/sdb"
    assert usb_only[0].has_ventoy is True
    assert usb_only[0].has_mok_cert is True
    assert usb_only[0].is_safe_target is True

    all_devs = parse_lsblk_json(payload, include_non_usb=True)
    assert len(all_devs) == 2
    assert all_devs[0].is_system_disk is True
    assert all_devs[0].is_safe_target is False


def test_parse_windows_disks_json_safety() -> None:
    raw = [
        {
            "Number": 0,
            "FriendlyName": "Samsung 980 PRO",
            "BusType": "NVMe",
            "PartitionStyle": "GPT",
            "Size": 1024 * 1024**3,
            "IsBoot": True,
            "IsSystem": True,
            "IsRemovable": False,
            "Partitions": [{"PartitionNumber": 3, "DriveLetter": "C:", "Size": 900 * 1024**3, "FileSystem": "NTFS", "FileSystemLabel": "OS"}],
        },
        {
            "Number": 1,
            "FriendlyName": "Kingston DataTraveler",
            "BusType": "USB",
            "PartitionStyle": "GPT",
            "Size": 128 * 1024**3,
            "IsBoot": False,
            "IsSystem": False,
            "IsRemovable": True,
            "Partitions": [
                {"PartitionNumber": 1, "DriveLetter": "E:", "Size": 127 * 1024**3, "FileSystem": "exFAT", "FileSystemLabel": "Ventoy"},
                {"PartitionNumber": 2, "DriveLetter": "", "Size": 32 * 1024**2, "FileSystem": "FAT", "FileSystemLabel": "VTOYEFI"},
            ],
        },
    ]
    devs = parse_windows_disks_json(raw)
    assert len(devs) == 1
    assert devs[0].device_id == "PhysicalDrive1"
    assert devs[0].drive_letters == ["E:"]
    assert devs[0].has_ventoy is True
    assert extract_windows_phydrive_number(devs[0].device_id) == 1


def test_feature_combinations_validation() -> None:
    usb = get_demo_devices()[1]

    # None selected -> blocked
    p_none = generate_build_plan(BuildConfig(device=usb, features=FeatureSelection(False, False, False), dry_run=True))
    assert not p_none.is_valid
    assert any("至少勾选一项功能" in e for e in p_none.errors)

    # Storage only -> valid, no Ventoy
    p_storage = generate_build_plan(
        BuildConfig(device=usb, features=FeatureSelection(multiboot=False, portable=False, storage=True), dry_run=True),
        host_os="Windows",
    )
    assert p_storage.is_valid
    assert p_storage.uses_ventoy is False
    assert p_storage.ventoy_config == {}
    assert any("Format-Volume" in c for c in p_storage.commands)

    # Multiboot + WTG conflict -> blocked
    p_conflict = generate_build_plan(
        BuildConfig(
            device=usb,
            features=FeatureSelection(multiboot=True, portable=True, storage=True),
            windows_portable=WindowsPortableConfig(mode=WindowsPortableMode.WTG_DIRECT),
            dry_run=True,
        )
    )
    assert not p_conflict.is_valid
    assert any("功能冲突" in e for e in p_conflict.errors)

    # Portable (WTG) + Storage (no multiboot) -> valid, no Ventoy
    p_wtg_storage = generate_build_plan(
        BuildConfig(
            device=usb,
            features=FeatureSelection(multiboot=False, portable=True, storage=True),
            windows_portable=WindowsPortableConfig(mode=WindowsPortableMode.WTG_DIRECT),
            dry_run=True,
        )
    )
    assert p_wtg_storage.is_valid
    assert p_wtg_storage.uses_ventoy is False
    assert any("MyFiles" in line for line in p_wtg_storage.folder_layout)

    # All 3 combined (multiboot + portable VHDX + Linux persistence + storage) -> valid, uses Ventoy
    p_all = generate_build_plan(
        BuildConfig(
            device=usb,
            features=FeatureSelection(multiboot=True, portable=True, storage=True),
            images=[ImageEntry(path="ubuntu-24.04-desktop-amd64.iso", name="Ubuntu", size_bytes=5 * 1024**3, supports_persistence=True)],
            persistence=PersistenceConfig(enabled=True, size_mb=4096),
            windows_portable=WindowsPortableConfig(mode=WindowsPortableMode.VHD_VENTOY, vhd_size_gb=64),
            dry_run=True,
        )
    )
    assert p_all.is_valid
    assert p_all.uses_ventoy is True
    assert "persistence" in p_all.ventoy_config
    assert any("VHD/" in line for line in p_all.folder_layout)
    assert any("MyFiles/" in line for line in p_all.folder_layout)


def test_planner_blocks_system_disk_and_fat32_large_iso() -> None:
    sys_disk = USBDevice(
        device_id="/dev/nvme0n1",
        name="OS Disk",
        size_bytes=512 * 1024**3,
        bus_type="NVMe",
        is_removable=False,
        is_system_disk=True,
        is_usb=False,
    )
    cfg = BuildConfig(device=sys_disk, features=FeatureSelection(multiboot=True, portable=False, storage=False))
    plan = generate_build_plan(cfg)
    assert not plan.is_valid
    assert any("系统/引导盘" in e for e in plan.errors)

    usb = get_demo_devices()[0]
    cfg_fat = BuildConfig(
        device=usb,
        features=FeatureSelection(multiboot=True, portable=False, storage=True),
        images=[ImageEntry(path="Win11.iso", name="Win11", size_bytes=6 * 1024**3)],
        ventoy=VentoySettings(filesystem=FileSystemType.FAT32),
        dry_run=True,
    )
    plan_fat = generate_build_plan(cfg_fat)
    assert not plan_fat.is_valid
    assert any("FAT32" in e for e in plan_fat.errors)


def test_ventoy_commands_and_json_schema() -> None:
    usb_win = USBDevice(
        device_id="PhysicalDrive2",
        name="Test SSD",
        size_bytes=256 * 1024**3,
        bus_type="USB",
        is_usb=True,
        drive_letters=["F:"],
    )
    cfg = BuildConfig(
        device=usb_win,
        features=FeatureSelection(multiboot=True, portable=True, storage=True),
        images=[ImageEntry(path="/tmp/ubuntu-24.04-desktop-amd64.iso", name="Ubuntu 24.04", supports_persistence=True, alias="Ubuntu Live")],
        ventoy=VentoySettings(
            partition_style=PartitionStyle.GPT,
            reserve_space_mb=2048,
            secure_boot_enabled=True,
            tree_view_mode=True,
        ),
        persistence=PersistenceConfig(enabled=True, size_mb=4096, preset=PersistencePreset.UBUNTU, autosel=1),
        windows_portable=WindowsPortableConfig(mode=WindowsPortableMode.VHD_VENTOY, vhd_size_gb=64),
    )

    win_cmd = build_ventoy_cli_command(cfg, host_os="Windows")
    assert "VTOYCLI" in win_cmd
    assert "/I" in win_cmd
    assert "/PhyDrive:2" in win_cmd
    assert "/GPT" in win_cmd
    assert "/R:2048" in win_cmd
    assert "/NOSB" not in win_cmd

    linux_cmd = build_ventoy_cli_command(cfg, host_os="Linux")
    assert "-i" in linux_cmd and "-g" in linux_cmd and "-s" in linux_cmd and "-r" in linux_cmd

    vj = build_ventoy_json(cfg)
    assert vj["persistence"][0]["backend"] == "/persistence/persistence.dat"
    assert vj["persistence"][0]["image"] == "/ISO/ubuntu-24.04-desktop-amd64.iso"
    assert vj["menu_alias"][0]["alias"] == "Ubuntu Live"
    assert json.loads(dump_ventoy_json(vj)) == vj


def test_windows_scripts_generation() -> None:
    usb = get_demo_devices()[1]
    cfg = BuildConfig(
        device=usb,
        features=FeatureSelection(multiboot=False, portable=True, storage=True),
        windows_portable=WindowsPortableConfig(mode=WindowsPortableMode.VHD_VENTOY, vhd_size_gb=80),
    )
    vhd_ps1 = generate_windows_vhd_script(cfg, iso_path="D:\\Win11.iso")
    assert "create vdisk" in vhd_ps1 and "81920" in vhd_ps1 and "ventoy_vhdboot.img" in vhd_ps1

    wtg_ps1 = generate_windows_wtg_script(cfg, iso_path="D:\\Win11.iso", disk_number=2)
    assert "IsSystem" in wtg_ps1 and "bcdboot" in wtg_ps1 and "ERASE-" in wtg_ps1


def test_secure_boot_inspection_and_guide(tmp_path: Path) -> None:
    cert = tmp_path / CERT_FILENAME
    cert.write_bytes(b"DER-FAKE-CERT")
    res = inspect_mok_certificate(custom_dir=str(tmp_path))
    assert res.found is True
    assert res.sha256 == hashlib.sha256(b"DER-FAKE-CERT").hexdigest()

    guide = render_secure_boot_guide_text(True, "SanDisk 128GB")
    assert CERT_FILENAME in guide
    assert "Enroll key from disk" in guide
    assert "Lenovo" in guide


def test_dry_run_builds_all_three_and_storage_only(tmp_path: Path) -> None:
    usb = get_demo_devices()[1]

    # All 3 combined
    out_all = tmp_path / "all_three"
    cfg_all = BuildConfig(
        device=usb,
        features=FeatureSelection(multiboot=True, portable=True, storage=True),
        images=[ImageEntry(path="ubuntu-24.04-desktop-amd64.iso", name="Ubuntu 24.04", size_bytes=5 * 1024**3, supports_persistence=True)],
        persistence=PersistenceConfig(enabled=True, size_mb=4096),
        windows_portable=WindowsPortableConfig(mode=WindowsPortableMode.VHD_VENTOY, vhd_size_gb=64),
        dry_run=True,
        output_dir=str(out_all),
    )
    res_all = execute_build(cfg_all)
    assert res_all.success is True and res_all.uses_ventoy is True
    assert (out_all / "ventoy" / "ventoy.json").is_file()
    assert (out_all / "MyFiles" / "README.txt").is_file()
    assert (out_all / "安全启动证书导入说明.txt").is_file()
    assert (out_all / "persistence" / "CREATE_PERSISTENCE.txt").is_file()
    assert (out_all / "scripts" / "create_windows_vhd.ps1").is_file()

    # Pure daily storage only
    out_store = tmp_path / "storage_only"
    cfg_store = BuildConfig(
        device=usb,
        features=FeatureSelection(multiboot=False, portable=False, storage=True),
        dry_run=True,
        output_dir=str(out_store),
    )
    res_store = execute_build(cfg_store)
    assert res_store.success is True and res_store.uses_ventoy is False
    assert not (out_store / "ventoy" / "ventoy.json").exists()
    assert (out_store / "MyFiles" / "README.txt").is_file()
    assert (out_store / "scripts" / "format_storage_usb.ps1").is_file()


def test_downloader_with_local_http_server_and_sha256(tmp_path: Path) -> None:
    srv_dir = tmp_path / "srv"
    srv_dir.mkdir()
    sample = srv_dir / "sample.iso"
    sample.write_bytes(b"USB-MULTIBOOT-STUDIO-ISO-DATA" * 1000)
    expected = compute_sha256(sample)

    handler = partial(SimpleHTTPRequestHandler, directory=str(srv_dir))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        dest = tmp_path / "dl" / "sample.iso"
        download_file(f"http://127.0.0.1:{port}/sample.iso", dest, expected_sha256=expected)
        ok, actual = verify_sha256(dest, expected)
        assert ok is True
        assert actual == expected
        sums_text = f"{expected} *sample.iso\n"
        assert parse_sha256_from_sums_text(sums_text, "sample.iso") == expected
    finally:
        server.shutdown()


def test_hidden_subprocess_kwargs_on_windows(monkeypatch) -> None:
    from usb_studio.core import usb_detector

    monkeypatch.setattr(usb_detector.platform, "system", lambda: "Windows")
    kwargs = usb_detector.hidden_subprocess_kwargs()
    assert kwargs.get("creationflags") == getattr(usb_detector.subprocess, "CREATE_NO_WINDOW", 0x08000000)

    monkeypatch.setattr(usb_detector.platform, "system", lambda: "Linux")
    assert usb_detector.hidden_subprocess_kwargs() == {}


def test_i18n_and_pe_catalog() -> None:
    from usb_studio.core.i18n import available_languages, get_language, set_language, t
    from usb_studio.core.iso_catalog import get_catalog_item

    langs = dict(available_languages())
    assert "zh_CN" in langs and "en_US" in langs

    assert set_language("en_US") == "en_US"
    assert get_language() == "en_US"
    assert t("header.settings") == "⚙ Settings"
    assert t("missing.key.fallback") == "missing.key.fallback"

    assert set_language("zh_CN") == "zh_CN"
    assert t("header.settings") == "⚙ 设置"

    wepe = get_catalog_item("wepe-2.3")
    assert wepe is not None and wepe.family == "rescue" and "wepe.com.cn" in wepe.official_page
    hbcd = get_catalog_item("hirens-bootcd-pe")
    assert hbcd is not None and hbcd.family == "rescue"
