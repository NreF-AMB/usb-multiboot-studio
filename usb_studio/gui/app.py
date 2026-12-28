"""multibooter — Modern minimalist pure-GUI desktop application."""

from __future__ import annotations

import ctypes
import platform
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from usb_studio import __app_name__, __version__
from usb_studio.core.builder import execute_build
from usb_studio.core.downloader import fetch_and_extract_ventoy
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
    format_bytes,
    get_app_dir,
)
from usb_studio.core.planner import generate_build_plan
from usb_studio.core.usb_detector import detect_usb_devices
from usb_studio.core.ventoy import dump_ventoy_json
from usb_studio.core.windows_portable import write_windows_portable_scripts

from .dialogs import SecureBootDialog, SettingsDialog
from .image_hub import UnifiedImageHub
from .widgets import (
    ACCENT,
    ACCENT_BORDER,
    ACCENT_SOFT,
    BG,
    BORDER,
    DANGER,
    DANGER_BG,
    DANGER_BORDER,
    SUCCESS,
    SUCCESS_BG,
    SUCCESS_BORDER,
    SURFACE,
    SURFACE_ALT,
    TEXT,
    TEXT_MUTED,
    TEXT_SECONDARY,
    WARN,
    WARN_BG,
    WARN_BORDER,
    ModernScrollbar,
    RoundedButton,
    RoundedCard,
    RoundedPill,
    get_dpi_scale,
    pick_font,
    setup_minimal_ttk_styles,
)


class USBStudioApp(tk.Tk):
    """Main pure-GUI window with minimalist Easy (简易版) & modern Advanced (高级版)."""

    def __init__(self, demo: bool = False) -> None:
        super().__init__()
        self.title(f"{__app_name__} v{__version__}")
        scale = get_dpi_scale(self)
        w = min(int(self.winfo_screenwidth() * 0.9), int(980 * scale))
        h = min(int(self.winfo_screenheight() * 0.88), int(680 * scale))
        self.geometry(f"{w}x{h}")
        self.minsize(min(840, w), min(580, h))
        self.configure(bg=BG)

        setup_minimal_ttk_styles(self)
        self.f = pick_font()

        self.ui_queue: queue.Queue = queue.Queue()
        self.cancel_event = threading.Event()
        self.devices: list[USBDevice] = []
        self.images: list[ImageEntry] = []
        self._detect_seq = 0

        # Mode & directory state
        self.ui_mode_var = tk.StringVar(value="easy")
        self.easy_step = 1
        self.adv_section = "device"
        self.demo_var = tk.BooleanVar(value=demo)
        self.dry_run_var = tk.BooleanVar(value=demo)
        self.allow_non_usb_var = tk.BooleanVar(value=False)
        self.device_combo_var = tk.StringVar()

        self.image_dir_var = tk.StringVar(value=str(get_app_dir() / "images"))
        self.output_dir_var = tk.StringVar(value=str(get_app_dir() / "usb_studio_output"))

        # Three freely combinable features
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

        self.log_visible = False

        self._build_header()
        self._build_workspace()
        self._refresh_header_badges()
        self._on_features_changed()
        self._switch_ui_mode("easy")
        self._refresh_devices()
        self.after(80, self._poll_queue)

    # ------------------------------------------------------------------
    # Header & Top USB Bar
    # ------------------------------------------------------------------
    def _build_header(self) -> None:
        f = self.f
        header = tk.Frame(self, bg=SURFACE, padx=24, pady=12)
        header.pack(fill="x")
        tk.Frame(self, bg=BORDER, height=1).pack(fill="x")

        left = tk.Frame(header, bg=SURFACE)
        left.pack(side="left")
        tk.Label(left, text=__app_name__, bg=SURFACE, fg=TEXT, font=(f, 15, "bold")).pack(side="left")
        RoundedPill(left, f"v{__version__}", bg_outer=SURFACE, fill=SURFACE_ALT, fg=TEXT_SECONDARY, outline=BORDER).pack(
            side="left", padx=(8, 0)
        )
        self.mode_badge_host = tk.Frame(left, bg=SURFACE)
        self.mode_badge_host.pack(side="left", padx=(6, 0))

        right = tk.Frame(header, bg=SURFACE)
        right.pack(side="right")
        RoundedButton(right, "证书指南", self._open_cert_dialog, variant="subtle", bg_outer=SURFACE, padx=12, pady=6).pack(
            side="left", padx=(0, 8)
        )
        RoundedButton(right, "⚙ 设置", self._open_settings_dialog, variant="secondary", bg_outer=SURFACE, padx=12, pady=6).pack(
            side="left"
        )

    def _refresh_header_badges(self) -> None:
        for w in self.mode_badge_host.winfo_children():
            w.destroy()
        if self.demo_var.get():
            RoundedPill(
                self.mode_badge_host, "演示模式", bg_outer=SURFACE, fill=ACCENT_SOFT, fg=ACCENT, outline=ACCENT_BORDER
            ).pack(side="left", padx=(0, 4))
        elif self.dry_run_var.get():
            RoundedPill(
                self.mode_badge_host, "仅演练", bg_outer=SURFACE, fill=WARN_BG, fg=WARN, outline=WARN_BORDER
            ).pack(side="left", padx=(0, 4))
        if self.ui_mode_var.get() == "advanced":
            RoundedPill(
                self.mode_badge_host, "高级版", bg_outer=SURFACE, fill=SURFACE_ALT, fg=TEXT_SECONDARY, outline=BORDER
            ).pack(side="left")

    def _build_workspace(self) -> None:
        self.container = tk.Frame(self, bg=BG, padx=24, pady=14)
        self.container.pack(fill="both", expand=True)

        self.easy_root = tk.Frame(self.container, bg=BG)
        self.adv_root = tk.Frame(self.container, bg=BG)

        self._build_easy_view(self.easy_root)
        self._build_advanced_view(self.adv_root)

    # ------------------------------------------------------------------
    # Easy Mode ("简易版") — Clean top USB bar + 3-step progressive flow
    # ------------------------------------------------------------------
    def _build_easy_view(self, parent: tk.Frame) -> None:
        f = self.f

        # Compact top USB selector strip
        usb_card = RoundedCard(parent, bg_outer=BG, fill=SURFACE, outline=BORDER, radius=12, padx=14, pady=8)
        usb_card.pack(fill="x", pady=(0, 12))
        usb_row = usb_card.body

        tk.Label(usb_row, text="目标 U 盘", bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 9, "bold")).pack(side="left", padx=(0, 10))
        self.easy_dev_combo = ttk.Combobox(
            usb_row, textvariable=self.device_combo_var, state="readonly", style="Minimal.TCombobox", font=(f, 9), width=42
        )
        self.easy_dev_combo.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.easy_dev_combo.bind("<<ComboboxSelected>>", self._on_device_selected)

        RoundedButton(usb_row, "刷新", self._refresh_devices, variant="subtle", bg_outer=SURFACE, padx=10, pady=4, font_size=8).pack(
            side="left", padx=(0, 10)
        )
        self.easy_dev_status_var = tk.StringVar(value="检测中...")
        self.easy_dev_status_lbl = tk.Label(
            usb_row, textvariable=self.easy_dev_status_var, bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 8), anchor="e"
        )
        self.easy_dev_status_lbl.pack(side="right")

        # Minimalist 3-step stepper bar
        stepper = tk.Frame(parent, bg=BG)
        stepper.pack(fill="x", pady=(0, 12))
        self.step_badges: dict[int, tuple[tk.Label, tk.Label]] = {}
        step_titles = [(1, "1  选择功能"), (2, "2  准备镜像"), (3, "3  开始制作")]
        for idx, (snum, stitle) in enumerate(step_titles):
            wrap = tk.Frame(stepper, bg=BG, cursor="hand2")
            wrap.pack(side="left")
            lbl = tk.Label(wrap, text=stitle, bg=BG, fg=TEXT_MUTED, font=(f, 9, "bold"), padx=6, pady=2, cursor="hand2")
            lbl.pack()
            bar = tk.Frame(wrap, bg=BORDER, height=2)
            bar.pack(fill="x", padx=6)
            for w in (wrap, lbl):
                w.bind("<Button-1>", lambda _e, n=snum: self._try_jump_easy_step(n))
            self.step_badges[snum] = (lbl, bar)
            if idx < len(step_titles) - 1:
                tk.Label(stepper, text="—", bg=BG, fg=BORDER, font=(f, 9)).pack(side="left", padx=8)

        # Progressive step container
        self.easy_stage = tk.Frame(parent, bg=BG)
        self.easy_stage.pack(fill="both", expand=True)

        self.easy_step1 = tk.Frame(self.easy_stage, bg=BG)
        self.easy_step2 = tk.Frame(self.easy_stage, bg=BG)
        self.easy_step3 = tk.Frame(self.easy_stage, bg=BG)

        self._build_easy_step1(self.easy_step1)
        self._build_easy_step2(self.easy_step2)
        self._build_easy_step3(self.easy_step3)

        self._set_easy_step(1)

    def _build_easy_step1(self, parent: tk.Frame) -> None:
        f = self.f
        tk.Label(parent, text="需要这个 U 盘做什么？（可多选组合）", bg=BG, fg=TEXT, font=(f, 12, "bold")).pack(
            anchor="w", pady=(2, 10)
        )

        cards_row = tk.Frame(parent, bg=BG)
        cards_row.pack(fill="x")
        self.feature_cards: list[tuple[tk.BooleanVar, RoundedCard, list[tk.Widget]]] = []

        feat_defs = [
            (self.feat_multiboot_var, "多系统安装", "放入多个系统 ISO\n开机菜单切换安装"),
            (self.feat_portable_var, "随身系统", "直接从 U 盘运行系统\n支持 Linux / Windows"),
            (self.feat_storage_var, "日常纯资料", "正常存文档、照片与软件\n单选即格式化为普通 U 盘"),
        ]
        for idx, (var, title, desc) in enumerate(feat_defs):
            card = RoundedCard(cards_row, bg_outer=BG, fill=SURFACE, outline=BORDER, radius=14, padx=16, pady=16)
            card.grid(row=0, column=idx, sticky="nsew", padx=(0 if idx == 0 else 10, 0))
            cards_row.columnconfigure(idx, weight=1)
            box = card.body

            chk = tk.Checkbutton(
                box,
                text=f"  {title}",
                variable=var,
                command=self._on_features_changed,
                bg=SURFACE,
                fg=TEXT,
                activebackground=SURFACE,
                selectcolor=SURFACE,
                font=(f, 11, "bold"),
                anchor="w",
                cursor="hand2",
            )
            chk.pack(fill="x")

            lbl_d = tk.Label(box, text=desc, bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 9), justify="left", anchor="w", cursor="hand2")
            lbl_d.pack(fill="x", pady=(8, 0), padx=(24, 0))

            for w in (box, lbl_d):
                w.bind("<Button-1>", lambda _e, v=var: self._toggle_feature_var(v))
            self.feature_cards.append((var, card, [chk, lbl_d]))

        # Sub-options shown only when portable is checked
        self.easy_portable_card = RoundedCard(
            parent, bg_outer=BG, fill=ACCENT_SOFT, outline=ACCENT_BORDER, radius=12, padx=14, pady=10
        )
        pbar = self.easy_portable_card.body
        tk.Label(pbar, text="随身方式", bg=ACCENT_SOFT, fg=ACCENT, font=(f, 9, "bold")).pack(side="left", padx=(0, 12))
        tk.Checkbutton(
            pbar,
            text="Linux 持久化 (4 GB)",
            variable=self.persist_enabled_var,
            command=self._on_features_changed,
            bg=ACCENT_SOFT,
            fg=TEXT,
            activebackground=ACCENT_SOFT,
            font=(f, 9),
        ).pack(side="left", padx=(0, 16))
        tk.Label(pbar, text="Windows 随身:", bg=ACCENT_SOFT, fg=TEXT_SECONDARY, font=(f, 9)).pack(side="left", padx=(0, 6))
        self.easy_win_combo = ttk.Combobox(
            pbar,
            state="readonly",
            style="Minimal.TCombobox",
            width=32,
            values=[
                "不启用 Windows 随身",
                "VHDX 虚拟硬盘（可与多系统共存）",
                "Windows To Go（独占整盘）",
            ],
        )
        self.easy_win_combo.current(0)
        self.easy_win_combo.pack(side="left")
        self.easy_win_combo.bind("<<ComboboxSelected>>", self._on_easy_win_combo_changed)

        # Compact live status pill
        self.combo_card = RoundedCard(parent, bg_outer=BG, fill=SUCCESS_BG, outline=SUCCESS_BORDER, radius=10, padx=14, pady=8)
        self.combo_card.pack(fill="x", pady=(12, 0))
        self.combo_banner_var = tk.StringVar()
        self.combo_banner_lbl = tk.Label(
            self.combo_card.body, textvariable=self.combo_banner_var, bg=SUCCESS_BG, fg=SUCCESS, font=(f, 9), anchor="w"
        )
        self.combo_banner_lbl.pack(fill="x")

        # Bottom navigation
        nav = tk.Frame(parent, bg=BG)
        nav.pack(fill="x", side="bottom", pady=(12, 0))
        self.btn_step1_next = RoundedButton(
            nav, "下一步  →", lambda: self._go_from_step1(), variant="primary", bg_outer=BG, padx=22, pady=9, bold=True
        )
        self.btn_step1_next.pack(side="right")

    def _build_easy_step2(self, parent: tk.Frame) -> None:
        f = self.f
        self.easy_step2_hint_var = tk.StringVar(value="添加本地镜像，或直接在线下载（保存到同一镜像目录）")
        tk.Label(parent, textvariable=self.easy_step2_hint_var, bg=BG, fg=TEXT_SECONDARY, font=(f, 9)).pack(
            anchor="w", pady=(0, 8)
        )

        # Pin bottom nav FIRST so UnifiedImageHub never pushes it off-screen
        nav = tk.Frame(parent, bg=BG)
        nav.pack(fill="x", side="bottom", pady=(12, 0))
        RoundedButton(nav, "←  上一步", lambda: self._set_easy_step(1), variant="secondary", bg_outer=BG, padx=16, pady=8).pack(
            side="left"
        )
        RoundedButton(nav, "下一步  →", lambda: self._set_easy_step(3), variant="primary", bg_outer=BG, padx=22, pady=8, bold=True).pack(
            side="right"
        )

        self.easy_image_hub = UnifiedImageHub(
            parent,
            image_dir_var=self.image_dir_var,
            images=self.images,
            on_images_changed=self._sync_images_everywhere,
            bg_outer=BG,
            show_sha_tools=False,
        )
        self.easy_image_hub.pack(fill="both", expand=True)

    def _build_easy_step3(self, parent: tk.Frame) -> None:
        f = self.f

        sum_card = RoundedCard(parent, bg_outer=BG, fill=SURFACE, outline=BORDER, radius=14, padx=18, pady=14)
        sum_card.pack(fill="x", pady=(0, 10))
        tk.Label(sum_card.body, text="制作确认", bg=SURFACE, fg=TEXT, font=(f, 11, "bold")).pack(anchor="w", pady=(0, 10))

        self.easy_summary_lbl = tk.Label(
            sum_card.body, text="", bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 9), justify="left", anchor="w"
        )
        self.easy_summary_lbl.pack(fill="x")

        # Concise Secure Boot hint row
        self.easy_cert_card = RoundedCard(
            parent, bg_outer=BG, fill=WARN_BG, outline=WARN_BORDER, radius=10, padx=14, pady=8
        )
        self.easy_cert_lbl = tk.Label(
            self.easy_cert_card.body,
            text="首次在开启 Secure Boot 的电脑启动需导入一次证书，说明文档会自动写入 U 盘。",
            bg=WARN_BG,
            fg=WARN,
            font=(f, 9),
            anchor="w",
        )
        self.easy_cert_lbl.pack(side="left", fill="x", expand=True)
        RoundedButton(
            self.easy_cert_card.body, "查看步骤", self._open_cert_dialog, variant="subtle", bg_outer=WARN_BG, padx=10, pady=4, font_size=8
        ).pack(side="right")

        # Pin bottom nav FIRST
        nav = tk.Frame(parent, bg=BG)
        nav.pack(fill="x", side="bottom", pady=(12, 0))
        RoundedButton(nav, "←  上一步", lambda: self._set_easy_step(2), variant="secondary", bg_outer=BG, padx=16, pady=8).pack(
            side="left"
        )
        self.btn_build_easy = RoundedButton(
            nav, "开始制作", self._start_build, variant="primary", bg_outer=BG, padx=26, pady=9, bold=True
        )
        self.btn_build_easy.pack(side="right")

        # Progress & log area
        prog_card = RoundedCard(
            parent, bg_outer=BG, fill=SURFACE, outline=BORDER, radius=14, padx=18, pady=12, expand_height=True
        )
        prog_card.pack(fill="both", expand=True, pady=(10, 0))
        self.easy_status_var = tk.StringVar(value="准备就绪")
        top_p = tk.Frame(prog_card.body, bg=SURFACE)
        top_p.pack(fill="x", pady=(0, 8))
        tk.Label(top_p, textvariable=self.easy_status_var, bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 9)).pack(side="left")
        RoundedButton(top_p, "日志", self._toggle_log, variant="subtle", bg_outer=SURFACE, padx=10, pady=3, font_size=8).pack(
            side="right"
        )

        self.progress_bar = ttk.Progressbar(
            prog_card.body, style="Minimal.Horizontal.TProgressbar", mode="determinate", maximum=100
        )
        self.progress_bar.pack(fill="x")

        self.log_wrap = tk.Frame(prog_card.body, bg=SURFACE_ALT)
        self.log_box = tk.Text(
            self.log_wrap,
            height=6,
            font=("DejaVu Sans Mono", 8),
            bg=SURFACE_ALT,
            fg=TEXT,
            relief="flat",
            highlightthickness=0,
            bd=0,
            padx=8,
            pady=6,
        )
        log_sb = ModernScrollbar(self.log_wrap, self.log_box.yview, bg=SURFACE_ALT, width=8)
        self.log_box.configure(yscrollcommand=log_sb.set)
        self.log_box.pack(side="left", fill="both", expand=True)
        log_sb.pack(side="right", fill="y", padx=(2, 0))

    def _set_easy_step(self, step: int) -> None:
        self.easy_step = step
        for frame in (self.easy_step1, self.easy_step2, self.easy_step3):
            frame.pack_forget()

        for snum, (lbl, bar) in self.step_badges.items():
            if snum == step:
                lbl.configure(fg=TEXT)
                bar.configure(bg=ACCENT)
            elif snum < step:
                lbl.configure(fg=ACCENT)
                bar.configure(bg=ACCENT_BORDER)
            else:
                lbl.configure(fg=TEXT_MUTED)
                bar.configure(bg=BORDER)

        if step == 1:
            self.easy_step1.pack(fill="both", expand=True)
        elif step == 2:
            feat = self._current_features()
            if feat.is_storage_only:
                self.easy_step2_hint_var.set("当前仅选「日常纯资料」— 可选添加要顺便拷入的文件，或直接点下一步")
            else:
                self.easy_step2_hint_var.set("添加本地镜像，或直接在线下载（统一保存至下方镜像目录）")
            self.easy_image_hub.refresh_selected_list()
            self.easy_step2.pack(fill="both", expand=True)
        else:
            self._refresh_easy_summary()
            self.easy_step3.pack(fill="both", expand=True)

    def _try_jump_easy_step(self, target: int) -> None:
        if target > 1 and not self._validate_step1(show_dialog=True):
            return
        self._set_easy_step(target)

    def _go_from_step1(self) -> None:
        if not self._validate_step1(show_dialog=True):
            return
        self._set_easy_step(2)

    def _validate_step1(self, show_dialog: bool = False) -> bool:
        feat = self._current_features()
        win_mode = WindowsPortableMode(self.win_mode_var.get())
        if not feat.any_selected:
            if show_dialog:
                messagebox.showwarning("提示", "请至少勾选一项功能。", parent=self)
            return False
        if feat.multiboot and feat.portable and win_mode == WindowsPortableMode.WTG_DIRECT:
            if show_dialog:
                messagebox.showwarning(
                    "功能冲突", "Windows To Go 独占整盘，无法与「多系统安装」共存，请改选 VHDX 或取消勾选多系统。", parent=self
                )
            return False
        return True

    def _refresh_easy_summary(self) -> None:
        dev = self._selected_device()
        feat = self._current_features()
        if not dev:
            self.easy_summary_lbl.configure(text="未检测到 U 盘 — 请在顶部刷新或于「设置」中开启演示模式。")
            self.easy_cert_card.pack_forget()
            return
        cfg = self._build_config()
        plan = generate_build_plan(cfg)

        img_names = "、".join(i.name for i in self.images[:3]) + (f" 等 {len(self.images)} 个" if len(self.images) > 3 else "")
        if not self.images:
            img_names = "无（仅初始化分区结构）"

        mode_txt = "演示/演练（不修改真实磁盘）" if cfg.dry_run else "真实写入 U 盘"
        lines = [
            f"目标设备：  {dev.name}  ({dev.size_gb:.1f} GB)",
            f"功能组合：  {feat.summary_zh}",
            f"镜像文件：  {img_names}",
            f"空间估算：  预计占用 {format_bytes(plan.estimated_bytes)}  ·  剩余约 {format_bytes(max(0, plan.free_after_bytes))}",
            f"执行方式：  {mode_txt}",
        ]
        if plan.errors:
            lines.append("")
            lines.extend(f"⚠ {e}" for e in plan.errors)

        self.easy_summary_lbl.configure(text="\n".join(lines))
        self.btn_build_easy.configure_button(text="生成演练方案" if cfg.dry_run else "开始制作")

        if plan.uses_ventoy and self.secure_boot_var.get():
            self.easy_cert_card.pack(fill="x", pady=(0, 2))
        else:
            self.easy_cert_card.pack_forget()

    # ------------------------------------------------------------------
    # Advanced Mode ("高级版") — Complete Modern Sidebar Workspace
    # ------------------------------------------------------------------
    def _build_advanced_view(self, parent: tk.Frame) -> None:
        f = self.f
        shell = tk.Frame(parent, bg=BG)
        shell.pack(fill="both", expand=True)

        # Left sidebar
        side_card = RoundedCard(shell, bg_outer=BG, fill=SURFACE, outline=BORDER, radius=14, padx=10, pady=12)
        side_card.pack(side="left", fill="y", padx=(0, 14))
        side_card.configure(width=185)
        side = side_card.body

        tk.Label(side, text="高级配置", bg=SURFACE, fg=TEXT_MUTED, font=(f, 8, "bold"), padx=10).pack(anchor="w", pady=(0, 8))
        self.adv_nav_btns: dict[str, RoundedButton] = {}
        nav_items = [
            ("device", "设备与功能"),
            ("partition", "分区与格式"),
            ("images", "镜像与校验"),
            ("portable", "随身系统"),
            ("ventoy", "引导与证书"),
            ("plan", "方案与执行"),
        ]
        for key, label in nav_items:
            btn = RoundedButton(
                side,
                label,
                lambda k=key: self._select_adv_section(k),
                variant="primary" if key == "device" else "subtle",
                bg_outer=SURFACE,
                padx=12,
                pady=8,
                width=155,
            )
            btn.pack(fill="x", pady=(0, 5))
            self.adv_nav_btns[key] = btn

        # Right content area
        right_col = tk.Frame(shell, bg=BG)
        right_col.pack(side="left", fill="both", expand=True)

        # Bottom action bar in Advanced mode (packed FIRST so it never clips)
        bottom = tk.Frame(right_col, bg=BG)
        bottom.pack(fill="x", side="bottom", pady=(12, 0))

        self.adv_stage = tk.Frame(right_col, bg=BG)
        self.adv_stage.pack(fill="both", expand=True)

        self.adv_panels: dict[str, tk.Frame] = {}
        for key, _ in nav_items:
            self.adv_panels[key] = tk.Frame(self.adv_stage, bg=BG)

        self._build_adv_device(self.adv_panels["device"])
        self._build_adv_partition(self.adv_panels["partition"])
        self._build_adv_images(self.adv_panels["images"])
        self._build_adv_portable(self.adv_panels["portable"])
        self._build_adv_ventoy(self.adv_panels["ventoy"])
        self._build_adv_plan(self.adv_panels["plan"])

        RoundedButton(
            bottom, "← 返回简易版", lambda: self._switch_ui_mode("easy"), variant="secondary", bg_outer=BG, padx=14, pady=7
        ).pack(side="left")
        RoundedButton(
            bottom, "恢复默认", self._confirm_reset_defaults, variant="danger", bg_outer=BG, padx=12, pady=7
        ).pack(side="left", padx=(8, 0))

        self.adv_status_var = tk.StringVar(value="")
        tk.Label(bottom, textvariable=self.adv_status_var, bg=BG, fg=TEXT_SECONDARY, font=(f, 8)).pack(side="left", padx=14)
        self.btn_build_adv = RoundedButton(
            bottom, "开始制作", self._start_build, variant="primary", bg_outer=BG, padx=22, pady=8, bold=True
        )
        self.btn_build_adv.pack(side="right")

        self._select_adv_section("device")

    def _adv_card(self, parent: tk.Misc, title: str) -> tk.Frame:
        card = RoundedCard(parent, bg_outer=BG, fill=SURFACE, outline=BORDER, radius=14, padx=18, pady=14)
        card.pack(fill="x", pady=(0, 12))
        tk.Label(card.body, text=title, bg=SURFACE, fg=TEXT, font=(self.f, 10, "bold")).pack(anchor="w", pady=(0, 10))
        return card.body

    def _build_adv_device(self, parent: tk.Frame) -> None:
        f = self.f
        b1 = self._adv_card(parent, "目标存储设备")
        row = tk.Frame(b1, bg=SURFACE)
        row.pack(fill="x", pady=(0, 8))
        self.adv_dev_combo = ttk.Combobox(row, textvariable=self.device_combo_var, state="readonly", style="Minimal.TCombobox")
        self.adv_dev_combo.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.adv_dev_combo.bind("<<ComboboxSelected>>", self._on_device_selected)
        RoundedButton(row, "刷新", self._refresh_devices, variant="subtle", bg_outer=SURFACE, padx=12, pady=5).pack(side="left")
        tk.Checkbutton(
            b1,
            text="显示非 USB / 内部磁盘（危险，仅只读排查用）",
            variable=self.allow_non_usb_var,
            command=self._refresh_devices,
            bg=SURFACE,
            fg=TEXT_SECONDARY,
            activebackground=SURFACE,
            font=(f, 9),
        ).pack(anchor="w")

        b2 = self._adv_card(parent, "功能自由组合")
        for var, txt in [
            (self.feat_multiboot_var, "多系统安装（Ventoy 隐藏引导 + /ISO/ 菜单）"),
            (self.feat_portable_var, "随身系统（Linux 持久化 / Windows VHDX / Windows To Go）"),
            (self.feat_storage_var, "日常纯资料存储（保留/创建资料区，单选时格式化为普通数据盘）"),
        ]:
            tk.Checkbutton(
                b2, text=txt, variable=var, command=self._on_features_changed, bg=SURFACE, fg=TEXT, activebackground=SURFACE, font=(f, 9)
            ).pack(anchor="w", pady=3)

    def _build_adv_partition(self, parent: tk.Frame) -> None:
        f = self.f
        b1 = self._adv_card(parent, "分区与文件系统")
        grid = tk.Frame(b1, bg=SURFACE)
        grid.pack(fill="x")

        items = [
            ("分区表格式", ttk.Combobox(grid, textvariable=self.partition_var, values=["GPT", "MBR"], state="readonly", style="Minimal.TCombobox", width=16)),
            ("文件系统", ttk.Combobox(grid, textvariable=self.fs_var, values=[x.value for x in FileSystemType], state="readonly", style="Minimal.TCombobox", width=16)),
            ("分区卷标", tk.Entry(grid, textvariable=self.label_var, font=(f, 9), bg=SURFACE_ALT, relief="flat", highlightthickness=1, highlightbackground=BORDER, width=18)),
            ("末尾保留空间 (MB)", tk.Entry(grid, textvariable=self.reserve_mb_var, font=(f, 9), bg=SURFACE_ALT, relief="flat", highlightthickness=1, highlightbackground=BORDER, width=18)),
            ("日常资料目录名", tk.Entry(grid, textvariable=self.storage_dir_var, font=(f, 9), bg=SURFACE_ALT, relief="flat", highlightthickness=1, highlightbackground=BORDER, width=18)),
            ("ISO 搜索目录", tk.Entry(grid, textvariable=self.search_root_var, font=(f, 9), bg=SURFACE_ALT, relief="flat", highlightthickness=1, highlightbackground=BORDER, width=18)),
        ]
        for idx, (lbl, w) in enumerate(items):
            r, c = divmod(idx, 2)
            tk.Label(grid, text=lbl, bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 9), width=15, anchor="w").grid(row=r, column=c * 2, pady=6, padx=(0, 6))
            w.grid(row=r, column=c * 2 + 1, sticky="w", pady=6, padx=(0, 20))

        b2 = self._adv_card(parent, "写入方式")
        for var, txt in [
            (self.non_destructive_var, "无损安装模式（保留现有数据写入 Ventoy）"),
            (self.update_only_var, "仅无损升级已有 Ventoy"),
            (self.create_storage_dir_var, "在数据区自动创建日常资料目录"),
        ]:
            tk.Checkbutton(b2, text=txt, variable=var, bg=SURFACE, fg=TEXT, activebackground=SURFACE, font=(f, 9)).pack(
                anchor="w", pady=3
            )

    def _build_adv_images(self, parent: tk.Frame) -> None:
        chk_card = RoundedCard(parent, bg_outer=BG, fill=SURFACE, outline=BORDER, radius=10, padx=14, pady=8)
        chk_card.pack(fill="x", side="bottom", pady=(10, 0))
        tk.Checkbutton(
            chk_card.body,
            text="复制镜像到 U 盘后自动校验 SHA-256 完整性",
            variable=self.verify_sha_var,
            bg=SURFACE,
            fg=TEXT,
            activebackground=SURFACE,
            font=(self.f, 9),
        ).pack(anchor="w")

        self.adv_image_hub = UnifiedImageHub(
            parent,
            image_dir_var=self.image_dir_var,
            images=self.images,
            on_images_changed=self._sync_images_everywhere,
            bg_outer=BG,
            show_sha_tools=True,
        )
        self.adv_image_hub.pack(fill="both", expand=True)

    def _build_adv_portable(self, parent: tk.Frame) -> None:
        f = self.f
        b1 = self._adv_card(parent, "Linux Live 持久化 (Persistence)")
        tk.Checkbutton(
            b1,
            text="启用 Linux 持久化镜像（需勾选「随身系统」）",
            variable=self.persist_enabled_var,
            command=self._on_features_changed,
            bg=SURFACE,
            fg=TEXT,
            activebackground=SURFACE,
            font=(f, 9),
        ).pack(anchor="w", pady=(0, 8))

        pgrid = tk.Frame(b1, bg=SURFACE)
        pgrid.pack(fill="x")
        tk.Label(pgrid, text="容量 (MB)", bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 9)).grid(row=0, column=0, sticky="w", pady=4)
        tk.Entry(pgrid, textvariable=self.persist_mb_var, font=(f, 9), bg=SURFACE_ALT, relief="flat", highlightthickness=1, highlightbackground=BORDER, width=12).grid(row=0, column=1, sticky="w", padx=(6, 18))
        tk.Label(pgrid, text="文件系统", bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 9)).grid(row=0, column=2, sticky="w")
        ttk.Combobox(pgrid, textvariable=self.persist_fs_var, values=["ext4", "xfs"], state="readonly", style="Minimal.TCombobox", width=10).grid(row=0, column=3, sticky="w", padx=(6, 18))
        tk.Label(pgrid, text="卷标预设", bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 9)).grid(row=1, column=0, sticky="w", pady=6)
        ttk.Combobox(pgrid, textvariable=self.persist_preset_var, values=[p.value for p in PersistencePreset], state="readonly", style="Minimal.TCombobox", width=14).grid(row=1, column=1, sticky="w", padx=(6, 18))
        tk.Label(pgrid, text="自定义卷标", bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 9)).grid(row=1, column=2, sticky="w")
        tk.Entry(pgrid, textvariable=self.persist_custom_label_var, font=(f, 9), bg=SURFACE_ALT, relief="flat", highlightthickness=1, highlightbackground=BORDER, width=14).grid(row=1, column=3, sticky="w", padx=6)

        tk.Checkbutton(
            b1, text="开机自动挂载持久化（autosel=1）", variable=self.persist_autosel_var, bg=SURFACE, fg=TEXT_SECONDARY, activebackground=SURFACE, font=(f, 9)
        ).pack(anchor="w", pady=(6, 0))

        b2 = self._adv_card(parent, "Windows 随身运行")
        for m in WindowsPortableMode:
            tk.Radiobutton(
                b2,
                text=m.label_zh,
                variable=self.win_mode_var,
                value=m.value,
                command=self._sync_easy_win_combo_from_var,
                bg=SURFACE,
                fg=TEXT,
                activebackground=SURFACE,
                font=(f, 9),
            ).pack(anchor="w", pady=2)

        wrow = tk.Frame(b2, bg=SURFACE)
        wrow.pack(fill="x", pady=(8, 4))
        tk.Label(wrow, text="VHDX 容量 (GB)", bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 9)).pack(side="left")
        tk.Entry(wrow, textvariable=self.vhd_gb_var, font=(f, 9), bg=SURFACE_ALT, relief="flat", highlightthickness=1, highlightbackground=BORDER, width=8).pack(side="left", padx=(6, 16))
        tk.Label(wrow, text="镜像 Index", bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 9)).pack(side="left")
        tk.Entry(wrow, textvariable=self.wim_index_var, font=(f, 9), bg=SURFACE_ALT, relief="flat", highlightthickness=1, highlightbackground=BORDER, width=6).pack(side="left", padx=(6, 16))
        tk.Checkbutton(wrow, text="动态扩展 VHDX", variable=self.vhd_dynamic_var, bg=SURFACE, fg=TEXT, activebackground=SURFACE, font=(f, 9)).pack(side="left")

        wrow2 = tk.Frame(b2, bg=SURFACE)
        wrow2.pack(fill="x", pady=(6, 0))
        tk.Checkbutton(wrow2, text="绕过 Win11 TPM/内存检查", variable=self.win11_bypass_var, bg=SURFACE, fg=TEXT, activebackground=SURFACE, font=(f, 9)).pack(side="left", padx=(0, 14))
        tk.Checkbutton(wrow2, text="跳过强制联网登录 (BypassNRO)", variable=self.win11_nro_var, bg=SURFACE, fg=TEXT, activebackground=SURFACE, font=(f, 9)).pack(side="left")
        RoundedButton(wrow2, "导出 PS1 脚本", self._export_win_scripts, variant="subtle", bg_outer=SURFACE, padx=10, pady=4, font_size=8).pack(side="right")

    def _build_adv_ventoy(self, parent: tk.Frame) -> None:
        f = self.f
        b1 = self._adv_card(parent, "Ventoy 菜单与安全启动")
        r1 = tk.Frame(b1, bg=SURFACE)
        r1.pack(fill="x", pady=(0, 6))
        for var, txt in [
            (self.secure_boot_var, "启用 Secure Boot 支持"),
            (self.tree_view_var, "树形目录菜单"),
            (self.filter_dot_var, "过滤 ._ 文件"),
            (self.copy_guide_var, "写入证书说明.txt"),
        ]:
            tk.Checkbutton(r1, text=txt, variable=var, bg=SURFACE, fg=TEXT, activebackground=SURFACE, font=(f, 9)).pack(
                side="left", padx=(0, 12)
            )

        r2 = tk.Frame(b1, bg=SURFACE)
        r2.pack(fill="x", pady=4)
        tk.Label(r2, text="菜单语言", bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 9)).pack(side="left")
        ttk.Combobox(r2, textvariable=self.menu_lang_var, values=["zh_CN", "en_US", "ja_JP"], style="Minimal.TCombobox", width=10).pack(
            side="left", padx=(6, 16)
        )
        tk.Label(r2, text="超时启动 (秒)", bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 9)).pack(side="left")
        tk.Entry(r2, textvariable=self.timeout_var, font=(f, 9), bg=SURFACE_ALT, relief="flat", highlightthickness=1, highlightbackground=BORDER, width=8).pack(
            side="left", padx=(6, 16)
        )
        RoundedButton(r2, "检查证书", self._open_cert_dialog, variant="subtle", bg_outer=SURFACE, padx=10, pady=4, font_size=8).pack(
            side="right"
        )

        r3 = tk.Frame(b1, bg=SURFACE)
        r3.pack(fill="x", pady=(6, 0))
        tk.Checkbutton(r3, text="自动下载最新 Ventoy", variable=self.auto_dl_ventoy_var, bg=SURFACE, fg=TEXT, activebackground=SURFACE, font=(f, 9)).pack(
            side="left", padx=(0, 10)
        )
        tk.Entry(r3, textvariable=self.ventoy_dir_var, font=(f, 9), bg=SURFACE_ALT, relief="flat", highlightthickness=1, highlightbackground=BORDER).pack(
            side="left", fill="x", expand=True, padx=(0, 6), ipady=3
        )
        RoundedButton(r3, "浏览", self._pick_ventoy_dir, variant="subtle", bg_outer=SURFACE, padx=9, pady=4, font_size=8).pack(side="left", padx=(0, 6))
        RoundedButton(r3, "下载 Ventoy", self._download_ventoy_now, variant="secondary", bg_outer=SURFACE, padx=10, pady=4, font_size=8).pack(side="left")

        jcard = RoundedCard(
            parent, bg_outer=BG, fill=SURFACE, outline=BORDER, radius=14, padx=18, pady=12, expand_height=True
        )
        jcard.pack(fill="both", expand=True)
        jtop = tk.Frame(jcard.body, bg=SURFACE)
        jtop.pack(fill="x", pady=(0, 6))
        tk.Label(jtop, text="ventoy.json 预览", bg=SURFACE, fg=TEXT, font=(f, 10, "bold")).pack(side="left")
        RoundedButton(jtop, "导出 JSON", self._export_ventoy_json, variant="subtle", bg_outer=SURFACE, padx=10, pady=4, font_size=8).pack(
            side="right"
        )
        RoundedButton(jtop, "刷新", self._refresh_plan_and_json, variant="subtle", bg_outer=SURFACE, padx=10, pady=4, font_size=8).pack(
            side="right", padx=(0, 6)
        )
        jwrap = tk.Frame(jcard.body, bg=SURFACE_ALT)
        jwrap.pack(fill="both", expand=True)
        self.json_preview = tk.Text(
            jwrap, height=8, font=("DejaVu Sans Mono", 9), bg=SURFACE_ALT, fg=TEXT, relief="flat", highlightthickness=0, bd=0, padx=8, pady=6
        )
        jsb = ModernScrollbar(jwrap, self.json_preview.yview, bg=SURFACE_ALT, width=8)
        self.json_preview.configure(yscrollcommand=jsb.set)
        self.json_preview.pack(side="left", fill="both", expand=True)
        jsb.pack(side="right", fill="y", padx=(2, 0))

    def _build_adv_plan(self, parent: tk.Frame) -> None:
        card = RoundedCard(
            parent, bg_outer=BG, fill=SURFACE, outline=BORDER, radius=14, padx=18, pady=14, expand_height=True
        )
        card.pack(fill="both", expand=True)
        top = tk.Frame(card.body, bg=SURFACE)
        top.pack(fill="x", pady=(0, 8))
        tk.Label(top, text="构建方案与安全检查", bg=SURFACE, fg=TEXT, font=(self.f, 10, "bold")).pack(side="left")
        RoundedButton(top, "刷新检查", self._refresh_plan_and_json, variant="subtle", bg_outer=SURFACE, padx=10, pady=4, font_size=8).pack(
            side="right"
        )
        pwrap = tk.Frame(card.body, bg=SURFACE_ALT)
        pwrap.pack(fill="both", expand=True)
        self.plan_text = tk.Text(
            pwrap, font=("DejaVu Sans Mono", 9), bg=SURFACE_ALT, fg=TEXT, relief="flat", highlightthickness=0, bd=0, padx=8, pady=6
        )
        psb = ModernScrollbar(pwrap, self.plan_text.yview, bg=SURFACE_ALT, width=8)
        self.plan_text.configure(yscrollcommand=psb.set)
        self.plan_text.pack(side="left", fill="both", expand=True)
        psb.pack(side="right", fill="y", padx=(2, 0))

    def _select_adv_section(self, key: str) -> None:
        self.adv_section = key
        for _k, panel in self.adv_panels.items():
            panel.pack_forget()
        for k, btn in self.adv_nav_btns.items():
            btn.configure_button(variant="primary" if k == key else "subtle")
        self.adv_panels[key].pack(fill="both", expand=True)
        if key == "images":
            self.adv_image_hub.refresh_selected_list()
        elif key in {"ventoy", "plan"}:
            self._refresh_plan_and_json()

    # ------------------------------------------------------------------
    # Mode Switching, Feature State & Async Device Detection
    # ------------------------------------------------------------------
    def _switch_ui_mode(self, mode: str) -> None:
        self.ui_mode_var.set(mode)
        if mode == "easy":
            self.adv_root.pack_forget()
            self.easy_root.pack(fill="both", expand=True)
            self._set_easy_step(self.easy_step)
        else:
            self.easy_root.pack_forget()
            self.adv_root.pack(fill="both", expand=True)
            self._select_adv_section(self.adv_section)
            self._refresh_plan_and_json()
        self._refresh_header_badges()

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

        for var, card, widgets in self.feature_cards:
            active = var.get()
            fill = ACCENT_SOFT if active else SURFACE
            outline = ACCENT_BORDER if active else BORDER
            card.set_style(fill=fill, outline=outline, border_width=2 if active else 1)
            for w in widgets:
                try:
                    w.configure(bg=fill)
                except tk.TclError:
                    pass

        if feat.portable:
            self.easy_portable_card.pack(fill="x", pady=(10, 0), before=self.combo_card)
        else:
            self.easy_portable_card.pack_forget()

        has_conflict = feat.multiboot and feat.portable and win_mode == WindowsPortableMode.WTG_DIRECT
        if not feat.any_selected:
            fill, outline, fg = DANGER_BG, DANGER_BORDER, DANGER
            msg = "请至少勾选一项功能"
        elif has_conflict:
            fill, outline, fg = DANGER_BG, DANGER_BORDER, DANGER
            msg = "冲突：Windows To Go 无法与「多系统安装」共存，请改选 VHDX 或取消多系统"
        elif feat.is_storage_only:
            fill, outline, fg = WARN_BG, WARN_BORDER, WARN
            msg = "纯资料模式：直接格式化为普通 U 盘，不写入引导分区"
        elif feat.multiboot and feat.portable and feat.storage:
            fill, outline, fg = SUCCESS_BG, SUCCESS_BORDER, SUCCESS
            msg = "已组合：多系统安装 + 随身系统 + 日常纯资料（全能盘）"
        else:
            fill, outline, fg = SUCCESS_BG, SUCCESS_BORDER, SUCCESS
            msg = f"已组合：{feat.summary_zh}"

        self.combo_card.set_style(fill=fill, outline=outline)
        self.combo_banner_lbl.configure(bg=fill, fg=fg)
        self.combo_banner_var.set(msg)

    def _sync_images_everywhere(self) -> None:
        self.easy_image_hub.refresh_selected_list()
        self.adv_image_hub.refresh_selected_list()
        if self.easy_step == 3:
            self._refresh_easy_summary()

    def _refresh_devices(self) -> None:
        """Run USB device detection in a background thread (zero UI freeze, zero PowerShell flash)."""
        self._detect_seq += 1
        seq = self._detect_seq
        include_non_usb = self.allow_non_usb_var.get()
        demo = self.demo_var.get()
        self.easy_dev_status_var.set("检测中...")
        self.easy_dev_status_lbl.configure(fg=TEXT_SECONDARY)

        def worker() -> None:
            found = detect_usb_devices(include_non_usb=include_non_usb, demo=demo)
            self.ui_queue.put(("devices_ready", (seq, found)))

        threading.Thread(target=worker, daemon=True).start()

    def _apply_detected_devices(self, found: list[USBDevice]) -> None:
        self.devices = found
        names = [d.display_name for d in self.devices]
        self.easy_dev_combo["values"] = names
        self.adv_dev_combo["values"] = names
        if names:
            self.easy_dev_combo.current(0)
            self.adv_dev_combo.current(0)
            self._on_device_selected()
        else:
            self.device_combo_var.set("")
            self.easy_dev_status_var.set("未检测到 U 盘（可在「设置」开演示模式）")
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
            self.easy_dev_status_var.set("系统盘（已锁定）")
            self.easy_dev_status_lbl.configure(fg=DANGER)
        elif dev.has_ventoy:
            self.easy_dev_status_var.set(f"已装 Ventoy · {dev.size_gb:.1f} GB")
            self.easy_dev_status_lbl.configure(fg=SUCCESS)
        else:
            self.easy_dev_status_var.set(f"已就绪 · {dev.size_gb:.1f} GB")
            self.easy_dev_status_lbl.configure(fg=TEXT_SECONDARY)
        if self.easy_step == 3:
            self._refresh_easy_summary()

    # ------------------------------------------------------------------
    # Settings & Reset Defaults
    # ------------------------------------------------------------------
    def _open_settings_dialog(self) -> None:
        SettingsDialog(
            self,
            ui_mode=self.ui_mode_var.get(),
            demo_mode=self.demo_var.get(),
            dry_run=self.dry_run_var.get(),
            image_dir=self.image_dir_var.get(),
            output_dir=self.output_dir_var.get(),
            on_apply=self._apply_settings,
            on_reset=self._reset_all_defaults,
        )

    def _apply_settings(self, ui_mode: str, demo: bool, dry_run: bool, img_dir: str, out_dir: str) -> None:
        prev_demo = self.demo_var.get()
        self.demo_var.set(demo)
        self.dry_run_var.set(dry_run)
        if img_dir:
            self.image_dir_var.set(img_dir)
        if out_dir:
            self.output_dir_var.set(out_dir)
        self._switch_ui_mode(ui_mode)
        if prev_demo != demo:
            self._refresh_devices()
        elif self.easy_step == 3:
            self._refresh_easy_summary()

    def _confirm_reset_defaults(self) -> None:
        if messagebox.askyesno("恢复默认", "确定将所有设置恢复为默认状态吗？", parent=self):
            self._reset_all_defaults()
            messagebox.showinfo("已重置", "所有设置已恢复默认。", parent=self)

    def _reset_all_defaults(self) -> dict:
        self.allow_non_usb_var.set(False)
        self.demo_var.set(False)
        self.dry_run_var.set(False)

        self.feat_multiboot_var.set(True)
        self.feat_portable_var.set(False)
        self.feat_storage_var.set(True)

        self.partition_var.set(PartitionStyle.GPT.value)
        self.fs_var.set(FileSystemType.EXFAT.value)
        self.label_var.set("USBStudio")
        self.reserve_mb_var.set("0")
        self.secure_boot_var.set(True)
        self.non_destructive_var.set(False)
        self.update_only_var.set(False)
        self.menu_lang_var.set("zh_CN")
        self.tree_view_var.set(False)
        self.search_root_var.set("/ISO")
        self.storage_dir_var.set("MyFiles")
        self.create_storage_dir_var.set(True)
        self.timeout_var.set("0")
        self.filter_dot_var.set(True)
        self.auto_dl_ventoy_var.set(True)
        self.ventoy_dir_var.set("")
        self.copy_guide_var.set(True)
        self.verify_sha_var.set(False)

        self.persist_enabled_var.set(True)
        self.persist_mb_var.set("4096")
        self.persist_fs_var.set("ext4")
        self.persist_preset_var.set(PersistencePreset.UBUNTU.value)
        self.persist_custom_label_var.set("")
        self.persist_autosel_var.set(True)

        self.win_mode_var.set(WindowsPortableMode.NONE.value)
        self.easy_win_combo.current(0)
        self.vhd_gb_var.set("64")
        self.vhd_dynamic_var.set(True)
        self.wim_index_var.set("1")
        self.win11_bypass_var.set(True)
        self.win11_nro_var.set(True)

        def_img_dir = str(get_app_dir() / "images")
        def_out_dir = str(get_app_dir() / "usb_studio_output")
        self.image_dir_var.set(def_img_dir)
        self.output_dir_var.set(def_out_dir)

        self.images.clear()
        self._sync_images_everywhere()
        self._on_features_changed()
        self.easy_step = 1
        self._switch_ui_mode("easy")
        self._refresh_devices()

        return {
            "ui_mode": "easy",
            "demo": False,
            "dry_run": False,
            "image_dir": def_img_dir,
            "output_dir": def_out_dir,
        }

    # ------------------------------------------------------------------
    # Dialogs, Helpers & Plan/Build
    # ------------------------------------------------------------------
    def _open_cert_dialog(self) -> None:
        SecureBootDialog(self, self._selected_device(), self.secure_boot_var.get())

    def _pick_ventoy_dir(self) -> None:
        d = filedialog.askdirectory(parent=self, title="选择已解压的 Ventoy 目录")
        if d:
            self.ventoy_dir_var.set(d)

    def _download_ventoy_now(self) -> None:
        dest = get_app_dir() / "tools" / "ventoy"
        os_tag = "windows" if platform.system() == "Windows" else "linux"
        self.adv_status_var.set("正在下载最新版 Ventoy...")

        def worker() -> None:
            try:
                folder, version = fetch_and_extract_ventoy(
                    dest,
                    target_os=os_tag,
                    progress_cb=lambda p: self.ui_queue.put(("progress", (p.percent, f"Ventoy {p.percent:.0f}%"))),
                )
                self.ui_queue.put(("ventoy_done", (str(folder), version)))
            except Exception as exc:
                self.ui_queue.put(("error_msg", f"下载 Ventoy 失败：{exc}"))

        threading.Thread(target=worker, daemon=True).start()

    def _toggle_log(self) -> None:
        if self.log_visible:
            self.log_wrap.pack_forget()
            self.log_visible = False
        else:
            self.log_wrap.pack(fill="both", expand=True, pady=(8, 0))
            self.log_visible = True

    def _append_log(self, msg: str) -> None:
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")

    def _build_config(self) -> BuildConfig:
        dev = self._selected_device()
        if not dev:
            raise ValueError("请先选择一个目标 U 盘（或在「设置」中开启演示模式）。")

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
            self.plan_text.insert("end", f"{exc}\n")
            return
        plan = generate_build_plan(config)
        self.json_preview.delete("1.0", "end")
        if plan.uses_ventoy and plan.ventoy_config:
            self.json_preview.insert("end", dump_ventoy_json(plan.ventoy_config))
        else:
            self.json_preview.insert("end", "// 当前功能组合不使用 Ventoy\n")

        lines = [
            f"设备：{config.device.display_name}",
            f"组合：{config.features.summary_zh}",
            f"校验：{'通过' if plan.is_valid else '未通过'}",
            f"空间：预计 {format_bytes(plan.estimated_bytes)} / 剩余 {format_bytes(plan.free_after_bytes)}",
            "",
            "执行步骤：",
        ]
        for i, s in enumerate(plan.steps, 1):
            lines.append(f"  {i}. {s}")
        lines.append("\n目录布局：")
        for line in plan.folder_layout:
            lines.append(f"  {line}")
        if plan.warnings:
            lines.append("\n提醒：")
            for w in plan.warnings:
                lines.append(f"  ! {w}")
        if plan.errors:
            lines.append("\n错误：")
            for e in plan.errors:
                lines.append(f"  X {e}")

        self.plan_text.delete("1.0", "end")
        self.plan_text.insert("end", "\n".join(lines))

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
            parent=self, title="导出 ventoy.json", initialfile="ventoy.json", defaultextension=".json"
        )
        if path:
            Path(path).write_text(dump_ventoy_json(plan.ventoy_config), encoding="utf-8")
            messagebox.showinfo("已导出", path, parent=self)

    def _export_win_scripts(self) -> None:
        try:
            cfg = self._build_config()
            if cfg.windows_portable.mode == WindowsPortableMode.NONE:
                messagebox.showinfo("提示", "请先选择 VHDX 或 Windows To Go。", parent=self)
                return
            d = filedialog.askdirectory(parent=self, title="选择脚本导出目录")
            if not d:
                return
            paths = write_windows_portable_scripts(cfg, d)
            messagebox.showinfo("导出成功", "\n".join(str(p) for p in paths), parent=self)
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
            if platform.system() == "Windows":
                try:
                    is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
                except Exception:
                    is_admin = True
                if not is_admin:
                    if messagebox.askyesno(
                        "需要管理员权限",
                        "真实写入 U 盘需要管理员权限（浏览/演练/下载镜像不需要）。\n\n是否立即以管理员身份重新打开 multibooter？",
                        parent=self,
                    ):
                        params = " ".join(f'"{a}"' for a in sys.argv[1:]) if not getattr(sys, "frozen", False) else ""
                        target = sys.executable
                        args = f'"{Path(__file__).resolve().parents[2] / "main.py"}" {params}'.strip() if not getattr(sys, "frozen", False) else params
                        ctypes.windll.shell32.ShellExecuteW(None, "runas", target, args, None, 1)
                        self.destroy()
                    return
            msg = f"即将操作 {config.device.name} ({config.device.size_gb:.1f} GB)\n组合：{config.features.summary_zh}\n\n首次格式化会清空原数据，确认继续吗？"
            if not messagebox.askyesno("确认写入", msg, icon="warning", parent=self):
                return
        else:
            msg = f"将以演练模式生成文件到：\n{config.output_dir}\n\n不会修改物理磁盘。继续吗？"
            if not messagebox.askyesno("演练确认", msg, parent=self):
                return

        self.progress_bar["value"] = 0
        self.btn_build_easy.configure_button(state="disabled")
        self.btn_build_adv.configure_button(state="disabled")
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
                if kind == "devices_ready":
                    seq, found = payload
                    if seq == self._detect_seq:
                        self._apply_detected_devices(found)
                elif kind == "log":
                    self._append_log(payload)
                elif kind == "progress":
                    pct, text = payload
                    self.progress_bar["value"] = pct
                    self.easy_status_var.set(text)
                    self.adv_status_var.set(text)
                elif kind == "ventoy_done":
                    folder, ver = payload
                    self.ventoy_dir_var.set(folder)
                    self.adv_status_var.set(f"Ventoy {ver} 已就绪")
                    messagebox.showinfo("下载完成", f"Ventoy {ver} 已就绪：\n{folder}", parent=self)
                elif kind == "error_msg":
                    messagebox.showerror("错误", payload, parent=self)
                elif kind == "build_done":
                    result, sb_on = payload
                    self.btn_build_easy.configure_button(state="normal")
                    self.btn_build_adv.configure_button(state="normal")
                    self.easy_status_var.set(result.summary)
                    self.adv_status_var.set(result.summary)
                    if result.success:
                        self.progress_bar["value"] = 100
                        if result.uses_ventoy:
                            if messagebox.askyesno("完成", f"{result.summary}\n\n是否查看安全启动证书导入步骤？", parent=self):
                                SecureBootDialog(self, self._selected_device(), sb_on)
                        else:
                            messagebox.showinfo("完成", result.summary, parent=self)
                    else:
                        messagebox.showerror("失败", result.summary, parent=self)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(80, self._poll_queue)


def launch_gui(demo: bool = False) -> int:
    app = USBStudioApp(demo=demo)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(launch_gui())
