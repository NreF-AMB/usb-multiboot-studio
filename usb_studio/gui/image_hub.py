"""Unified minimalist Image & Official ISO Download hub with dynamic theme and i18n."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
import webbrowser
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from usb_studio.core.downloader import DownloadProgress, compute_sha256, download_file
from usb_studio.core.i18n import t
from usb_studio.core.iso_catalog import list_catalog, resolve_download_url
from usb_studio.core.models import (
    CatalogItem,
    ImageEntry,
    PersistencePreset,
    format_bytes,
)

from . import widgets as w
from .widgets import RoundedButton, RoundedCard, RoundedPill, ScrollableFrame, pick_font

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
        bg_outer: str | None = None,
        show_sha_tools: bool = False,
    ) -> None:
        self._bg_outer = bg_outer if bg_outer is not None else w.BG
        super().__init__(parent, bg=self._bg_outer)
        self.image_dir_var = image_dir_var
        self.images = images
        self._on_images_changed = on_images_changed
        self._show_sha_tools = show_sha_tools

        self.f = pick_font()
        self.sub_tab = "selected"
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
            fill=w.SURFACE,
            outline=w.BORDER,
            radius=14,
            padx=16,
            pady=12,
            expand_height=True,
        )
        card.pack(fill="both", expand=True)
        body = card.body

        top = tk.Frame(body, bg=w.SURFACE)
        top.pack(fill="x", pady=(0, 10))

        self.btn_tab_sel = RoundedButton(
            top,
            t("hub.tab_selected", count=len(self.images)),
            lambda: self.switch_tab("selected"),
            variant="primary",
            bg_outer=w.SURFACE,
            padx=12,
            pady=5,
            bold=True,
        )
        self.btn_tab_sel.pack(side="left", padx=(0, 6))

        self.btn_tab_cat = RoundedButton(
            top,
            t("hub.tab_catalog"),
            lambda: self.switch_tab("catalog"),
            variant="secondary",
            bg_outer=w.SURFACE,
            padx=12,
            pady=5,
        )
        self.btn_tab_cat.pack(side="left")

        dir_wrap = tk.Frame(top, bg=w.SURFACE)
        dir_wrap.pack(side="right")
        tk.Label(dir_wrap, text=t("hub.dir_label"), bg=w.SURFACE, fg=w.TEXT_SECONDARY, font=(f, 8)).pack(side="left", padx=(0, 4))
        self.dir_display_lbl = tk.Label(
            dir_wrap,
            text=self._short_dir(self.image_dir_var.get()),
            bg=w.SURFACE_ALT,
            fg=w.TEXT,
            font=(f, 8),
            padx=8,
            pady=3,
        )
        self.dir_display_lbl.pack(side="left", padx=(0, 6))
        RoundedButton(
            dir_wrap, t("hub.change"), self._pick_image_dir, variant="subtle", bg_outer=w.SURFACE, padx=9, pady=3, font_size=8
        ).pack(side="left")
        self.image_dir_var.trace_add("write", lambda *_: self._sync_dir_label())

        self.stack = tk.Frame(body, bg=w.SURFACE)
        self.stack.pack(fill="both", expand=True)

        # Panel A: Selected images
        self.panel_selected = tk.Frame(self.stack, bg=w.SURFACE)
        act_a = tk.Frame(self.panel_selected, bg=w.SURFACE)
        act_a.pack(fill="x", pady=(0, 8))
        RoundedButton(
            act_a, t("hub.add_local"), self.add_local_files, variant="secondary", bg_outer=w.SURFACE, padx=12, pady=5
        ).pack(side="left", padx=(0, 6))
        RoundedButton(
            act_a, t("hub.scan_dir"), self.scan_image_dir, variant="subtle", bg_outer=w.SURFACE, padx=11, pady=5
        ).pack(side="left", padx=(0, 6))
        RoundedButton(
            act_a, t("hub.goto_download"), lambda: self.switch_tab("catalog"), variant="subtle", bg_outer=w.SURFACE, padx=11, pady=5
        ).pack(side="left")
        RoundedButton(act_a, t("hub.clear"), self.clear_images, variant="subtle", bg_outer=w.SURFACE, padx=10, pady=5).pack(side="right")

        self.sel_scroll = ScrollableFrame(self.panel_selected, bg=w.SURFACE)
        self.sel_scroll.pack(fill="both", expand=True)

        # Panel B: Official catalog + custom URL + inline progress
        self.panel_catalog = tk.Frame(self.stack, bg=w.SURFACE)

        fbar = tk.Frame(self.panel_catalog, bg=w.SURFACE)
        fbar.pack(fill="x", pady=(0, 8))
        self.filter_btns: dict[str, RoundedButton] = {}
        for key, lbl_k in [
            ("all", "hub.filter_all"),
            ("linux", "hub.filter_linux"),
            ("windows", "hub.filter_windows"),
            ("rescue", "hub.filter_rescue"),
        ]:
            btn = RoundedButton(
                fbar,
                t(lbl_k),
                lambda k=key: self._set_filter(k),
                variant="primary" if key == "all" else "subtle",
                bg_outer=w.SURFACE,
                padx=11,
                pady=4,
                font_size=8,
            )
            btn.pack(side="left", padx=(0, 6))
            self.filter_btns[key] = btn

        dl_bar = tk.Frame(self.panel_catalog, bg=w.SURFACE_ALT, padx=10, pady=8)
        dl_bar.pack(fill="x", side="bottom", pady=(8, 0))

        self.cat_scroll = ScrollableFrame(self.panel_catalog, bg=w.SURFACE)
        self.cat_scroll.pack(fill="both", expand=True)

        url_row = tk.Frame(dl_bar, bg=w.SURFACE_ALT)
        url_row.pack(fill="x")
        tk.Label(url_row, text=t("hub.direct_url"), bg=w.SURFACE_ALT, fg=w.TEXT_SECONDARY, font=(f, 8)).pack(side="left", padx=(0, 6))
        ent = tk.Entry(
            url_row,
            textvariable=self.custom_url_var,
            font=(f, 9),
            bg=w.SURFACE,
            fg=w.TEXT,
            insertbackground=w.TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=w.BORDER,
        )
        ent.pack(side="left", fill="x", expand=True, padx=(0, 6), ipady=3)
        self.btn_custom_dl = RoundedButton(
            url_row, t("hub.download"), self._download_custom_url, variant="secondary", bg_outer=w.SURFACE_ALT, padx=10, pady=4, font_size=8
        )
        self.btn_custom_dl.pack(side="left")

        self.dl_prog_wrap = tk.Frame(dl_bar, bg=w.SURFACE_ALT)
        self.dl_pbar = ttk.Progressbar(self.dl_prog_wrap, style="Minimal.Horizontal.TProgressbar", mode="determinate", maximum=100)
        self.dl_pbar.pack(side="left", fill="x", expand=True, padx=(0, 8))
        RoundedButton(
            self.dl_prog_wrap, t("hub.cancel"), self.cancel_download, variant="danger", bg_outer=w.SURFACE_ALT, padx=9, pady=3, font_size=8
        ).pack(side="right")
        tk.Label(self.dl_prog_wrap, textvariable=self.dl_status_var, bg=w.SURFACE_ALT, fg=w.TEXT_SECONDARY, font=(f, 8)).pack(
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
        d = filedialog.askdirectory(parent=self, initialdir=self.image_dir_var.get(), title=t("settings.img_dir"))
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
            title=t("hub.add_local"),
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
            messagebox.showinfo(t("hub.scan_dir"), f"{folder}\n(0)", parent=self)
            return
        found = [p for p in sorted(folder.iterdir()) if p.is_file() and p.suffix.lower() in BOOTABLE_EXTS]
        if not found:
            messagebox.showinfo(t("hub.scan_dir"), f"{folder} (0)", parent=self)
            return
        existing = {str(Path(i.path).resolve()) for i in self.images if Path(i.path).exists()}
        count = 0
        for p in found:
            if str(p.resolve()) not in existing and self._append_local_path(p):
                count += 1
        self.refresh_selected_list()
        self._on_images_changed()
        messagebox.showinfo(t("hub.scan_dir"), f"+{count} ({folder.name})", parent=self)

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
            return
        digest = compute_sha256(img.path)
        img.sha256 = digest
        self.refresh_selected_list()
        messagebox.showinfo("SHA-256", f"{img.name}\n\n{digest}", parent=self)

    def refresh_selected_list(self) -> None:
        f = self.f
        self.btn_tab_sel.configure_button(text=t("hub.tab_selected", count=len(self.images)))
        for child in self.sel_scroll.inner.winfo_children():
            child.destroy()

        if not self.images:
            empty = tk.Frame(self.sel_scroll.inner, bg=w.SURFACE, pady=36)
            empty.pack(fill="both", expand=True)
            tk.Label(empty, text=t("hub.empty_title"), bg=w.SURFACE, fg=w.TEXT, font=(f, 11, "bold")).pack()
            tk.Label(empty, text=t("hub.empty_desc"), bg=w.SURFACE, fg=w.TEXT_SECONDARY, font=(f, 9)).pack(pady=(4, 0))
            return

        for idx, img in enumerate(self.images):
            row_card = RoundedCard(
                self.sel_scroll.inner, bg_outer=w.SURFACE, fill=w.SURFACE_ALT, outline=w.BORDER, radius=10, padx=12, pady=8
            )
            row_card.pack(fill="x", pady=(0, 6))
            row = row_card.body

            left = tk.Frame(row, bg=w.SURFACE_ALT)
            left.pack(side="left", fill="x", expand=True)

            title_line = tk.Frame(left, bg=w.SURFACE_ALT)
            title_line.pack(fill="x")
            tk.Label(title_line, text=img.name, bg=w.SURFACE_ALT, fg=w.TEXT, font=(f, 9, "bold")).pack(side="left")
            size_txt = format_bytes(img.size_bytes) if img.size_bytes else t("hub.pending_size")
            RoundedPill(title_line, size_txt, bg_outer=w.SURFACE_ALT, fill=w.SURFACE, fg=w.TEXT_SECONDARY, outline=w.BORDER).pack(
                side="left", padx=(8, 0)
            )
            if img.supports_persistence:
                RoundedPill(
                    title_line, t("hub.persist_badge"), bg_outer=w.SURFACE_ALT, fill=w.SUCCESS_BG, fg=w.SUCCESS, outline=w.SUCCESS_BORDER
                ).pack(side="left", padx=(6, 0))

            sub_txt = img.sha256[:18] + "..." if img.sha256 else img.path
            tk.Label(left, text=sub_txt, bg=w.SURFACE_ALT, fg=w.TEXT_MUTED, font=(f, 8), anchor="w").pack(fill="x", pady=(2, 0))

            btns = tk.Frame(row, bg=w.SURFACE_ALT)
            btns.pack(side="right")
            if self._show_sha_tools:
                RoundedButton(
                    btns, "SHA-256", lambda i=idx: self._calc_sha_at(i), variant="subtle", bg_outer=w.SURFACE_ALT, padx=9, pady=4, font_size=8
                ).pack(side="left", padx=(0, 6))
            RoundedButton(
                btns, t("hub.remove"), lambda i=idx: self._remove_at(i), variant="danger", bg_outer=w.SURFACE_ALT, padx=10, pady=4, font_size=8
            ).pack(side="left")

    def _render_catalog_rows(self) -> None:
        f = self.f
        for child in self.cat_scroll.inner.winfo_children():
            child.destroy()
        items = list_catalog(family=None if self.filter_family == "all" else self.filter_family)
        for item in items:
            card = RoundedCard(
                self.cat_scroll.inner, bg_outer=w.SURFACE, fill=w.SURFACE_ALT, outline=w.BORDER, radius=10, padx=12, pady=8
            )
            card.pack(fill="x", pady=(0, 6))
            row = card.body

            left = tk.Frame(row, bg=w.SURFACE_ALT)
            left.pack(side="left", fill="x", expand=True)

            top_l = tk.Frame(left, bg=w.SURFACE_ALT)
            top_l.pack(fill="x")
            tk.Label(top_l, text=item.name, bg=w.SURFACE_ALT, fg=w.TEXT, font=(f, 9, "bold")).pack(side="left")
            RoundedPill(
                top_l, f"~{item.approx_size_gb:.2f} GB" if item.approx_size_gb < 1 else f"~{item.approx_size_gb:.1f} GB",
                bg_outer=w.SURFACE_ALT, fill=w.SURFACE, fg=w.TEXT_SECONDARY, outline=w.BORDER,
            ).pack(side="left", padx=(8, 0))
            if item.supports_persistence:
                RoundedPill(
                    top_l, t("hub.persist_badge"), bg_outer=w.SURFACE_ALT, fill=w.SUCCESS_BG, fg=w.SUCCESS, outline=w.SUCCESS_BORDER
                ).pack(side="left", padx=(6, 0))

            tk.Label(left, text=item.description_zh, bg=w.SURFACE_ALT, fg=w.TEXT_SECONDARY, font=(f, 8), anchor="w").pack(
                fill="x", pady=(2, 0)
            )

            right = tk.Frame(row, bg=w.SURFACE_ALT)
            right.pack(side="right", padx=(8, 0))
            if item.direct_url or item.resolver:
                RoundedButton(
                    right,
                    t("hub.download"),
                    lambda it=item: self._start_download(item=it),
                    variant="primary",
                    bg_outer=w.SURFACE_ALT,
                    padx=12,
                    pady=4,
                    font_size=8,
                ).pack(side="left", padx=(0, 6))
            else:
                RoundedButton(
                    right,
                    t("hub.open_site"),
                    lambda it=item: webbrowser.open(it.official_page),
                    variant="secondary",
                    bg_outer=w.SURFACE_ALT,
                    padx=10,
                    pady=4,
                    font_size=8,
                ).pack(side="left", padx=(0, 6))
            RoundedButton(
                right,
                t("hub.add_plan"),
                lambda it=item: self._add_placeholder(it),
                variant="subtle",
                bg_outer=w.SURFACE_ALT,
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
            messagebox.showwarning(t("hub.download"), "Please enter a valid http(s):// URL.", parent=self)
            return
        self._start_download(custom_url=url)

    def _start_download(self, *, item: CatalogItem | None = None, custom_url: str | None = None) -> None:
        if self.downloading:
            return
        self.downloading = True
        self.cancel_event.clear()
        self.dl_pbar["value"] = 0
        self.dl_status_var.set("...")
        self.dl_prog_wrap.pack(fill="x", pady=(6, 0))
        dest_dir = Path(self.image_dir_var.get())

        def worker() -> None:
            try:
                url = custom_url or (resolve_download_url(item) if item else None)
                if not url:
                    self.dl_queue.put(("error", "Could not resolve direct download URL. Please use Official Site."))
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
                self.dl_queue.put(("cancelled", ""))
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
                    messagebox.showinfo(t("hub.download"), f"{entry.path}", parent=self)
                elif kind == "cancelled":
                    self.downloading = False
                    self.dl_prog_wrap.pack_forget()
                elif kind == "error":
                    self.downloading = False
                    self.dl_prog_wrap.pack_forget()
                    messagebox.showerror(t("hub.download"), str(payload), parent=self)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(100, self._poll_dl_queue)
