"""Minimalist low-saturation palette and rounded-corner Tkinter widgets."""

from __future__ import annotations

import platform
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

# Low-saturation modern minimalist palette
BG = "#F6F7F9"
SURFACE = "#FFFFFF"
SURFACE_ALT = "#F1F3F6"
SURFACE_HOVER = "#E9EDF2"
BORDER = "#E2E6EC"
BORDER_ACTIVE = "#7D96B0"

ACCENT = "#4F6D8A"
ACCENT_HOVER = "#3F5973"
ACCENT_SOFT = "#EEF3F8"
ACCENT_BORDER = "#C8D5E3"

SUCCESS = "#3B7A57"
SUCCESS_BG = "#EEF5F1"
SUCCESS_BORDER = "#C6DEC9"

WARN = "#9A6B2F"
WARN_BG = "#FAF4EC"
WARN_BORDER = "#E7D6BE"

DANGER = "#A84A4A"
DANGER_BG = "#FAF0F0"
DANGER_BORDER = "#E6C9C9"

TEXT = "#1E293B"
TEXT_SECONDARY = "#64748B"
TEXT_MUTED = "#94A3B8"


def pick_font() -> str:
    sys_name = platform.system()
    if sys_name == "Windows":
        return "Microsoft YaHei UI"
    if sys_name == "Darwin":
        return "PingFang SC"
    return "DejaVu Sans"


def draw_rounded_rect(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    radius: float = 12,
    fill: str = SURFACE,
    outline: str = BORDER,
    width: int = 1,
) -> tuple[int, int]:
    """Draw a smooth rounded rectangle on a Canvas (fill + outline)."""
    r = max(2.0, min(radius, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    pts = [
        x1 + r, y1,
        x1 + r, y1,
        x2 - r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1 + r,
        x1, y1,
    ]
    poly_fill = canvas.create_polygon(pts, smooth=True, fill=fill, outline="")
    poly_outline = canvas.create_polygon(pts, smooth=True, fill="", outline=outline, width=width) if outline and width > 0 else 0
    return poly_fill, poly_outline


class RoundedCard(tk.Canvas):
    """Canvas-backed rounded container hosting an inner Frame (`self.body`)."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        bg_outer: str = BG,
        fill: str = SURFACE,
        outline: str = BORDER,
        border_width: int = 1,
        radius: int = 14,
        padx: int = 18,
        pady: int = 14,
    ) -> None:
        super().__init__(parent, bg=bg_outer, highlightthickness=0, bd=0)
        self._bg_outer = bg_outer
        self._fill = fill
        self._outline = outline
        self._border_width = border_width
        self._radius = radius
        self._padx = padx
        self._pady = pady

        self.body = tk.Frame(self, bg=fill)
        self._win_id = self.create_window(padx, pady, window=self.body, anchor="nw")
        self._shape_ids: tuple[int, int] = (0, 0)

        self.bind("<Configure>", self._on_configure)
        self.body.bind("<Configure>", self._on_body_configure)

    def set_style(self, *, fill: str | None = None, outline: str | None = None, border_width: int | None = None) -> None:
        if fill is not None:
            self._fill = fill
            self._recolor_children(self.body, fill)
        if outline is not None:
            self._outline = outline
        if border_width is not None:
            self._border_width = border_width
        self._redraw()

    def _recolor_children(self, widget: tk.Widget, color: str) -> None:
        try:
            if isinstance(widget, (tk.Frame, tk.Label, tk.Checkbutton, tk.Radiobutton)):
                widget.configure(bg=color)
        except tk.TclError:
            pass
        for child in widget.winfo_children():
            self._recolor_children(child, color)

    def _on_body_configure(self, _event=None) -> None:
        req_h = self.body.winfo_reqheight() + self._pady * 2
        if abs(self.winfo_reqheight() - req_h) > 1:
            self.configure(height=req_h)
        self._redraw()

    def _on_configure(self, event: tk.Event) -> None:
        inner_w = max(40, event.width - self._padx * 2)
        self.itemconfigure(self._win_id, width=inner_w)
        self._redraw()

    def _redraw(self) -> None:
        w = max(20, self.winfo_width() or self.winfo_reqwidth())
        h = max(20, self.winfo_height() or self.winfo_reqheight())
        for sid in self._shape_ids:
            if sid:
                self.delete(sid)
        self._shape_ids = draw_rounded_rect(
            self,
            1,
            1,
            w - 2,
            h - 2,
            radius=self._radius,
            fill=self._fill,
            outline=self._outline,
            width=self._border_width,
        )
        for sid in self._shape_ids:
            if sid:
                self.tag_lower(sid)


class RoundedButton(tk.Canvas):
    """Crisp pill/rounded button with hover & disabled states."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        command: Callable[[], None] | None = None,
        *,
        variant: str = "secondary",  # primary, secondary, subtle, danger
        bg_outer: str = BG,
        radius: int = 10,
        padx: int = 16,
        pady: int = 8,
        font_size: int = 9,
        bold: bool = False,
        width: int | None = None,
    ) -> None:
        self._text = text
        self._command = command
        self._variant = variant
        self._bg_outer = bg_outer
        self._radius = radius
        self._padx = padx
        self._pady = pady
        self._state = "normal"
        self._hovered = False
        self._font = (pick_font(), font_size, "bold" if bold else "normal")

        super().__init__(parent, bg=bg_outer, highlightthickness=0, bd=0, cursor="hand2")
        self._text_id = self.create_text(0, 0, text=text, font=self._font)
        bbox = self.bbox(self._text_id) or (0, 0, 60, 16)
        calc_w = width or (bbox[2] - bbox[0] + padx * 2)
        calc_h = (bbox[3] - bbox[1]) + pady * 2
        self.configure(width=calc_w, height=calc_h)
        self._shapes: tuple[int, int] = (0, 0)

        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)
        self._redraw()

    def configure_button(self, *, text: str | None = None, state: str | None = None, variant: str | None = None) -> None:
        if text is not None:
            self._text = text
            self.itemconfigure(self._text_id, text=text)
            bbox = self.bbox(self._text_id) or (0, 0, 60, 16)
            self.configure(width=max(self.winfo_reqwidth(), bbox[2] - bbox[0] + self._padx * 2))
        if state is not None:
            self._state = state
            self.configure(cursor="arrow" if state == "disabled" else "hand2")
        if variant is not None:
            self._variant = variant
        self._redraw()

    def _colors(self) -> tuple[str, str, str]:
        if self._state == "disabled":
            return "#E9ECEF", "#DCE1E8", TEXT_MUTED
        if self._variant == "primary":
            return (ACCENT_HOVER if self._hovered else ACCENT), "", "#FFFFFF"
        if self._variant == "danger":
            return ("#F5E4E4" if self._hovered else DANGER_BG), DANGER_BORDER, DANGER
        if self._variant == "subtle":
            return (SURFACE_HOVER if self._hovered else SURFACE_ALT), "", TEXT
        return (SURFACE_HOVER if self._hovered else SURFACE), BORDER, TEXT

    def _redraw(self) -> None:
        w = max(20, self.winfo_width() or self.winfo_reqwidth())
        h = max(20, self.winfo_height() or self.winfo_reqheight())
        for sid in self._shapes:
            if sid:
                self.delete(sid)
        fill, outline, fg = self._colors()
        self._shapes = draw_rounded_rect(
            self,
            1,
            1,
            w - 2,
            h - 2,
            radius=self._radius,
            fill=fill,
            outline=outline,
            width=1 if outline else 0,
        )
        self.itemconfigure(self._text_id, fill=fg)
        self.coords(self._text_id, w / 2, h / 2)
        self.tag_raise(self._text_id)

    def _on_enter(self, _e=None) -> None:
        if self._state != "disabled":
            self._hovered = True
            self._redraw()

    def _on_leave(self, _e=None) -> None:
        self._hovered = False
        self._redraw()

    def _on_click(self, _e=None) -> None:
        if self._state != "disabled" and self._command:
            self._command()


class RoundedPill(tk.Canvas):
    """Compact low-saturation status pill tag."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        *,
        bg_outer: str = SURFACE,
        fill: str = SURFACE_ALT,
        fg: str = TEXT_SECONDARY,
        outline: str = "",
        font_size: int = 8,
        padx: int = 9,
        pady: int = 3,
    ) -> None:
        super().__init__(parent, bg=bg_outer, highlightthickness=0, bd=0)
        self._fill = fill
        self._fg = fg
        self._outline = outline
        self._font = (pick_font(), font_size, "bold")
        self._text_id = self.create_text(0, 0, text=text, font=self._font, fill=fg)
        bbox = self.bbox(self._text_id) or (0, 0, 30, 14)
        w = bbox[2] - bbox[0] + padx * 2
        h = bbox[3] - bbox[1] + pady * 2
        self.configure(width=w, height=h)
        self._shapes = draw_rounded_rect(self, 1, 1, w - 2, h - 2, radius=h / 2, fill=fill, outline=outline, width=1 if outline else 0)
        self.coords(self._text_id, w / 2, h / 2)
        self.tag_raise(self._text_id)


class ScrollableFrame(tk.Frame):
    """Clean vertical scrollable frame without clunky borders."""

    def __init__(self, parent: tk.Misc, bg: str = SURFACE) -> None:
        super().__init__(parent, bg=bg)
        self._canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self._vsb = ttk.Scrollbar(self, orient="vertical", command=self._canvas.yview)
        self.inner = tk.Frame(self._canvas, bg=bg)
        self._win_id = self._canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self._canvas.configure(yscrollcommand=self._vsb.set)

        self._canvas.pack(side="left", fill="both", expand=True)
        self._vsb.pack(side="right", fill="y")

        self.inner.bind("<Configure>", lambda _e: self._canvas.configure(scrollregion=self._canvas.bbox("all")))
        self._canvas.bind("<Configure>", lambda e: self._canvas.itemconfigure(self._win_id, width=e.width))
        self.inner.bind("<Enter>", lambda _e: self._bind_wheel(True))
        self.inner.bind("<Leave>", lambda _e: self._bind_wheel(False))

    def _bind_wheel(self, bind: bool) -> None:
        if bind:
            self._canvas.bind_all("<MouseWheel>", self._on_wheel)
        else:
            self._canvas.unbind_all("<MouseWheel>")

    def _on_wheel(self, event: tk.Event) -> None:
        if self._canvas.winfo_exists():
            self._canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")


def setup_minimal_ttk_styles(root: tk.Misc) -> None:
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    f = pick_font()
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=TEXT, font=(f, 9))
    style.configure("TCheckbutton", background=SURFACE, foreground=TEXT, font=(f, 9))
    style.configure("TRadiobutton", background=SURFACE, foreground=TEXT, font=(f, 9))
    style.configure(
        "Minimal.TCombobox",
        fieldbackground=SURFACE,
        background=SURFACE_ALT,
        bordercolor=BORDER,
        arrowcolor=TEXT_SECONDARY,
        padding=(8, 5),
    )
    style.configure(
        "Minimal.Horizontal.TProgressbar",
        troughcolor=SURFACE_ALT,
        background=ACCENT,
        bordercolor=SURFACE_ALT,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
        thickness=8,
    )
