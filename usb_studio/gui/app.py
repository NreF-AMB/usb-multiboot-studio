"""Modern pure-GUI desktop application (Tkinter) with Easy & Advanced modes and combinable features."""

from __future__ import annotations

import platform
import queue
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

from usb_studio import __app_name__, __version__
from usb_studio.core.builder import execute_build
from usb_studio.core.downloader import (
    DownloadProgress,
    compute_sha256,
    download_file,
    fetch_and_extract_ventoy,
)
from usb_studio.core.iso_catalog import list_catalog, resolve_download_url
from usb_studio.core.models import (
    BuildConfig,
    CatalogItem,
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
    format_bytes,
    get_app_dir,
)
from usb_studio.core.planner import generate_build_plan
from usb_studio.core.secure_boot import (
    ALTERNATIVE_TIP_ZH,
    BIOS_HOTKEYS,
    MOK_STEPS_ZH,
    inspect_mok_certificate,
    render_secure_boot_guide_text,
)
from usb_studio.core.usb_detector import detect_usb_devices
from usb_studio.core.ventoy import dump_ventoy_json
from usb_studio.core.windows_portable import write_windows_portable_scripts

# Theme palette
BG = "#F4F6FA"
CARD = "#FFFFFF"
BORDER = "#DCE2EC"
HEADER_BG = "#0F172A"
HEADER_FG = "#F8FAFC"
PRIMARY = "#2563EB"
PRIMARY_DARK = "#1D4ED8"
SUCCESS = "#15803D"
SUCCESS_BG = "#DCFCE7"
WARN = "#B45309"
WARN_BG = "#FEF3C7"
DANGER = "#DC2626"
DANGER_BG = "#FEE2E2"
TEXT = "#0F172A"
MUTED = "#475569"
SUBTLE = "#64748B"


def _pick_font() -> str:
    sys_name = platform.system()
    if sys_name == "Windows":
        return "Microsoft YaHei UI"
    if sys_name == "Darwin":
        return "PingFang SC"
    return "DejaVu Sans"


class SecureBootDialog(tk.Toplevel):
    """Interactive modal guide for UEFI Secure Boot / MOK certificate enrollment."""

    def __init__(self, parent: tk.Misc, device: USBDevice | None, secure_boot_enabled: bool) -> None:
        super().__init__(parent)
        self.title("安全启动 (Secure Boot) 证书导入指南")
        self.geometry("760x620")
        self.configure(bg=BG)
        self.transient(parent)
        self.device = device
        self.secure_boot_enabled = secure_boot_enabled
        font = _pick_font()

        header = tk.Frame(self, bg=HEADER_BG, padx=18, pady=12)
        header.pack(fill="x")
        tk.Label(
            header,
            text="🔐  安全启动 (Secure Boot) 证书导入提示",
            bg=HEADER_BG,
            fg=HEADER_FG,
            font=(font, 13, "bold"),
        ).pack(anchor="w")
        tk.Label(
            header,
            text="首次在开启了 Secure Boot 的新电脑上启动 U 盘时，只需按以下步骤导入一次证书即可。",
            bg=HEADER_BG,
            fg="#CBD5E1",
            font=(font, 9),
        ).pack(anchor="w", pady=(2, 0))

        body = tk.Frame(self, bg=BG, padx=16, pady=12)
        body.pack(fill="both", expand=True)

        info = inspect_mok_certificate(device)
        status_bg = SUCCESS_BG if info.found else WARN_BG
        status_fg = SUCCESS if info.found else WARN
        status_frame = tk.Frame(body, bg=status_bg, highlightbackground=BORDER, highlightthickness=1, padx=12, pady=8)
        status_frame.pack(fill="x", pady=(0, 10))
        tk.Label(
            status_frame,
            text=("✓ " if info.found else "ℹ ") + info.message_zh,
            bg=status_bg,
            fg=status_fg,
            font=(font, 9, "bold" if info.found else "normal"),
            wraplength=690,
            justify="left",
        ).pack(anchor="w")

        nb = ttk.Notebook(body)
        nb.pack(fill="both", expand=True)

        tab_steps = tk.Frame(nb, bg=CARD, padx=14, pady=12)
        nb.add(tab_steps, text="  MOK 证书导入步骤 (6 步)  ")

        txt = scrolledtext.ScrolledText(
            tab_steps,
            wrap="word",
            font=(font, 10),
            bg=CARD,
            fg=TEXT,
            relief="flat",
            padx=6,
            pady=4,
        )
        txt.pack(fill="both", expand=True)
        for title, desc in MOK_STEPS_ZH:
            txt.insert("end", f"【{title}】\n", "title")
            txt.insert("end", f"{desc}\n\n", "body")
        txt.insert("end", f"{ALTERNATIVE_TIP_ZH}\n", "tip")
        txt.tag_configure("title", font=(font, 10, "bold"), foreground=PRIMARY)
        txt.tag_configure("body", font=(font, 9), foreground=TEXT)
        txt.tag_configure("tip", font=(font, 9), foreground=MUTED)
        txt.configure(state="disabled")

        tab_bios = tk.Frame(nb, bg=CARD, padx=10, pady=10)
        nb.add(tab_bios, text="  常见品牌 BIOS / 启动菜单快捷键  ")

        tree = ttk.Treeview(tab_bios, columns=("brand", "keys", "tip"), show="headings", height=12)
        tree.heading("brand", text="电脑 / 主板品牌")
        tree.heading("keys", text="启动菜单 / BIOS 快捷键")
        tree.heading("tip", text="补充说明")
        tree.column("brand", width=180)
        tree.column("keys", width=260)
        tree.column("tip", width=240)
        for row in BIOS_HOTKEYS:
            tree.insert("", "end", values=row)
        tree.pack(fill="both", expand=True)

        footer = tk.Frame(self, bg=BG, padx=16, pady=10)
        footer.pack(fill="x")
        ttk.Button(footer, text="导出说明文件 (.txt)", command=self._export_guide).pack(side="left")
        ttk.Button(footer, text="复制文字指南", command=self._copy_guide).pack(side="left", padx=8)
        ttk.Button(footer, text="关闭", command=self.destroy).pack(side="right")

    def _copy_guide(self) -> None:
        text = render_secure_boot_guide_text(
            self.secure_boot_enabled,
            self.device.display_name if self.device else "",
        )
        self.clipboard_clear()
        self.clipboard_append(text)
        messagebox.showinfo("已复制", "安全启动证书导入指南已复制到剪贴板。", parent=self)

    def _export_guide(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self,
            title="导出安全启动证书导入说明",
            initialfile="安全启动证书导入说明.txt",
            defaultextension=".txt",
            filetypes=[("Text Files", "*.txt")],
        )
        if not path:
            return
        Path(path).write_text(
            render_secure_boot_guide_text(
                self.secure_boot_enabled,
                self.device.display_name if self.device else "",
            ),
            encoding="utf-8",
        )
        messagebox.showinfo("导出成功", f"已保存到：{path}", parent=self)


class CatalogDownloadDialog(tk.Toplevel):
    """Browse official OS images, download directly with progress, or open official webpage."""

    def __init__(self, parent: tk.Misc, on_image_ready) -> None:
        super().__init__(parent)
        self.title("在线下载官方系统镜像")
        self.geometry("820x580")
        self.configure(bg=BG)
        self.transient(parent)
        self.on_image_ready = on_image_ready
        self.cancel_event = threading.Event()
        self.ui_queue: queue.Queue = queue.Queue()
        self.items: list[CatalogItem] = list_catalog()
        font = _pick_font()

        header = tk.Frame(self, bg=HEADER_BG, padx=16, pady=12)
        header.pack(fill="x")
        tk.Label(
            header,
            text="⬇  官方系统镜像下载中心",
            bg=HEADER_BG,
            fg=HEADER_FG,
            font=(font, 13, "bold"),
        ).pack(anchor="w")
        tk.Label(
            header,
            text="Linux / 救援工具支持直链断点续传；Windows 镜像提供微软官方直达页面与自定义直链下载。",
            bg=HEADER_BG,
            fg="#CBD5E1",
            font=(font, 9),
        ).pack(anchor="w", pady=(2, 0))

        body = tk.Frame(self, bg=BG, padx=14, pady=10)
        body.pack(fill="both", expand=True)

        fbar = tk.Frame(body, bg=BG)
        fbar.pack(fill="x", pady=(0, 6))
        self.filter_var = tk.StringVar(value="all")
        for val, text in [("all", "全部"), ("linux", "Linux"), ("windows", "Windows"), ("rescue", "救急工具")]:
            ttk.Radiobutton(
                fbar,
                text=text,
                variable=self.filter_var,
                value=val,
                command=self._refresh_list,
            ).pack(side="left", padx=(0, 12))

        ttk.Label(fbar, text="保存目录：").pack(side="left", padx=(16, 4))
        self.dir_var = tk.StringVar(value=str(get_app_dir() / "downloads"))
        ttk.Entry(fbar, textvariable=self.dir_var, width=28).pack(side="left")
        ttk.Button(fbar, text="浏览", command=self._pick_dir).pack(side="left", padx=4)

        cols = ("name", "family", "size", "mode", "persist")
        self.tree = ttk.Treeview(body, columns=cols, show="headings", height=9)
        self.tree.heading("name", text="系统名称")
        self.tree.heading("family", text="类别")
        self.tree.heading("size", text="约大小")
        self.tree.heading("mode", text="下载方式")
        self.tree.heading("persist", text="持久化")
        self.tree.column("name", width=250)
        self.tree.column("family", width=80, anchor="center")
        self.tree.column("size", width=80, anchor="center")
        self.tree.column("mode", width=130, anchor="center")
        self.tree.column("persist", width=90, anchor="center")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        self.detail_var = tk.StringVar(value="请选择一个系统查看说明与下载方式。")
        tk.Label(
            body,
            textvariable=self.detail_var,
            bg=CARD,
            fg=MUTED,
            font=(font, 9),
            wraplength=760,
            justify="left",
            padx=10,
            pady=8,
            highlightbackground=BORDER,
            highlightthickness=1,
        ).pack(fill="x", pady=8)

        url_frame = tk.LabelFrame(body, text=" 自定义直链下载（粘贴任意 .iso / .vhd / .vhdx 官方下载链接） ", bg=BG, fg=TEXT, padx=10, pady=6)
        url_frame.pack(fill="x", pady=(0, 8))
        self.custom_url_var = tk.StringVar()
        ttk.Entry(url_frame, textvariable=self.custom_url_var).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(url_frame, text="下载自定义链接", command=self._download_custom).pack(side="left")

        act = tk.Frame(body, bg=BG)
        act.pack(fill="x", pady=(2, 6))
        self.btn_dl = ttk.Button(act, text="直接下载选中镜像", command=self._download_selected)
        self.btn_dl.pack(side="left")
        ttk.Button(act, text="打开官方页面", command=self._open_official).pack(side="left", padx=8)
        ttk.Button(act, text="加入规划（暂不下载）", command=self._add_placeholder).pack(side="left", padx=4)
        self.btn_cancel = ttk.Button(act, text="取消下载", command=self._cancel, state="disabled")
        self.btn_cancel.pack(side="right")

        self.pbar = ttk.Progressbar(body, mode="determinate", maximum=100)
        self.pbar.pack(fill="x")
        self.status_var = tk.StringVar(value="就绪")
        tk.Label(body, textvariable=self.status_var, bg=BG, fg=SUBTLE, font=(font, 9)).pack(anchor="w", pady=(3, 0))

        self._refresh_list()
        self.after(100, self._poll_queue)

    def _pick_dir(self) -> None:
        d = filedialog.askdirectory(parent=self, initialdir=self.dir_var.get())
        if d:
            self.dir_var.set(d)

    def _refresh_list(self) -> None:
        for row in self.tree.get_children():
            self.tree.delete(row)
        fam = self.filter_var.get()
        self.items = list_catalog(family=None if fam == "all" else fam)
        for item in self.items:
            dl_mode = "直链下载" if (item.direct_url or item.resolver) else "打开官网"
            persist = "支持" if item.supports_persistence else "-"
            self.tree.insert("", "end", iid=item.id, values=(item.name, item.family, f"{item.approx_size_gb:.1f} GB", dl_mode, persist))

    def _selected_item(self) -> CatalogItem | None:
        sel = self.tree.selection()
        if not sel:
            return None
        for item in self.items:
            if item.id == sel[0]:
                return item
        return None

    def _on_select(self, _event=None) -> None:
        item = self._selected_item()
        if not item:
            return
        self.detail_var.set(f"{item.description_zh}\n说明：{item.download_note_zh}\n官网：{item.official_page}")

    def _open_official(self) -> None:
        item = self._selected_item()
        if not item:
            messagebox.showinfo("提示", "请先选择一个镜像。", parent=self)
            return
        webbrowser.open(item.official_page)

    def _add_placeholder(self) -> None:
        item = self._selected_item()
        if not item:
            messagebox.showinfo("提示", "请先选择一个镜像。", parent=self)
            return
        entry = ImageEntry(
            path=item.filename_hint or f"{item.id}.iso",
            name=item.name,
            size_bytes=int(item.approx_size_gb * 1024**3),
            supports_persistence=item.supports_persistence,
            persistence_preset=item.persistence_preset,
            source_url=item.direct_url or item.official_page,
        )
        self.on_image_ready(entry)
        self.status_var.set(f"已加入规划：{item.name}（尚未下载本地文件）")

    def _download_selected(self) -> None:
        item = self._selected_item()
        if not item:
            messagebox.showinfo("提示", "请先选择一个镜像。", parent=self)
            return
        if not (item.direct_url or item.resolver):
            if messagebox.askyesno("需要官网获取", f"{item.download_note_zh}\n\n现在打开官方下载页吗？", parent=self):
                webbrowser.open(item.official_page)
            return
        self._start_worker(item=item, custom_url=None)

    def _download_custom(self) -> None:
        url = self.custom_url_var.get().strip()
        if not url.startswith(("http://", "https://")):
            messagebox.showwarning("无效链接", "请输入以 http:// 或 https:// 开头的直链 URL。", parent=self)
            return
        self._start_worker(item=None, custom_url=url)

    def _start_worker(self, item: CatalogItem | None, custom_url: str | None) -> None:
        self.cancel_event.clear()
        self.btn_dl.configure(state="disabled")
        self.btn_cancel.configure(state="normal")
        self.pbar["value"] = 0
        self.status_var.set("正在解析官方直链...")
        dest_dir = Path(self.dir_var.get())

        def worker() -> None:
            try:
                url = custom_url or (resolve_download_url(item) if item else None)
                if not url:
                    self.ui_queue.put(("error", "暂时无法解析官方直链，请尝试点击“打开官方页面”手动下载。"))
                    return
                fname = item.filename_hint if item else (Path(url.split("?")[0]).name or "custom_image.iso")
                dest = dest_dir / fname

                def on_prog(p: DownloadProgress) -> None:
                    self.ui_queue.put(("prog", p))

                saved = download_file(url, dest, progress_cb=on_prog, cancel_event=self.cancel_event)
                entry = ImageEntry(
                    path=str(saved),
                    name=item.name if item else saved.name,
                    kind=saved.suffix.lstrip(".").lower() or "iso",
                    size_bytes=saved.stat().st_size,
                    supports_persistence=item.supports_persistence if item else False,
                    persistence_preset=item.persistence_preset if item else PersistencePreset.UBUNTU,
                    source_url=url,
                )
                self.ui_queue.put(("done", entry))
            except InterruptedError:
                self.ui_queue.put(("cancelled", "下载已暂停/取消（保留 .part 文件支持续传）。"))
            except Exception as exc:
                self.ui_queue.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _cancel(self) -> None:
        self.cancel_event.set()

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "prog":
                    p: DownloadProgress = payload
                    self.pbar["value"] = p.percent
                    spd = format_bytes(int(p.speed_bps)) + "/s"
                    eta = f" · 剩余 {int(p.eta_seconds)}s" if p.eta_seconds is not None else ""
                    self.status_var.set(
                        f"{p.percent:.1f}%  ({format_bytes(p.downloaded_bytes)} / {format_bytes(p.total_bytes)}) · {spd}{eta}"
                    )
                elif kind == "done":
                    entry: ImageEntry = payload
                    self.pbar["value"] = 100
                    self.status_var.set(f"下载完成：{entry.path}")
                    self.btn_dl.configure(state="normal")
                    self.btn_cancel.configure(state="disabled")
                    self.on_image_ready(entry)
                    messagebox.showinfo("下载完成", f"镜像已保存并加入制作清单：\n{entry.path}", parent=self)
                elif kind == "cancelled":
                    self.status_var.set(payload)
                    self.btn_dl.configure(state="normal")
                    self.btn_cancel.configure(state="disabled")
                elif kind == "error":
                    self.status_var.set(f"错误：{payload}")
                    self.btn_dl.configure(state="normal")
                    self.btn_cancel.configure(state="disabled")
                    messagebox.showerror("下载失败", payload, parent=self)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(100, self._poll_queue)


class USBStudioApp(tk.Tk):
    """Main pure-GUI desktop window supporting Easy (傻瓜版) and Advanced (高级版) modes."""

    def __init__(self, demo: bool = False) -> None:
        super().__init__()
        self.title(f"{__app_name__} v{__version__}")
        self.geometry("1120x800")
        self.minsize(960, 700)
        self.configure(bg=BG)

        self.font_name = _pick_font()
        self.ui_queue: queue.Queue = queue.Queue()
        self.cancel_event = threading.Event()
        self.devices: list[USBDevice] = []
        self.images: list[ImageEntry] = []

        # UI state
        self.ui_mode_var = tk.StringVar(value="easy")
        self.demo_var = tk.BooleanVar(value=demo)
        self.allow_non_usb_var = tk.BooleanVar(value=False)
        self.dry_run_var = tk.BooleanVar(value=demo)
        self.device_combo_var = tk.StringVar()

        # Three freely combinable feature checkboxes (shared between Easy & Advanced)
        self.feat_multiboot_var = tk.BooleanVar(value=True)
        self.feat_portable_var = tk.BooleanVar(value=False)
        self.feat_storage_var = tk.BooleanVar(value=True)

        # Ventoy / partition settings
        self.partition_var = tk.StringVar(value=PartitionStyle.GPT.value)
        self.fs_var = tk.StringVar(value=FileSystemType.EXFAT.value)
        self.label_var = tk.StringVar(value="USBStudio")
        self.reserve_mb_var = tk.StringVar(value="0")
        self.secure_boot_var = tk.BooleanVar(value=True)
        self.non_destructive_var = tk.BooleanVar(value=False)
        self.update_only_var = tk.BooleanVar(value=False)
        self.menu_lang_var = tk.StringVar(value="zh_CN")
        self.tree_view_var = tk.BooleanVar(value=False)
        self.search_root_var = tk.StringVar(value="/ISO")
        self.storage_dir_var = tk.StringVar(value="MyFiles")
        self.create_storage_dir_var = tk.BooleanVar(value=True)
        self.timeout_var = tk.StringVar(value="0")
        self.filter_dot_var = tk.BooleanVar(value=True)
        self.auto_dl_ventoy_var = tk.BooleanVar(value=True)
        self.ventoy_dir_var = tk.StringVar(value="")
        self.copy_guide_var = tk.BooleanVar(value=True)
        self.verify_sha_var = tk.BooleanVar(value=False)

        # Linux persistence
        self.persist_enabled_var = tk.BooleanVar(value=True)
        self.persist_mb_var = tk.StringVar(value="4096")
        self.persist_fs_var = tk.StringVar(value="ext4")
        self.persist_preset_var = tk.StringVar(value=PersistencePreset.UBUNTU.value)
        self.persist_custom_label_var = tk.StringVar(value="")
        self.persist_autosel_var = tk.BooleanVar(value=True)

        # Windows portable
        self.win_mode_var = tk.StringVar(value=WindowsPortableMode.NONE.value)
        self.vhd_gb_var = tk.StringVar(value="64")
        self.vhd_dynamic_var = tk.BooleanVar(value=True)
        self.wim_index_var = tk.StringVar(value="1")
        self.win11_bypass_var = tk.BooleanVar(value=True)
        self.win11_nro_var = tk.BooleanVar(value=True)

        self.output_dir_var = tk.StringVar(value=str(get_app_dir() / "usb_studio_output"))
        self.log_visible = False

        self._setup_styles()
        self._build_header()
        self._build_main_container()
        self._build_footer()

        self._refresh_devices()
        self._on_features_changed()
        self._switch_ui_mode("easy")
        self.after(100, self._poll_queue)

    def _setup_styles(self) -> None:
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        f = self.font_name
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD)
        style.configure("TLabel", background=BG, foreground=TEXT, font=(f, 9))
        style.configure("TCheckbutton", background=CARD, foreground=TEXT, font=(f, 9))
        style.configure("TRadiobutton", background=CARD, foreground=TEXT, font=(f, 9))
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", font=(f, 9, "bold"), padding=(14, 7))
        style.configure("Treeview", font=(f, 9), rowheight=26)
        style.configure("Treeview.Heading", font=(f, 9, "bold"))

    def _build_header(self) -> None:
        f = self.font_name
        header = tk.Frame(self, bg=HEADER_BG, padx=20, pady=12)
        header.pack(fill="x")

        left = tk.Frame(header, bg=HEADER_BG)
        left.pack(side="left")
        tk.Label(
            left,
            text=f"USB MultiBoot Studio  v{__version__}",
            bg=HEADER_BG,
            fg=HEADER_FG,
            font=(f, 15, "bold"),
        ).pack(anchor="w")
        tk.Label(
            left,
            text="自由勾选组合：多系统安装 · 随身运行系统 (Linux / Windows) · 日常纯资料存储",
            bg=HEADER_BG,
            fg="#94A3B8",
            font=(f, 9),
        ).pack(anchor="w", pady=(1, 0))

        right = tk.Frame(header, bg=HEADER_BG)
        right.pack(side="right")

        self.btn_easy = tk.Button(
            right,
            text="🟢 傻瓜版（简易）",
            command=lambda: self._switch_ui_mode("easy"),
            font=(f, 9, "bold"),
            relief="flat",
            padx=12,
            pady=6,
            cursor="hand2",
        )
        self.btn_easy.pack(side="left", padx=(0, 6))

        self.btn_adv = tk.Button(
            right,
            text="🛠️ 高级版（自定义）",
            command=lambda: self._switch_ui_mode("advanced"),
            font=(f, 9, "bold"),
            relief="flat",
            padx=12,
            pady=6,
            cursor="hand2",
        )
        self.btn_adv.pack(side="left", padx=(0, 12))

        tk.Checkbutton(
            right,
            text="演示模式",
            variable=self.demo_var,
            command=self._on_demo_toggle,
            bg=HEADER_BG,
            fg="#E2E8F0",
            selectcolor="#334155",
            activebackground=HEADER_BG,
            activeforeground="#FFFFFF",
            font=(f, 9),
        ).pack(side="left", padx=(0, 10))

        tk.Button(
            right,
            text="🔐 证书指南",
            command=self._open_cert_dialog,
            bg="#1E293B",
            fg="#F8FAFC",
            activebackground="#334155",
            relief="flat",
            font=(f, 9),
            padx=10,
            pady=6,
            cursor="hand2",
        ).pack(side="left", padx=(0, 6))

        tk.Button(
            right,
            text="🔄 刷新 U 盘",
            command=self._refresh_devices,
            bg="#1E293B",
            fg="#F8FAFC",
            activebackground="#334155",
            relief="flat",
            font=(f, 9),
            padx=10,
            pady=6,
            cursor="hand2",
        ).pack(side="left")

    def _build_main_container(self) -> None:
        self.main_area = tk.Frame(self, bg=BG, padx=18, pady=12)
        self.main_area.pack(fill="both", expand=True)

        self.easy_frame = tk.Frame(self.main_area, bg=BG)
        self.adv_frame = tk.Frame(self.main_area, bg=BG)

        self._build_easy_view(self.easy_frame)
        self._build_advanced_view(self.adv_frame)

    def _card(self, parent: tk.Misc, title: str, step_badge: str = "") -> tk.Frame:
        f = self.font_name
        outer = tk.Frame(parent, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=16, pady=12)
        head = tk.Frame(outer, bg=CARD)
        head.pack(fill="x", pady=(0, 8))
        if step_badge:
            tk.Label(
                head,
                text=step_badge,
                bg=PRIMARY,
                fg="#FFFFFF",
                font=(f, 8, "bold"),
                padx=7,
                pady=2,
            ).pack(side="left", padx=(0, 8))
        tk.Label(head, text=title, bg=CARD, fg=TEXT, font=(f, 11, "bold")).pack(side="left")
        return outer

    def _build_easy_view(self, parent: tk.Frame) -> None:
        f = self.font_name

        # Step 1: USB selection
        c1 = self._card(parent, "选择插入电脑的 U 盘 / 移动硬盘", "步骤 1")
        c1.pack(fill="x", pady=(0, 10))
        row1 = tk.Frame(c1, bg=CARD)
        row1.pack(fill="x")
        self.easy_dev_combo = ttk.Combobox(row1, textvariable=self.device_combo_var, state="readonly", font=(f, 10))
        self.easy_dev_combo.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.easy_dev_combo.bind("<<ComboboxSelected>>", self._on_device_selected)
        ttk.Button(row1, text="重新检测", command=self._refresh_devices).pack(side="left")

        self.easy_dev_status_var = tk.StringVar(value="正在检测设备...")
        self.easy_dev_status_lbl = tk.Label(c1, textvariable=self.easy_dev_status_var, bg=CARD, fg=MUTED, font=(f, 9), anchor="w")
        self.easy_dev_status_lbl.pack(fill="x", pady=(6, 0))

        # Step 2: Three freely combinable checkboxes
        c2 = self._card(parent, "自由勾选需要的功能（可单选、可任意多选组合）", "步骤 2")
        c2.pack(fill="x", pady=(0, 10))

        cards_row = tk.Frame(c2, bg=CARD)
        cards_row.pack(fill="x")
        self.feature_cards: list[tuple[tk.BooleanVar, tk.Frame, list[tk.Widget]]] = []

        feat_defs = [
            (
                self.feat_multiboot_var,
                "💿 多系统安装",
                "放多个 Windows / Linux / 救急 ISO\n开机自动出菜单切换，无需反复重做",
            ),
            (
                self.feat_portable_var,
                "🚀 随身系统",
                "插电脑直接运行系统（可关机保存）\n支持 Linux 持久化 与 Windows VHDX/WTG",
            ),
            (
                self.feat_storage_var,
                "🗂️ 日常纯资料",
                "保留普通分区存放文档 / 照片 / 软件\n单选时直接格式化为普通 U 盘",
            ),
        ]
        for idx, (var, title, desc) in enumerate(feat_defs):
            box = tk.Frame(
                cards_row,
                bg="#F8FAFC",
                highlightbackground=BORDER,
                highlightthickness=2,
                padx=12,
                pady=10,
                cursor="hand2",
            )
            box.grid(row=0, column=idx, sticky="nsew", padx=(0 if idx == 0 else 8, 0))
            cards_row.columnconfigure(idx, weight=1)

            chk = tk.Checkbutton(
                box,
                text=title,
                variable=var,
                command=self._on_features_changed,
                bg="#F8FAFC",
                fg=TEXT,
                activebackground="#F8FAFC",
                selectcolor="#FFFFFF",
                font=(f, 10, "bold"),
                anchor="w",
                cursor="hand2",
            )
            chk.pack(fill="x")

            lbl_d = tk.Label(box, text=desc, bg="#F8FAFC", fg=MUTED, font=(f, 9), justify="left", anchor="w", cursor="hand2")
            lbl_d.pack(fill="x", pady=(4, 0), padx=(22, 0))

            for w in (box, lbl_d):
                w.bind("<Button-1>", lambda _e, v=var: self._toggle_feature_var(v))
            self.feature_cards.append((var, box, [chk, lbl_d]))

        # Live combination summary banner
        self.combo_banner_frame = tk.Frame(c2, bg=SUCCESS_BG, highlightbackground="#86EFAC", highlightthickness=1, padx=10, pady=6)
        self.combo_banner_frame.pack(fill="x", pady=(10, 0))
        self.combo_banner_var = tk.StringVar()
        self.combo_banner_lbl = tk.Label(
            self.combo_banner_frame,
            textvariable=self.combo_banner_var,
            bg=SUCCESS_BG,
            fg=SUCCESS,
            font=(f, 9, "bold"),
            anchor="w",
            justify="left",
            wraplength=980,
        )
        self.combo_banner_lbl.pack(fill="x")

        # Sub-options shown when portable is checked
        self.easy_portable_bar = tk.Frame(c2, bg="#EFF6FF", highlightbackground="#BFDBFE", highlightthickness=1, padx=12, pady=8)
        tk.Label(self.easy_portable_bar, text="随身系统组合：", bg="#EFF6FF", fg=PRIMARY_DARK, font=(f, 9, "bold")).pack(side="left", padx=(0, 8))
        tk.Checkbutton(
            self.easy_portable_bar,
            text="Linux 持久化桌面 (4GB)",
            variable=self.persist_enabled_var,
            command=self._on_features_changed,
            bg="#EFF6FF",
            fg=TEXT,
            activebackground="#EFF6FF",
            font=(f, 9),
        ).pack(side="left", padx=(0, 14))

        tk.Label(self.easy_portable_bar, text="Windows 随身：", bg="#EFF6FF", fg=PRIMARY_DARK, font=(f, 9, "bold")).pack(side="left", padx=(0, 4))
        self.easy_win_combo = ttk.Combobox(
            self.easy_portable_bar,
            state="readonly",
            width=36,
            values=[
                "不启用 Windows 随身",
                "VHDX 虚拟硬盘（可与多系统、资料共存）",
                "Windows To Go（独占整盘，不可与多系统共存）",
            ],
        )
        self.easy_win_combo.current(0)
        self.easy_win_combo.pack(side="left")
        self.easy_win_combo.bind("<<ComboboxSelected>>", self._on_easy_win_combo_changed)

        # Step 3: Images
        self.easy_img_card = self._card(parent, "添加系统镜像 / 文件（支持本地导入 或 在线下载）", "步骤 3")
        self.easy_img_card.pack(fill="both", expand=True, pady=(0, 10))

        btn_row = tk.Frame(self.easy_img_card, bg=CARD)
        btn_row.pack(fill="x", pady=(0, 8))
        ttk.Button(btn_row, text="＋ 添加本地镜像 (.iso/.vhd/.vhdx)", command=self._add_local_images).pack(side="left")
        ttk.Button(btn_row, text="⬇ 在线下载官方镜像", command=self._open_catalog_dialog).pack(side="left", padx=8)
        ttk.Button(btn_row, text="移除选中", command=self._remove_selected_image).pack(side="right")

        self.easy_img_list = tk.Listbox(
            self.easy_img_card,
            height=5,
            font=(f, 9),
            relief="flat",
            highlightbackground=BORDER,
            highlightthickness=1,
            bg="#F8FAFC",
        )
        self.easy_img_list.pack(fill="both", expand=True)

        # Step 4: Execute + Secure Boot tip
        c4 = self._card(parent, "一键制作与安全启动提示", "步骤 4")
        c4.pack(fill="x")

        act_row = tk.Frame(c4, bg=CARD)
        act_row.pack(fill="x")
        ttk.Checkbutton(act_row, text="仅演练模式 (Dry-Run：安全生成配置与脚本，不写入磁盘)", variable=self.dry_run_var).pack(side="left")
        self.btn_build_easy = tk.Button(
            act_row,
            text="🚀  一键开始制作",
            command=self._start_build,
            bg=PRIMARY,
            fg="#FFFFFF",
            activebackground=PRIMARY_DARK,
            activeforeground="#FFFFFF",
            relief="flat",
            font=(f, 11, "bold"),
            padx=20,
            pady=8,
            cursor="hand2",
        )
        self.btn_build_easy.pack(side="right")
        ttk.Button(act_row, text="预览详细方案", command=self._preview_in_advanced).pack(side="right", padx=10)

        self.easy_cert_tip = tk.Frame(c4, bg=WARN_BG, highlightbackground="#FCD34D", highlightthickness=1, padx=10, pady=6)
        self.easy_cert_tip.pack(fill="x", pady=(10, 0))
        self.easy_cert_lbl = tk.Label(
            self.easy_cert_tip,
            text="🔐 证书提示：首次在开启 Secure Boot 的电脑上启动时需导入一次 ENROLL_THIS_KEY_IN_MOKMANAGER.cer（制作时会自动将教程写入 U 盘根目录）。",
            bg=WARN_BG,
            fg=WARN,
            font=(f, 9),
            anchor="w",
        )
        self.easy_cert_lbl.pack(side="left", fill="x", expand=True)
        ttk.Button(self.easy_cert_tip, text="查看教程", command=self._open_cert_dialog).pack(side="right", padx=(8, 0))

    def _build_advanced_view(self, parent: tk.Frame) -> None:
        f = self.font_name
        self.adv_nb = ttk.Notebook(parent)
        self.adv_nb.pack(fill="both", expand=True)

        # Tab 1: Device & Features & Partition
        t1 = tk.Frame(self.adv_nb, bg=CARD, padx=16, pady=14)
        self.adv_nb.add(t1, text="  设备、功能组合与分区  ")

        g1 = tk.LabelFrame(t1, text=" 目标设备 ", bg=CARD, fg=TEXT, padx=12, pady=10)
        g1.pack(fill="x", pady=(0, 12))
        self.adv_dev_combo = ttk.Combobox(g1, textvariable=self.device_combo_var, state="readonly", font=(f, 9))
        self.adv_dev_combo.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.adv_dev_combo.bind("<<ComboboxSelected>>", self._on_device_selected)
        ttk.Checkbutton(g1, text="显示非 USB / 内部磁盘（危险）", variable=self.allow_non_usb_var, command=self._refresh_devices).pack(side="left")

        g2 = tk.LabelFrame(t1, text=" 功能自由组合与分区参数 ", bg=CARD, fg=TEXT, padx=12, pady=10)
        g2.pack(fill="x", pady=(0, 12))

        r_mode = tk.Frame(g2, bg=CARD)
        r_mode.pack(fill="x", pady=(0, 8))
        tk.Label(r_mode, text="勾选功能：", bg=CARD, fg=TEXT, font=(f, 9, "bold")).pack(side="left")
        ttk.Checkbutton(r_mode, text="多系统安装", variable=self.feat_multiboot_var, command=self._on_features_changed).pack(side="left", padx=(8, 16))
        ttk.Checkbutton(r_mode, text="随身系统 (Linux / Windows)", variable=self.feat_portable_var, command=self._on_features_changed).pack(side="left", padx=(0, 16))
        ttk.Checkbutton(r_mode, text="日常纯资料存储", variable=self.feat_storage_var, command=self._on_features_changed).pack(side="left", padx=(0, 16))

        grid = tk.Frame(g2, bg=CARD)
        grid.pack(fill="x")
        fields = [
            ("分区表风格：", ttk.Combobox(grid, textvariable=self.partition_var, values=["GPT", "MBR"], state="readonly", width=12)),
            ("数据分区文件系统：", ttk.Combobox(grid, textvariable=self.fs_var, values=[x.value for x in FileSystemType], state="readonly", width=12)),
            ("数据分区卷标：", ttk.Entry(grid, textvariable=self.label_var, width=16)),
            ("末尾保留空间 (MB)：", ttk.Entry(grid, textvariable=self.reserve_mb_var, width=12)),
            ("日常资料目录名：", ttk.Entry(grid, textvariable=self.storage_dir_var, width=16)),
            ("镜像搜索目录：", ttk.Entry(grid, textvariable=self.search_root_var, width=16)),
        ]
        for idx, (lbl, widget) in enumerate(fields):
            r, c = divmod(idx, 3)
            tk.Label(grid, text=lbl, bg=CARD, fg=TEXT, font=(f, 9)).grid(row=r, column=c * 2, sticky="e", padx=(8, 4), pady=6)
            widget.grid(row=r, column=c * 2 + 1, sticky="w", padx=(0, 12), pady=6)

        opts = tk.Frame(g2, bg=CARD)
        opts.pack(fill="x", pady=(8, 0))
        ttk.Checkbutton(opts, text="无损安装模式 (/NonDest / -I)", variable=self.non_destructive_var).pack(side="left", padx=(0, 14))
        ttk.Checkbutton(opts, text="仅升级已有 Ventoy (/U / -u)", variable=self.update_only_var).pack(side="left", padx=(0, 14))
        ttk.Checkbutton(opts, text="创建日常资料区文件夹", variable=self.create_storage_dir_var).pack(side="left", padx=(0, 14))
        ttk.Checkbutton(opts, text="仅演练模式 (Dry-Run)", variable=self.dry_run_var).pack(side="left")

        g3 = tk.LabelFrame(t1, text=" 输出目录（演练模式 / 导出脚本位置，免安装版默认放在程序同目录） ", bg=CARD, fg=TEXT, padx=12, pady=10)
        g3.pack(fill="x")
        ttk.Entry(g3, textvariable=self.output_dir_var).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(g3, text="选择目录", command=self._pick_output_dir).pack(side="left")

        # Tab 2: Images & Downloads
        t2 = tk.Frame(self.adv_nb, bg=CARD, padx=16, pady=14)
        self.adv_nb.add(t2, text="  镜像与下载  ")

        bar2 = tk.Frame(t2, bg=CARD)
        bar2.pack(fill="x", pady=(0, 8))
        ttk.Button(bar2, text="＋ 添加本地镜像", command=self._add_local_images).pack(side="left")
        ttk.Button(bar2, text="⬇ 在线下载 / 镜像目录", command=self._open_catalog_dialog).pack(side="left", padx=8)
        ttk.Button(bar2, text="计算选中 SHA-256", command=self._calc_selected_sha256).pack(side="left", padx=4)
        ttk.Button(bar2, text="移除选中", command=self._remove_selected_image).pack(side="right", padx=(6, 0))
        ttk.Button(bar2, text="清空清单", command=self._clear_images).pack(side="right")

        self.adv_img_tree = ttk.Treeview(t2, columns=("name", "kind", "size", "persist", "path"), show="headings", height=12)
        for col, title, w in [
            ("name", "名称", 210),
            ("kind", "类型", 60),
            ("size", "大小", 95),
            ("persist", "持久化", 70),
            ("path", "路径 / 来源", 420),
        ]:
            self.adv_img_tree.heading(col, text=title)
            self.adv_img_tree.column(col, width=w)
        self.adv_img_tree.pack(fill="both", expand=True)

        ttk.Checkbutton(t2, text="复制镜像到 U 盘后自动校验 SHA-256 完整性", variable=self.verify_sha_var).pack(anchor="w", pady=(8, 0))

        # Tab 3: Portable Linux & Windows
        t3 = tk.Frame(self.adv_nb, bg=CARD, padx=16, pady=14)
        self.adv_nb.add(t3, text="  随身系统 (Linux / Windows)  ")

        gp = tk.LabelFrame(t3, text=" Linux Live 持久化 (Persistence) ", bg=CARD, fg=TEXT, padx=12, pady=10)
        gp.pack(fill="x", pady=(0, 12))
        ttk.Checkbutton(
            gp,
            text="启用 Linux 持久化数据镜像（需勾选“随身系统”，保存软件、设置与文件）",
            variable=self.persist_enabled_var,
            command=self._on_features_changed,
        ).pack(anchor="w", pady=(0, 8))

        pgrid = tk.Frame(gp, bg=CARD)
        pgrid.pack(fill="x")
        tk.Label(pgrid, text="大小 (MB)：", bg=CARD).grid(row=0, column=0, sticky="e", padx=4, pady=4)
        ttk.Entry(pgrid, textvariable=self.persist_mb_var, width=10).grid(row=0, column=1, sticky="w", padx=4)
        tk.Label(pgrid, text="文件系统：", bg=CARD).grid(row=0, column=2, sticky="e", padx=8)
        ttk.Combobox(pgrid, textvariable=self.persist_fs_var, values=["ext4", "xfs"], state="readonly", width=8).grid(row=0, column=3, sticky="w")
        tk.Label(pgrid, text="发行版卷标预设：", bg=CARD).grid(row=0, column=4, sticky="e", padx=8)
        ttk.Combobox(
            pgrid,
            textvariable=self.persist_preset_var,
            values=[p.value for p in PersistencePreset],
            state="readonly",
            width=14,
        ).grid(row=0, column=5, sticky="w")
        tk.Label(pgrid, text="自定义卷标：", bg=CARD).grid(row=1, column=0, sticky="e", padx=4, pady=6)
        ttk.Entry(pgrid, textvariable=self.persist_custom_label_var, width=14).grid(row=1, column=1, sticky="w", padx=4)
        ttk.Checkbutton(pgrid, text="启动时自动挂载持久化（autosel=1）", variable=self.persist_autosel_var).grid(row=1, column=2, columnspan=4, sticky="w", padx=8)

        tk.Label(
            gp,
            text="说明：Linux 下可直接生成 ext4/xfs 持久化 .dat 镜像；Windows 下建议下载 Ventoy 官方预制镜像 (github.com/ventoy/backend/releases)。",
            bg=CARD,
            fg=SUBTLE,
            font=(f, 8),
        ).pack(anchor="w", pady=(4, 0))

        gw = tk.LabelFrame(t3, text=" Windows 随身直接运行设置（需勾选“随身系统”） ", bg=CARD, fg=TEXT, padx=12, pady=10)
        gw.pack(fill="x")
        for m in WindowsPortableMode:
            ttk.Radiobutton(
                gw,
                text=m.label_zh,
                variable=self.win_mode_var,
                value=m.value,
                command=self._sync_easy_win_combo_from_var,
            ).pack(anchor="w", pady=2)

        wgrid = tk.Frame(gw, bg=CARD)
        wgrid.pack(fill="x", pady=(8, 4))
        tk.Label(wgrid, text="VHDX 容量 (GB)：", bg=CARD).grid(row=0, column=0, sticky="e", padx=4)
        ttk.Entry(wgrid, textvariable=self.vhd_gb_var, width=8).grid(row=0, column=1, sticky="w", padx=4)
        tk.Label(wgrid, text="Windows 镜像 Index：", bg=CARD).grid(row=0, column=2, sticky="e", padx=8)
        ttk.Entry(wgrid, textvariable=self.wim_index_var, width=6).grid(row=0, column=3, sticky="w", padx=4)
        ttk.Checkbutton(wgrid, text="动态扩展 VHDX（更省空间）", variable=self.vhd_dynamic_var).grid(row=0, column=4, padx=12)

        wopts = tk.Frame(gw, bg=CARD)
        wopts.pack(fill="x", pady=(6, 0))
        ttk.Checkbutton(wopts, text="自动绕过 Win11 TPM/内存/CPU 检测", variable=self.win11_bypass_var).pack(side="left", padx=(0, 14))
        ttk.Checkbutton(wopts, text="自动跳过 Win11 强制联网登录 (BypassNRO)", variable=self.win11_nro_var).pack(side="left", padx=(0, 14))
        ttk.Button(wopts, text="导出 Windows PowerShell 脚本", command=self._export_win_scripts).pack(side="right")

        # Tab 4: Ventoy & Secure Boot
        t4 = tk.Frame(self.adv_nb, bg=CARD, padx=16, pady=14)
        self.adv_nb.add(t4, text="  Ventoy 与证书  ")

        gv = tk.LabelFrame(t4, text=" Ventoy 启动菜单与安全启动 ", bg=CARD, fg=TEXT, padx=12, pady=10)
        gv.pack(fill="x", pady=(0, 10))
        vrow1 = tk.Frame(gv, bg=CARD)
        vrow1.pack(fill="x", pady=4)
        ttk.Checkbutton(vrow1, text="启用 Secure Boot 支持（推荐）", variable=self.secure_boot_var).pack(side="left", padx=(0, 16))
        ttk.Checkbutton(vrow1, text="树形视图菜单 (TreeView)", variable=self.tree_view_var).pack(side="left", padx=(0, 16))
        ttk.Checkbutton(vrow1, text="过滤 macOS ._ 文件", variable=self.filter_dot_var).pack(side="left", padx=(0, 16))
        ttk.Checkbutton(vrow1, text="自动写入证书导入说明.txt", variable=self.copy_guide_var).pack(side="left")

        vrow2 = tk.Frame(gv, bg=CARD)
        vrow2.pack(fill="x", pady=6)
        tk.Label(vrow2, text="菜单语言：", bg=CARD).pack(side="left")
        ttk.Combobox(vrow2, textvariable=self.menu_lang_var, values=["zh_CN", "en_US", "ja_JP"], width=10).pack(side="left", padx=(4, 16))
        tk.Label(vrow2, text="倒计时自动启动 (秒，0=不自动)：", bg=CARD).pack(side="left")
        ttk.Entry(vrow2, textvariable=self.timeout_var, width=8).pack(side="left", padx=(4, 16))
        ttk.Button(vrow2, text="检查当前 U 盘证书", command=self._open_cert_dialog).pack(side="right")

        vrow3 = tk.Frame(gv, bg=CARD)
        vrow3.pack(fill="x", pady=4)
        ttk.Checkbutton(vrow3, text="自动下载最新官方 Ventoy", variable=self.auto_dl_ventoy_var).pack(side="left", padx=(0, 12))
        tk.Label(vrow3, text="本地 Ventoy 目录：", bg=CARD).pack(side="left")
        ttk.Entry(vrow3, textvariable=self.ventoy_dir_var, width=32).pack(side="left", padx=4)
        ttk.Button(vrow3, text="浏览", command=self._pick_ventoy_dir).pack(side="left", padx=(0, 8))
        ttk.Button(vrow3, text="立即获取最新 Ventoy", command=self._download_ventoy_now).pack(side="left")

        jframe = tk.LabelFrame(t4, text=" ventoy.json 实时预览（仅在启用 Ventoy 的功能组合下写入） ", bg=CARD, fg=TEXT, padx=10, pady=8)
        jframe.pack(fill="both", expand=True)
        jbtns = tk.Frame(jframe, bg=CARD)
        jbtns.pack(fill="x", pady=(0, 6))
        ttk.Button(jbtns, text="刷新预览", command=self._refresh_plan_and_json).pack(side="left")
        ttk.Button(jbtns, text="导出 ventoy.json", command=self._export_ventoy_json).pack(side="left", padx=8)
        self.json_preview = scrolledtext.ScrolledText(jframe, height=10, font=("DejaVu Sans Mono", 9), bg="#0F172A", fg="#E2E8F0")
        self.json_preview.pack(fill="both", expand=True)

        # Tab 5: Plan & Execute
        t5 = tk.Frame(self.adv_nb, bg=CARD, padx=16, pady=14)
        self.adv_nb.add(t5, text="  方案预览与执行  ")

        pbar5 = tk.Frame(t5, bg=CARD)
        pbar5.pack(fill="x", pady=(0, 8))
        ttk.Button(pbar5, text="刷新制作方案与安全检查", command=self._refresh_plan_and_json).pack(side="left")
        tk.Button(
            pbar5,
            text="🚀  按当前高级设置执行制作",
            command=self._start_build,
            bg=PRIMARY,
            fg="#FFFFFF",
            activebackground=PRIMARY_DARK,
            relief="flat",
            font=(f, 10, "bold"),
            padx=16,
            pady=6,
            cursor="hand2",
        ).pack(side="right")

        self.plan_text = scrolledtext.ScrolledText(t5, font=("DejaVu Sans Mono", 9), bg="#F8FAFC", fg=TEXT)
        self.plan_text.pack(fill="both", expand=True)

    def _build_footer(self) -> None:
        f = self.font_name
        footer = tk.Frame(self, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=18, pady=8)
        footer.pack(fill="x", side="bottom")

        top = tk.Frame(footer, bg=CARD)
        top.pack(fill="x")
        self.progress_bar = ttk.Progressbar(top, mode="determinate", maximum=100, length=360)
        self.progress_bar.pack(side="left", padx=(0, 12))
        self.status_var = tk.StringVar(value="就绪 — 建议先开启右上角【演示模式】安全体验完整流程。")
        tk.Label(top, textvariable=self.status_var, bg=CARD, fg=MUTED, font=(f, 9)).pack(side="left", fill="x", expand=True, anchor="w")
        ttk.Button(top, text="运行日志", command=self._toggle_log).pack(side="right")

        self.log_box = scrolledtext.ScrolledText(footer, height=6, font=("DejaVu Sans Mono", 8), bg="#0F172A", fg="#CBD5E1")

    def _toggle_log(self) -> None:
        if self.log_visible:
            self.log_box.pack_forget()
            self.log_visible = False
        else:
            self.log_box.pack(fill="x", pady=(8, 0))
            self.log_visible = True

    def _append_log(self, msg: str) -> None:
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")

    def _switch_ui_mode(self, mode: str) -> None:
        self.ui_mode_var.set(mode)
        if mode == "easy":
            self.adv_frame.pack_forget()
            self.easy_frame.pack(fill="both", expand=True)
            self.btn_easy.configure(bg=PRIMARY, fg="#FFFFFF")
            self.btn_adv.configure(bg="#1E293B", fg="#CBD5E1")
        else:
            self.easy_frame.pack_forget()
            self.adv_frame.pack(fill="both", expand=True)
            self.btn_adv.configure(bg=PRIMARY, fg="#FFFFFF")
            self.btn_easy.configure(bg="#1E293B", fg="#CBD5E1")
            self._refresh_plan_and_json()

    def _toggle_feature_var(self, var: tk.BooleanVar) -> None:
        var.set(not var.get())
        self._on_features_changed()

    def _on_easy_win_combo_changed(self, _event=None) -> None:
        idx = self.easy_win_combo.current()
        mapping = {
            0: WindowsPortableMode.NONE.value,
            1: WindowsPortableMode.VHD_VENTOY.value,
            2: WindowsPortableMode.WTG_DIRECT.value,
        }
        self.win_mode_var.set(mapping.get(idx, WindowsPortableMode.NONE.value))
        self._on_features_changed()

    def _sync_easy_win_combo_from_var(self) -> None:
        rev = {
            WindowsPortableMode.NONE.value: 0,
            WindowsPortableMode.VHD_VENTOY.value: 1,
            WindowsPortableMode.WTG_DIRECT.value: 2,
        }
        self.easy_win_combo.current(rev.get(self.win_mode_var.get(), 0))
        self._on_features_changed()

    def _current_features(self) -> FeatureSelection:
        return FeatureSelection(
            multiboot=self.feat_multiboot_var.get(),
            portable=self.feat_portable_var.get(),
            storage=self.feat_storage_var.get(),
        )

    def _on_features_changed(self) -> None:
        feat = self._current_features()
        win_mode = WindowsPortableMode(self.win_mode_var.get())

        # Highlight checked feature cards
        for var, box, widgets in self.feature_cards:
            active = var.get()
            bg = "#EFF6FF" if active else "#F8FAFC"
            bd = PRIMARY if active else BORDER
            box.configure(bg=bg, highlightbackground=bd)
            for w in widgets:
                w.configure(bg=bg)

        # Toggle portable sub-options bar in Easy mode
        if feat.portable:
            self.easy_portable_bar.pack(fill="x", pady=(10, 0))
        else:
            self.easy_portable_bar.pack_forget()

        # Live summary banner & conflict notice
        has_conflict = feat.multiboot and feat.portable and win_mode == WindowsPortableMode.WTG_DIRECT
        if not feat.any_selected:
            bg, bd, fg = DANGER_BG, "#FCA5A5", DANGER
            msg = "⚠️ 请至少勾选一项功能（多系统安装 / 随身系统 / 日常纯资料）。"
        elif has_conflict:
            bg, bd, fg = DANGER_BG, "#FCA5A5", DANGER
            msg = "⚠️ 功能冲突：Windows To Go 会独占整块磁盘，无法与【多系统安装】共存！请改选“VHDX 虚拟硬盘”或取消【多系统安装】。"
        elif feat.is_storage_only:
            bg, bd, fg = WARN_BG, "#FCD34D", WARN
            msg = "✓ 当前组合：日常纯资料（仅格式化为普通数据 U 盘，不写入 Ventoy 引导分区，也无需安全启动证书）"
        elif feat.multiboot and feat.portable and feat.storage:
            bg, bd, fg = SUCCESS_BG, "#86EFAC", SUCCESS
            msg = "✓ 当前组合：多系统安装 + 随身系统 + 日常纯资料（一盘三用全能盘！）"
        else:
            bg, bd, fg = SUCCESS_BG, "#86EFAC", SUCCESS
            msg = f"✓ 当前组合：{feat.summary_zh}"

        self.combo_banner_frame.configure(bg=bg, highlightbackground=bd)
        self.combo_banner_lbl.configure(bg=bg, fg=fg)
        self.combo_banner_var.set(msg)

        # Adjust Secure Boot hint visibility/text based on whether Ventoy is used
        if feat.is_storage_only:
            self.easy_cert_lbl.configure(
                text="ℹ️ 提示：纯资料盘不包含引导分区，插入任意电脑即可直接读写，不受 Secure Boot 限制。"
            )
        elif feat.portable and win_mode == WindowsPortableMode.WTG_DIRECT and not feat.multiboot:
            self.easy_cert_lbl.configure(
                text="ℹ️ 提示：Windows To Go 使用微软官方 UEFI 引导文件，一般可直接通过 Secure Boot 启动。"
            )
        else:
            self.easy_cert_lbl.configure(
                text="🔐 证书提示：首次在开启 Secure Boot 的电脑上启动时需导入一次 ENROLL_THIS_KEY_IN_MOKMANAGER.cer（制作时会自动将教程写入 U 盘根目录）。"
            )

    def _on_demo_toggle(self) -> None:
        if self.demo_var.get():
            self.dry_run_var.set(True)
        self._refresh_devices()

    def _refresh_devices(self) -> None:
        self.devices = detect_usb_devices(
            include_non_usb=self.allow_non_usb_var.get(),
            demo=self.demo_var.get(),
        )
        names = [d.display_name for d in self.devices]
        self.easy_dev_combo["values"] = names
        self.adv_dev_combo["values"] = names
        if names:
            self.easy_dev_combo.current(0)
            self.adv_dev_combo.current(0)
            self._on_device_selected()
        else:
            self.device_combo_var.set("")
            self.easy_dev_status_var.set("未检测到 USB 存储设备。请插入 U 盘后点“重新检测”，或开启右上角“演示模式”体验。")
            self.easy_dev_status_lbl.configure(fg=WARN)

    def _selected_device(self) -> USBDevice | None:
        cur = self.device_combo_var.get()
        for d in self.devices:
            if d.display_name == cur:
                return d
        idx = self.easy_dev_combo.current()
        if 0 <= idx < len(self.devices):
            return self.devices[idx]
        return self.devices[0] if self.devices else None

    def _on_device_selected(self, _event=None) -> None:
        dev = self._selected_device()
        if not dev:
            return
        if dev.is_system_disk:
            self.easy_dev_status_var.set(f"⛔ 安全锁：{dev.name} 是系统盘，严禁写入！")
            self.easy_dev_status_lbl.configure(fg=DANGER)
        elif dev.has_ventoy:
            cert_txt = "已检测到 MOK 安全启动证书" if dev.has_mok_cert else "隐藏分区含引导文件"
            self.easy_dev_status_var.set(f"✓ 已检测到 Ventoy 环境（{cert_txt}） · 容量 {dev.size_gb:.1f} GB")
            self.easy_dev_status_lbl.configure(fg=SUCCESS)
        else:
            extra = " · ".join(dev.notes) if dev.notes else f"总线类型：{dev.bus_type}"
            self.easy_dev_status_var.set(f"已选：{dev.name} ({dev.device_id}) · {dev.size_gb:.1f} GB · {extra}")
            self.easy_dev_status_lbl.configure(fg=MUTED)

    def _add_local_images(self) -> None:
        paths = filedialog.askopenfilenames(
            parent=self,
            title="选择本地系统镜像或文件",
            filetypes=[("Bootable Images", "*.iso *.vhd *.vhdx *.wim *.img"), ("All Files", "*.*")],
        )
        for p in paths:
            path = Path(p)
            if not path.is_file():
                continue
            name_l = path.name.lower()
            supports_p = any(k in name_l for k in ("ubuntu", "mint", "debian", "kali", "mx"))
            self._add_image_entry(
                ImageEntry(
                    path=str(path),
                    name=path.name,
                    kind=path.suffix.lstrip(".").lower() or "iso",
                    size_bytes=path.stat().st_size,
                    supports_persistence=supports_p,
                )
            )

    def _add_image_entry(self, entry: ImageEntry) -> None:
        self.images.append(entry)
        self._refresh_image_views()

    def _refresh_image_views(self) -> None:
        self.easy_img_list.delete(0, "end")
        for row in self.adv_img_tree.get_children():
            self.adv_img_tree.delete(row)
        for idx, img in enumerate(self.images):
            size_txt = format_bytes(img.size_bytes) if img.size_bytes else "待确认"
            tag = " [支持持久化]" if img.supports_persistence else ""
            self.easy_img_list.insert("end", f"{img.name}  ({size_txt}){tag}")
            self.adv_img_tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(img.name, img.kind.upper(), size_txt, "支持" if img.supports_persistence else "-", img.path),
            )

    def _remove_selected_image(self) -> None:
        if self.ui_mode_var.get() == "easy":
            sel = self.easy_img_list.curselection()
            if sel:
                self.images.pop(sel[0])
        else:
            sel = self.adv_img_tree.selection()
            if sel:
                self.images.pop(int(sel[0]))
        self._refresh_image_views()

    def _clear_images(self) -> None:
        self.images.clear()
        self._refresh_image_views()

    def _calc_selected_sha256(self) -> None:
        sel = self.adv_img_tree.selection()
        if not sel:
            messagebox.showinfo("提示", "请先在清单中选择一个本地镜像。", parent=self)
            return
        img = self.images[int(sel[0])]
        if not Path(img.path).is_file():
            messagebox.showwarning("提示", "该镜像尚未下载到本地。", parent=self)
            return
        self.status_var.set(f"正在计算 {img.name} 的 SHA-256...")
        self.update_idletasks()
        digest = compute_sha256(img.path)
        img.sha256 = digest
        self.status_var.set("SHA-256 计算完成。")
        messagebox.showinfo("SHA-256 校验值", f"文件：{img.name}\n\nSHA-256:\n{digest}", parent=self)

    def _open_catalog_dialog(self) -> None:
        CatalogDownloadDialog(self, on_image_ready=self._add_image_entry)

    def _open_cert_dialog(self) -> None:
        SecureBootDialog(self, self._selected_device(), self.secure_boot_var.get())

    def _pick_output_dir(self) -> None:
        d = filedialog.askdirectory(parent=self, initialdir=self.output_dir_var.get())
        if d:
            self.output_dir_var.set(d)

    def _pick_ventoy_dir(self) -> None:
        d = filedialog.askdirectory(parent=self, title="选择已解压的 Ventoy 目录")
        if d:
            self.ventoy_dir_var.set(d)

    def _download_ventoy_now(self) -> None:
        dest = get_app_dir() / "tools" / "ventoy"
        os_tag = "windows" if platform.system() == "Windows" else "linux"
        self.status_var.set(f"正在从 GitHub 下载最新版 Ventoy ({os_tag})...")

        def worker() -> None:
            try:
                folder, version = fetch_and_extract_ventoy(
                    dest,
                    target_os=os_tag,
                    progress_cb=lambda p: self.ui_queue.put(("progress", (p.percent, p.message or f"下载 Ventoy {p.percent:.1f}%"))),
                )
                self.ui_queue.put(("ventoy_done", (str(folder), version)))
            except Exception as exc:
                self.ui_queue.put(("log", f"[下载 Ventoy 失败] {exc}"))
                self.ui_queue.put(("error_msg", f"下载 Ventoy 失败：{exc}"))

        threading.Thread(target=worker, daemon=True).start()

    def _build_config(self) -> BuildConfig:
        dev = self._selected_device()
        if not dev:
            raise ValueError("请先选择一个目标 U 盘（或开启演示模式）。")

        def safe_int(raw: str, default: int = 0) -> int:
            try:
                return max(0, int(raw.strip()))
            except ValueError:
                return default

        fs_map = {x.value: x for x in FileSystemType}
        preset_map = {p.value: p for p in PersistencePreset}

        return BuildConfig(
            device=dev,
            features=self._current_features(),
            images=list(self.images),
            ventoy=VentoySettings(
                partition_style=PartitionStyle(self.partition_var.get()),
                filesystem=fs_map.get(self.fs_var.get(), FileSystemType.EXFAT),
                volume_label=self.label_var.get().strip() or "USBStudio",
                reserve_space_mb=safe_int(self.reserve_mb_var.get(), 0),
                secure_boot_enabled=self.secure_boot_var.get(),
                non_destructive=self.non_destructive_var.get(),
                update_only=self.update_only_var.get(),
                allow_non_usb=self.allow_non_usb_var.get(),
                menu_language=self.menu_lang_var.get().strip() or "zh_CN",
                tree_view_mode=self.tree_view_var.get(),
                search_root=self.search_root_var.get().strip() or "/ISO",
                create_storage_dir=self.create_storage_dir_var.get(),
                storage_dir_name=self.storage_dir_var.get().strip() or "MyFiles",
                auto_download_ventoy=self.auto_dl_ventoy_var.get(),
                ventoy_dir=self.ventoy_dir_var.get().strip(),
                copy_secure_boot_guide=self.copy_guide_var.get(),
                filter_macos_dot_files=self.filter_dot_var.get(),
                menu_timeout_sec=safe_int(self.timeout_var.get(), 0),
                verify_sha256_before_copy=self.verify_sha_var.get(),
            ),
            persistence=PersistenceConfig(
                enabled=self.persist_enabled_var.get(),
                size_mb=max(64, safe_int(self.persist_mb_var.get(), 4096)),
                filesystem=self.persist_fs_var.get(),
                preset=preset_map.get(self.persist_preset_var.get(), PersistencePreset.UBUNTU),
                custom_label=self.persist_custom_label_var.get().strip(),
                autosel=1 if self.persist_autosel_var.get() else 0,
            ),
            windows_portable=WindowsPortableConfig(
                mode=WindowsPortableMode(self.win_mode_var.get()),
                vhd_size_gb=max(20, safe_int(self.vhd_gb_var.get(), 64)),
                vhd_dynamic=self.vhd_dynamic_var.get(),
                image_index=max(1, safe_int(self.wim_index_var.get(), 1)),
                bypass_win11_checks=self.win11_bypass_var.get(),
                bypass_nro=self.win11_nro_var.get(),
            ),
            dry_run=self.dry_run_var.get() or dev.is_demo,
            output_dir=self.output_dir_var.get().strip(),
        )

    def _refresh_plan_and_json(self) -> None:
        try:
            config = self._build_config()
        except Exception as exc:
            self.plan_text.delete("1.0", "end")
            self.plan_text.insert("end", f"[提示] {exc}\n")
            return
        plan = generate_build_plan(config)
        self.json_preview.delete("1.0", "end")
        if plan.uses_ventoy and plan.ventoy_config:
            self.json_preview.insert("end", dump_ventoy_json(plan.ventoy_config))
        else:
            self.json_preview.insert("end", "// 当前功能组合不使用 Ventoy（无需 ventoy.json）。\n")

        lines = [
            f"目标设备：{config.device.display_name}",
            f"功能组合：{config.features.summary_zh}",
            f"安全检查：{'通过 ✓' if plan.is_valid else '未通过 ✗'}",
            f"执行模式：{'演练 Dry-Run（不修改磁盘）' if config.dry_run else '真实写入磁盘'}",
            f"预计占用：{format_bytes(plan.estimated_bytes)}  |  剩余估算：{format_bytes(plan.free_after_bytes)}",
            "",
            "【执行步骤】",
        ]
        for i, s in enumerate(plan.steps, 1):
            lines.append(f"  {i}. {s}")
        lines.append("\n【计划命令】")
        for c in plan.commands:
            lines.append(f"  $ {c}")
        lines.append("\n【分区与目录布局】")
        for f_line in plan.folder_layout:
            lines.append(f"  {f_line}")
        if plan.warnings:
            lines.append("\n【提醒与证书提示】")
            for w in plan.warnings:
                lines.append(f"  ! {w}")
        if plan.errors:
            lines.append("\n【安全阻止 / 错误】")
            for e in plan.errors:
                lines.append(f"  X {e}")

        self.plan_text.delete("1.0", "end")
        self.plan_text.insert("end", "\n".join(lines))

    def _preview_in_advanced(self) -> None:
        self._switch_ui_mode("advanced")
        self.adv_nb.select(4)
        self._refresh_plan_and_json()

    def _export_ventoy_json(self) -> None:
        try:
            cfg = self._build_config()
            plan = generate_build_plan(cfg)
            if not plan.uses_ventoy:
                messagebox.showinfo("提示", "当前功能组合不使用 Ventoy。", parent=self)
                return
        except Exception as exc:
            messagebox.showerror("错误", str(exc), parent=self)
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            title="导出 ventoy.json",
            initialfile="ventoy.json",
            defaultextension=".json",
            filetypes=[("JSON Files", "*.json")],
        )
        if path:
            Path(path).write_text(dump_ventoy_json(plan.ventoy_config), encoding="utf-8")
            messagebox.showinfo("已导出", f"ventoy.json 已保存到：{path}", parent=self)

    def _export_win_scripts(self) -> None:
        try:
            cfg = self._build_config()
            if cfg.windows_portable.mode == WindowsPortableMode.NONE:
                messagebox.showinfo("提示", "请先选择 VHD/VHDX 或 Windows To Go 模式。", parent=self)
                return
            d = filedialog.askdirectory(parent=self, title="选择脚本导出目录")
            if not d:
                return
            paths = write_windows_portable_scripts(cfg, d)
            messagebox.showinfo("导出成功", "已导出：\n" + "\n".join(str(p) for p in paths), parent=self)
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc), parent=self)

    def _start_build(self) -> None:
        try:
            config = self._build_config()
        except Exception as exc:
            messagebox.showerror("无法开始", str(exc), parent=self)
            return

        plan = generate_build_plan(config)
        if not plan.is_valid:
            messagebox.showerror("安全阻止", "\n".join(plan.errors), parent=self)
            return

        if not config.dry_run:
            msg = (
                f"即将真实操作磁盘：\n\n"
                f"设备：{config.device.name} ({config.device.device_id})\n"
                f"容量：{config.device.size_gb:.1f} GB\n"
                f"功能组合：{config.features.summary_zh}\n\n"
                f"警告：首次分区/格式化将会清除该 U 盘上的所有数据！\n确认继续吗？"
            )
            if not messagebox.askyesno("危险操作确认", msg, icon="warning", parent=self):
                return
        else:
            msg = (
                f"即将以【演练 Dry-Run】模式生成方案与配置文件到：\n{config.output_dir}\n\n"
                f"功能组合：{config.features.summary_zh}\n不会修改任何物理磁盘。继续吗？"
            )
            if not messagebox.askyesno("演练模式确认", msg, parent=self):
                return

        if not self.log_visible:
            self._toggle_log()
        self.progress_bar["value"] = 0
        self.btn_build_easy.configure(state="disabled")
        self.cancel_event.clear()

        def worker() -> None:
            result = execute_build(
                config,
                log_cb=lambda m: self.ui_queue.put(("log", m)),
                progress_cb=lambda pct, text: self.ui_queue.put(("progress", (pct, text))),
                cancel_event=self.cancel_event,
            )
            self.ui_queue.put(("build_done", (result, config.ventoy.secure_boot_enabled)))

        threading.Thread(target=worker, daemon=True).start()

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "log":
                    self._append_log(payload)
                elif kind == "progress":
                    pct, text = payload
                    self.progress_bar["value"] = pct
                    self.status_var.set(text)
                elif kind == "ventoy_done":
                    folder, ver = payload
                    self.ventoy_dir_var.set(folder)
                    self.status_var.set(f"已下载 Ventoy {ver}：{folder}")
                    messagebox.showinfo("下载完成", f"Ventoy {ver} 已就绪：\n{folder}", parent=self)
                elif kind == "error_msg":
                    messagebox.showerror("错误", payload, parent=self)
                elif kind == "build_done":
                    result, sb_on = payload
                    self.btn_build_easy.configure(state="normal")
                    self.status_var.set(result.summary)
                    if result.success:
                        self.progress_bar["value"] = 100
                        extra = (
                            "\n\n是否现在查看《安全启动 (Secure Boot) 证书导入指南》？"
                            if result.uses_ventoy
                            else ""
                        )
                        if result.uses_ventoy:
                            if messagebox.askyesno("制作完成", f"{result.summary}{extra}", parent=self):
                                SecureBootDialog(self, self._selected_device(), sb_on)
                        else:
                            messagebox.showinfo("制作完成", result.summary, parent=self)
                    else:
                        messagebox.showerror("制作失败", result.summary, parent=self)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(100, self._poll_queue)


def launch_gui(demo: bool = False) -> int:
    app = USBStudioApp(demo=demo)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(launch_gui())
