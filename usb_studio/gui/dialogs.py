"""Modern minimalist dialogs with proper DPI sizing, pinned footers, and sleek scrollbars."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox

from usb_studio.core.models import USBDevice
from usb_studio.core.secure_boot import (
    ALTERNATIVE_TIP_ZH,
    BIOS_HOTKEYS,
    MOK_STEPS_ZH,
    inspect_mok_certificate,
    render_secure_boot_guide_text,
)

from .widgets import (
    ACCENT,
    ACCENT_BORDER,
    ACCENT_SOFT,
    BG,
    BORDER,
    SUCCESS,
    SUCCESS_BG,
    SUCCESS_BORDER,
    SURFACE,
    SURFACE_ALT,
    TEXT,
    TEXT_SECONDARY,
    WARN,
    WARN_BG,
    WARN_BORDER,
    ModernScrollbar,
    RoundedButton,
    RoundedCard,
    RoundedPill,
    ScrollableFrame,
    get_dpi_scale,
    pick_font,
)


def _auto_fit_dialog(win: tk.Toplevel, base_w: int, base_h: int, *, min_w: int, min_h: int) -> None:
    """Resize dialog cleanly for current Windows/Linux DPI so bottom buttons never clip."""
    scale = get_dpi_scale(win)
    win.update_idletasks()
    req_w = win.winfo_reqwidth()
    req_h = win.winfo_reqheight()
    scr_w = win.winfo_screenwidth()
    scr_h = win.winfo_screenheight()

    target_w = min(int(scr_w * 0.9), max(int(base_w * scale), req_w + 12))
    target_h = min(int(scr_h * 0.88), max(int(base_h * scale), req_h + 16))
    win.minsize(min(min_w, target_w), min(min_h, target_h))
    win.geometry(f"{target_w}x{target_h}")


class SecureBootDialog(tk.Toplevel):
    """Minimalist rounded dialog for UEFI Secure Boot / MOK certificate enrollment."""

    def __init__(self, parent: tk.Misc, device: USBDevice | None, secure_boot_enabled: bool) -> None:
        super().__init__(parent)
        self.title("安全启动证书指南")
        self.configure(bg=BG)
        self.transient(parent)
        self.device = device
        self.secure_boot_enabled = secure_boot_enabled
        f = pick_font()

        root = tk.Frame(self, bg=BG, padx=20, pady=16)
        root.pack(fill="both", expand=True)

        # Header
        head = tk.Frame(root, bg=BG)
        head.pack(fill="x", pady=(0, 12))
        tk.Label(head, text="安全启动 (Secure Boot) 证书指南", bg=BG, fg=TEXT, font=(f, 13, "bold")).pack(side="left")

        tab_bar = tk.Frame(head, bg=BG)
        tab_bar.pack(side="right")
        self.tab_var = tk.StringVar(value="steps")
        self.btn_tab_steps = RoundedButton(
            tab_bar, "导入步骤", lambda: self._switch_tab("steps"), variant="primary", bg_outer=BG, padx=12, pady=5
        )
        self.btn_tab_steps.pack(side="left", padx=(0, 6))
        self.btn_tab_keys = RoundedButton(
            tab_bar, "品牌快捷键", lambda: self._switch_tab("keys"), variant="secondary", bg_outer=BG, padx=12, pady=5
        )
        self.btn_tab_keys.pack(side="left")

        # Live inspection status card
        info = inspect_mok_certificate(device)
        st_card = RoundedCard(
            root,
            bg_outer=BG,
            fill=SUCCESS_BG if info.found else WARN_BG,
            outline=SUCCESS_BORDER if info.found else WARN_BORDER,
            radius=12,
            padx=14,
            pady=10,
        )
        st_card.pack(fill="x", pady=(0, 12))
        tk.Label(
            st_card.body,
            text=("✓  " if info.found else "•  ") + info.message_zh,
            bg=SUCCESS_BG if info.found else WARN_BG,
            fg=SUCCESS if info.found else WARN,
            font=(f, 9),
            wraplength=650,
            justify="left",
            anchor="w",
        ).pack(fill="x")

        # Pin footer FIRST so buttons are never pushed off-screen
        footer = tk.Frame(root, bg=BG)
        footer.pack(fill="x", side="bottom", pady=(12, 0))
        RoundedButton(footer, "导出说明 (.txt)", self._export_guide, variant="secondary", bg_outer=BG).pack(side="left")
        RoundedButton(footer, "复制文本", self._copy_guide, variant="subtle", bg_outer=BG).pack(side="left", padx=8)
        RoundedButton(footer, "关闭", self.destroy, variant="primary", bg_outer=BG).pack(side="right")

        # Content stack (expand_height=True so inner area stays bounded within window)
        self.content_wrap = tk.Frame(root, bg=BG)
        self.content_wrap.pack(fill="both", expand=True)

        self.steps_panel = RoundedCard(
            self.content_wrap,
            bg_outer=BG,
            fill=SURFACE,
            outline=BORDER,
            radius=14,
            padx=14,
            pady=12,
            expand_height=True,
        )
        txt_wrap = tk.Frame(self.steps_panel.body, bg=SURFACE)
        txt_wrap.pack(fill="both", expand=True)

        txt = tk.Text(
            txt_wrap,
            wrap="word",
            font=(f, 9),
            bg=SURFACE,
            fg=TEXT,
            relief="flat",
            padx=6,
            pady=4,
            height=10,
            highlightthickness=0,
            bd=0,
        )
        txt_sb = ModernScrollbar(txt_wrap, txt.yview, bg=SURFACE, width=8)
        txt.configure(yscrollcommand=txt_sb.set)
        txt.pack(side="left", fill="both", expand=True)
        txt_sb.pack(side="right", fill="y", padx=(4, 0))

        for title, desc in MOK_STEPS_ZH:
            txt.insert("end", f"{title}\n", "title")
            txt.insert("end", f"{desc}\n\n", "body")
        txt.insert("end", f"{ALTERNATIVE_TIP_ZH}\n", "tip")
        txt.tag_configure("title", font=(f, 10, "bold"), foreground=ACCENT)
        txt.tag_configure("body", font=(f, 9), foreground=TEXT)
        txt.tag_configure("tip", font=(f, 9), foreground=TEXT_SECONDARY)
        txt.configure(state="disabled")

        self.keys_panel = RoundedCard(
            self.content_wrap,
            bg_outer=BG,
            fill=SURFACE,
            outline=BORDER,
            radius=14,
            padx=14,
            pady=12,
            expand_height=True,
        )
        scroll_keys = ScrollableFrame(self.keys_panel.body, bg=SURFACE)
        scroll_keys.pack(fill="both", expand=True)
        for idx, (brand, keys, tip) in enumerate(BIOS_HOTKEYS):
            row = tk.Frame(scroll_keys.inner, bg=SURFACE_ALT if idx % 2 == 0 else SURFACE, padx=10, pady=8)
            row.pack(fill="x", pady=2)
            tk.Label(row, text=brand, bg=row["bg"], fg=TEXT, font=(f, 9, "bold"), width=18, anchor="w").pack(side="left")
            tk.Label(row, text=keys, bg=row["bg"], fg=ACCENT, font=(f, 9), width=32, anchor="w").pack(side="left")
            tk.Label(row, text=tip, bg=row["bg"], fg=TEXT_SECONDARY, font=(f, 8), anchor="w").pack(side="left", fill="x", expand=True)

        self.steps_panel.pack(fill="both", expand=True)
        _auto_fit_dialog(self, 760, 620, min_w=640, min_h=500)

    def _switch_tab(self, tab: str) -> None:
        self.tab_var.set(tab)
        if tab == "steps":
            self.keys_panel.pack_forget()
            self.steps_panel.pack(fill="both", expand=True)
            self.btn_tab_steps.configure_button(variant="primary")
            self.btn_tab_keys.configure_button(variant="secondary")
        else:
            self.steps_panel.pack_forget()
            self.keys_panel.pack(fill="both", expand=True)
            self.btn_tab_keys.configure_button(variant="primary")
            self.btn_tab_steps.configure_button(variant="secondary")

    def _copy_guide(self) -> None:
        text = render_secure_boot_guide_text(
            self.secure_boot_enabled,
            self.device.display_name if self.device else "",
        )
        self.clipboard_clear()
        self.clipboard_append(text)
        messagebox.showinfo("已复制", "证书导入指南已复制到剪贴板。", parent=self)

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
        messagebox.showinfo("已导出", f"已保存到：{path}", parent=self)


class SettingsDialog(tk.Toplevel):
    """Unified Settings modal with pinned footer and auto-fit sizing."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        ui_mode: str,
        demo_mode: bool,
        dry_run: bool,
        image_dir: str,
        output_dir: str,
        on_apply: Callable[[str, bool, bool, str, str], None],
        on_reset: Callable[[], dict],
    ) -> None:
        super().__init__(parent)
        self.title("设置")
        self.configure(bg=BG)
        self.transient(parent)
        self.grab_set()
        self._on_apply = on_apply
        self._on_reset = on_reset

        f = pick_font()
        self.ui_mode_var = tk.StringVar(value=ui_mode)
        self.run_mode_var = tk.StringVar(
            value="demo" if demo_mode else ("dry_run" if dry_run else "real")
        )
        self.img_dir_var = tk.StringVar(value=image_dir)
        self.out_dir_var = tk.StringVar(value=output_dir)

        root = tk.Frame(self, bg=BG, padx=22, pady=18)
        root.pack(fill="both", expand=True)

        tk.Label(root, text="应用设置", bg=BG, fg=TEXT, font=(f, 14, "bold")).pack(anchor="w", pady=(0, 12))

        # Pin footer FIRST so "一键恢复默认 / 取消 / 保存并应用" are NEVER clipped
        footer = tk.Frame(root, bg=BG)
        footer.pack(fill="x", side="bottom", pady=(12, 0))
        RoundedButton(footer, "一键恢复默认", self._reset_defaults, variant="danger", bg_outer=BG, padx=12, pady=7).pack(side="left")
        RoundedButton(footer, "保存并应用", self._apply_and_close, variant="primary", bg_outer=BG, padx=16, pady=7, bold=True).pack(side="right")
        RoundedButton(footer, "取消", self.destroy, variant="secondary", bg_outer=BG, padx=14, pady=7).pack(side="right", padx=(0, 8))

        # Scrollable cards body so even small screens or high DPI never cut off fields
        scroll_body = ScrollableFrame(root, bg=BG)
        scroll_body.pack(fill="both", expand=True)
        body = scroll_body.inner

        # Card 1: Interface mode
        c1 = RoundedCard(body, bg_outer=BG, fill=SURFACE, outline=BORDER, radius=14, padx=16, pady=12)
        c1.pack(fill="x", pady=(0, 10))
        tk.Label(c1.body, text="界面模式", bg=SURFACE, fg=TEXT, font=(f, 10, "bold")).pack(anchor="w", pady=(0, 8))

        m_row = tk.Frame(c1.body, bg=SURFACE)
        m_row.pack(fill="x")
        for val, title, desc in [
            ("easy", "简易版", "分步引导，干净清爽"),
            ("advanced", "高级版", "全部底层与插件参数"),
        ]:
            box = tk.Frame(m_row, bg=SURFACE_ALT, padx=12, pady=8)
            box.pack(side="left", fill="x", expand=True, padx=(0 if val == "easy" else 8, 0))
            tk.Radiobutton(
                box,
                text=title,
                variable=self.ui_mode_var,
                value=val,
                bg=SURFACE_ALT,
                fg=TEXT,
                activebackground=SURFACE_ALT,
                font=(f, 9, "bold"),
            ).pack(anchor="w")
            tk.Label(box, text=desc, bg=SURFACE_ALT, fg=TEXT_SECONDARY, font=(f, 8)).pack(anchor="w", padx=(20, 0))

        # Card 2: Execution / Demo mode
        c2 = RoundedCard(body, bg_outer=BG, fill=SURFACE, outline=BORDER, radius=14, padx=16, pady=12)
        c2.pack(fill="x", pady=(0, 10))
        rhead = tk.Frame(c2.body, bg=SURFACE)
        rhead.pack(fill="x", pady=(0, 6))
        tk.Label(rhead, text="运行模式", bg=SURFACE, fg=TEXT, font=(f, 10, "bold")).pack(side="left")
        RoundedPill(rhead, "安全可控", bg_outer=SURFACE, fill=ACCENT_SOFT, fg=ACCENT, outline=ACCENT_BORDER).pack(side="right")

        for val, label in [
            ("real", "真实写盘模式（识别物理 U 盘并执行写入）"),
            ("demo", "演示模式（模拟虚拟 U 盘，完全不修改真实磁盘）"),
            ("dry_run", "仅演练模式（识别真实 U 盘，只生成方案与脚本不写盘）"),
        ]:
            tk.Radiobutton(
                c2.body,
                text=label,
                variable=self.run_mode_var,
                value=val,
                bg=SURFACE,
                fg=TEXT,
                activebackground=SURFACE,
                font=(f, 9),
            ).pack(anchor="w", pady=2)

        # Card 3: Unified paths
        c3 = RoundedCard(body, bg_outer=BG, fill=SURFACE, outline=BORDER, radius=14, padx=16, pady=12)
        c3.pack(fill="x", pady=(0, 4))
        tk.Label(c3.body, text="目录设置", bg=SURFACE, fg=TEXT, font=(f, 10, "bold")).pack(anchor="w", pady=(0, 8))

        for label_txt, var, picker in [
            ("镜像默认目录：", self.img_dir_var, self._pick_img_dir),
            ("脚本/演练输出：", self.out_dir_var, self._pick_out_dir),
        ]:
            row = tk.Frame(c3.body, bg=SURFACE)
            row.pack(fill="x", pady=4)
            tk.Label(row, text=label_txt, bg=SURFACE, fg=TEXT_SECONDARY, font=(f, 9), width=13, anchor="w").pack(side="left")
            ent = tk.Entry(
                row,
                textvariable=var,
                font=(f, 9),
                bg=SURFACE_ALT,
                fg=TEXT,
                relief="flat",
                highlightthickness=1,
                highlightbackground=BORDER,
            )
            ent.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=4)
            RoundedButton(row, "浏览", picker, variant="subtle", bg_outer=SURFACE, padx=10, pady=4, font_size=8).pack(side="right")

        # Measure real height of inner cards to fit cleanly without clipping
        self.update_idletasks()
        cards_h = body.winfo_reqheight()
        _auto_fit_dialog(self, 600, max(560, cards_h + 150), min_w=540, min_h=480)

    def _pick_img_dir(self) -> None:
        d = filedialog.askdirectory(parent=self, initialdir=self.img_dir_var.get())
        if d:
            self.img_dir_var.set(d)

    def _pick_out_dir(self) -> None:
        d = filedialog.askdirectory(parent=self, initialdir=self.out_dir_var.get())
        if d:
            self.out_dir_var.set(d)

    def _reset_defaults(self) -> None:
        if not messagebox.askyesno("恢复默认", "确定将界面模式、功能选项、高级参数与目录全部恢复为默认值吗？", parent=self):
            return
        defaults = self._on_reset()
        self.ui_mode_var.set(defaults["ui_mode"])
        self.run_mode_var.set("demo" if defaults["demo"] else ("dry_run" if defaults["dry_run"] else "real"))
        self.img_dir_var.set(defaults["image_dir"])
        self.out_dir_var.set(defaults["output_dir"])
        messagebox.showinfo("已重置", "所有设置已恢复默认。", parent=self)

    def _apply_and_close(self) -> None:
        rm = self.run_mode_var.get()
        demo = rm == "demo"
        dry = rm in {"demo", "dry_run"}
        self._on_apply(
            self.ui_mode_var.get(),
            demo,
            dry,
            self.img_dir_var.get().strip(),
            self.out_dir_var.get().strip(),
        )
        self.destroy()
