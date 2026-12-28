"""Resumable HTTP/HTTPS file downloader with SHA-256 verification and Ventoy archive extraction."""

from __future__ import annotations

import hashlib
import shutil
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .iso_catalog import USER_AGENT, resolve_latest_ventoy_release

ProgressCallback = Callable[["DownloadProgress"], None]


@dataclass
class DownloadProgress:
    downloaded_bytes: int
    total_bytes: int
    speed_bps: float
    eta_seconds: float | None
    status: str = "downloading"  # downloading, verifying, extracting, done, cancelled, error
    message: str = ""

    @property
    def percent(self) -> float:
        if self.total_bytes <= 0:
            return 0.0
        return min(100.0, (self.downloaded_bytes / self.total_bytes) * 100.0)


def compute_sha256(file_path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def verify_sha256(file_path: str | Path, expected_sha256: str) -> tuple[bool, str]:
    actual = compute_sha256(file_path)
    expected = expected_sha256.strip().lower()
    return actual.lower() == expected, actual


def parse_sha256_from_sums_text(text: str, filename: str) -> str | None:
    target = Path(filename).name
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 2 and len(parts[0]) == 64:
            name = parts[-1].lstrip("*")
            if Path(name).name == target:
                return parts[0].lower()
    return None


def download_file(
    url: str,
    dest_path: str | Path,
    *,
    expected_sha256: str | None = None,
    resume: bool = True,
    chunk_size: int = 256 * 1024,
    timeout: int = 30,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """Download a file to dest_path with resume support and optional SHA-256 verification."""
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part_path = dest.with_suffix(dest.suffix + ".part")

    existing_bytes = part_path.stat().st_size if (resume and part_path.exists()) else 0
    headers = {"User-Agent": USER_AGENT}
    if existing_bytes > 0:
        headers["Range"] = f"bytes={existing_bytes}-"

    req = urllib.request.Request(url, headers=headers)
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code == 416 and existing_bytes > 0:
            # Already fully downloaded
            part_path.replace(dest)
            if expected_sha256:
                ok, actual = verify_sha256(dest, expected_sha256)
                if not ok:
                    raise ValueError(f"SHA-256 校验失败：期望 {expected_sha256}，实际 {actual}") from exc
            if progress_cb:
                size = dest.stat().st_size
                progress_cb(DownloadProgress(size, size, 0.0, 0.0, status="done", message="下载完成"))
            return dest
        raise

    with resp:
        status_code = getattr(resp, "status", 200)
        if status_code == 206 and existing_bytes > 0:
            mode = "ab"
            downloaded = existing_bytes
            content_range = resp.headers.get("Content-Range", "")
            if "/" in content_range and content_range.rsplit("/", 1)[1].isdigit():
                total = int(content_range.rsplit("/", 1)[1])
            else:
                cl = resp.headers.get("Content-Length")
                total = existing_bytes + (int(cl) if cl and cl.isdigit() else 0)
        else:
            mode = "wb"
            downloaded = 0
            cl = resp.headers.get("Content-Length")
            total = int(cl) if cl and cl.isdigit() else 0

        start_time = time.monotonic()
        session_bytes = 0
        last_notify = 0.0

        with open(part_path, mode) as out:
            while True:
                if cancel_event and cancel_event.is_set():
                    if progress_cb:
                        progress_cb(
                            DownloadProgress(
                                downloaded, total, 0.0, None, status="cancelled", message="用户已取消下载（支持断点续传）"
                            )
                        )
                    raise InterruptedError("下载已取消")

                chunk = resp.read(chunk_size)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                session_bytes += len(chunk)

                now = time.monotonic()
                if progress_cb and (now - last_notify >= 0.1 or (total > 0 and downloaded >= total)):
                    elapsed = max(now - start_time, 1e-3)
                    speed = session_bytes / elapsed
                    eta = ((total - downloaded) / speed) if (total > 0 and speed > 0) else None
                    progress_cb(DownloadProgress(downloaded, total, speed, eta, status="downloading"))
                    last_notify = now

    part_path.replace(dest)

    if expected_sha256:
        if progress_cb:
            progress_cb(
                DownloadProgress(downloaded, total or downloaded, 0.0, 0.0, status="verifying", message="正在校验 SHA-256...")
            )
        ok, actual = verify_sha256(dest, expected_sha256)
        if not ok:
            raise ValueError(f"SHA-256 校验失败：期望 {expected_sha256}，实际 {actual}")

    if progress_cb:
        final_size = dest.stat().st_size
        progress_cb(DownloadProgress(final_size, final_size, 0.0, 0.0, status="done", message=f"已保存到 {dest}"))
    return dest


def fetch_and_extract_ventoy(
    target_dir: str | Path,
    target_os: str = "windows",
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> tuple[Path, str]:
    """Download and extract the latest official Ventoy release into target_dir."""
    info = resolve_latest_ventoy_release(target_os=target_os)
    asset_url = info.get("asset_url")
    asset_name = info.get("asset_name")
    version = info.get("version") or "unknown"
    if not asset_url or not asset_name:
        raise RuntimeError(f"未在 Ventoy 官方 Release 中找到适用于 {target_os} 的安装包")

    dest_root = Path(target_dir)
    dest_root.mkdir(parents=True, exist_ok=True)
    archive_path = dest_root / asset_name

    download_file(
        asset_url,
        archive_path,
        progress_cb=progress_cb,
        cancel_event=cancel_event,
    )

    if progress_cb:
        progress_cb(DownloadProgress(0, 0, 0.0, None, status="extracting", message=f"正在解压 {asset_name}..."))

    extract_dir = dest_root / f"ventoy-{version}"
    if extract_dir.exists():
        shutil.rmtree(extract_dir)
    extract_dir.mkdir(parents=True, exist_ok=True)

    if archive_path.suffix == ".zip":
        with zipfile.ZipFile(archive_path, "r") as zf:
            zf.extractall(extract_dir)
    else:
        with tarfile.open(archive_path, "r:*") as tf:
            tf.extractall(extract_dir, filter="data")

    # Find inner folder containing Ventoy2Disk.*
    for child in extract_dir.iterdir():
        if child.is_dir() and child.name.lower().startswith("ventoy"):
            return child, version
    return extract_dir, version
