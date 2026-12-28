"""Unified minimalist Image & Official ISO Download hub (no legacy popup dialog)."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
import webbrowser
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from usb_studio.core.downloader import DownloadProgress, compute_sha256, download_file
from usb_studio.core.iso_catalog import list_catalog, resolve_download_url
from usb_studio.core.models import (
    CatalogItem,
    ImageEntry,
    PersistencePreset,
    format_bytes,
)

from .widgets import (
    BG,
    BORDER,
    SUCCESS,
    SUCCESS_BG,
    SUCCESS_BORDER,
    SURFACE,
    SURFACE_ALT,
    TEXT,
    TEXT_MUTED,
    TEXT_SECONDARY,
    RoundedButton,
    RoundedCard,
    RoundedPill,
    ScrollableFrame,
    pick_font,
)

BOOTABLE_EXTS = {".iso", ".vhd", ".vhdx", ".wim", ".img"}


class UnifiedImageHub(tk.Frame):
    """Embedded unified workspace for local images, unified image folder, and official downloads."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        image_dir_var: tk.StringVar,
        images: list[ImageEntry],
        on_images_changed: Callable[[], None],
        bg_outer: str = BG,
        show_sha_tools: bool = False,
    ) -> None:
        super().__init__(parent, bg=bg_outer)
        self._bg_outer = bg_outer
        self.image_dir_var = image_dir_var
        self.images = images
        self._on_images_changed = on_images_changed
        self._show_sha_tools = show_sha_tools

        self.f = pick_font()
        self.sub_tab = "selected"  # "selected" | "catalog"
        self.filter_family = "all"
        self.cancel_event = threading.Event()
        self.dl_queue: queue.Queue = queue.Queue()
        self.downloading = False
        self.custom_url_var = tk.StringVar()
        self.dl_status_var = tk.StringVar(value="")

        self._build_ui()
        self.refresh_selected_list()
        self._render_catalog_rows()
        self.after(100, self._poll_dl_queue)

    def _build_ui(self) -> None:
        f = self.f
        card = RoundedCard(
            self,
            bg_outer=self._bg_outer,
            fill=SURFACE,
            outline=BORDER,
            radius=14,
            padx=16,
            pady=12,
            expand_height=True,
        )
        card.pack(fill="both", expand=True)
        body = card.body

        # Top unified bar: sub-tabs + unified image folder path
        top = tk.Frame(body, bg=SURFACE)
        top.pack(fill="x", pady=(0, 10))

        self.btn_tab_sel = RoundedButton(
            top,
            "已选镜像 (0)",
            lambda: self.switch_tab("selected"),
            variant="primary",
            bg_outer=SURFACE,
            padx=12,
            pady=5,
            bold=True,
        )
        self.btn_tab_sel.pack(side="left", padx=(0, 6))

        self.btn_tab_cat = RoundedButton(
            top,
            "下载官方镜像",
            lambda: self.switch_tab("catalog"),
            variant="secondary",
            bg_outer=SURFACE,
            padx=12,
            pady=5,
        )
        self.btn_tab_cat.pack(side="left")

        # Unified folder selector right-aligned
        dir_wrap = tk.Frame(top, bg=SURFACE)
        dir_wrap.pack(side="right")
        tk.Label(dir_wrap, text="镜像目录:", bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 8)).pack(side="left", padx=(0, 4))
        self.dir_display_lbl = tk.Label(
            dir_wrap,
            text=self._short_dir(self.image_dir_var.get()),
            bg=SURFACE_ALT,
            fg=TEXT,
            font=(f, 8),
            padx=8,
            pady=3,
        )
        self.dir_display_lbl.pack(side="left", padx=(0, 6))
        RoundedButton(dir_wrap, "更改", self._pick_image_dir, variant="subtle", bg_outer=SURFACE, padx=9, pady=3, font_size=8).pack(
            side="left"
        )
        self.image_dir_var.trace_add("write", lambda *_: self._sync_dir_label())

        # Stack panels
        self.stack = tk.Frame(body, bg=SURFACE)
        self.stack.pack(fill="both", expand=True)

        # Panel A: Selected images
        self.panel_selected = tk.Frame(self.stack, bg=SURFACE)
        act_a = tk.Frame(self.panel_selected, bg=SURFACE)
        act_a.pack(fill="x", pady=(0, 8))
        RoundedButton(act_a, "＋ 添加本地文件", self.add_local_files, variant="secondary", bg_outer=SURFACE, padx=12, pady=5).pack(
            side="left", padx=(0, 6)
        )
        RoundedButton(act_a, "扫描镜像目录", self.scan_image_dir, variant="subtle", bg_outer=SURFACE, padx=11, pady=5).pack(
            side="left", padx=(0, 6)
        )
        RoundedButton(act_a, "去下载镜像 →", lambda: self.switch_tab("catalog"), variant="subtle", bg_outer=SURFACE, padx=11, pady=5).pack(
            side="left"
        )
        RoundedButton(act_a, "清空", self.clear_images, variant="subtle", bg_outer=SURFACE, padx=10, pady=5).pack(side="right")

        self.sel_scroll = ScrollableFrame(self.panel_selected, bg=SURFACE)
        self.sel_scroll.pack(fill="both", expand=True)

        # Panel B: Official catalog + custom URL + inline progress
        self.panel_catalog = tk.Frame(self.stack, bg=SURFACE)

        fbar = tk.Frame(self.panel_catalog, bg=SURFACE)
        fbar.pack(fill="x", pady=(0, 8))
        self.filter_btns: dict[str, RoundedButton] = {}
        for key, lbl in [("all", "全部"), ("linux", "Linux"), ("windows", "Windows"), ("rescue", "救急")]:
            btn = RoundedButton(
                fbar,
                lbl,
                lambda k=key: self._set_filter(k),
                variant="primary" if key == "all" else "subtle",
                bg_outer=SURFACE,
                padx=11,
                pady=4,
                font_size=8,
            )
            btn.pack(side="left", padx=(0, 6))
            self.filter_btns[key] = btn

        # Pin inline custom URL & download progress footer BEFORE cat_scroll
        dl_bar = tk.Frame(self.panel_catalog, bg=SURFACE_ALT, padx=10, pady=8)
        dl_bar.pack(fill="x", side="bottom", pady=(8, 0))

        self.cat_scroll = ScrollableFrame(self.panel_catalog, bg=SURFACE)
        self.cat_scroll.pack(fill="both", expand=True)

        url_row = tk.Frame(dl_bar, bg=SURFACE_ALT)
        url_row.pack(fill="x")
        tk.Label(url_row, text="直链下载:", bg=SURFACE_ALT, fg=TEXT_SECONDARY, font=(f, 8)).pack(side="left", padx=(0, 6))
        ent = tk.Entry(
            url_row,
            textvariable=self.custom_url_var,
            font=(f, 9),
            bg=SURFACE,
            fg=TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        ent.pack(side="left", fill="x", expand=True, padx=(0, 6), ipady=3)
        self.btn_custom_dl = RoundedButton(
            url_row, "下载", self._download_custom_url, variant="secondary", bg_outer=SURFACE_ALT, padx=10, pady=4, font_size=8
        )
        self.btn_custom_dl.pack(side="left")

        self.dl_prog_wrap = tk.Frame(dl_bar, bg=SURFACE_ALT)
        self.dl_pbar = ttk.Progressbar(self.dl_prog_wrap, style="Minimal.Horizontal.TProgressbar", mode="determinate", maximum=100)
        self.dl_pbar.pack(side="left", fill="x", expand=True, padx=(0, 8))
        RoundedButton(
            self.dl_prog_wrap, "取消", self.cancel_download, variant="danger", bg_outer=SURFACE_ALT, padx=9, pady=3, font_size=8
        ).pack(side="right")
        tk.Label(self.dl_prog_wrap, textvariable=self.dl_status_var, bg=SURFACE_ALT, fg=TEXT_SECONDARY, font=(f, 8)).pack(
            side="right", padx=(0, 8)
        )

        self.panel_selected.pack(fill="both", expand=True)

    def _short_dir(self, path: str) -> str:
        p = Path(path)
        parts = p.parts
        if len(parts) > 3:
            return f".../{'/'.join(parts[-2:])}"
        return str(p)

    def _sync_dir_label(self) -> None:
        if self.winfo_exists():
            self.dir_display_lbl.configure(text=self._short_dir(self.image_dir_var.get()))

    def _pick_image_dir(self) -> None:
        d = filedialog.askdirectory(parent=self, initialdir=self.image_dir_var.get(), title="选择镜像默认保存/扫描目录")
        if d:
            self.image_dir_var.set(d)

    def switch_tab(self, tab: str) -> None:
        self.sub_tab = tab
        if tab == "selected":
            self.panel_catalog.pack_forget()
            self.panel_selected.pack(fill="both", expand=True)
            self.btn_tab_sel.configure_button(variant="primary")
            self.btn_tab_cat.configure_button(variant="secondary")
        else:
            self.panel_selected.pack_forget()
            self.panel_catalog.pack(fill="both", expand=True)
            self.btn_tab_cat.configure_button(variant="primary")
            self.btn_tab_sel.configure_button(variant="secondary")

    def _set_filter(self, family: str) -> None:
        self.filter_family = family
        for k, btn in self.filter_btns.items():
            btn.configure_button(variant="primary" if k == family else "subtle")
        self._render_catalog_rows()

    def add_local_files(self) -> None:
        init_dir = self.image_dir_var.get()
        Path(init_dir).mkdir(parents=True, exist_ok=True)
        paths = filedialog.askopenfilenames(
            parent=self,
            initialdir=init_dir,
            title="选择系统镜像文件",
            filetypes=[("Bootable Images", "*.iso *.vhd *.vhdx *.wim *.img"), ("All Files", "*.*")],
        )
        added = False
        for p in paths:
            if self._append_local_path(Path(p)):
                added = True
        if added:
            self.refresh_selected_list()
            self._on_images_changed()

    def scan_image_dir(self) -> None:
        folder = Path(self.image_dir_var.get())
        if not folder.exists():
            folder.mkdir(parents=True, exist_ok=True)
            messagebox.showinfo("提示", f"已创建镜像目录：\n{folder}\n目录内暂无镜像文件。", parent=self)
            return
        found = [p for p in sorted(folder.iterdir()) if p.is_file() and p.suffix.lower() in BOOTABLE_EXTS]
        if not found:
            messagebox.showinfo("未找到镜像", f"目录 {folder} 内没有 .iso/.vhd/.vhdx/.wim/.img 文件。", parent=self)
            return
        existing = {str(Path(i.path).resolve()) for i in self.images if Path(i.path).exists()}
        count = 0
        for p in found:
            if str(p.resolve()) not in existing:
                if self._append_local_path(p):
                    count += 1
        self.refresh_selected_list()
        self._on_images_changed()
        messagebox.showinfo("扫描完成", f"从 {folder.name} 导入了 {count} 个新镜像。", parent=self)

    def _append_local_path(self, path: Path) -> bool:
        if not path.is_file():
            return False
        name_l = path.name.lower()
        supports_p = any(k in name_l for k in ("ubuntu", "mint", "debian", "kali", "mx"))
        self.images.append(
            ImageEntry(
                path=str(path),
                name=path.name,
                kind=path.suffix.lstrip(".").lower() or "iso",
                size_bytes=path.stat().st_size,
                supports_persistence=supports_p,
            )
        )
        return True

    def clear_images(self) -> None:
        self.images.clear()
        self.refresh_selected_list()
        self._on_images_changed()

    def _remove_at(self, idx: int) -> None:
        if 0 <= idx < len(self.images):
            self.images.pop(idx)
            self.refresh_selected_list()
            self._on_images_changed()

    def _calc_sha_at(self, idx: int) -> None:
        if not (0 <= idx < len(self.images)):
            return
        img = self.images[idx]
        if not Path(img.path).is_file():
            messagebox.showinfo("提示", "该镜像尚未下载到本地。", parent=self)
            return
        digest = compute_sha256(img.path)
        img.sha256 = digest
        self.refresh_selected_list()
        messagebox.showinfo("SHA-256", f"{img.name}\n\n{digest}", parent=self)

    def refresh_selected_list(self) -> None:
        f = self.f
        self.btn_tab_sel.configure_button(text=f"已选镜像 ({len(self.images)})")
        for w in self.sel_scroll.inner.winfo_children():
            w.destroy()

        if not self.images:
            empty = tk.Frame(self.sel_scroll.inner, bg=SURFACE, pady=36)
            empty.pack(fill="both", expand=True)
            tk.Label(empty, text="暂无镜像", bg=SURFACE, fg=TEXT, font=(f, 11, "bold")).pack()
            tk.Label(
                empty,
                text="点上方「添加本地文件」，或切到「下载官方镜像」直接获取",
                bg=SURFACE,
                fg=TEXT_SECONDARY,
                font=(f, 9),
            ).pack(pady=(4, 0))
            return

        for idx, img in enumerate(self.images):
            row_card = RoundedCard(
                self.sel_scroll.inner,
                bg_outer=SURFACE,
                fill=SURFACE_ALT,
                outline=BORDER,
                radius=10,
                padx=12,
                pady=8,
            )
            row_card.pack(fill="x", pady=(0, 6))
            row = row_card.body

            left = tk.Frame(row, bg=SURFACE_ALT)
            left.pack(side="left", fill="x", expand=True)

            title_line = tk.Frame(left, bg=SURFACE_ALT)
            title_line.pack(fill="x")
            tk.Label(title_line, text=img.name, bg=SURFACE_ALT, fg=TEXT, font=(f, 9, "bold")).pack(side="left")
            size_txt = format_bytes(img.size_bytes) if img.size_bytes else "待下载"
            RoundedPill(title_line, size_txt, bg_outer=SURFACE_ALT, fill=SURFACE, fg=TEXT_SECONDARY, outline=BORDER).pack(
                side="left", padx=(8, 0)
            )
            if img.supports_persistence:
                RoundedPill(
                    title_line, "可持久化", bg_outer=SURFACE_ALT, fill=SUCCESS_BG, fg=SUCCESS, outline=SUCCESS_BORDER
                ).pack(side="left", padx=(6, 0))

            sub_txt = img.sha256[:18] + "..." if img.sha256 else img.path
            tk.Label(left, text=sub_txt, bg=SURFACE_ALT, fg=TEXT_MUTED, font=(f, 8), anchor="w").pack(fill="x", pady=(2, 0))

            btns = tk.Frame(row, bg=SURFACE_ALT)
            btns.pack(side="right")
            if self._show_sha_tools:
                RoundedButton(
                    btns, "SHA-256", lambda i=idx: self._calc_sha_at(i), variant="subtle", bg_outer=SURFACE_ALT, padx=9, pady=4, font_size=8
                ).pack(side="left", padx=(0, 6))
            RoundedButton(
                btns, "移除", lambda i=idx: self._remove_at(i), variant="danger", bg_outer=SURFACE_ALT, padx=10, pady=4, font_size=8
            ).pack(side="left")

    def _render_catalog_rows(self) -> None:
        f = self.f
        for w in self.cat_scroll.inner.winfo_children():
            w.destroy()
        items = list_catalog(family=None if self.filter_family == "all" else self.filter_family)
        for item in items:
            card = RoundedCard(
                self.cat_scroll.inner,
                bg_outer=SURFACE,
                fill=SURFACE_ALT,
                outline=BORDER,
                radius=10,
                padx=12,
                pady=8,
            )
            card.pack(fill="x", pady=(0, 6))
            row = card.body

            left = tk.Frame(row, bg=SURFACE_ALT)
            left.pack(side="left", fill="x", expand=True)

            top_l = tk.Frame(left, bg=SURFACE_ALT)
            top_l.pack(fill="x")
            tk.Label(top_l, text=item.name, bg=SURFACE_ALT, fg=TEXT, font=(f, 9, "bold")).pack(side="left")
            RoundedPill(
                top_l, f"~{item.approx_size_gb:.1f} GB", bg_outer=SURFACE_ALT, fill=SURFACE, fg=TEXT_SECONDARY, outline=BORDER
            ).pack(side="left", padx=(8, 0))
            if item.supports_persistence:
                RoundedPill(top_l, "可持久化", bg_outer=SURFACE_ALT, fill=SUCCESS_BG, fg=SUCCESS, outline=SUCCESS_BORDER).pack(
                    side="left", padx=(6, 0)
                )

            tk.Label(left, text=item.description_zh, bg=SURFACE_ALT, fg=TEXT_SECONDARY, font=(f, 8), anchor="w").pack(
                fill="x", pady=(2, 0)
            )

            right = tk.Frame(row, bg=SURFACE_ALT)
            right.pack(side="right", padx=(8, 0))
            has_direct = bool(item.direct_url or item.resolver)
            if has_direct:
                RoundedButton(
                    right,
                    "下载",
                    lambda it=item: self._start_download(item=it),
                    variant="primary",
                    bg_outer=SURFACE_ALT,
                    padx=12,
                    pady=4,
                    font_size=8,
                ).pack(side="left", padx=(0, 6))
            else:
                RoundedButton(
                    right,
                    "去官网",
                    lambda it=item: webbrowser.open(it.official_page),
                    variant="secondary",
                    bg_outer=SURFACE_ALT,
                    padx=10,
                    pady=4,
                    font_size=8,
                ).pack(side="left", padx=(0, 6))
            RoundedButton(
                right,
                "加入规划",
                lambda it=item: self._add_placeholder(it),
                variant="subtle",
                bg_outer=SURFACE_ALT,
                padx=9,
                pady=4,
                font_size=8,
            ).pack(side="left")

    def _add_placeholder(self, item: CatalogItem) -> None:
        self.images.append(
            ImageEntry(
                path=str(Path(self.image_dir_var.get()) / (item.filename_hint or f"{item.id}.iso")),
                name=item.name,
                size_bytes=int(item.approx_size_gb * 1024**3),
                supports_persistence=item.supports_persistence,
                persistence_preset=item.persistence_preset,
                source_url=item.direct_url or item.official_page,
            )
        )
        self.refresh_selected_list()
        self._on_images_changed()
        self.switch_tab("selected")

    def _download_custom_url(self) -> None:
        url = self.custom_url_var.get().strip()
        if not url.startswith(("http://", "https://")):
            messagebox.showwarning("链接无效", "请输入 http:// 或 https:// 开头的直链。", parent=self)
            return
        self._start_download(custom_url=url)

    def _start_download(self, *, item: CatalogItem | None = None, custom_url: str | None = None) -> None:
        if self.downloading:
            messagebox.showinfo("提示", "已有下载任务正在进行中。", parent=self)
            return
        self.downloading = True
        self.cancel_event.clear()
        self.dl_pbar["value"] = 0
        self.dl_status_var.set("解析直链...")
        self.dl_prog_wrap.pack(fill="x", pady=(6, 0))
        dest_dir = Path(self.image_dir_var.get())

        def worker() -> None:
            try:
                url = custom_url or (resolve_download_url(item) if item else None)
                if not url:
                    self.dl_queue.put(("error", "暂时无法解析直链，请点「去官网」手动下载到镜像目录。"))
                    return
                fname = item.filename_hint if item else (Path(url.split("?")[0]).name or "custom_image.iso")
                dest = dest_dir / fname

                saved = download_file(
                    url,
                    dest,
                    progress_cb=lambda p: self.dl_queue.put(("prog", p)),
                    cancel_event=self.cancel_event,
                )
                entry = ImageEntry(
                    path=str(saved),
                    name=item.name if item else saved.name,
                    kind=saved.suffix.lstrip(".").lower() or "iso",
                    size_bytes=saved.stat().st_size,
                    supports_persistence=item.supports_persistence if item else False,
                    persistence_preset=item.persistence_preset if item else PersistencePreset.UBUNTU,
                    source_url=url,
                )
                self.dl_queue.put(("done", entry))
            except InterruptedError:
                self.dl_queue.put(("cancelled", "已取消（支持断点续传）"))
            except Exception as exc:
                self.dl_queue.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def cancel_download(self) -> None:
        self.cancel_event.set()

    def _poll_dl_queue(self) -> None:
        try:
            while True:
                kind, payload = self.dl_queue.get_nowait()
                if kind == "prog":
                    p: DownloadProgress = payload
                    self.dl_pbar["value"] = p.percent
                    spd = format_bytes(int(p.speed_bps)) + "/s"
                    eta = f" · {int(p.eta_seconds)}s" if p.eta_seconds is not None else ""
                    self.dl_status_var.set(f"{p.percent:.1f}% · {spd}{eta}")
                elif kind == "done":
                    entry: ImageEntry = payload
                    self.downloading = False
                    self.dl_prog_wrap.pack_forget()
                    self.images.append(entry)
                    self.refresh_selected_list()
                    self._on_images_changed()
                    self.switch_tab("selected")
                    messagebox.showinfo("下载完成", f"已保存到统一镜像目录并加入清单：\n{entry.path}", parent=self)
                elif kind == "cancelled":
                    self.downloading = False
                    self.dl_prog_wrap.pack_forget()
                elif kind == "error":
                    self.downloading = False
                    self.dl_prog_wrap.pack_forget()
                    messagebox.showerror("下载失败", str(payload), parent=self)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(100, self._poll_dl_queue)
