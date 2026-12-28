"""Modern minimalist dialogs with dynamic theme, extensible i18n, and DPI auto-fit."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from usb_studio.core.i18n import available_languages, t
from usb_studio.core.models import USBDevice
from usb_studio.core.secure_boot import (
    ALTERNATIVE_TIP_ZH,
    BIOS_HOTKEYS,
    MOK_STEPS_ZH,
    inspect_mok_certificate,
    render_secure_boot_guide_text,
)

from . import widgets as w
from .widgets import (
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
        self.title(t("cert.title"))
        self.configure(bg=w.BG)
        self.transient(parent)
        self.device = device
        self.secure_boot_enabled = secure_boot_enabled
        f = pick_font()

        root = tk.Frame(self, bg=w.BG, padx=20, pady=16)
        root.pack(fill="both", expand=True)

        head = tk.Frame(root, bg=w.BG)
        head.pack(fill="x", pady=(0, 12))
        tk.Label(head, text=t("cert.heading"), bg=w.BG, fg=w.TEXT, font=(f, 13, "bold")).pack(side="left")

        tab_bar = tk.Frame(head, bg=w.BG)
        tab_bar.pack(side="right")
        self.btn_tab_steps = RoundedButton(
            tab_bar, t("cert.tab_steps"), lambda: self._switch_tab("steps"), variant="primary", bg_outer=w.BG, padx=12, pady=5
        )
        self.btn_tab_steps.pack(side="left", padx=(0, 6))
        self.btn_tab_keys = RoundedButton(
            tab_bar, t("cert.tab_keys"), lambda: self._switch_tab("keys"), variant="secondary", bg_outer=w.BG, padx=12, pady=5
        )
        self.btn_tab_keys.pack(side="left")

        info = inspect_mok_certificate(device)
        st_bg = w.SUCCESS_BG if info.found else w.WARN_BG
        st_bd = w.SUCCESS_BORDER if info.found else w.WARN_BORDER
        st_fg = w.SUCCESS if info.found else w.WARN
        st_card = RoundedCard(root, bg_outer=w.BG, fill=st_bg, outline=st_bd, radius=12, padx=14, pady=10)
        st_card.pack(fill="x", pady=(0, 12))
        tk.Label(
            st_card.body,
            text=("✓  " if info.found else "•  ") + info.message_zh,
            bg=st_bg,
            fg=st_fg,
            font=(f, 9),
            wraplength=650,
            justify="left",
            anchor="w",
        ).pack(fill="x")

        footer = tk.Frame(root, bg=w.BG)
        footer.pack(fill="x", side="bottom", pady=(12, 0))
        RoundedButton(footer, t("cert.export"), self._export_guide, variant="secondary", bg_outer=w.BG).pack(side="left")
        RoundedButton(footer, t("cert.copy"), self._copy_guide, variant="subtle", bg_outer=w.BG).pack(side="left", padx=8)
        RoundedButton(footer, t("cert.close"), self.destroy, variant="primary", bg_outer=w.BG).pack(side="right")

        self.content_wrap = tk.Frame(root, bg=w.BG)
        self.content_wrap.pack(fill="both", expand=True)

        self.steps_panel = RoundedCard(
            self.content_wrap, bg_outer=w.BG, fill=w.SURFACE, outline=w.BORDER, radius=14, padx=14, pady=12, expand_height=True
        )
        txt_wrap = tk.Frame(self.steps_panel.body, bg=w.SURFACE)
        txt_wrap.pack(fill="both", expand=True)

        txt = tk.Text(
            txt_wrap, wrap="word", font=(f, 9), bg=w.SURFACE, fg=w.TEXT, relief="flat", padx=6, pady=4, height=10, highlightthickness=0, bd=0
        )
        txt_sb = ModernScrollbar(txt_wrap, txt.yview, bg=w.SURFACE, width=8)
        txt.configure(yscrollcommand=txt_sb.set)
        txt.pack(side="left", fill="both", expand=True)
        txt_sb.pack(side="right", fill="y", padx=(4, 0))

        for title, desc in MOK_STEPS_ZH:
            txt.insert("end", f"{title}\n", "title")
            txt.insert("end", f"{desc}\n\n", "body")
        txt.insert("end", f"{ALTERNATIVE_TIP_ZH}\n", "tip")
        txt.tag_configure("title", font=(f, 10, "bold"), foreground=w.ACCENT)
        txt.tag_configure("body", font=(f, 9), foreground=w.TEXT)
        txt.tag_configure("tip", font=(f, 9), foreground=w.TEXT_SECONDARY)
        txt.configure(state="disabled")

        self.keys_panel = RoundedCard(
            self.content_wrap, bg_outer=w.BG, fill=w.SURFACE, outline=w.BORDER, radius=14, padx=14, pady=12, expand_height=True
        )
        scroll_keys = ScrollableFrame(self.keys_panel.body, bg=w.SURFACE)
        scroll_keys.pack(fill="both", expand=True)
        for idx, (brand, keys, tip) in enumerate(BIOS_HOTKEYS):
            row_bg = w.SURFACE_ALT if idx % 2 == 0 else w.SURFACE
            row = tk.Frame(scroll_keys.inner, bg=row_bg, padx=10, pady=8)
            row.pack(fill="x", pady=2)
            tk.Label(row, text=brand, bg=row_bg, fg=w.TEXT, font=(f, 9, "bold"), width=18, anchor="w").pack(side="left")
            tk.Label(row, text=keys, bg=row_bg, fg=w.ACCENT, font=(f, 9), width=32, anchor="w").pack(side="left")
            tk.Label(row, text=tip, bg=row_bg, fg=w.TEXT_SECONDARY, font=(f, 8), anchor="w").pack(side="left", fill="x", expand=True)

        self.steps_panel.pack(fill="both", expand=True)
        _auto_fit_dialog(self, 760, 620, min_w=640, min_h=500)

    def _switch_tab(self, tab: str) -> None:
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
        messagebox.showinfo(t("cert.copy"), "Copied to clipboard.", parent=self)

    def _export_guide(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self,
            title=t("cert.export"),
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
        messagebox.showinfo(t("cert.export"), f"{path}", parent=self)


class SettingsDialog(tk.Toplevel):
    """Unified Settings modal: UI mode, Theme (Auto/Light/Dark), Language, Run mode, Directories, Reset."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        ui_mode: str,
        theme_mode: str,
        language: str,
        demo_mode: bool,
        dry_run: bool,
        image_dir: str,
        output_dir: str,
        on_apply: Callable[[str, str, str, bool, bool, str, str], None],
        on_reset: Callable[[], dict],
    ) -> None:
        super().__init__(parent)
        self.title(t("settings.title"))
        self.configure(bg=w.BG)
        self.transient(parent)
        self.grab_set()
        self._on_apply = on_apply
        self._on_reset = on_reset

        f = pick_font()
        self.ui_mode_var = tk.StringVar(value=ui_mode)
        self.theme_var = tk.StringVar(value=theme_mode)
        self.lang_choices = available_languages()
        self._code_to_name = dict(self.lang_choices)
        self._name_to_code = {name: code for code, name in self.lang_choices}
        self.lang_name_var = tk.StringVar(value=self._code_to_name.get(language, self.lang_choices[0][1]))
        self.run_mode_var = tk.StringVar(value="demo" if demo_mode else ("dry_run" if dry_run else "real"))
        self.img_dir_var = tk.StringVar(value=image_dir)
        self.out_dir_var = tk.StringVar(value=output_dir)

        root = tk.Frame(self, bg=w.BG, padx=22, pady=18)
        root.pack(fill="both", expand=True)

        tk.Label(root, text=t("settings.heading"), bg=w.BG, fg=w.TEXT, font=(f, 14, "bold")).pack(anchor="w", pady=(0, 12))

        footer = tk.Frame(root, bg=w.BG)
        footer.pack(fill="x", side="bottom", pady=(12, 0))
        RoundedButton(footer, t("settings.reset"), self._reset_defaults, variant="danger", bg_outer=w.BG, padx=12, pady=7).pack(side="left")
        RoundedButton(footer, t("settings.save"), self._apply_and_close, variant="primary", bg_outer=w.BG, padx=16, pady=7, bold=True).pack(side="right")
        RoundedButton(footer, t("settings.cancel"), self.destroy, variant="secondary", bg_outer=w.BG, padx=14, pady=7).pack(side="right", padx=(0, 8))

        scroll_body = ScrollableFrame(root, bg=w.BG)
        scroll_body.pack(fill="both", expand=True)
        body = scroll_body.inner

        # Card 1: Interface mode
        c1 = RoundedCard(body, bg_outer=w.BG, fill=w.SURFACE, outline=w.BORDER, radius=14, padx=16, pady=12)
        c1.pack(fill="x", pady=(0, 10))
        tk.Label(c1.body, text=t("settings.ui_mode"), bg=w.SURFACE, fg=w.TEXT, font=(f, 10, "bold")).pack(anchor="w", pady=(0, 8))

        m_row = tk.Frame(c1.body, bg=w.SURFACE)
        m_row.pack(fill="x")
        for val, title_k, desc_k in [
            ("easy", "settings.easy_title", "settings.easy_desc"),
            ("advanced", "settings.adv_title", "settings.adv_desc"),
        ]:
            box = tk.Frame(m_row, bg=w.SURFACE_ALT, padx=12, pady=8)
            box.pack(side="left", fill="x", expand=True, padx=(0 if val == "easy" else 8, 0))
            tk.Radiobutton(
                box,
                text=t(title_k),
                variable=self.ui_mode_var,
                value=val,
                bg=w.SURFACE_ALT,
                fg=w.TEXT,
                selectcolor=w.SURFACE,
                activebackground=w.SURFACE_ALT,
                activeforeground=w.TEXT,
                font=(f, 9, "bold"),
            ).pack(anchor="w")
            tk.Label(box, text=t(desc_k), bg=w.SURFACE_ALT, fg=w.TEXT_SECONDARY, font=(f, 8)).pack(anchor="w", padx=(20, 0))

        # Card 2: Appearance (Theme + Language)
        c_app = RoundedCard(body, bg_outer=w.BG, fill=w.SURFACE, outline=w.BORDER, radius=14, padx=16, pady=12)
        c_app.pack(fill="x", pady=(0, 10))
        tk.Label(c_app.body, text=t("settings.appearance"), bg=w.SURFACE, fg=w.TEXT, font=(f, 10, "bold")).pack(anchor="w", pady=(0, 8))

        t_row = tk.Frame(c_app.body, bg=w.SURFACE)
        t_row.pack(fill="x", pady=(0, 6))
        tk.Label(t_row, text=t("settings.theme"), bg=w.SURFACE, fg=w.TEXT_SECONDARY, font=(f, 9), width=13, anchor="w").pack(side="left")
        for val, lbl_k in [("auto", "settings.theme_auto"), ("light", "settings.theme_light"), ("dark", "settings.theme_dark")]:
            tk.Radiobutton(
                t_row,
                text=t(lbl_k),
                variable=self.theme_var,
                value=val,
                bg=w.SURFACE,
                fg=w.TEXT,
                selectcolor=w.SURFACE_ALT,
                activebackground=w.SURFACE,
                activeforeground=w.TEXT,
                font=(f, 9),
            ).pack(side="left", padx=(0, 12))

        l_row = tk.Frame(c_app.body, bg=w.SURFACE)
        l_row.pack(fill="x")
        tk.Label(l_row, text=t("settings.language"), bg=w.SURFACE, fg=w.TEXT_SECONDARY, font=(f, 9), width=13, anchor="w").pack(side="left")
        ttk.Combobox(
            l_row,
            textvariable=self.lang_name_var,
            values=[name for _code, name in self.lang_choices],
            state="readonly",
            style="Minimal.TCombobox",
            width=20,
        ).pack(side="left")

        # Card 3: Execution / Demo mode
        c2 = RoundedCard(body, bg_outer=w.BG, fill=w.SURFACE, outline=w.BORDER, radius=14, padx=16, pady=12)
        c2.pack(fill="x", pady=(0, 10))
        rhead = tk.Frame(c2.body, bg=w.SURFACE)
        rhead.pack(fill="x", pady=(0, 6))
        tk.Label(rhead, text=t("settings.run_mode"), bg=w.SURFACE, fg=w.TEXT, font=(f, 10, "bold")).pack(side="left")
        RoundedPill(rhead, t("settings.safe_pill"), bg_outer=w.SURFACE, fill=w.ACCENT_SOFT, fg=w.ACCENT, outline=w.ACCENT_BORDER).pack(
            side="right"
        )

        for val, lbl_k in [
            ("real", "settings.run_real"),
            ("demo", "settings.run_demo"),
            ("dry_run", "settings.run_dry"),
        ]:
            tk.Radiobutton(
                c2.body,
                text=t(lbl_k),
                variable=self.run_mode_var,
                value=val,
                bg=w.SURFACE,
                fg=w.TEXT,
                selectcolor=w.SURFACE_ALT,
                activebackground=w.SURFACE,
                activeforeground=w.TEXT,
                font=(f, 9),
            ).pack(anchor="w", pady=2)

        # Card 4: Unified paths
        c3 = RoundedCard(body, bg_outer=w.BG, fill=w.SURFACE, outline=w.BORDER, radius=14, padx=16, pady=12)
        c3.pack(fill="x", pady=(0, 4))
        tk.Label(c3.body, text=t("settings.paths"), bg=w.SURFACE, fg=w.TEXT, font=(f, 10, "bold")).pack(anchor="w", pady=(0, 8))

        for label_k, var, picker in [
            ("settings.img_dir", self.img_dir_var, self._pick_img_dir),
            ("settings.out_dir", self.out_dir_var, self._pick_out_dir),
        ]:
            row = tk.Frame(c3.body, bg=w.SURFACE)
            row.pack(fill="x", pady=4)
            tk.Label(row, text=t(label_k), bg=w.SURFACE, fg=w.TEXT_SECONDARY, font=(f, 9), width=13, anchor="w").pack(side="left")
            ent = tk.Entry(
                row,
                textvariable=var,
                font=(f, 9),
                bg=w.SURFACE_ALT,
                fg=w.TEXT,
                insertbackground=w.TEXT,
                relief="flat",
                highlightthickness=1,
                highlightbackground=w.BORDER,
            )
            ent.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=4)
            RoundedButton(row, t("settings.browse"), picker, variant="subtle", bg_outer=w.SURFACE, padx=10, pady=4, font_size=8).pack(
                side="right"
            )

        self.update_idletasks()
        cards_h = body.winfo_reqheight()
        _auto_fit_dialog(self, 620, min(690, max(580, cards_h + 150)), min_w=540, min_h=480)

    def _pick_img_dir(self) -> None:
        d = filedialog.askdirectory(parent=self, initialdir=self.img_dir_var.get())
        if d:
            self.img_dir_var.set(d)

    def _pick_out_dir(self) -> None:
        d = filedialog.askdirectory(parent=self, initialdir=self.out_dir_var.get())
        if d:
            self.out_dir_var.set(d)

    def _reset_defaults(self) -> None:
        if not messagebox.askyesno(t("settings.reset"), "Reset all settings to defaults?", parent=self):
            return
        defaults = self._on_reset()
        self.destroy()
        _ = defaults

    def _apply_and_close(self) -> None:
        rm = self.run_mode_var.get()
        demo = rm == "demo"
        dry = rm in {"demo", "dry_run"}
        lang_code = self._name_to_code.get(self.lang_name_var.get(), "zh_CN")
        self._on_apply(
            self.ui_mode_var.get(),
            self.theme_var.get(),
            lang_code,
            demo,
            dry,
            self.img_dir_var.get().strip(),
            self.out_dir_var.get().strip(),
        )
        self.destroy()
