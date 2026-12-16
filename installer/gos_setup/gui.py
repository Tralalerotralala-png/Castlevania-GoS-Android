"""Desktop setup UI. All controller work runs off Tk's event thread."""
from __future__ import annotations

import json
from pathlib import Path
import queue
import sys
import threading
from typing import Any, Callable

from .gui_state import INSTALLER_VERSION, ViewState
from .pixel_art import (
    BG,
    CRIMSON_HOVER,
    DISABLED_BG,
    DISABLED_FG,
    EMERALD,
    ERROR,
    FLAME,
    GOLD,
    GOLD_BRIGHT,
    INK,
    MORTAR,
    MUTED,
    PANEL,
    PANEL_DARK,
    PANEL_HOVER,
    SKY,
    STONE_HI,
    STONE_SH,
    SUBTLE,
    TEXT,
    BeveledButton,
    VitalityProgressBar,
    enable_windows_dpi_awareness,
    make_app_icon,
    make_grimoire_sprite,
    make_sconce_frames,
    make_stage_icons,
)


class SetupWindow:
    def __init__(
        self,
        root: Any,
        app_root: Path,
        controller_factory: Callable[..., Any] | None = None,
        *,
        enable_animations: bool = True,
    ):
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk

        if controller_factory is None:
            from .controller import SetupController

            controller_factory = SetupController
        self.tk, self.ttk = tk, ttk
        self.filedialog, self.messagebox = filedialog, messagebox
        self.root = root
        self.app_root = app_root
        self.events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.controller = controller_factory(app_root=app_root, event=self._controller_event)
        self.state = ViewState(output=Path.home() / "Downloads" / "GoSRecomp")
        self._closing = False
        self._cancel_requested = False
        self._worker: threading.Thread | None = None
        self._device_options: list[dict[str, Any]] = []
        self._progress_running = False
        self._enable_animations = enable_animations
        self._poll_id: str | None = None
        self._flicker_id: str | None = None
        self._sconce_frame = 0
        self._drop_hover = False
        self._drop_drag = False

        root.title(f"GoSRecomp · Android Setup · Builder v{INSTALLER_VERSION}")
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Destroy>", self._on_destroy, add="+")

        # Keep procedural sprites referenced on self so Tk never GCs them.
        self._app_icon = None
        try:
            self._app_icon = make_app_icon(root, zoom=2)
            root.iconphoto(True, self._app_icon)
        except Exception:
            self._app_icon = None

        self._sconce_frames = make_sconce_frames(root, zoom=3)
        self._grimoire_sprite = make_grimoire_sprite(root, zoom=3)
        self._stage_icons = make_stage_icons(root, zoom=2)

        self._configure_ttk_styles(root, ttk)

        viewport = tk.Frame(root, bg=BG, bd=0, highlightthickness=0)
        viewport.pack(fill="both", expand=True)
        self._scroll = tk.Canvas(viewport, bg=BG, highlightthickness=0, bd=0)
        scrollbar = ttk.Scrollbar(viewport, orient="vertical", command=self._scroll.yview, style="Gothic.Vertical.TScrollbar")
        scrollbar.pack(side="right", fill="y")
        self._scroll.pack(side="left", fill="both", expand=True)
        self._scroll.configure(yscrollcommand=scrollbar.set)

        self._outer = tk.Frame(self._scroll, bg=BG, padx=22, pady=18, bd=0)
        self._content_id = self._scroll.create_window((0, 0), window=self._outer, anchor="nw")
        self._outer.bind("<Configure>", lambda _e: self._scroll.configure(scrollregion=self._scroll.bbox("all")))
        self._scroll.bind("<Configure>", lambda event: self._scroll.itemconfigure(self._content_id, width=event.width))
        root.bind_all("<MouseWheel>", self._on_mousewheel)

        # 1. Castle Battlement Header
        self.header_canvas = tk.Canvas(self._outer, height=92, bg=SKY, highlightthickness=0, bd=0)
        self.header_canvas.pack(fill="x", pady=(0, 12))
        self.header_canvas.bind("<Configure>", self._paint_header)

        # Keep the builder identity inside the client area so screenshots and
        # support reports remain attributable even when the OS title bar is
        # cropped or hidden by a window capture tool.
        self.version_badge = tk.Label(
            self._outer,
            text=f"BUILDER VERSION  {INSTALLER_VERSION}",
            bg=BG,
            fg=GOLD_BRIGHT,
            font=("Consolas", 9, "bold"),
            anchor="e",
        )
        self.version_badge.pack(fill="x", pady=(0, 8))

        # 2. Classic Castlevania Top-HUD Step Bar
        hud_bar = tk.Frame(self._outer, bg=BG, bd=0)
        hud_bar.pack(fill="x", pady=(0, 12))
        for col in range(3):
            hud_bar.columnconfigure(col, weight=1, uniform="hud")
        self._stage_cards: list[dict[str, Any]] = []
        stage_defs = [
            ("STAGE 1 · CHECK IPA", "check"),
            ("STAGE 2 · BUILD APK", "build"),
            ("STAGE 3 · INSTALL", "install"),
        ]
        for idx, (label_text, icon_key) in enumerate(stage_defs):
            outer_box = tk.Frame(hud_bar, bg=INK, padx=1, pady=1)
            outer_box.grid(row=0, column=idx, sticky="ew", padx=(0 if idx == 0 else 6, 0))
            border_box = tk.Frame(outer_box, bg=STONE_SH, padx=1, pady=1)
            border_box.pack(fill="both", expand=True)
            inner = tk.Frame(border_box, bg=PANEL_DARK, padx=8, pady=6)
            inner.pack(fill="both", expand=True)
            icon_lbl = tk.Label(inner, image=self._stage_icons[icon_key], bg=PANEL_DARK, bd=0)
            icon_lbl.pack(side="left", padx=(0, 7))
            text_lbl = tk.Label(
                inner,
                text=label_text,
                bg=PANEL_DARK,
                fg=MUTED,
                font=("Consolas", 9, "bold"),
                anchor="w",
            )
            text_lbl.pack(side="left", fill="x", expand=True)
            dot_lbl = tk.Label(inner, text="◆", bg=PANEL_DARK, fg=SUBTLE, font=("Consolas", 9, "bold"))
            dot_lbl.pack(side="right")
            self._stage_cards.append({
                "border": border_box,
                "inner": inner,
                "icon": icon_lbl,
                "icon_key": icon_key,
                "text": text_lbl,
                "dot": dot_lbl,
            })

        # 3. Pixel-Framed Grimoire Altar Drop Zone
        self.drop = tk.Canvas(self._outer, height=136, bg=PANEL, highlightthickness=0, bd=0, cursor="hand2")
        self.drop.pack(fill="x", pady=(0, 12))
        self.drop.bind("<Configure>", self._paint_drop)
        self.drop.bind("<Button-1>", lambda _e: self.choose_image())
        self.drop.bind("<Return>", lambda _e: self.choose_image())
        self.drop.bind("<Enter>", lambda _e: self._set_drop_visual(hover=True))
        self.drop.bind("<Leave>", lambda _e: self._set_drop_visual(hover=False))
        self.drop.configure(takefocus=True)
        from tkinterdnd2 import DND_FILES

        self.drop.drop_target_register(DND_FILES)
        self.drop.dnd_bind("<<Drop>>", self._drop_file)
        self.drop.dnd_bind("<<DropEnter>>", lambda _e: self._set_drop_visual(drag=True))
        self.drop.dnd_bind("<<DropLeave>>", lambda _e: self._set_drop_visual(drag=False))

        # 4. Aligned 2-Column Path Form Grid
        form = tk.Frame(self._outer, bg=BG, bd=0)
        form.pack(fill="x", pady=(0, 6))
        form.columnconfigure(0, minsize=92)
        form.columnconfigure(1, weight=1)
        form.columnconfigure(2, minsize=108)

        tk.Label(
            form,
            text="GAME IPA",
            bg=BG,
            fg=GOLD_BRIGHT,
            font=("Consolas", 9, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.image_text = tk.StringVar(value="No game file selected")
        self.image_entry = self._make_entry(form, self.image_text)
        self.image_entry.grid(row=0, column=1, sticky="ew", padx=(0, 10), pady=(0, 8))
        self.browse_button = BeveledButton(form, "Browse…", self.choose_image, width=10)
        self.browse_button.grid(row=0, column=2, sticky="ew", pady=(0, 8))

        tk.Label(
            form,
            text="OUTPUT",
            bg=BG,
            fg=GOLD_BRIGHT,
            font=("Consolas", 9, "bold"),
            anchor="w",
        ).grid(row=1, column=0, sticky="w")
        self.output_text = tk.StringVar(value=str(self.state.output))
        self.output_entry = self._make_entry(form, self.output_text)
        self.output_entry.grid(row=1, column=1, sticky="ew", padx=(0, 10))
        self.output_button = BeveledButton(form, "Change…", self.choose_output, width=10)
        self.output_button.grid(row=1, column=2, sticky="ew")

        self.skip_splash = tk.BooleanVar(value=False)
        self.skip_opening = tk.BooleanVar(value=False)
        movies = tk.Frame(self._outer, bg=BG)
        movies.pack(anchor="w", pady=(6, 0))
        style = dict(fg=GOLD, bg=BG, selectcolor=PANEL, activeforeground=GOLD_BRIGHT,
                     activebackground=BG, font=("Segoe UI", 10, "bold"))
        self.splash_box = tk.Checkbutton(movies, text="Skip Apple Arcade startup splash",
                                         variable=self.skip_splash, **style)
        self.opening_box = tk.Checkbutton(movies, text="Skip opening video",
                                          variable=self.skip_opening, **style)
        self.splash_box.pack(side="left")
        self.opening_box.pack(side="left", padx=(12, 0))
        tk.Label(self._outer, text="Replaces selected videos with a brief blank clip. Keeps all story movies.",
                 fg=MUTED, bg=BG, font=("Segoe UI", 9)).pack(anchor="w")

        # 5. Provider Hint + Action Buttons
        self.provider_text = tk.StringVar()
        tk.Label(
            self._outer,
            textvariable=self.provider_text,
            bg=BG,
            fg=MUTED,
            font=("Segoe UI", 9),
            wraplength=730,
            justify="left",
            anchor="w",
        ).pack(anchor="w", fill="x", pady=(6, 10))

        action_row = tk.Frame(self._outer, bg=BG, bd=0)
        action_row.pack(fill="x", pady=(0, 12))
        self.inspect_button = BeveledButton(action_row, "Check game file", self.inspect)
        self.inspect_button.pack(side="left")
        self.build_button = BeveledButton(action_row, "Prepare Android APK", self.build, primary=True)
        self.build_button.pack(side="left", padx=10)
        self.cancel_button = BeveledButton(action_row, "Cancel", self.cancel)
        self.cancel_button.pack(side="right")

        # 6. Castlevania Vitality-Bar Progress Gauge + Status Line
        self.progress = VitalityProgressBar(self._outer, height=24)
        self.progress.pack(fill="x")
        self.status_text = tk.StringVar(value="Choose a compatible iOS 1.4.2 IPA to begin.")
        self.status_label = tk.Label(
            self._outer,
            textvariable=self.status_text,
            bg=BG,
            fg=TEXT,
            font=("Segoe UI", 10),
            wraplength=730,
            justify="left",
            anchor="w",
        )
        self.status_label.pack(anchor="w", fill="x", pady=(8, 12))

        # 7. Classic RPG Dialog-Box Install Panel
        dlg_ink = tk.Frame(self._outer, bg=INK, padx=1, pady=1)
        dlg_ink.pack(fill="x", pady=(0, 12))
        dlg_gold = tk.Frame(dlg_ink, bg=GOLD, padx=1, pady=1)
        dlg_gold.pack(fill="both", expand=True)
        dlg_inner = tk.Frame(dlg_gold, bg=PANEL, padx=14, pady=10)
        dlg_inner.pack(fill="both", expand=True)

        hdr_row = tk.Frame(dlg_inner, bg=PANEL)
        hdr_row.pack(fill="x", pady=(0, 8))
        tk.Label(
            hdr_row,
            text="◆ OPTIONAL · SELECT A PHONE BEFORE BUILDING TO TEST ES 3.1 TEXT",
            bg=PANEL,
            fg=GOLD_BRIGHT,
            font=("Consolas", 9, "bold"),
            anchor="w",
        ).pack(side="left")

        device_row = tk.Frame(dlg_inner, bg=PANEL)
        device_row.pack(fill="x")
        self.device_var = tk.StringVar(value="Connect a phone, then refresh")
        self.device_combo = ttk.Combobox(
            device_row,
            textvariable=self.device_var,
            state="readonly",
            width=24,
            style="Gothic.TCombobox",
        )
        self.device_combo.pack(side="left", fill="x", expand=True)
        self.device_combo.bind("<<ComboboxSelected>>", lambda _e: self._sync())
        self.refresh_button = BeveledButton(device_row, "Refresh", self.refresh_devices)
        self.refresh_button.pack(side="left", padx=8)
        self.install_button = BeveledButton(device_row, "Install", self.install)
        self.install_button.pack(side="right")
        self.backup_button = BeveledButton(device_row, "Back up", lambda: self.save_transfer(False))
        self.backup_button.pack(side="left")
        self.restore_button = BeveledButton(device_row, "Restore", lambda: self.save_transfer(True))
        self.restore_button.pack(side="left", padx=6)

        tk.Label(
            dlg_inner,
            text="Close the game before transferring saves. Restore requires confirmation on your device.",
            bg=PANEL,
            fg=MUTED,
            font=("Segoe UI", 9),
            wraplength=700,
            justify="left",
            anchor="w",
        ).pack(anchor="w", pady=(8, 0))

        # 8. Utility Bar & Unclipped Clean-Room Footer
        bottom = tk.Frame(self._outer, bg=BG)
        bottom.pack(fill="x", pady=(0, 10))
        self.advanced_button = BeveledButton(bottom, "Build provider…", self.choose_provider)
        self.advanced_button.pack(side="left")
        self.report_button = BeveledButton(bottom, "Copy support details", self.copy_report)
        self.report_button.pack(side="right")

        footer_bar = tk.Frame(self._outer, bg=PANEL_DARK, pady=7, padx=10)
        footer_bar.pack(fill="x")
        tk.Label(
            footer_bar,
            text="Files stay local on your PC · No telemetry, game assets, or saves included",
            bg=PANEL_DARK,
            fg=SUBTLE,
            font=("Consolas", 8, "bold"),
            anchor="center",
        ).pack(fill="x")

        self.refresh_capabilities()

        # Compute exact required height dynamically so bottom footer never clips at 100%-150% DPI.
        root.update_idletasks()
        req_w = max(800, self._outer.winfo_reqwidth() + 26)
        req_h = max(700, self._outer.winfo_reqheight() + 28)
        scr_w = max(800, root.winfo_screenwidth() - 60)
        scr_h = max(620, root.winfo_screenheight() - 80)
        init_w = min(req_w, scr_w)
        init_h = min(req_h, scr_h)
        root.geometry(f"{init_w}x{init_h}")
        root.minsize(min(780, scr_w), min(req_h, scr_h))

        self._poll_id = self.root.after(80, self._poll)
        if self._enable_animations:
            self._flicker_id = self.root.after(450, self._tick_sconce)

    def _configure_ttk_styles(self, root: Any, ttk: Any) -> None:
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 10))
        style.configure(
            "Gothic.TCombobox",
            fieldbackground=PANEL_DARK,
            background=STONE_SH,
            foreground=TEXT,
            arrowcolor=GOLD_BRIGHT,
            bordercolor=STONE_HI,
            darkcolor=INK,
            lightcolor=STONE_HI,
            padding=6,
        )
        style.map(
            "Gothic.TCombobox",
            fieldbackground=[("readonly", PANEL_DARK), ("disabled", DISABLED_BG)],
            foreground=[("readonly", TEXT), ("disabled", DISABLED_FG)],
            background=[("active", STONE_HI), ("disabled", DISABLED_BG)],
        )
        style.configure(
            "Gothic.Vertical.TScrollbar",
            background=STONE_SH,
            troughcolor=PANEL_DARK,
            bordercolor=INK,
            arrowcolor=GOLD,
        )
        root.option_add("*TCombobox*Listbox.background", PANEL_DARK)
        root.option_add("*TCombobox*Listbox.foreground", TEXT)
        root.option_add("*TCombobox*Listbox.selectBackground", CRIMSON_HOVER)
        root.option_add("*TCombobox*Listbox.selectForeground", TEXT)

    def _make_entry(self, parent: Any, var: Any) -> Any:
        tk = self.tk
        border = tk.Frame(parent, bg=STONE_SH, padx=1, pady=1)
        entry = tk.Entry(
            border,
            textvariable=var,
            state="readonly",
            readonlybackground=PANEL_DARK,
            bg=PANEL_DARK,
            fg=TEXT,
            disabledbackground=DISABLED_BG,
            disabledforeground=DISABLED_FG,
            relief="flat",
            bd=4,
            highlightthickness=1,
            highlightbackground=INK,
            highlightcolor=GOLD,
            font=("Consolas", 9),
        )
        entry.pack(fill="both", expand=True)
        # Expose widget border frame for grid while keeping entry reference clean.
        border._entry = entry
        return border

    def _on_mousewheel(self, event: Any) -> None:
        try:
            if self._scroll.winfo_exists():
                self._scroll.yview_scroll(-1 if event.delta > 0 else 1, "units")
        except Exception:
            pass

    def _on_destroy(self, event: Any) -> None:
        if event.widget is self.root:
            self._cancel_timers()

    def _cancel_timers(self) -> None:
        for attr in ("_poll_id", "_flicker_id"):
            tid = getattr(self, attr, None)
            if tid is not None:
                try:
                    self.root.after_cancel(tid)
                except Exception:
                    pass
                setattr(self, attr, None)
        if hasattr(self, "progress"):
            self.progress.stop()

    def _tick_sconce(self) -> None:
        if self._closing or not self._enable_animations:
            return
        self._sconce_frame = 1 - self._sconce_frame
        self._paint_header()
        try:
            self._flicker_id = self.root.after(450, self._tick_sconce)
        except Exception:
            self._flicker_id = None

    def _paint_header(self, _event: Any = None) -> None:
        c = self.header_canvas
        w = max(c.winfo_width(), 400)
        h = 92
        c.delete("all")

        # Midnight sky + castle stone battlement silhouettes
        c.create_rectangle(0, 0, w - 1, h - 1, fill=SKY, outline=INK)
        # Pixel stars & crescent moon
        for sx, sy in ((46, 18), (112, 12), (188, 24), (w - 190, 14), (w - 122, 22), (w - 58, 13)):
            if 0 < sx < w - 4:
                c.create_rectangle(sx, sy, sx + 2, sy + 2, fill=SUBTLE, outline="")
        mx = w - 88
        c.create_oval(mx, 10, mx + 16, 26, fill=GOLD_BRIGHT, outline="")
        c.create_oval(mx + 5, 8, mx + 20, 23, fill=SKY, outline="")

        # Lower castle stone parapet & pixel-stepped merlons
        c.create_rectangle(1, 24, w - 2, h - 2, fill=PANEL, outline="")
        merlon_w = 24
        gap_w = 14
        step = merlon_w + gap_w
        x = 8
        while x < w - 16:
            c.create_rectangle(x, 14, min(w - 6, x + merlon_w), 25, fill=PANEL, outline=INK)
            c.create_line(x + 1, 15, min(w - 7, x + merlon_w - 1), 15, fill=STONE_HI)
            x += step
        # Subtle stone mortar lines
        for my in (44, 66):
            c.create_line(2, my, w - 3, my, fill=MORTAR)
        # Outer double-bevel & antique gold bottom trim
        c.create_rectangle(1, 24, w - 2, h - 2, outline=STONE_HI)
        c.create_line(2, h - 3, w - 3, h - 3, fill=GOLD)
        c.create_line(2, h - 2, w - 3, h - 2, fill=INK)

        # Flanking animated burning wall sconces
        sconce = self._sconce_frames[self._sconce_frame]
        c.create_image(36, 56, image=sconce)
        c.create_image(w - 36, 56, image=sconce)

        # Title + HUD badge
        cx = w / 2
        c.create_text(cx + 2, 43, text="GoSRecomp", fill=INK, font=("Consolas", 22, "bold"))
        c.create_text(cx, 41, text="GoSRecomp", fill=TEXT, font=("Consolas", 22, "bold"))

        tag_w = 278
        c.create_rectangle(cx - tag_w / 2, 61, cx + tag_w / 2, 81, fill=PANEL_DARK, outline=GOLD)
        c.create_text(
            cx,
            71,
            text="ANDROID SETUP · iOS 1.4.2",
            fill=GOLD_BRIGHT,
            font=("Consolas", 9, "bold"),
        )

    def _set_drop_visual(self, *, hover: bool | None = None, drag: bool | None = None) -> None:
        if hover is not None:
            self._drop_hover = hover
        if drag is not None:
            self._drop_drag = drag
        self._paint_drop()

    def _paint_drop(self, _event: Any = None) -> None:
        c = self.drop
        w = max(c.winfo_width(), 240)
        h = 136
        c.delete("all")

        active = self._drop_hover or self._drop_drag
        bg_fill = PANEL_HOVER if active else PANEL
        outer_border = CRIMSON_HOVER if active else STONE_HI
        inner_dash = FLAME if active else GOLD

        # Stone-brick altar card + mortar lines
        c.create_rectangle(0, 0, w - 1, h - 1, fill=INK, outline=INK)
        c.create_rectangle(1, 1, w - 2, h - 2, fill=bg_fill, outline=outer_border)
        for my in (34, 68, 102):
            c.create_line(3, my, w - 4, my, fill=MORTAR)
        c.create_rectangle(8, 8, w - 9, h - 9, outline=inner_dash, dash=(6, 4))

        # Pixel-stepped antique gold corner brackets
        for cx, dx in ((3, 1), (w - 4, -1)):
            for cy, dy in ((3, 1), (h - 4, -1)):
                c.create_line(cx, cy, cx + dx * 14, cy, fill=GOLD_BRIGHT, width=2)
                c.create_line(cx, cy, cx, cy + dy * 14, fill=GOLD_BRIGHT, width=2)

        # Centered Grimoire tome sprite + text
        c.create_image(w / 2, 42, image=self._grimoire_sprite)
        c.create_text(
            w / 2,
            84,
            text="DROP YOUR iOS 1.4.2 IPA HERE",
            fill=GOLD_BRIGHT if active else TEXT,
            font=("Consolas", 11, "bold"),
        )
        c.create_text(
            w / 2,
            108,
            text="Compatible IPA · iOS 1.4.2 · Click anywhere in this pedestal to browse",
            fill=MUTED,
            font=("Segoe UI", 9),
        )

    def _refresh_stage_hud(self) -> None:
        if not hasattr(self, "_stage_cards"):
            return
        # Determine per-stage status: pending | active | done
        s1 = "done" if self.state.verified else ("active" if self.state.image is not None else "pending")
        if self.state.receipt is not None:
            s2 = "done"
        elif self.state.verified:
            s2 = "active"
        else:
            s2 = "pending"
        if self.state.last_operation == "install" and self.state.busy is None and not self.state.error_type:
            s3 = "done"
        elif self.state.receipt is not None:
            s3 = "active"
        else:
            s3 = "pending"

        for card, status in zip(self._stage_cards, (s1, s2, s3)):
            if status == "done":
                border, dot, fg, icon_key = EMERALD, EMERALD, TEXT, "done"
            elif status == "active":
                border, dot, fg, icon_key = GOLD, FLAME, GOLD_BRIGHT, card["icon_key"]
            else:
                border, dot, fg, icon_key = STONE_SH, SUBTLE, MUTED, card["icon_key"]
            card["border"].configure(bg=border)
            card["text"].configure(fg=fg)
            card["dot"].configure(fg=dot)
            card["icon"].configure(image=self._stage_icons[icon_key])

    def _set_status(self, message: str, *, kind: str = "normal") -> None:
        self.status_text.set(message)
        if hasattr(self, "status_label"):
            fg = TEXT if kind == "normal" else (EMERALD if kind == "ok" else ERROR)
            self.status_label.configure(fg=fg)
        if hasattr(self, "progress"):
            self.progress.set_error(kind == "error")

    def _drop_file(self, event: Any) -> str:
        self._set_drop_visual(drag=False)
        if self.state.busy:
            return "refuse_drop"
        paths = self.root.tk.splitlist(event.data)
        if len(paths) != 1:
            self._set_status("Drop one original game file at a time.", kind="error")
            return "refuse_drop"
        self.set_image(Path(paths[0]))
        return "copy"

    def set_image(self, path: Path) -> None:
        if self.state.busy:
            return
        self.state.select_image(path)
        self.image_text.set(str(path))
        self.progress.configure(mode="determinate", value=0)
        self._set_status("Game file selected. Check its version and contents before building.")
        self._sync()

    def choose_image(self) -> None:
        if self.state.busy:
            return
        selected = self.filedialog.askopenfilename(
            title="Select your original iOS 1.4.2 game image",
            filetypes=[("Original iOS game image", "*.ipa"), ("All files", "*.*")],
        )
        if selected:
            self.set_image(Path(selected))

    def choose_output(self) -> None:
        selected = self.filedialog.askdirectory(
            title="Choose where to save the APK",
            initialdir=str(self.state.output.parent),
        )
        if selected:
            self.state.output = Path(selected)
            self.output_text.set(selected)
            self._sync()

    def choose_provider(self) -> None:
        if self.state.busy:
            return
        selected = self.filedialog.askopenfilename(
            title="Select a trusted maintainer build provider",
            filetypes=[("Provider manifest", "*.json")],
        )
        if not selected:
            return
        if not self.messagebox.askokcancel(
            "Trusted build provider",
            "A build provider runs programs on your computer. Use a provider supplied by a maintainer you trust.\n\nContinue with this provider?",
            parent=self.root,
        ):
            return
        self.state.select_provider(Path(selected))
        self.refresh_capabilities()

    def refresh_capabilities(self) -> None:
        capabilities: dict[str, Any] = {}
        try:
            fn = getattr(self.controller, "capabilities", None)
            if callable(fn):
                capabilities = fn()
        except Exception:
            capabilities = {}
        self.state.install_available = capabilities.get("install_available") is True
        # Explicit maintainer providers receive full validation when build() starts.
        self.state.build_available = self.state.provider is not None or capabilities.get("build_available") is True
        if self.state.provider is not None:
            self.provider_text.set("Custom provider selected. Its identity and files will be checked before building.")
        elif self.state.build_available:
            self.provider_text.set("Build provider ready. All game preparation runs locally.")
        else:
            self.provider_text.set("This preview checks iOS 1.4.2 IPAs. APK creation requires a trusted local build provider manifest.")
        self._sync()

    def _controller_event(self, event: dict[str, Any]) -> None:
        self.events.put(("event", (self.state.generation, dict(event))))

    def _start(self, operation: str, work: Callable[[], Any]) -> None:
        try:
            token = self.state.begin(operation)
        except RuntimeError as exc:
            self._set_status(str(exc), kind="error")
            return
        self._cancel_requested = False
        self.progress.configure(mode="indeterminate", value=0)
        self.progress.start(12)
        self._progress_running = True
        self._set_status(
            {
                "inspect": "Checking the original game file…",
                "build": "Preparing your Android build…",
                "install": "Installing to the selected device…",
                "devices": "Looking for connected Android devices…",
                "backup": "Copying and verifying saves…",
                "restore": "Checking your backup and sending it for review…",
            }[operation]
        )
        self._sync()

        def run() -> None:
            try:
                value = work()
            except Exception as exc:
                self.events.put(("done", (token, operation, None, exc)))
            else:
                self.events.put(("done", (token, operation, value, None)))

        self._worker = threading.Thread(target=run, name="gos-setup-worker", daemon=False)
        self._worker.start()

    def inspect(self) -> None:
        image = self.state.image
        if image is not None:
            self._start("inspect", lambda: self.controller.inspect(image))

    def build(self) -> None:
        image, output, provider = self.state.image, self.state.output, self.state.provider
        if image is not None and output is not None:
            skip = self.skip_splash.get()
            opening = self.skip_opening.get()
            index = self.device_combo.current()
            target = self._device_options[index]["device_id"] if 0 <= index < len(self._device_options) else None
            self._start("build", lambda: self.controller.build(
                image, output, provider_path=provider, skip_startup_splash=skip,
                skip_opening_video=opening, device_id=target))

    def refresh_devices(self) -> None:
        self._start("devices", self.controller.devices)

    def save_transfer(self, restore: bool) -> None:
        selection = self.device_combo.current()
        if self.state.busy or not 0 <= selection < len(self._device_options):
            return
        device_id = self._device_options[selection]["device_id"]
        options = {"filetypes": [("GoS save backup", "*.gosbak")], "parent": self.root}
        if restore:
            path = self.filedialog.askopenfilename(title="Choose your backup", **options)
        else:
            path = self.filedialog.asksaveasfilename(title="Choose a new backup file",
                                                     defaultextension=".gosbak", **options)
        if path:
            self._start("restore" if restore else "backup",
                        lambda: self.controller.saves(device_id, Path(path), restore=restore))

    def install(self) -> None:
        selection = self.device_combo.current()
        if not self.state.can_install or selection < 0 or selection >= len(self._device_options):
            return
        device = self._device_options[selection]
        if device.get("status") != "device":
            self._set_status("Authorize USB debugging on the selected phone, then refresh.", kind="error")
            return
        receipt, device_id = self.state.receipt, device.get("device_id")
        if receipt and isinstance(device_id, str):
            self._start("install", lambda: self.controller.install(receipt, device_id))

    def cancel(self) -> None:
        if not self.state.busy or self._cancel_requested:
            return
        self._cancel_requested = True
        self.controller.cancel()
        self._set_status("Stopping safely. Waiting for the current operation to finish…")
        self._sync()

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "event":
                    token, event = payload
                    if token != self.state.generation or not self.state.busy or self._cancel_requested:
                        continue
                    if isinstance(event.get("message"), str):
                        self._set_status(event["message"][:1200])
                    progress = event.get("progress")
                    if isinstance(progress, (int, float)) and 0 <= progress <= 1:
                        if self._progress_running:
                            self.progress.stop()
                            self._progress_running = False
                        self.progress.configure(mode="determinate", value=progress * 100)
                else:
                    token, operation, result, error = payload
                    if not self.state.complete(token, result, error):
                        continue
                    self.progress.stop()
                    self._progress_running = False
                    self.progress.configure(mode="determinate", value=0 if self.state.error_type else 100)
                    if operation == "build" and not self.state.error_type:
                        self.refresh_capabilities()
                    if error:
                        self._set_status(
                            str(error)[:1200] or "The operation did not finish. Copy support details for the maintainer.",
                            kind="error",
                        )
                    elif self.state.error_type:
                        self._set_status(
                            "The setup tool returned an incomplete result. No success has been recorded.",
                            kind="error",
                        )
                    elif operation == "inspect":
                        self._set_status(
                            "Original image verified. Ready to prepare your APK."
                            if self.state.build_available
                            else "Original image verified. Supply a trusted local build provider manifest to create an APK.",
                            kind="ok",
                        )
                    elif operation == "build":
                        self._set_status(
                            "APK verified (text mode ES " + ("3.1" if result.get("text_es31") else "3.0") +
                            "). Saved to " + str(result["apk_path"]) + ".",
                            kind="ok",
                        )
                    elif operation == "install":
                        self._set_status(
                            "Installed APK verified. Open the game on your phone to prepare its files.",
                            kind="ok",
                        )
                    elif operation == "devices":
                        self._update_devices()
                    elif operation == "backup":
                        self._set_status(f"Backup verified. ID {result['backup_id']}. Keep the file somewhere safe.", kind="ok")
                    elif operation == "restore":
                        self._set_status(f"On your device, tap Review Windows backup. Confirm only if the backup ID is {result['backup_id']}.", kind="ok")
                    self._sync()
                    if self._closing:
                        self._cancel_timers()
                        self.root.destroy()
                        return
        except queue.Empty:
            pass
        if not self._closing:
            try:
                self._poll_id = self.root.after(80, self._poll)
            except Exception:
                self._poll_id = None

    def _update_devices(self) -> None:
        self._device_options = [item for item in self.state.devices if isinstance(item.get("device_id"), str)]
        labels = [
            f"{index + 1}. {item.get('label', 'Android device')} ({item.get('status', 'unknown')})"
            for index, item in enumerate(self._device_options)
        ]
        self.device_combo.configure(values=labels)
        self.device_var.set("Choose a device" if labels else "No device found")
        self._set_status(
            "Select a phone before building to check its graphics support. No selection uses ES 3.0."
            if labels
            else "No device found. Connect a phone, enable USB debugging, and approve its connection."
        )

    def _sync(self) -> None:
        if not hasattr(self, "build_button"):
            return

        def enabled(widget: Any, value: bool) -> None:
            widget.configure(state="normal" if value else "disabled")

        idle = self.state.busy is None
        enabled(self.inspect_button, self.state.can_inspect)
        enabled(self.build_button, self.state.can_build)
        enabled(self.cancel_button, not idle and not self._cancel_requested)
        for widget in (self.splash_box, self.opening_box, self.browse_button, self.output_button, self.advanced_button):
            enabled(widget, idle)
        enabled(self.refresh_button, idle and self.state.install_available)
        self.device_combo.configure(state="readonly" if idle else "disabled")
        selection = self.device_combo.current()
        selected = 0 <= selection < len(self._device_options) and self._device_options[selection].get("status") == "device"
        enabled(self.install_button, self.state.can_install and selected)
        enabled(self.backup_button, idle and selected and self.state.install_available)
        enabled(self.restore_button, idle and selected and self.state.install_available)
        self._refresh_stage_hud()

    def copy_report(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(json.dumps(self.state.diagnostic(), indent=2))
        self._set_status("Support details copied. File paths, game content, device identifiers and raw logs are excluded.")

    def close(self) -> None:
        if not self.state.busy:
            self._cancel_timers()
            self.root.destroy()
            return
        if self.messagebox.askyesno(
            "Operation in progress",
            "Cancel the current operation and close when it stops safely?",
            parent=self.root,
        ):
            self._closing = True
            self.cancel()


def create_window(app_root: Path | None = None, *, enable_animations: bool = True) -> SetupWindow:
    enable_windows_dpi_awareness()
    from tkinterdnd2 import TkinterDnD

    root = TkinterDnD.Tk()
    if app_root is None:
        app_root = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
    return SetupWindow(root, app_root, enable_animations=enable_animations)


def self_test(report_path: Path | None = None) -> int:
    """Smoke-test actual Tk/TkDnD loading without game files or screenshots."""
    report: dict[str, Any] = {"installer_version": INSTALLER_VERSION, "scope": "desktop-runtime-only", "status": "failed"}
    window = None
    try:
        window = create_window(enable_animations=False)
        window.root.withdraw()
        window.root.update_idletasks()
        report["tcl"] = str(window.root.tk.call("info", "patchlevel"))
        report["tk"] = str(window.root.tk.call("package", "require", "Tk"))
        report["tkdnd"] = str(window.root.tk.call("package", "require", "tkdnd"))
        assert str(window.build_button.cget("state")) == "disabled"
        assert str(window.install_button.cget("state")) == "disabled"
        assert window.root.winfo_reqheight() > 0
        assert window._grimoire_sprite is not None
        report["status"] = "passed"
    except Exception as exc:
        report["error_type"] = type(exc).__name__
    finally:
        if window is not None:
            window._cancel_timers()
            window.root.destroy()
    if report_path is not None:
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if sys.stdout is not None:
        print(json.dumps(report))
    return 0 if report["status"] == "passed" else 1
