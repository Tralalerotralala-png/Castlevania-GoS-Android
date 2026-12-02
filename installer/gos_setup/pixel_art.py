"""Original procedural 16-bit gothic pixel-art sprites and widgets for GoSSetup.

All artwork is generated in pure Python via tk.PhotoImage and tk.Canvas with
zero external image assets or third-party graphics dependencies.
"""
from __future__ import annotations

import ctypes
import sys
from typing import Any, Callable

# Retro 16-bit Gothic Castle Palette
BG = "#0B0914"
SKY = "#090712"
PANEL = "#171326"
PANEL_DARK = "#100D1B"
PANEL_HOVER = "#23111B"
INK = "#06050B"
STONE_HI = "#4B4166"
STONE_SH = "#26203A"
MORTAR = "#120E1F"

GOLD = "#D4A843"
GOLD_BRIGHT = "#F3D37A"
GOLD_DARK = "#8A6621"

TEXT = "#F4ECD8"
MUTED = "#A89EC0"
SUBTLE = "#6E6586"

CRIMSON = "#A61728"
CRIMSON_HOVER = "#C91E34"
CRIMSON_PRESS = "#7A101D"
CRIMSON_DARK = "#540B15"

FLAME = "#F59E0B"
FLAME_BRIGHT = "#FDE047"
EMERALD = "#22C55E"
EMERALD_DARK = "#14532D"
ERROR = "#EF4444"

DISABLED_BG = "#151222"
DISABLED_FG = "#57506D"

_DPI_INITIALIZED = False


def enable_windows_dpi_awareness() -> None:
    """Safely enable system DPI awareness on Windows so text and canvas stay crisp."""
    global _DPI_INITIALIZED
    if _DPI_INITIALIZED or sys.platform != "win32":
        return
    _DPI_INITIALIZED = True
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def build_sprite(master: Any, rows: tuple[str, ...], palette: dict[str, str], zoom: int = 2) -> Any:
    """Render an integer-scaled procedural tk.PhotoImage from an ASCII pixel grid."""
    import tkinter as tk

    height = len(rows)
    width = len(rows[0]) if rows else 0
    raw = tk.PhotoImage(master=master, width=width, height=height)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            color = palette.get(ch)
            if color:
                raw.put(color, to=(x, y))
    if zoom > 1:
        return raw.zoom(zoom, zoom)
    return raw


_SCONCE_PALETTE = {
    "K": INK,
    "I": STONE_HI,
    "S": STONE_SH,
    "W": TEXT,
    "C": "#D6CEBE",
    "O": FLAME,
    "Y": FLAME_BRIGHT,
    "R": CRIMSON_HOVER,
    "G": GOLD,
}

_SCONCE_FRAME_0 = (
    "...Y....",
    "..OYO...",
    "..RYY...",
    "..OYO...",
    "...R....",
    "..KWWK..",
    "..KWWK..",
    "..KCWK..",
    "..KCCK..",
    "..KGGK..",
    ".KIIIIK.",
    ".KISSSK.",
    "..KSSK..",
    "..KIK...",
    "..KIK...",
    "...K....",
)

_SCONCE_FRAME_1 = (
    "..Y.....",
    "..OYO...",
    ".RYYO...",
    "..OYO...",
    "...R....",
    "..KWWK..",
    "..KWWK..",
    "..KWCK..",
    "..KCCK..",
    "..KGGK..",
    ".KIIIIK.",
    ".KISSSK.",
    "..KSSK..",
    "..KIK...",
    "..KIK...",
    "...K....",
)


def make_sconce_frames(master: Any, zoom: int = 3) -> tuple[Any, Any]:
    """Return 2 frames of an original 8x16 iron wall sconce with flickering flame."""
    return (
        build_sprite(master, _SCONCE_FRAME_0, _SCONCE_PALETTE, zoom=zoom),
        build_sprite(master, _SCONCE_FRAME_1, _SCONCE_PALETTE, zoom=zoom),
    )


_GRIMOIRE_PALETTE = {
    "K": INK,
    "R": CRIMSON,
    "B": CRIMSON_HOVER,
    "D": CRIMSON_DARK,
    "G": GOLD,
    "L": GOLD_BRIGHT,
    "P": TEXT,
    "S": "#C7BCA6",
    "Y": FLAME_BRIGHT,
    "O": FLAME,
}

_GRIMOIRE_ROWS = (
    "....KKKKKKKKKK..",
    "...KGGLLLLLLGGK.",
    "..KGBBBBBBBBBGK.",
    "..KGDRRRRRRRDGK.",
    ".KKGDRRGGGGDRGK.",
    ".KPKDRGYYYYGRDK.",
    ".KSKDRGYOOYGRDK.",
    ".KPKDRGYYYYGRDK.",
    ".KSKDRRGGGGDRDK.",
    ".KPKDRRRRRRRRDK.",
    ".KSKDRRBLLBRRDK.",
    ".KPKDRRRRRRRRDK.",
    "..KSDDDDDDDDDGK.",
    "..KGGLLLLLLLLGK.",
    "...KPPPPPPPPPK..",
    "...KKKKKKKKKK...",
)


def make_grimoire_sprite(master: Any, zoom: int = 3) -> Any:
    """Return an original 16x16 crimson-and-gold Grimoire tome sprite."""
    return build_sprite(master, _GRIMOIRE_ROWS, _GRIMOIRE_PALETTE, zoom=zoom)


_ICON_PALETTE = {
    "K": INK,
    "G": GOLD,
    "L": GOLD_BRIGHT,
    "R": CRIMSON_HOVER,
    "S": STONE_HI,
    "D": STONE_SH,
    "E": EMERALD,
    "P": TEXT,
    "Y": FLAME_BRIGHT,
}

_STAGE_ICON_ROWS = {
    "check": (
        ".KKKKKKKK.",
        ".KGGGGGGK.",
        ".KRRRRRRK.",
        ".KRRLLRRK.",
        ".KRRLLRRK.",
        ".KRRRRRRK.",
        ".KGGGGGGK.",
        ".KPPPPPPK.",
        ".KKKKKKKK.",
        "..........",
    ),
    "build": (
        "....KK....",
        "...KLLK...",
        "..KLYYLK..",
        ".KLYGGYLK.",
        ".KGGGGGGK.",
        "..KGRRGK..",
        "..KDDDDK..",
        ".KSSSSSSK.",
        ".KKKKKKKK.",
        "..........",
    ),
    "install": (
        "..KKKKKK..",
        ".KSSSSSSK.",
        ".KSPPPPSK.",
        ".KSPGGPSK.",
        ".KSPPPPSK.",
        ".KSSSSSSK.",
        ".KSDDDDSK.",
        ".KSSGGSSK.",
        "..KKKKKK..",
        "..........",
    ),
    "done": (
        "..........",
        ".......KK.",
        "......KEK.",
        ".....KEEK.",
        ".KK.KEEK..",
        "KEKKEEK...",
        ".KEEEK....",
        "..KEK.....",
        "...K......",
        "..........",
    ),
}


def make_stage_icons(master: Any, zoom: int = 2) -> dict[str, Any]:
    """Return original 10x10 stage HUD pixel icons."""
    return {
        key: build_sprite(master, rows, _ICON_PALETTE, zoom=zoom)
        for key, rows in _STAGE_ICON_ROWS.items()
    }


_CASTLE_ICON_ROWS = (
    ".KK..KK..KK..KK.",
    ".KS..KS..KS..KS.",
    ".KSSSSK..KSSSSK.",
    ".KSDDDKKKKDDDSK.",
    ".KSDDDDDDDDDDSK.",
    ".KSDGYYGGYYGDSK.",
    ".KSDDDDDDDDDDSK.",
    ".KSDDKKKKKKDDSK.",
    ".KSDKRRRRRRKDSK.",
    ".KSDKRRRRRRKDSK.",
    ".KSDKRRLLRRKDSK.",
    ".KSDKRRLLRRKDSK.",
    ".KSDKRRRRRRKDSK.",
    ".KSDKRRRRRRKDSK.",
    ".KGGKKKKKKKKGGK.",
    ".KKKKKKKKKKKKKK.",
)


def make_app_icon(master: Any, zoom: int = 2) -> Any:
    """Return an original 16x16 gothic castle tower icon for window chrome."""
    return build_sprite(master, _CASTLE_ICON_ROWS, _ICON_PALETTE, zoom=zoom)


class VitalityProgressBar:
    """Castlevania-inspired segmented vitality bar built on tk.Canvas."""

    def __init__(self, master: Any, height: int = 24) -> None:
        import tkinter as tk

        self.canvas = tk.Canvas(
            master,
            height=height,
            bg=PANEL_DARK,
            highlightthickness=0,
            bd=0,
        )
        self._height = height
        self._mode = "determinate"
        self._value = 0.0
        self._maximum = 100.0
        self._running = False
        self._pulse_pos = 0
        self._after_id: str | None = None
        self._error = False
        self.canvas.bind("<Configure>", lambda _e: self._draw())
        self.canvas.bind("<Destroy>", lambda _e: self._cancel_timer())

    def pack(self, **kwargs: Any) -> None:
        self.canvas.pack(**kwargs)

    def grid(self, **kwargs: Any) -> None:
        self.canvas.grid(**kwargs)

    def set_error(self, is_error: bool) -> None:
        self._error = bool(is_error)
        self._draw()

    def configure(self, **kwargs: Any) -> None:
        if "mode" in kwargs:
            self._mode = str(kwargs["mode"])
        if "maximum" in kwargs:
            self._maximum = max(1.0, float(kwargs["maximum"]))
        if "value" in kwargs:
            self._value = max(0.0, min(self._maximum, float(kwargs["value"])))
            if self._value > 0:
                self._error = False
        self._draw()

    def start(self, interval: int = 12) -> None:
        self._error = False
        self._mode = "indeterminate"
        if self._running:
            return
        self._running = True
        delay = max(45, min(120, int(interval) * 5))
        self._tick(delay)

    def stop(self) -> None:
        self._running = False
        self._cancel_timer()
        try:
            if self.canvas.winfo_exists():
                self._draw()
        except Exception:
            pass

    def _cancel_timer(self) -> None:
        self._running = False
        if self._after_id is not None:
            try:
                self.canvas.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def _tick(self, delay: int) -> None:
        if not self._running:
            return
        self._pulse_pos = (self._pulse_pos + 1) % 24
        self._draw()
        try:
            self._after_id = self.canvas.after(delay, self._tick, delay)
        except Exception:
            self._running = False
            self._after_id = None

    def _draw(self) -> None:
        c = self.canvas
        try:
            if not c.winfo_exists():
                return
            w = max(c.winfo_width(), 120)
        except Exception:
            return
        h = self._height
        c.delete("all")

        # Double-bevel gothic gauge frame with antique gold endcaps
        c.create_rectangle(0, 0, w - 1, h - 1, fill=PANEL_DARK, outline=INK)
        c.create_rectangle(1, 1, w - 2, h - 2, outline=STONE_SH)
        c.create_line(1, 1, w - 2, 1, fill=STONE_HI)
        c.create_line(1, 1, 1, h - 2, fill=STONE_HI)
        c.create_rectangle(3, 3, w - 4, h - 4, fill=SKY, outline=INK)

        # Gold corner rivets
        for rx in (2, w - 5):
            for ry in (2, h - 5):
                c.create_rectangle(rx, ry, rx + 2, ry + 2, fill=GOLD, outline="")

        inner_x0 = 7
        inner_x1 = w - 8
        inner_w = max(inner_x1 - inner_x0, 20)
        seg_w = 6
        gap = 3
        step = seg_w + gap
        total_segs = max(1, (inner_w + gap) // step)

        if self._mode == "indeterminate" and self._running:
            band = max(3, total_segs // 5)
            head = int((self._pulse_pos / 24.0) * (total_segs + band)) - band
            for idx in range(total_segs):
                x0 = inner_x0 + idx * step
                x1 = min(inner_x1, x0 + seg_w)
                dist = idx - head
                if 0 <= dist < band:
                    color = FLAME_BRIGHT if dist == band - 1 else (FLAME if dist >= band - 2 else CRIMSON_HOVER)
                    top_hi = GOLD_BRIGHT
                else:
                    color = PANEL
                    top_hi = STONE_SH
                c.create_rectangle(x0, 6, x1, h - 7, fill=color, outline="")
                c.create_line(x0, 6, x1, 6, fill=top_hi)
            return

        ratio = max(0.0, min(1.0, self._value / self._maximum))
        filled_segs = int(round(ratio * total_segs))
        for idx in range(total_segs):
            x0 = inner_x0 + idx * step
            x1 = min(inner_x1, x0 + seg_w)
            if self._error and idx < max(2, total_segs // 4):
                fill_c = ERROR
                hi_c = "#FCA5A5"
            elif idx < filled_segs:
                if ratio >= 0.999:
                    fill_c = EMERALD
                    hi_c = "#86EFAC"
                else:
                    fill_c = FLAME if idx >= filled_segs - 2 and ratio < 1.0 else CRIMSON_HOVER
                    hi_c = FLAME_BRIGHT if fill_c == FLAME else "#F87171"
            else:
                fill_c = PANEL
                hi_c = STONE_SH
            c.create_rectangle(x0, 6, x1, h - 7, fill=fill_c, outline="")
            c.create_line(x0, 6, x1, 6, fill=hi_c)


class BeveledButton:
    """16-bit beveled button wrapped in an ink frame with clean disabled state."""

    def __init__(
        self,
        master: Any,
        text: str,
        command: Callable[[], Any],
        *,
        primary: bool = False,
        width: int | None = None,
    ) -> None:
        import tkinter as tk

        self._primary = primary
        self.frame = tk.Frame(master, bg=INK, padx=1, pady=1, bd=0)
        self._bevel = tk.Frame(
            self.frame,
            bg=GOLD if primary else STONE_HI,
            padx=1,
            pady=1,
            bd=0,
        )
        self._bevel.pack(fill="both", expand=True)

        bg_normal = CRIMSON if primary else PANEL
        bg_hover = CRIMSON_HOVER if primary else STONE_SH
        bg_press = CRIMSON_PRESS if primary else PANEL_DARK

        btn_kwargs: dict[str, Any] = {
            "text": text,
            "command": command,
            "bg": bg_normal,
            "fg": TEXT,
            "activebackground": bg_press,
            "activeforeground": GOLD_BRIGHT if primary else TEXT,
            "disabledforeground": DISABLED_FG,
            "relief": "flat",
            "bd": 0,
            "highlightthickness": 0,
            "padx": 14,
            "pady": 7,
            "cursor": "hand2",
            "font": ("Consolas", 10, "bold") if primary else ("Segoe UI", 9, "bold"),
        }
        if width is not None:
            btn_kwargs["width"] = width

        self._btn = tk.Button(self._bevel, **btn_kwargs)
        self._btn.pack(fill="both", expand=True)
        self._bg_normal = bg_normal
        self._bg_hover = bg_hover
        self._hovered = False

        self._btn.bind("<Enter>", self._on_enter)
        self._btn.bind("<Leave>", self._on_leave)

    def _on_enter(self, _event: Any = None) -> None:
        self._hovered = True
        self._refresh_colors()

    def _on_leave(self, _event: Any = None) -> None:
        self._hovered = False
        self._refresh_colors()

    def _refresh_colors(self) -> None:
        state = str(self._btn.cget("state"))
        if state == "disabled":
            self._btn.configure(bg=DISABLED_BG, cursor="arrow")
            self._bevel.configure(bg=STONE_SH)
        else:
            self._btn.configure(
                bg=self._bg_hover if self._hovered else self._bg_normal,
                cursor="hand2",
            )
            self._bevel.configure(bg=GOLD_BRIGHT if (self._primary and self._hovered) else (GOLD if self._primary else STONE_HI))

    def configure(self, **kwargs: Any) -> None:
        self._btn.configure(**kwargs)
        self._refresh_colors()

    config = configure

    def cget(self, key: str) -> Any:
        return self._btn.cget(key)

    def pack(self, **kwargs: Any) -> None:
        self.frame.pack(**kwargs)

    def grid(self, **kwargs: Any) -> None:
        self.frame.grid(**kwargs)
