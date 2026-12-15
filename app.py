import asyncio
import ctypes
from ctypes import wintypes
import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.request
import webbrowser
from tkinter import colorchooser, filedialog, messagebox

import customtkinter as ctk
import pystray
from PIL import Image, ImageDraw, ImageEnhance, ImageTk

from bot_runner import DiscordBotController

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


def get_base_dir() -> str:
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


APP_DIR = get_base_dir()
DATA_DIR = os.path.join(APP_DIR, "data")


def get_appdata_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, "DD Controller")
    os.makedirs(folder, exist_ok=True)
    return folder


PRESETS_FILE = os.path.join(get_appdata_dir(), "presets.json")
CONFIG_FILE = os.path.join(get_appdata_dir(), "config.json")
SCHEDULED_FILE = os.path.join(get_appdata_dir(), "scheduled_messages.json")

# Palette Cyber / Liminal Space
UI_VOID = "#090C12"
UI_SURFACE = "#101520"
UI_CARD = "#151C2B"
UI_CARD_ALT = "#1A2234"
UI_INPUT = "#0D121C"
UI_BORDER = "#243047"
UI_BORDER_ACTIVE = "#47E3FF"

ACCENT_CYAN = "#47E3FF"
ACCENT_CYAN_HOVER = "#26C6E6"
ACCENT_PURPLE = "#8B5CF6"
ACCENT_PURPLE_HOVER = "#7644EC"
TEXT_PRIMARY = "#F1F5F9"
TEXT_SECONDARY = "#94A3B8"
TEXT_MUTED = "#64748B"

# Style Discord Chat
DC_CHAT_BG = "#1A1D26"
DC_MSG_HOVER = "#202430"
DC_MENTION_BG = "#2D3354"
DC_MENTION_FG = "#C9CDFB"
DC_PREVIEW_BG = "#1E222D"
DC_PREVIEW_EMBED = "#141821"
DC_BLURPLE = "#5865F2"

STATUS_COLORS = {
    "En ligne": "#22C55E",
    "Inactif": "#F59E0B",
    "Ne pas déranger": "#EF4444",
    "Hors ligne": "#64748B",
}

CUSTOM_EMOJI_RE = re.compile(r"<(a?):([a-zA-Z0-9_]+):(\d+)>")


def find_app_logo_file() -> str | None:
    if not os.path.isdir(DATA_DIR):
        return None
    preferred = ["logo.ico", "logo.jpg", "logo.jpeg", "logo.png", "icon.ico", "icon.png", "app_icon.png", "logo.webp"]
    for name in preferred:
        candidate = os.path.join(DATA_DIR, name)
        if os.path.isfile(candidate):
            return candidate
    for fname in sorted(os.listdir(DATA_DIR)):
        if fname.lower().endswith((".ico", ".jpg", ".jpeg", ".png", ".webp")):
            return os.path.join(DATA_DIR, fname)
    return None


class DiscordStyleControllerApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("DD Controller")
        self.minsize(1120, 740)
        self.configure(fg_color=UI_VOID)

        self._is_quitting = False
        self.tray_icon: pystray.Icon | None = None
        self.tray_image_pil: Image.Image | None = None

        self.selected_color = ACCENT_CYAN
        self.bg_image_path = ""
        self.bg_source_image: Image.Image | None = None
        self.bg_photo_tk: ImageTk.PhotoImage | None = None

        self.app_logo_ctk: ctk.CTkImage | None = None
        self.app_window_icon_tk: ImageTk.PhotoImage | None = None

        self.extra_fields: list[dict] = []
        self.sequence_messages: list[dict] = [self._empty_message_dict()]
        self.editing_index: int = 0

        # Serveurs & salons
        self.guilds_cache: list[dict] = []
        self.guild_label_to_id: dict[str, str] = {}
        self.channel_label_to_id: dict[str, str] = {}
        self.selected_guild_id: str = ""
        self.selected_channel_id: str = ""
        self.selected_channel_name: str = ""

        # Caches d'images pour éviter la collecte GC
        self._avatar_cache: dict[str, ctk.CTkImage] = {}
        self._chat_media_refs: list[ctk.CTkImage] = []
        self._chat_load_token: int = 0

        self.active_nav = "composer"
        self.bot_display_name = "DD Bot"
        self.bot_avatar_url: str | None = None
        self.bot_avatar_ctk: ctk.CTkImage | None = None
        self.preview_media_ctk: ctk.CTkImage | None = None

        self.scheduled_items: list[dict] = self._read_scheduled()
        self._preset_sync_job = None

        self.bot = DiscordBotController(
            on_log=self.log,
            on_bot_ready=self._on_bot_ready_callback,
        )

        self._build_layout()
        self._load_app_logo()
        self._apply_windowed_fullscreen()
        self._setup_tray_icon()
        self.protocol("WM_DELETE_WINDOW", self._on_close_to_tray)

        self._load_config()
        self._refresh_presets_list()
        self._refresh_scheduled_view()
        self._switch_nav("composer")
        self._refresh_sequence_buttons()
        self._update_live_preview()
        self._sync_status_ui()

        self.log("[DÉMARRAGE] DD Controller prêt.")
        self.after(5000, self._tick_scheduler)

    def _empty_message_dict(self) -> dict:
        return {
            "content": "",
            "use_embed": True,
            "color": ACCENT_CYAN,
            "author": "",
            "title": "",
            "description": "",
            "media": "",
            "footer": "",
            "fields": [],
        }

    def _get_work_area(self) -> tuple[int, int, int, int]:
        if sys.platform.startswith("win"):
            try:
                rect = wintypes.RECT()
                SPI_GETWORKAREA = 0x0030
                if ctypes.windll.user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
                    w = max(rect.right - rect.left, 1120)
                    h = max(rect.bottom - rect.top, 740)
                    return rect.left, rect.top, w, h
            except Exception:
                pass
        self.update_idletasks()
        sw = max(self.winfo_screenwidth(), 1280)
        sh = max(self.winfo_screenheight(), 780)
        return 0, 0, sw, max(sh - 48, 740)

    def _apply_windowed_fullscreen(self):
        self.update_idletasks()
        left, top, wa_w, wa_h = self._get_work_area()
        win_w = wa_w
        win_h = wa_h
        pos_x = left + max((wa_w - win_w) // 2, 0)
        pos_y = top + max((wa_h - win_h) // 2, 0)
        self.geometry(f"{win_w}x{win_h}+{pos_x}+{pos_y}")
        try:
            self.state("normal")
        except Exception:
            pass

    def _build_fallback_tray_image(self) -> Image.Image:
        img = Image.new("RGBA", (64, 64), (16, 21, 32, 255))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle((6, 6, 58, 58), radius=14, fill=(21, 28, 43, 255), outline=(71, 227, 255, 255), width=3)
        draw.ellipse((20, 20, 44, 44), fill=(139, 92, 246, 255))
        return img

    def _setup_tray_icon(self):
        icon_img = self.tray_image_pil or self._build_fallback_tray_image()
        menu = pystray.Menu(
            pystray.MenuItem("Ouvrir DD Controller", self._tray_show_window, default=True),
            pystray.MenuItem("Quitter", self._tray_quit_app),
        )
        self.tray_icon = pystray.Icon("DDController", icon_img, "DD Controller", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def _tray_show_window(self, _icon=None, _item=None):
        def _show():
            self.deiconify()
            self._apply_windowed_fullscreen()
            self.lift()
            self.focus_force()

        self.after(0, _show)

    def _tray_quit_app(self, _icon=None, _item=None):
        def _quit():
            self._is_quitting = True
            try:
                if self.tray_icon is not None:
                    self.tray_icon.stop()
            except Exception:
                pass
            try:
                self.bot.stop()
            except Exception:
                pass
            self.destroy()

        self.after(0, _quit)

    def _on_close_to_tray(self):
        if self._is_quitting:
            self.destroy()
            return
        self.withdraw()
        self.log("[ARRIÈRE-PLAN] DD Controller tourne dans la zone de notification.")

    def _load_app_logo(self):
        logo_path = find_app_logo_file()
        if not logo_path:
            self.tray_image_pil = self._build_fallback_tray_image()
            return
        try:
            if logo_path.lower().endswith(".ico") and sys.platform.startswith("win"):
                try:
                    self.iconbitmap(logo_path)
                except Exception:
                    pass

            raw = Image.open(logo_path).convert("RGBA")
            self.tray_image_pil = raw.resize((64, 64), Image.Resampling.LANCZOS)

            bar_img = raw.resize((30, 30), Image.Resampling.LANCZOS)
            self.app_logo_ctk = ctk.CTkImage(light_image=bar_img, dark_image=bar_img, size=(30, 30))
            if hasattr(self, "brand_logo_lbl"):
                self.brand_logo_lbl.configure(image=self.app_logo_ctk, text="")

            win_img = raw.resize((64, 64), Image.Resampling.LANCZOS)
            self.app_window_icon_tk = ImageTk.PhotoImage(win_img)
            self.iconphoto(True, self.app_window_icon_tk)
        except Exception as exc:
            self.tray_image_pil = self._build_fallback_tray_image()
            self.log(f"[WARN] Logo data/ non chargé : {exc}")

    def _build_layout(self):
        self.bg_canvas = tk.Canvas(self, highlightthickness=0, bd=0, bg=UI_VOID)
        self.bg_canvas.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.bg_canvas.bind("<Configure>", self._redraw_backdrop)

        self.shell = ctk.CTkFrame(
            self,
            fg_color=UI_SURFACE,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=14,
        )
        self.shell.place(relx=0.01, rely=0.01, relwidth=0.98, relheight=0.98)
        self.shell.grid_columnconfigure(1, weight=1)
        self.shell.grid_rowconfigure(0, weight=1)

        self.sidebar = ctk.CTkFrame(
            self.shell,
            width=250,
            fg_color=UI_CARD,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=12,
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew", padx=(10, 6), pady=10)
        self.sidebar.grid_propagate(False)

        brand_box = ctk.CTkFrame(self.sidebar, fg_color=UI_CARD_ALT, corner_radius=10, border_color=UI_BORDER, border_width=1)
        brand_box.pack(fill="x", padx=10, pady=(10, 6))

        self.brand_logo_lbl = ctk.CTkLabel(brand_box, text="", width=30, height=30)
        self.brand_logo_lbl.pack(side="left", padx=(10, 8), pady=10)

        title_stack = ctk.CTkFrame(brand_box, fg_color="transparent")
        title_stack.pack(side="left", fill="x", expand=True, pady=8)

        ctk.CTkLabel(
            title_stack,
            text="DD CONTROLLER",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x")

        ctk.CTkLabel(
            title_stack,
            text="CYBER STUDIO • V2",
            font=ctk.CTkFont(family="Consolas", size=9, weight="bold"),
            text_color=ACCENT_CYAN,
            anchor="w",
        ).pack(fill="x")

        ctk.CTkLabel(
            self.sidebar,
            text="MODULES",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=16, pady=(12, 6))

        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        nav_items = [
            ("composer", "◈  Studio Embed & Suite"),
            ("servers", "☰  Serveurs & Messages"),
            ("presets", "❖  Presets JSON"),
            ("scheduled", "◷  Planificateur"),
            ("settings", "⚙  Bot & Système"),
        ]
        for key, label in nav_items:
            btn = ctk.CTkButton(
                self.sidebar,
                text=label,
                anchor="w",
                height=38,
                corner_radius=8,
                fg_color="transparent",
                hover_color=UI_CARD_ALT,
                text_color=TEXT_SECONDARY,
                font=ctk.CTkFont(size=13, weight="bold"),
                command=lambda k=key: self._switch_nav(k),
            )
            btn.pack(fill="x", padx=10, pady=3)
            self.nav_buttons[key] = btn

        bot_card = ctk.CTkFrame(
            self.sidebar,
            fg_color=UI_CARD_ALT,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=10,
        )
        bot_card.pack(side="bottom", fill="x", padx=10, pady=10)

        top_bot = ctk.CTkFrame(bot_card, fg_color="transparent")
        top_bot.pack(fill="x", padx=10, pady=(10, 2))

        self.status_dot = ctk.CTkLabel(
            top_bot,
            text="●",
            font=ctk.CTkFont(size=14),
            text_color=STATUS_COLORS["Hors ligne"],
            width=18,
        )
        self.status_dot.pack(side="left")

        self.bot_name_lbl = ctk.CTkLabel(
            top_bot,
            text="Bot déconnecté",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.bot_name_lbl.pack(side="left", padx=4)

        self.bot_presence_lbl = ctk.CTkLabel(
            bot_card,
            text="Visibilité : Hors ligne",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_SECONDARY,
            anchor="w",
        )
        self.bot_presence_lbl.pack(fill="x", padx=12, pady=(0, 4))

        ctk.CTkButton(
            bot_card,
            text="Masquer en arrière-plan",
            height=26,
            corner_radius=6,
            fg_color=UI_INPUT,
            hover_color="#162033",
            border_color=UI_BORDER,
            border_width=1,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._on_close_to_tray,
        ).pack(fill="x", padx=10, pady=(4, 10))

        right_area = ctk.CTkFrame(self.shell, fg_color="transparent")
        right_area.grid(row=0, column=1, sticky="nsew", padx=(4, 10), pady=10)
        right_area.grid_rowconfigure(1, weight=1)
        right_area.grid_columnconfigure(0, weight=1)

        top_bar = ctk.CTkFrame(
            right_area,
            fg_color=UI_CARD,
            border_color=UI_BORDER,
            border_width=1,
            height=54,
            corner_radius=12,
        )
        top_bar.grid(row=0, column=0, sticky="ew")
        top_bar.grid_propagate(False)

        self.channel_header_lbl = ctk.CTkLabel(
            top_bar,
            text="◈  Studio Embed & Suite",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.channel_header_lbl.pack(side="left", padx=16)

        self.live_pill_lbl = ctk.CTkLabel(
            top_bar,
            text="TRAY ACTIF",
            font=ctk.CTkFont(family="Consolas", size=10, weight="bold"),
            text_color=ACCENT_PURPLE,
            fg_color=UI_CARD_ALT,
            corner_radius=6,
            padx=8,
            pady=3,
        )
        self.live_pill_lbl.pack(side="left", padx=6)

        self.active_channel_pill_lbl = ctk.CTkLabel(
            top_bar,
            text="Salon : non sélectionné",
            font=ctk.CTkFont(family="Consolas", size=10, weight="bold"),
            text_color=ACCENT_CYAN,
            fg_color=UI_CARD_ALT,
            corner_radius=6,
            padx=8,
            pady=3,
        )
        self.active_channel_pill_lbl.pack(side="left", padx=4)

        ctk.CTkButton(
            top_bar,
            text="Envoyer maintenant",
            width=136,
            height=34,
            corner_radius=8,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color="#051018",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._on_send_clicked,
        ).pack(side="right", padx=12)

        self.views_container = ctk.CTkFrame(right_area, fg_color="transparent")
        self.views_container.grid(row=1, column=0, sticky="nsew", pady=(8, 8))
        self.views_container.grid_rowconfigure(0, weight=1)
        self.views_container.grid_columnconfigure(0, weight=1)

        self.view_composer = ctk.CTkFrame(self.views_container, fg_color="transparent")
        self.view_servers = ctk.CTkFrame(self.views_container, fg_color="transparent")
        self.view_presets = ctk.CTkFrame(self.views_container, fg_color="transparent")
        self.view_scheduled = ctk.CTkFrame(self.views_container, fg_color="transparent")
        self.view_settings = ctk.CTkFrame(self.views_container, fg_color="transparent")

        for v in (self.view_composer, self.view_servers, self.view_presets, self.view_scheduled, self.view_settings):
            v.grid(row=0, column=0, sticky="nsew")

        self._build_composer_view()
        self._build_servers_view()
        self._build_presets_view()
        self._build_scheduled_view()
        self._build_settings_view()

        log_bar = ctk.CTkFrame(
            right_area,
            fg_color=UI_CARD,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=12,
        )
        log_bar.grid(row=2, column=0, sticky="ew")

        log_hdr = ctk.CTkFrame(log_bar, fg_color="transparent")
        log_hdr.pack(fill="x", padx=12, pady=(6, 2))
        ctk.CTkLabel(
            log_hdr,
            text="CONSOLE LOGS",
            font=ctk.CTkFont(family="Consolas", size=10, weight="bold"),
            text_color=ACCENT_CYAN,
        ).pack(side="left")

        ctk.CTkButton(
            log_hdr,
            text="Effacer",
            width=68,
            height=22,
            corner_radius=6,
            fg_color=UI_INPUT,
            hover_color=UI_CARD_ALT,
            border_color=UI_BORDER,
            border_width=1,
            font=ctk.CTkFont(size=10),
            command=self._clear_logs,
        ).pack(side="right")

        self.log_box = tk.Text(
            log_bar,
            height=4,
            bg=UI_INPUT,
            fg="#E2E8F0",
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            bd=8,
            font=("Consolas", 10),
            state="disabled",
        )
        self.log_box.pack(fill="x", padx=12, pady=(2, 10))
        self.log_box.tag_configure("success", foreground="#22C55E")
        self.log_box.tag_configure("error", foreground="#FF5555")
        self.log_box.tag_configure("warn", foreground="#FACC15")
        self.log_box.tag_configure("accent", foreground="#47E3FF")
        self.log_box.tag_configure("info", foreground="#94A3B8")

    def _switch_nav(self, key: str):
        self.active_nav = key
        titles = {
            "composer": "◈  Studio Embed & Suite",
            "servers": "☰  Serveurs & Messages",
            "presets": "❖  Presets JSON",
            "scheduled": "◷  Planificateur",
            "settings": "⚙  Bot & Système",
        }
        views = {
            "composer": self.view_composer,
            "servers": self.view_servers,
            "presets": self.view_presets,
            "scheduled": self.view_scheduled,
            "settings": self.view_settings,
        }
        self.channel_header_lbl.configure(text=titles[key])
        views[key].tkraise()

        if key == "servers":
            self._refresh_guilds_and_channels()
        elif key == "scheduled":
            self._refresh_scheduled_view()

        for k, btn in self.nav_buttons.items():
            if k == key:
                btn.configure(
                    fg_color=UI_CARD_ALT,
                    text_color=ACCENT_CYAN,
                    border_color=UI_BORDER,
                    border_width=1,
                )
            else:
                btn.configure(fg_color="transparent", text_color=TEXT_SECONDARY, border_width=0)

    def _on_bot_ready_callback(self, bot_name: str, avatar_url: str | None):
        def _apply():
            self.bot_display_name = bot_name
            self.bot_avatar_url = avatar_url
            self._load_avatar_image(avatar_url)
            self._sync_status_ui()
            self._update_live_preview()
            self._refresh_guilds_and_channels()

        self.after(0, _apply)

    def _make_circular_image(self, raw_img: Image.Image, size: int = 38) -> ctk.CTkImage:
        img = raw_img.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size, size), fill=255)
        img.putalpha(mask)
        return ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))

    def _make_initials_avatar(self, name: str, color_hex: str = "#5865F2", size: int = 38) -> ctk.CTkImage:
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.ellipse((0, 0, size - 1, size - 1), fill=color_hex)
        initials = (name.strip()[:2] or "?").upper()
        draw.text((size // 2 - 7, size // 2 - 6), initials, fill="#FFFFFF")
        return ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))

    def _load_avatar_image(self, url: str | None):
        img: Image.Image | None = None
        if url:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    data = resp.read()
                img = Image.open(io.BytesIO(data)).convert("RGBA")
            except Exception:
                img = None

        if img is None:
            img = Image.new("RGBA", (64, 64), (71, 227, 255, 255))
            draw = ImageDraw.Draw(img)
            draw.ellipse((8, 8, 56, 56), fill=(139, 92, 246, 255))

        self.bot_avatar_ctk = self._make_circular_image(img, size=38)
        if hasattr(self, "preview_avatar_lbl"):
            self.preview_avatar_lbl.configure(image=self.bot_avatar_ctk, text="")

    def _set_background_image(self, image_path: str, brightness: float = 0.28):
        if not image_path or not os.path.isfile(image_path):
            self.bg_source_image = None
            self.bg_photo_tk = None
            self.bg_canvas.delete("bg_img")
            return
        try:
            raw = Image.open(image_path).convert("RGB")
            self.bg_source_image = ImageEnhance.Brightness(raw).enhance(brightness)
            self.bg_image_path = image_path
            self._redraw_backdrop()
        except Exception as exc:
            self.log(f"[ERREUR FOND] {exc}")

    def _redraw_backdrop(self, _event=None):
        w = max(self.winfo_width(), 1)
        h = max(self.winfo_height(), 1)
        self.bg_canvas.delete("bg_img")
        if self.bg_source_image is not None:
            resized = self.bg_source_image.resize((w, h), Image.Resampling.LANCZOS)
            self.bg_photo_tk = ImageTk.PhotoImage(resized)
            self.bg_canvas.create_image(0, 0, image=self.bg_photo_tk, anchor="nw", tags="bg_img")

    # -------------------------------------------------------------------------
    # SECTION SERVEURS & MESSAGES (FLUX VISUEL DISCORD)
    # -------------------------------------------------------------------------
    def _build_servers_view(self):
        self.view_servers.grid_columnconfigure(0, weight=2)
        self.view_servers.grid_columnconfigure(1, weight=4)
        self.view_servers.grid_rowconfigure(0, weight=1)

        left_col = ctk.CTkFrame(
            self.view_servers,
            fg_color=UI_CARD,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=12,
        )
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left_col.grid_rowconfigure(2, weight=1)
        left_col.grid_columnconfigure(0, weight=1)

        hdr_left = ctk.CTkFrame(left_col, fg_color="transparent")
        hdr_left.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 6))

        ctk.CTkLabel(
            hdr_left,
            text="SERVEURS & SALONS",
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
            text_color=ACCENT_CYAN,
        ).pack(side="left")

        ctk.CTkButton(
            hdr_left,
            text="Actualiser",
            width=86,
            height=26,
            corner_radius=6,
            fg_color=UI_INPUT,
            hover_color=UI_CARD_ALT,
            border_color=UI_BORDER,
            border_width=1,
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._refresh_guilds_and_channels,
        ).pack(side="right")

        pick_box = ctk.CTkFrame(left_col, fg_color=UI_CARD_ALT, border_color=UI_BORDER, border_width=1, corner_radius=10)
        pick_box.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 8))
        pick_box.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(pick_box, text="Serveur :", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).grid(
            row=0, column=0, padx=(10, 6), pady=(10, 4), sticky="w"
        )
        self.guild_select_menu = ctk.CTkOptionMenu(
            pick_box,
            values=["Aucun serveur"],
            fg_color=UI_INPUT,
            button_color=ACCENT_PURPLE,
            button_hover_color=ACCENT_PURPLE_HOVER,
            text_color=TEXT_PRIMARY,
            command=self._on_guild_selected,
        )
        self.guild_select_menu.grid(row=0, column=1, padx=(0, 10), pady=(10, 4), sticky="ew")

        ctk.CTkLabel(pick_box, text="Salon :", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).grid(
            row=1, column=0, padx=(10, 6), pady=(4, 10), sticky="w"
        )
        self.channel_select_menu = ctk.CTkOptionMenu(
            pick_box,
            values=["Aucun salon"],
            fg_color=UI_INPUT,
            button_color=ACCENT_CYAN,
            button_hover_color=ACCENT_CYAN_HOVER,
            text_color=TEXT_PRIMARY,
            command=self._on_channel_menu_selected,
        )
        self.channel_select_menu.grid(row=1, column=1, padx=(0, 10), pady=(4, 10), sticky="ew")

        self.channels_list_scroll = ctk.CTkScrollableFrame(
            left_col,
            fg_color=UI_INPUT,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=10,
        )
        self.channels_list_scroll.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 12))

        # Colonne droite : Flux style Discord (Avatars, Mentions, Emojis, Images, Vidéos, Embeds, Réactions)
        right_col = ctk.CTkFrame(
            self.view_servers,
            fg_color=DC_CHAT_BG,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=12,
        )
        right_col.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right_col.grid_rowconfigure(1, weight=1)
        right_col.grid_columnconfigure(0, weight=1)

        hdr_right = ctk.CTkFrame(right_col, fg_color=UI_CARD, corner_radius=10, border_color=UI_BORDER, border_width=1)
        hdr_right.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 6))

        self.messages_header_lbl = ctk.CTkLabel(
            hdr_right,
            text="#  Aucun salon sélectionné",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.messages_header_lbl.pack(side="left", padx=12, pady=8)

        ctk.CTkButton(
            hdr_right,
            text="Actualiser chat",
            width=116,
            height=28,
            corner_radius=6,
            fg_color=ACCENT_PURPLE,
            hover_color=ACCENT_PURPLE_HOVER,
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._load_messages_for_selected_channel,
        ).pack(side="right", padx=10, pady=6)

        self.messages_feed_scroll = ctk.CTkScrollableFrame(
            right_col,
            fg_color=DC_CHAT_BG,
            corner_radius=8,
        )
        self.messages_feed_scroll.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 6))

        quick_send_bar = ctk.CTkFrame(
            right_col,
            fg_color=UI_CARD,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=10,
        )
        quick_send_bar.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 10))
        quick_send_bar.grid_columnconfigure(0, weight=1)

        self.entry_quick_chat = ctk.CTkEntry(
            quick_send_bar,
            fg_color=UI_INPUT,
            border_color=UI_BORDER,
            border_width=1,
            height=36,
            placeholder_text="Envoyer un message dans le salon sélectionné...",
        )
        self.entry_quick_chat.grid(row=0, column=0, padx=(10, 6), pady=8, sticky="ew")
        self.entry_quick_chat.bind("<Return>", lambda _e: self._send_quick_chat_message())

        ctk.CTkButton(
            quick_send_bar,
            text="Envoyer",
            width=96,
            height=36,
            corner_radius=8,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color="#051018",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._send_quick_chat_message,
        ).grid(row=0, column=1, padx=(0, 10), pady=8)

    def _run_on_bot_loop(self, coro, on_done=None):
        client = getattr(self.bot, "client", None)
        loop = getattr(client, "loop", None) if client else None
        if not self.bot.is_running or client is None or loop is None or loop.is_closed():
            if on_done:
                self.after(0, lambda: on_done(None, "Bot non connecté."))
            return

        def _worker():
            try:
                fut = asyncio.run_coroutine_threadsafe(coro, loop)
                result = fut.result(timeout=20)
                if on_done:
                    self.after(0, lambda r=result: on_done(r, None))
            except Exception as exc:
                if on_done:
                    self.after(0, lambda e=exc: on_done(None, str(e)))

        threading.Thread(target=_worker, daemon=True).start()

    def _fetch_guilds_snapshot(self) -> list[dict]:
        if hasattr(self.bot, "get_guilds_overview"):
            data = self.bot.get_guilds_overview()
            if isinstance(data, list):
                return data

        client = getattr(self.bot, "client", None)
        if client is None or not getattr(client, "guilds", None):
            return []

        guilds_out: list[dict] = []
        for g in sorted(client.guilds, key=lambda x: str(getattr(x, "name", "")).lower()):
            channels_out: list[dict] = []
            text_chs = list(getattr(g, "text_channels", []))
            for ch in sorted(text_chs, key=lambda c: (getattr(c, "position", 0), str(getattr(c, "name", "")).lower())):
                channels_out.append({
                    "id": str(getattr(ch, "id", "")),
                    "name": str(getattr(ch, "name", "")),
                    "category": getattr(getattr(ch, "category", None), "name", "") or "",
                })
            guilds_out.append({
                "id": str(getattr(g, "id", "")),
                "name": str(getattr(g, "name", "")),
                "member_count": getattr(g, "member_count", None),
                "channels": channels_out,
            })
        return guilds_out

    def _refresh_guilds_and_channels(self):
        self.guilds_cache = self._fetch_guilds_snapshot()
        self.guild_label_to_id.clear()

        if not self.guilds_cache:
            self.guild_select_menu.configure(values=["Aucun serveur"])
            self.guild_select_menu.set("Aucun serveur")
            self.channel_select_menu.configure(values=["Aucun salon"])
            self.channel_select_menu.set("Aucun salon")
            self._render_channel_cards([])
            self._show_chat_notice("Connecte le bot pour afficher la liste des serveurs, salons et messages.")
            return

        guild_labels: list[str] = []
        for g in self.guilds_cache:
            members = f" ({g['member_count']} membres)" if g.get("member_count") is not None else ""
            lbl = f"{g['name']}{members} [{g['id']}]"
            guild_labels.append(lbl)
            self.guild_label_to_id[lbl] = g["id"]

        self.guild_select_menu.configure(values=guild_labels)

        target_label = guild_labels[0]
        if self.selected_guild_id:
            for lbl, gid in self.guild_label_to_id.items():
                if gid == self.selected_guild_id:
                    target_label = lbl
                    break

        self.guild_select_menu.set(target_label)
        self._on_guild_selected(target_label)

    def _on_guild_selected(self, guild_label: str):
        gid = self.guild_label_to_id.get(guild_label, "")
        self.selected_guild_id = gid
        guild = next((g for g in self.guilds_cache if g["id"] == gid), None)
        channels = guild.get("channels", []) if guild else []

        self.channel_label_to_id.clear()
        self._render_channel_cards(channels)

        if not channels:
            self.channel_select_menu.configure(values=["Aucun salon"])
            self.channel_select_menu.set("Aucun salon")
            return

        ch_labels: list[str] = []
        for ch in channels:
            cat_prefix = f"{ch['category']} / " if ch.get("category") else ""
            lbl = f"#{ch['name']}  •  {cat_prefix}{ch['id']}"
            ch_labels.append(lbl)
            self.channel_label_to_id[lbl] = ch["id"]

        self.channel_select_menu.configure(values=ch_labels)

        chosen_lbl = ch_labels[0]
        if self.selected_channel_id:
            for lbl, cid in self.channel_label_to_id.items():
                if cid == self.selected_channel_id:
                    chosen_lbl = lbl
                    break

        self.channel_select_menu.set(chosen_lbl)
        self._select_channel(self.channel_label_to_id[chosen_lbl], auto_load_messages=True)

    def _on_channel_menu_selected(self, channel_label: str):
        cid = self.channel_label_to_id.get(channel_label, "")
        if cid:
            self._select_channel(cid, auto_load_messages=True)

    def _render_channel_cards(self, channels: list[dict]):
        for w in self.channels_list_scroll.winfo_children():
            w.destroy()

        if not channels:
            ctk.CTkLabel(
                self.channels_list_scroll,
                text="Aucun salon textuel disponible.",
                text_color=TEXT_MUTED,
                font=ctk.CTkFont(size=12),
            ).pack(pady=16)
            return

        for ch in channels:
            cid = ch["id"]
            cname = ch["name"]
            is_selected = cid == self.selected_channel_id
            row = ctk.CTkFrame(
                self.channels_list_scroll,
                fg_color=UI_CARD_ALT if is_selected else UI_CARD,
                border_color=ACCENT_CYAN if is_selected else UI_BORDER,
                border_width=1,
                corner_radius=8,
            )
            row.pack(fill="x", padx=4, pady=3)

            sub = f" ({ch['category']})" if ch.get("category") else ""
            ctk.CTkLabel(
                row,
                text=f"# {cname}{sub}",
                font=ctk.CTkFont(size=12, weight="bold" if is_selected else "normal"),
                text_color=ACCENT_CYAN if is_selected else TEXT_PRIMARY,
                anchor="w",
            ).pack(side="left", padx=10, pady=7, fill="x", expand=True)

            ctk.CTkButton(
                row,
                text="Choisir",
                width=74,
                height=24,
                corner_radius=6,
                fg_color=ACCENT_CYAN if is_selected else UI_INPUT,
                hover_color=ACCENT_CYAN_HOVER if is_selected else UI_CARD_ALT,
                text_color="#051018" if is_selected else TEXT_PRIMARY,
                border_color=UI_BORDER,
                border_width=0 if is_selected else 1,
                font=ctk.CTkFont(size=11, weight="bold"),
                command=lambda c_id=cid: self._select_channel(c_id, auto_load_messages=True),
            ).pack(side="right", padx=8, pady=5)

    def _select_channel(self, channel_id: str, auto_load_messages: bool = True):
        if not channel_id:
            return
        self.selected_channel_id = channel_id

        ch_info = None
        for g in self.guilds_cache:
            for ch in g.get("channels", []):
                if ch["id"] == channel_id:
                    ch_info = ch
                    break
            if ch_info:
                break

        self.selected_channel_name = ch_info["name"] if ch_info else channel_id
        self.entry_channel_id.delete(0, "end")
        self.entry_channel_id.insert(0, channel_id)
        self.active_channel_pill_lbl.configure(text=f"Salon : #{self.selected_channel_name}")
        self.messages_header_lbl.configure(text=f"#  {self.selected_channel_name}")
        self.entry_quick_chat.configure(placeholder_text=f"Envoyer un message dans #{self.selected_channel_name}...")

        guild = next((g for g in self.guilds_cache if g["id"] == self.selected_guild_id), None)
        if guild:
            self._render_channel_cards(guild.get("channels", []))

        if auto_load_messages:
            self._load_messages_for_selected_channel()

    def _clear_chat_feed(self):
        self._chat_media_refs.clear()
        for w in self.messages_feed_scroll.winfo_children():
            w.destroy()

    def _show_chat_notice(self, text: str):
        self._clear_chat_feed()
        ctk.CTkLabel(
            self.messages_feed_scroll,
            text=text,
            text_color=TEXT_SECONDARY,
            font=ctk.CTkFont(size=12),
            wraplength=560,
        ).pack(pady=28, padx=16)

    def _resolve_discord_text(self, message, text: str, client=None) -> str:
        if not text:
            return ""
        out = text

        for u in getattr(message, "mentions", []) or []:
            uid = getattr(u, "id", None)
            uname = getattr(u, "display_name", None) or getattr(u, "name", None)
            if uid is not None and uname:
                out = out.replace(f"<@{uid}>", f"@{uname}").replace(f"<@!{uid}>", f"@{uname}")

        guild = getattr(message, "guild", None)

        def _repl_user(match):
            uid = int(match.group(1))
            member = guild.get_member(uid) if guild and hasattr(guild, "get_member") else None
            if member:
                return f"@{getattr(member, 'display_name', None) or member.name}"
            user = client.get_user(uid) if client and hasattr(client, "get_user") else None
            if user:
                return f"@{getattr(user, 'display_name', None) or user.name}"
            return f"@utilisateur-{str(uid)[-4:]}"

        def _repl_role(match):
            rid = int(match.group(1))
            role = guild.get_role(rid) if guild and hasattr(guild, "get_role") else None
            return f"@{role.name}" if role else "@rôle"

        def _repl_channel(match):
            cid = int(match.group(1))
            ch = guild.get_channel(cid) if guild and hasattr(guild, "get_channel") else None
            if ch is None and client and hasattr(client, "get_channel"):
                ch = client.get_channel(cid)
            return f"#{ch.name}" if ch else "#salon"

        out = re.sub(r"<@!?(\d+)>", _repl_user, out)
        out = re.sub(r"<@&(\d+)>", _repl_role, out)
        out = re.sub(r"<#(\d+)>", _repl_channel, out)
        return out

    def _open_url_or_file(self, target: str):
        if not target:
            return
        try:
            if target.startswith(("http://", "https://")):
                webbrowser.open(target)
            elif os.path.exists(target):
                if sys.platform.startswith("win"):
                    os.startfile(target)
        except Exception as exc:
            self.log(f"[ERREUR OUVERTURE] {exc}")

    def _extract_video_thumbnail_pil(self, source_url_or_path: str) -> Image.Image | None:
        if not source_url_or_path:
            return None

        # 1) Essai via imageio / imageio_ffmpeg (installé via Install.bat)
        try:
            import imageio.v3 as iio
            for frame in iio.imiter(source_url_or_path):
                if frame is not None:
                    return Image.fromarray(frame).convert("RGBA")
        except Exception:
            pass

        # 2) Repli via ffmpeg en ligne de commande si présent sur le système
        ffmpeg_bin = shutil.which("ffmpeg")
        if ffmpeg_bin:
            tmp_png = os.path.join(tempfile.gettempdir(), f"dd_thumb_{abs(hash(source_url_or_path))}.png")
            try:
                cmd = [
                    ffmpeg_bin,
                    "-y",
                    "-ss", "00:00:01",
                    "-i", source_url_or_path,
                    "-frames:v", "1",
                    "-vf", "scale=320:-1",
                    tmp_png,
                ]
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=True)
                if os.path.isfile(tmp_png):
                    img = Image.open(tmp_png).convert("RGBA")
                    try:
                        os.remove(tmp_png)
                    except Exception:
                        pass
                    return img
            except Exception:
                try:
                    if os.path.isfile(tmp_png):
                        os.remove(tmp_png)
                except Exception:
                    pass
        return None

    def _load_messages_for_selected_channel(self):
        cid = self.selected_channel_id or self.entry_channel_id.get().strip()
        if not cid or not cid.isdigit():
            self._show_chat_notice("Sélectionne d'abord un salon dans la liste à gauche.")
            return

        client = getattr(self.bot, "client", None)
        if client is None or not self.bot.is_running:
            self._show_chat_notice("Bot déconnecté. Connecte le bot pour afficher les messages du salon.")
            return

        self._chat_load_token += 1
        current_token = self._chat_load_token
        self._show_chat_notice(f"Chargement des messages de #{self.selected_channel_name or cid}...")

        async def _fetch_rich_history():
            ch = client.get_channel(int(cid))
            if ch is None:
                ch = await client.fetch_channel(int(cid))

            messages_data: list[dict] = []
            async for m in ch.history(limit=25):
                author_obj = getattr(m, "author", None)
                author_name = getattr(author_obj, "display_name", None) or getattr(author_obj, "name", "Utilisateur")
                is_bot = bool(getattr(author_obj, "bot", False))

                avatar_url = None
                try:
                    disp_av = getattr(author_obj, "display_avatar", None)
                    if disp_av:
                        avatar_url = str(disp_av.with_size(64).url)
                except Exception:
                    avatar_url = None

                role_color = "#F1F5F9"
                try:
                    col = getattr(author_obj, "color", None)
                    if col and getattr(col, "value", 0) != 0:
                        role_color = f"#{col.value:06X}"
                except Exception:
                    pass

                ts = ""
                if getattr(m, "created_at", None):
                    local_dt = m.created_at.astimezone()
                    ts = local_dt.strftime("%d/%m/%Y %H:%M")

                raw_text = getattr(m, "content", "") or ""
                resolved_text = self._resolve_discord_text(m, raw_text, client=client)

                custom_emojis: list[dict] = []
                for anim_flag, ename, eid in CUSTOM_EMOJI_RE.findall(resolved_text):
                    ext = "gif" if anim_flag == "a" else "png"
                    custom_emojis.append({
                        "name": ename,
                        "url": f"https://cdn.discordapp.com/emojis/{eid}.{ext}?size=48&quality=lossless",
                    })
                clean_text = CUSTOM_EMOJI_RE.sub(lambda match: f":{match.group(2)}:", resolved_text).strip()

                reply_preview = None
                ref = getattr(m, "reference", None)
                ref_resolved = getattr(ref, "resolved", None) if ref else None
                if ref_resolved is not None and hasattr(ref_resolved, "author"):
                    ref_author = getattr(ref_resolved.author, "display_name", None) or getattr(ref_resolved.author, "name", "Membre")
                    ref_body = self._resolve_discord_text(ref_resolved, getattr(ref_resolved, "content", "") or "[Pièce jointe / Embed]", client=client)
                    reply_preview = f"↳ Réponse à @{ref_author} : {ref_body[:70]}"

                attachments_data: list[dict] = []
                for att in getattr(m, "attachments", []) or []:
                    fname = getattr(att, "filename", "fichier")
                    url = getattr(att, "url", "")
                    ctype = (getattr(att, "content_type", "") or "").lower()
                    is_img = ctype.startswith("image/") or fname.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp"))
                    attachments_data.append({
                        "filename": fname,
                        "url": url,
                        "is_image": is_img,
                    })

                stickers_data: list[dict] = []
                for st in getattr(m, "stickers", []) or []:
                    stickers_data.append({
                        "name": getattr(st, "name", "Sticker"),
                        "url": str(getattr(st, "url", "")),
                    })

                embeds_data: list[dict] = []
                for emb in getattr(m, "embeds", []) or []:
                    ecol = "#5865F2"
                    try:
                        if getattr(emb, "color", None) and emb.color.value:
                            ecol = f"#{emb.color.value:06X}"
                    except Exception:
                        pass
                    emb_img = None
                    try:
                        if getattr(emb, "image", None) and emb.image.url:
                            emb_img = str(emb.image.url)
                        elif getattr(emb, "thumbnail", None) and emb.thumbnail.url:
                            emb_img = str(emb.thumbnail.url)
                    except Exception:
                        pass
                    fields = [
                        {"name": getattr(f, "name", ""), "value": getattr(f, "value", "")}
                        for f in (getattr(emb, "fields", []) or [])
                    ]
                    embeds_data.append({
                        "color": ecol,
                        "author": getattr(getattr(emb, "author", None), "name", "") or "",
                        "title": getattr(emb, "title", "") or "",
                        "description": self._resolve_discord_text(m, getattr(emb, "description", "") or "", client=client),
                        "footer": getattr(getattr(emb, "footer", None), "text", "") or "",
                        "image_url": emb_img,
                        "fields": fields,
                    })

                reactions_data: list[dict] = []
                for react in getattr(m, "reactions", []) or []:
                    em = getattr(react, "emoji", "")
                    count = getattr(react, "count", 1)
                    if isinstance(em, str):
                        reactions_data.append({"label": f"{em} {count}", "url": None})
                    else:
                        ename = getattr(em, "name", "emoji")
                        eurl = str(getattr(em, "url", "")) if getattr(em, "url", None) else None
                        reactions_data.append({"label": f":{ename}: {count}", "url": eurl})

                messages_data.append({
                    "author_name": author_name,
                    "is_bot": is_bot,
                    "avatar_url": avatar_url,
                    "role_color": role_color,
                    "timestamp": ts,
                    "reply_preview": reply_preview,
                    "text": clean_text,
                    "custom_emojis": custom_emojis,
                    "attachments": attachments_data,
                    "stickers": stickers_data,
                    "embeds": embeds_data,
                    "reactions": reactions_data,
                })

            messages_data.reverse()
            return messages_data

        def _on_fetched(rows, err):
            if current_token != self._chat_load_token:
                return
            if err:
                self.log(f"[ERREUR CHAT] #{self.selected_channel_name or cid} : {err}")
                self._show_chat_notice(f"Erreur lecture messages : {err}")
                return
            if not rows:
                self.log(f"[INFO CHAT] Aucun message retourné pour #{self.selected_channel_name or cid}.")
                self._show_chat_notice("Aucun message récent dans ce salon (ou accès limité).")
                return
            self._render_discord_cards(rows, current_token)

        self._run_on_bot_loop(_fetch_rich_history(), _on_fetched)

    def _download_pil_image(self, url: str) -> Image.Image | None:
        if not url:
            return None
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = resp.read()
            return Image.open(io.BytesIO(data)).convert("RGBA")
        except Exception:
            return None

    def _attach_remote_image_async(self, url: str, target_label: ctk.CTkLabel, max_w: int, max_h: int, token: int, circular: bool = False):
        if not url:
            return

        if circular and url in self._avatar_cache:
            target_label.configure(image=self._avatar_cache[url], text="")
            return

        def _worker():
            pil_img = self._download_pil_image(url)
            if pil_img is None:
                return

            def _apply():
                if token != self._chat_load_token or not target_label.winfo_exists():
                    return
                if circular:
                    ctk_img = self._make_circular_image(pil_img, size=max_w)
                    self._avatar_cache[url] = ctk_img
                else:
                    rgb_img = pil_img.convert("RGBA")
                    ratio = min(max_w / max(rgb_img.width, 1), max_h / max(rgb_img.height, 1), 1.0)
                    nw = max(int(rgb_img.width * ratio), 1)
                    nh = max(int(rgb_img.height * ratio), 1)
                    resized = rgb_img.resize((nw, nh), Image.Resampling.LANCZOS)
                    ctk_img = ctk.CTkImage(light_image=resized, dark_image=resized, size=(nw, nh))
                    self._chat_media_refs.append(ctk_img)
                target_label.configure(image=ctk_img, text="")

            self.after(0, _apply)

        threading.Thread(target=_worker, daemon=True).start()

    def _render_discord_cards(self, messages: list[dict], token: int):
        self._clear_chat_feed()

        for msg in messages:
            card = ctk.CTkFrame(
                self.messages_feed_scroll,
                fg_color=DC_MSG_HOVER,
                corner_radius=10,
                border_color="#282E3D",
                border_width=1,
            )
            card.pack(fill="x", padx=6, pady=5)

            if msg.get("reply_preview"):
                ctk.CTkLabel(
                    card,
                    text=msg["reply_preview"],
                    font=ctk.CTkFont(size=11),
                    text_color=TEXT_SECONDARY,
                    anchor="w",
                ).pack(fill="x", padx=56, pady=(6, 0))

            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=10, pady=(8, 8))

            # Colonne Avatar
            fallback_av = self._make_initials_avatar(msg["author_name"], msg.get("role_color", DC_BLURPLE), size=38)
            self._chat_media_refs.append(fallback_av)
            av_lbl = ctk.CTkLabel(row, text="", image=fallback_av, width=38, height=38)
            av_lbl.pack(side="left", anchor="n", padx=(2, 10))
            if msg.get("avatar_url"):
                self._attach_remote_image_async(msg["avatar_url"], av_lbl, 38, 38, token, circular=True)

            # Colonne Contenu
            body_col = ctk.CTkFrame(row, fg_color="transparent")
            body_col.pack(side="left", fill="x", expand=True)

            hdr = ctk.CTkFrame(body_col, fg_color="transparent")
            hdr.pack(fill="x")

            ctk.CTkLabel(
                hdr,
                text=msg["author_name"],
                font=ctk.CTkFont(size=13, weight="bold"),
                text_color=msg.get("role_color", TEXT_PRIMARY),
            ).pack(side="left")

            if msg.get("is_bot"):
                ctk.CTkLabel(
                    hdr,
                    text=" APP ",
                    font=ctk.CTkFont(size=9, weight="bold"),
                    text_color="#FFFFFF",
                    fg_color=DC_BLURPLE,
                    corner_radius=4,
                ).pack(side="left", padx=6)

            if msg.get("timestamp"):
                ctk.CTkLabel(
                    hdr,
                    text=msg["timestamp"],
                    font=ctk.CTkFont(size=10),
                    text_color=TEXT_MUTED,
                ).pack(side="left", padx=6)

            # Texte du message
            text_val = msg.get("text", "")
            if text_val:
                is_only_mention = text_val.startswith("@") and " " not in text_val
                ctk.CTkLabel(
                    body_col,
                    text=text_val,
                    font=ctk.CTkFont(size=13, weight="bold" if is_only_mention else "normal"),
                    text_color=DC_MENTION_FG if is_only_mention else TEXT_PRIMARY,
                    fg_color=DC_MENTION_BG if is_only_mention else "transparent",
                    corner_radius=4 if is_only_mention else 0,
                    justify="left",
                    anchor="w",
                    wraplength=500,
                ).pack(anchor="w", pady=(3, 2))
            elif not msg.get("attachments") and not msg.get("embeds") and not msg.get("stickers"):
                ctk.CTkLabel(
                    body_col,
                    text="(Message vide — active Message Content Intent dans le Developer Portal)",
                    font=ctk.CTkFont(size=11, slant="italic"),
                    text_color=TEXT_MUTED,
                    anchor="w",
                ).pack(anchor="w", pady=(2, 2))

            # Emojis personnalisés
            if msg.get("custom_emojis"):
                em_bar = ctk.CTkFrame(body_col, fg_color="transparent")
                em_bar.pack(anchor="w", pady=(2, 4))
                for em in msg["custom_emojis"][:8]:
                    em_lbl = ctk.CTkLabel(
                        em_bar,
                        text=f":{em['name']}:",
                        font=ctk.CTkFont(size=11),
                        text_color=ACCENT_CYAN,
                    )
                    em_lbl.pack(side="left", padx=(0, 6))
                    self._attach_remote_image_async(em["url"], em_lbl, 28, 28, token, circular=False)

            # Stickers
            for st in msg.get("stickers", []):
                st_lbl = ctk.CTkLabel(
                    body_col,
                    text=f"[Sticker : {st['name']}]",
                    font=ctk.CTkFont(size=11),
                    text_color=ACCENT_PURPLE,
                    anchor="w",
                )
                st_lbl.pack(anchor="w", pady=3)
                if st.get("url"):
                    self._attach_remote_image_async(st["url"], st_lbl, 110, 110, token, circular=False)

            # Pièces jointes (Images, Vidéos, Fichiers)
            for att in msg.get("attachments", []):
                fname = att.get("filename", "fichier")
                url = att.get("url", "")
                lower_name = fname.lower()
                is_video = lower_name.endswith((".mp4", ".webm", ".mov", ".mkv"))

                if att.get("is_image") and url:
                    img_lbl = ctk.CTkLabel(
                        body_col,
                        text=f"Chargement image : {fname}...",
                        font=ctk.CTkFont(size=11),
                        text_color=TEXT_SECONDARY,
                        anchor="w",
                    )
                    img_lbl.pack(anchor="w", pady=4)
                    img_lbl.bind("<Button-1>", lambda _e, u=url: self._open_url_or_file(u))
                    self._attach_remote_image_async(url, img_lbl, 380, 240, token, circular=False)
                elif is_video:
                    vid_box = ctk.CTkFrame(
                        body_col,
                        fg_color=DC_PREVIEW_EMBED,
                        border_color="#333B4E",
                        border_width=1,
                        corner_radius=8,
                    )
                    vid_box.pack(anchor="w", pady=4)

                    thumb_lbl = ctk.CTkLabel(
                        vid_box,
                        text=f"🎬 Vidéo : {fname}",
                        font=ctk.CTkFont(size=12, weight="bold"),
                        text_color=ACCENT_CYAN,
                        padx=10,
                        pady=8,
                    )
                    thumb_lbl.pack(anchor="w", padx=8, pady=(8, 4))
                    if url:
                        thumb_lbl.bind("<Button-1>", lambda _e, u=url: self._open_url_or_file(u))

                    if url:
                        ctk.CTkButton(
                            vid_box,
                            text="Ouvrir la vidéo",
                            height=26,
                            corner_radius=6,
                            fg_color=ACCENT_PURPLE,
                            hover_color=ACCENT_PURPLE_HOVER,
                            font=ctk.CTkFont(size=11, weight="bold"),
                            command=lambda u=url: self._open_url_or_file(u),
                        ).pack(anchor="w", padx=8, pady=(0, 8))

                        def _load_vid_thumb(v_url=url, lbl=thumb_lbl, tok=token):
                            pil_thumb = self._extract_video_thumbnail_pil(v_url)
                            if pil_thumb is None:
                                return

                            def _apply_thumb():
                                if tok != self._chat_load_token or not lbl.winfo_exists():
                                    return
                                ratio = min(260 / max(pil_thumb.width, 1), 360 / max(pil_thumb.height, 1), 1.0)
                                nw = max(int(pil_thumb.width * ratio), 1)
                                nh = max(int(pil_thumb.height * ratio), 1)
                                resized = pil_thumb.resize((nw, nh), Image.Resampling.LANCZOS).convert("RGBA")

                                overlay = Image.new("RGBA", (nw, nh), (0, 0, 0, 0))
                                draw = ImageDraw.Draw(overlay)
                                cx, cy = nw // 2, nh // 2
                                r = max(min(nw, nh) // 6, 16)
                                draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(15, 23, 42, 190))
                                draw.polygon(
                                    [
                                        (cx - r // 3, cy - r // 2),
                                        (cx - r // 3, cy + r // 2),
                                        (cx + (2 * r) // 3, cy),
                                    ],
                                    fill=(255, 255, 255, 235),
                                )
                                composed = Image.alpha_composite(resized, overlay)

                                ctk_img = ctk.CTkImage(light_image=composed, dark_image=composed, size=(nw, nh))
                                self._chat_media_refs.append(ctk_img)
                                lbl.configure(image=ctk_img, text="", padx=0, pady=0)

                            self.after(0, _apply_thumb)

                        threading.Thread(target=_load_vid_thumb, daemon=True).start()
                else:
                    file_btn = ctk.CTkButton(
                        body_col,
                        text=f"📎 {fname}",
                        height=28,
                        corner_radius=6,
                        fg_color=DC_PREVIEW_EMBED,
                        hover_color="#252B3B",
                        text_color=ACCENT_CYAN,
                        font=ctk.CTkFont(size=11, weight="bold"),
                        command=lambda u=url: self._open_url_or_file(u),
                    )
                    file_btn.pack(anchor="w", pady=3)

            # Embeds
            for emb in msg.get("embeds", []):
                emb_outer = ctk.CTkFrame(body_col, fg_color=emb.get("color", DC_BLURPLE), corner_radius=6)
                emb_outer.pack(fill="x", pady=(4, 4))
                emb_inner = ctk.CTkFrame(emb_outer, fg_color=DC_PREVIEW_EMBED, corner_radius=5)
                emb_inner.pack(fill="x", padx=(4, 0))

                if emb.get("author"):
                    ctk.CTkLabel(
                        emb_inner,
                        text=emb["author"],
                        font=ctk.CTkFont(size=11, weight="bold"),
                        text_color=TEXT_PRIMARY,
                        anchor="w",
                    ).pack(fill="x", padx=10, pady=(8, 2))

                if emb.get("title"):
                    ctk.CTkLabel(
                        emb_inner,
                        text=emb["title"],
                        font=ctk.CTkFont(size=13, weight="bold"),
                        text_color="#FFFFFF",
                        anchor="w",
                        wraplength=440,
                    ).pack(fill="x", padx=10, pady=(4, 2))

                if emb.get("description"):
                    ctk.CTkLabel(
                        emb_inner,
                        text=emb["description"],
                        font=ctk.CTkFont(size=12),
                        text_color="#CBD5E1",
                        justify="left",
                        anchor="w",
                        wraplength=440,
                    ).pack(fill="x", padx=10, pady=(2, 6))

                for fld in emb.get("fields", []):
                    ctk.CTkLabel(
                        emb_inner,
                        text=f"• {fld['name']} : {fld['value']}",
                        font=ctk.CTkFont(size=11),
                        text_color=TEXT_SECONDARY,
                        justify="left",
                        anchor="w",
                        wraplength=440,
                    ).pack(fill="x", padx=10, pady=1)

                if emb.get("image_url"):
                    e_img_lbl = ctk.CTkLabel(emb_inner, text="", anchor="w")
                    e_img_lbl.pack(anchor="w", padx=10, pady=(4, 6))
                    e_img_lbl.bind("<Button-1>", lambda _e, u=emb["image_url"]: self._open_url_or_file(u))
                    self._attach_remote_image_async(emb["image_url"], e_img_lbl, 340, 190, token, circular=False)

                if emb.get("footer"):
                    ctk.CTkLabel(
                        emb_inner,
                        text=emb["footer"],
                        font=ctk.CTkFont(size=10),
                        text_color=TEXT_MUTED,
                        anchor="w",
                    ).pack(fill="x", padx=10, pady=(2, 8))

            # Réactions sous le message
            if msg.get("reactions"):
                react_bar = ctk.CTkFrame(body_col, fg_color="transparent")
                react_bar.pack(anchor="w", pady=(4, 0))
                for r in msg["reactions"]:
                    pill = ctk.CTkFrame(
                        react_bar,
                        fg_color="#262B3A",
                        border_color="#3B4256",
                        border_width=1,
                        corner_radius=6,
                    )
                    pill.pack(side="left", padx=(0, 5))
                    r_lbl = ctk.CTkLabel(
                        pill,
                        text=r["label"],
                        font=ctk.CTkFont(size=11, weight="bold"),
                        text_color=TEXT_PRIMARY,
                        padx=7,
                        pady=2,
                    )
                    r_lbl.pack()
                    if r.get("url"):
                        self._attach_remote_image_async(r["url"], r_lbl, 16, 16, token, circular=False)

        self.after(150, lambda: self.messages_feed_scroll._parent_canvas.yview_moveto(1.0))

    def _send_quick_chat_message(self):
        txt = self.entry_quick_chat.get().strip()
        if not txt:
            return
        cid = self.selected_channel_id or self.entry_channel_id.get().strip()
        if not cid or not cid.isdigit():
            messagebox.showwarning("Salon non sélectionné", "Choisis d'abord un salon dans la liste à gauche.")
            return

        if hasattr(self.bot, "send_plain_text"):
            self.bot.send_plain_text(cid, txt)
        else:
            self.bot.send_message({
                "channel_id": cid,
                "content": txt,
                "use_embed": False,
            })

        self.entry_quick_chat.delete(0, "end")
        self.after(900, self._load_messages_for_selected_channel)

    # -------------------------------------------------------------------------
    # COMPOSER VIEW
    # -------------------------------------------------------------------------
    def _build_composer_view(self):
        self.view_composer.grid_columnconfigure(0, weight=1)
        self.view_composer.grid_columnconfigure(1, weight=1)
        self.view_composer.grid_rowconfigure(0, weight=1)

        left = ctk.CTkScrollableFrame(
            self.view_composer,
            fg_color=UI_CARD,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=12,
        )
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        right = ctk.CTkScrollableFrame(
            self.view_composer,
            fg_color=UI_CARD,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=12,
        )
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        c_top = ctk.CTkFrame(left, fg_color=UI_CARD_ALT, border_color=UI_BORDER, border_width=1, corner_radius=10)
        c_top.pack(fill="x", padx=10, pady=(10, 8))
        c_top.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(c_top, text="SALON CIBLE", font=ctk.CTkFont(size=10, weight="bold"), text_color=ACCENT_CYAN).grid(
            row=0, column=0, columnspan=3, padx=12, pady=(8, 2), sticky="w"
        )

        ctk.CTkLabel(c_top, text="ID Salon", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).grid(
            row=1, column=0, padx=12, pady=6, sticky="w"
        )
        self.entry_channel_id = ctk.CTkEntry(
            c_top, width=210, fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1, placeholder_text="123456789012345678"
        )
        self.entry_channel_id.grid(row=1, column=1, padx=6, pady=6, sticky="w")

        self.switch_use_embed = ctk.CTkSwitch(
            c_top,
            text="Embed actif",
            progress_color=ACCENT_CYAN,
            command=self._on_editor_change,
        )
        self.switch_use_embed.select()
        self.switch_use_embed.grid(row=1, column=2, padx=12, pady=6)

        ctk.CTkLabel(c_top, text="Texte", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).grid(
            row=2, column=0, padx=12, pady=(4, 12), sticky="w"
        )
        self.entry_content = ctk.CTkEntry(
            c_top,
            fg_color=UI_INPUT,
            border_color=UI_BORDER,
            border_width=1,
            placeholder_text="Message texte au-dessus de l'embed",
        )
        self.entry_content.grid(row=2, column=1, columnspan=2, padx=(6, 12), pady=(4, 12), sticky="ew")
        self.entry_content.bind("<KeyRelease>", lambda _e: self._on_editor_change())

        c_emb = ctk.CTkFrame(left, fg_color=UI_CARD_ALT, border_color=UI_BORDER, border_width=1, corner_radius=10)
        c_emb.pack(fill="x", padx=10, pady=(0, 8))

        ctk.CTkLabel(c_emb, text="CONTENU EMBED", font=ctk.CTkFont(size=10, weight="bold"), text_color=ACCENT_CYAN).pack(
            anchor="w", padx=12, pady=(8, 2)
        )

        pal_row = ctk.CTkFrame(c_emb, fg_color="transparent")
        pal_row.pack(fill="x", padx=12, pady=(4, 6))

        ctk.CTkLabel(pal_row, text="Couleur :", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).pack(side="left", padx=(0, 6))
        self.color_btn = ctk.CTkButton(
            pal_row,
            text=self.selected_color,
            fg_color=self.selected_color,
            text_color="#051018",
            font=ctk.CTkFont(size=11, weight="bold"),
            width=96,
            height=26,
            corner_radius=6,
            command=self._pick_color,
        )
        self.color_btn.pack(side="left", padx=4)

        for col in ["#47E3FF", "#8B5CF6", "#22C55E", "#F59E0B", "#EF4444", "#EC4899"]:
            ctk.CTkButton(
                pal_row,
                text="",
                width=22,
                height=22,
                corner_radius=5,
                fg_color=col,
                hover_color=col,
                command=lambda c=col: self._set_color(c),
            ).pack(side="left", padx=2)

        row_at = ctk.CTkFrame(c_emb, fg_color="transparent")
        row_at.pack(fill="x", padx=12, pady=4)
        row_at.grid_columnconfigure(1, weight=1)
        row_at.grid_columnconfigure(3, weight=1)

        ctk.CTkLabel(row_at, text="Auteur", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).grid(row=0, column=0, padx=4, sticky="w")
        self.entry_author = ctk.CTkEntry(row_at, fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1, placeholder_text="Auteur")
        self.entry_author.grid(row=0, column=1, padx=4, sticky="ew")
        self.entry_author.bind("<KeyRelease>", lambda _e: self._on_editor_change())

        ctk.CTkLabel(row_at, text="Titre", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).grid(row=0, column=2, padx=8, sticky="w")
        self.entry_title = ctk.CTkEntry(row_at, fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1, placeholder_text="Titre")
        self.entry_title.grid(row=0, column=3, padx=4, sticky="ew")
        self.entry_title.bind("<KeyRelease>", lambda _e: self._on_editor_change())

        ctk.CTkLabel(c_emb, text="Description", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).pack(
            anchor="w", padx=14, pady=(6, 2)
        )
        self.txt_description = ctk.CTkTextbox(c_emb, height=84, fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1)
        self.txt_description.pack(fill="x", padx=14, pady=(0, 6))
        self.txt_description.bind("<KeyRelease>", lambda _e: self._on_editor_change())

        m_row = ctk.CTkFrame(c_emb, fg_color="transparent")
        m_row.pack(fill="x", padx=12, pady=4)
        m_row.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(m_row, text="Média", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).grid(
            row=0, column=0, padx=4, pady=4, sticky="w"
        )
        self.entry_media = ctk.CTkEntry(
            m_row, fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1, placeholder_text="URL image/vidéo ou fichier local"
        )
        self.entry_media.grid(row=0, column=1, padx=4, pady=4, sticky="ew")
        self.entry_media.bind("<KeyRelease>", lambda _e: self._on_editor_change())

        ctk.CTkButton(
            m_row,
            text="Fichier",
            width=74,
            height=28,
            corner_radius=6,
            fg_color=UI_INPUT,
            hover_color=UI_CARD,
            border_color=UI_BORDER,
            border_width=1,
            command=self._browse_media,
        ).grid(row=0, column=2, padx=4, pady=4)

        ctk.CTkLabel(m_row, text="Footer", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).grid(
            row=1, column=0, padx=4, pady=(4, 10), sticky="w"
        )
        self.entry_footer = ctk.CTkEntry(
            m_row, fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1, placeholder_text="Texte de pied d'embed"
        )
        self.entry_footer.grid(row=1, column=1, columnspan=2, padx=4, pady=(4, 10), sticky="ew")
        self.entry_footer.bind("<KeyRelease>", lambda _e: self._on_editor_change())

        c_fld = ctk.CTkFrame(left, fg_color=UI_CARD_ALT, border_color=UI_BORDER, border_width=1, corner_radius=10)
        c_fld.pack(fill="x", padx=10, pady=(0, 8))

        f_in = ctk.CTkFrame(c_fld, fg_color="transparent")
        f_in.pack(fill="x", padx=10, pady=(8, 4))
        self.entry_field_name = ctk.CTkEntry(f_in, width=120, fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1, placeholder_text="Champ")
        self.entry_field_name.pack(side="left", padx=3)
        self.entry_field_val = ctk.CTkEntry(f_in, width=165, fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1, placeholder_text="Valeur")
        self.entry_field_val.pack(side="left", padx=3)
        self.chk_field_inline = ctk.CTkCheckBox(f_in, text="Inline", width=56)
        self.chk_field_inline.pack(side="left", padx=4)
        ctk.CTkButton(
            f_in,
            text="+",
            width=34,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color="#051018",
            font=ctk.CTkFont(weight="bold"),
            command=self._add_field,
        ).pack(side="left", padx=2)
        ctk.CTkButton(
            f_in,
            text="Vider",
            width=56,
            fg_color=UI_INPUT,
            hover_color=UI_CARD,
            border_color=UI_BORDER,
            border_width=1,
            command=self._clear_fields,
        ).pack(side="left", padx=2)

        self.fields_listbox = ctk.CTkTextbox(
            c_fld, height=48, fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1, state="disabled"
        )
        self.fields_listbox.pack(fill="x", padx=10, pady=(0, 10))

        c_chain = ctk.CTkFrame(left, fg_color=UI_CARD_ALT, border_color=UI_BORDER, border_width=1, corner_radius=10)
        c_chain.pack(fill="x", padx=10, pady=(0, 8))

        ch_hdr = ctk.CTkFrame(c_chain, fg_color="transparent")
        ch_hdr.pack(fill="x", padx=12, pady=(8, 4))
        ctk.CTkLabel(ch_hdr, text="SÉQUENCE DE MESSAGES", font=ctk.CTkFont(size=10, weight="bold"), text_color=ACCENT_PURPLE).pack(
            side="left"
        )
        ctk.CTkButton(
            ch_hdr,
            text="+ Ajouter message",
            fg_color=ACCENT_PURPLE,
            hover_color=ACCENT_PURPLE_HOVER,
            height=26,
            corner_radius=6,
            command=self._add_new_message_to_sequence,
        ).pack(side="right", padx=(0, 4))
        ctk.CTkButton(
            ch_hdr,
            text="Reset",
            fg_color=UI_INPUT,
            hover_color=UI_CARD,
            border_color=UI_BORDER,
            border_width=1,
            height=26,
            width=66,
            corner_radius=6,
            command=self._reset_sequence,
        ).pack(side="right", padx=4)

        self.sequence_buttons_frame = ctk.CTkFrame(c_chain, fg_color="transparent")
        self.sequence_buttons_frame.pack(fill="x", padx=12, pady=(2, 10))

        c_sched = ctk.CTkFrame(left, fg_color=UI_CARD_ALT, border_color=UI_BORDER, border_width=1, corner_radius=10)
        c_sched.pack(fill="x", padx=10, pady=(0, 8))

        ctk.CTkLabel(
            c_sched,
            text="PLANIFIER UN ENVOI (YYYY-MM-DD HH:MM)",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=TEXT_SECONDARY,
        ).pack(anchor="w", padx=12, pady=(8, 4))

        sc_row = ctk.CTkFrame(c_sched, fg_color="transparent")
        sc_row.pack(fill="x", padx=12, pady=(0, 10))

        default_dt = (datetime.datetime.now() + datetime.timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M")
        self.entry_schedule_dt = ctk.CTkEntry(
            sc_row, width=170, fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1, placeholder_text="YYYY-MM-DD HH:MM"
        )
        self.entry_schedule_dt.insert(0, default_dt)
        self.entry_schedule_dt.pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            sc_row,
            text="Programmer",
            fg_color="#E67E22",
            hover_color="#C86A19",
            corner_radius=6,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._schedule_current_message,
        ).pack(side="left")

        c_save = ctk.CTkFrame(left, fg_color=UI_CARD_ALT, border_color=UI_BORDER, border_width=1, corner_radius=10)
        c_save.pack(fill="x", padx=10, pady=(0, 10))

        s_row = ctk.CTkFrame(c_save, fg_color="transparent")
        s_row.pack(fill="x", padx=12, pady=10)

        self.entry_preset_quick = ctk.CTkEntry(
            s_row, fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1, placeholder_text="Nom du preset JSON"
        )
        self.entry_preset_quick.pack(side="left", fill="x", expand=True, padx=(0, 8))

        ctk.CTkButton(
            s_row,
            text="Sauvegarder JSON",
            fg_color="#22C55E",
            hover_color="#16A34A",
            text_color="#051018",
            corner_radius=6,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._save_preset_from_compose,
        ).pack(side="right")

        ctk.CTkLabel(
            right,
            text="APERÇU DISCORD EN DIRECT",
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
            text_color=ACCENT_CYAN,
        ).pack(anchor="w", padx=14, pady=(12, 6))

        msg_box = ctk.CTkFrame(
            right,
            fg_color=DC_PREVIEW_BG,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=12,
        )
        msg_box.pack(fill="x", padx=12, pady=(0, 10))

        hdr_msg = ctk.CTkFrame(msg_box, fg_color="transparent")
        hdr_msg.pack(fill="x", padx=14, pady=(14, 4))

        self.preview_avatar_lbl = ctk.CTkLabel(hdr_msg, text="", width=38, height=38)
        self.preview_avatar_lbl.pack(side="left", padx=(0, 10))
        self._load_avatar_image(None)

        name_col = ctk.CTkFrame(hdr_msg, fg_color="transparent")
        name_col.pack(side="left", fill="x", expand=True)

        name_line = ctk.CTkFrame(name_col, fg_color="transparent")
        name_line.pack(anchor="w")

        self.preview_bot_name_lbl = ctk.CTkLabel(
            name_line,
            text=self.bot_display_name,
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.preview_bot_name_lbl.pack(side="left")

        ctk.CTkLabel(
            name_line,
            text=" BOT ",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#FFFFFF",
            fg_color=DC_BLURPLE,
            corner_radius=4,
        ).pack(side="left", padx=6)

        self.preview_slot_badge = ctk.CTkLabel(
            name_line,
            text="Message #1",
            font=ctk.CTkFont(family="Consolas", size=10, weight="bold"),
            text_color=ACCENT_CYAN,
        )
        self.preview_slot_badge.pack(side="left", padx=6)

        self.preview_content_lbl = ctk.CTkLabel(
            name_col,
            text="",
            justify="left",
            anchor="w",
            wraplength=430,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(size=13),
        )
        self.preview_content_lbl.pack(anchor="w", pady=(3, 0))

        self.embed_outer = ctk.CTkFrame(msg_box, fg_color=self.selected_color, corner_radius=6)
        self.embed_outer.pack(fill="x", padx=14, pady=(8, 12))

        self.embed_inner = ctk.CTkFrame(self.embed_outer, fg_color=DC_PREVIEW_EMBED, corner_radius=5)
        self.embed_inner.pack(fill="x", padx=(4, 0), pady=0)

        self.preview_author_lbl = ctk.CTkLabel(
            self.embed_inner, text="", font=ctk.CTkFont(size=11, weight="bold"), text_color=TEXT_PRIMARY, anchor="w"
        )
        self.preview_author_lbl.pack(fill="x", padx=14, pady=(12, 2))

        self.preview_title_lbl = ctk.CTkLabel(
            self.embed_inner,
            text="Titre de l'Embed",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#FFFFFF",
            anchor="w",
            wraplength=410,
        )
        self.preview_title_lbl.pack(fill="x", padx=14, pady=(2, 4))

        self.preview_desc_lbl = ctk.CTkLabel(
            self.embed_inner,
            text="Aperçu de ta description...",
            font=ctk.CTkFont(size=12),
            text_color="#CBD5E1",
            justify="left",
            anchor="nw",
            wraplength=410,
        )
        self.preview_desc_lbl.pack(fill="x", padx=14, pady=(0, 8))

        self.preview_image_lbl = ctk.CTkLabel(self.embed_inner, text="", anchor="w")
        self.preview_image_lbl.pack(fill="x", padx=14, pady=(0, 8))

        self.preview_footer_lbl = ctk.CTkLabel(
            self.embed_inner,
            text="",
            font=ctk.CTkFont(size=10),
            text_color=TEXT_MUTED,
            anchor="w",
            wraplength=410,
        )
        self.preview_footer_lbl.pack(fill="x", padx=14, pady=(0, 12))

        self.preview_chain_summary_lbl = ctk.CTkLabel(
            msg_box,
            text="",
            font=ctk.CTkFont(size=11, slant="italic"),
            text_color=ACCENT_PURPLE,
            anchor="w",
        )
        self.preview_chain_summary_lbl.pack(fill="x", padx=16, pady=(0, 10))

        status_card = ctk.CTkFrame(
            right,
            fg_color=DC_PREVIEW_BG,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=12,
        )
        status_card.pack(fill="x", padx=12, pady=(0, 12))

        ctk.CTkLabel(
            status_card,
            text="APERÇU STATUT",
            font=ctk.CTkFont(family="Consolas", size=10, weight="bold"),
            text_color=ACCENT_PURPLE,
        ).pack(anchor="w", padx=14, pady=(10, 4))

        st_body = ctk.CTkFrame(status_card, fg_color="transparent")
        st_body.pack(fill="x", padx=14, pady=(0, 12))

        self.preview_status_img_badge = ctk.CTkLabel(
            st_body,
            text="IMG",
            width=46,
            height=46,
            corner_radius=8,
            fg_color=DC_PREVIEW_EMBED,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Consolas", size=10, weight="bold"),
        )
        self.preview_status_img_badge.pack(side="left", padx=(0, 10))

        st_txt_col = ctk.CTkFrame(st_body, fg_color="transparent")
        st_txt_col.pack(side="left", fill="x", expand=True)

        self.preview_status_activity_lbl = ctk.CTkLabel(
            st_txt_col,
            text="Joue à — Aucune activité",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        )
        self.preview_status_activity_lbl.pack(fill="x")

        self.preview_status_img_lbl = ctk.CTkLabel(
            st_txt_col,
            text="Image statut : aucune",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_SECONDARY,
            anchor="w",
        )
        self.preview_status_img_lbl.pack(fill="x")

    def _read_current_form_dict(self) -> dict:
        return {
            "content": self.entry_content.get().strip(),
            "use_embed": bool(self.switch_use_embed.get()),
            "color": self.selected_color,
            "author": self.entry_author.get().strip(),
            "title": self.entry_title.get().strip(),
            "description": self.txt_description.get("1.0", "end").strip(),
            "media": self.entry_media.get().strip(),
            "footer": self.entry_footer.get().strip(),
            "fields": list(self.extra_fields),
        }

    def _write_form_from_dict(self, item: dict):
        self.entry_content.delete(0, "end")
        self.entry_content.insert(0, str(item.get("content", "")))

        if item.get("use_embed", True):
            self.switch_use_embed.select()
        else:
            self.switch_use_embed.deselect()

        self._set_color(str(item.get("color", ACCENT_CYAN)), sync_only=True)

        self.entry_author.delete(0, "end")
        self.entry_author.insert(0, str(item.get("author", "")))

        self.entry_title.delete(0, "end")
        self.entry_title.insert(0, str(item.get("title", "")))

        self.txt_description.delete("1.0", "end")
        self.txt_description.insert("1.0", str(item.get("description", "")))

        self.entry_media.delete(0, "end")
        self.entry_media.insert(0, str(item.get("media", "")))

        self.entry_footer.delete(0, "end")
        self.entry_footer.insert(0, str(item.get("footer", "")))

        self.extra_fields = list(item.get("fields", []))
        self._render_fields_preview()

    def _on_editor_change(self):
        if 0 <= self.editing_index < len(self.sequence_messages):
            self.sequence_messages[self.editing_index] = self._read_current_form_dict()
        self._refresh_sequence_buttons()
        self._update_live_preview()

    def _add_new_message_to_sequence(self):
        self.sequence_messages[self.editing_index] = self._read_current_form_dict()
        new_msg = self._empty_message_dict()
        self.sequence_messages.append(new_msg)
        self.editing_index = len(self.sequence_messages) - 1
        self._write_form_from_dict(new_msg)
        self._refresh_sequence_buttons()
        self._update_live_preview()
        self.log(f"[SUITE] Message #{self.editing_index + 1} créé et sélectionné.")

    def _select_sequence_message(self, idx: int):
        if not (0 <= idx < len(self.sequence_messages)):
            return
        self.sequence_messages[self.editing_index] = self._read_current_form_dict()
        self.editing_index = idx
        self._write_form_from_dict(self.sequence_messages[idx])
        self._refresh_sequence_buttons()
        self._update_live_preview()

    def _reset_sequence(self):
        self.sequence_messages = [self._empty_message_dict()]
        self.editing_index = 0
        self._write_form_from_dict(self.sequence_messages[0])
        self._refresh_sequence_buttons()
        self._update_live_preview()

    def _refresh_sequence_buttons(self):
        for w in self.sequence_buttons_frame.winfo_children():
            w.destroy()

        for idx, msg in enumerate(self.sequence_messages):
            label_txt = msg.get("title") or msg.get("content") or "Embed / Message"
            btn_text = f"#{idx + 1} : {label_txt[:22]}"
            is_active = idx == self.editing_index
            btn = ctk.CTkButton(
                self.sequence_buttons_frame,
                text=btn_text,
                height=28,
                corner_radius=6,
                fg_color=ACCENT_CYAN if is_active else UI_INPUT,
                hover_color=ACCENT_CYAN_HOVER if is_active else UI_CARD,
                text_color="#051018" if is_active else TEXT_PRIMARY,
                border_color=UI_BORDER,
                border_width=0 if is_active else 1,
                font=ctk.CTkFont(size=11, weight="bold" if is_active else "normal"),
                command=lambda i=idx: self._select_sequence_message(i),
            )
            btn.pack(side="left", padx=(0, 6), pady=2)

    def _build_presets_view(self):
        box = ctk.CTkFrame(
            self.view_presets,
            fg_color=UI_CARD,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=12,
        )
        box.pack(fill="both", expand=True)

        ctk.CTkLabel(
            box,
            text=f"PRESETS APPDATA : {PRESETS_FILE}",
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
            text_color=ACCENT_CYAN,
        ).pack(anchor="w", padx=14, pady=(12, 4))

        bar = ctk.CTkFrame(box, fg_color="transparent")
        bar.pack(fill="x", padx=14, pady=6)

        self.preset_menu = ctk.CTkOptionMenu(
            bar,
            values=["Aucun preset"],
            width=260,
            fg_color=UI_INPUT,
            button_color=ACCENT_CYAN,
            button_hover_color=ACCENT_CYAN_HOVER,
            text_color=TEXT_PRIMARY,
            command=self._show_preset_json,
        )
        self.preset_menu.pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            bar,
            text="Charger dans Éditeur",
            fg_color=ACCENT_PURPLE,
            hover_color=ACCENT_PURPLE_HOVER,
            corner_radius=8,
            command=self._load_selected_preset,
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            bar,
            text="Envoyer",
            fg_color="#22C55E",
            hover_color="#16A34A",
            text_color="#051018",
            font=ctk.CTkFont(weight="bold"),
            corner_radius=8,
            command=self._load_and_send_preset,
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            bar,
            text="Supprimer",
            fg_color="#EF4444",
            hover_color="#DC2626",
            corner_radius=8,
            command=self._delete_selected_preset,
        ).pack(side="left", padx=4)

        self.preset_preview_box = ctk.CTkTextbox(
            box,
            fg_color=UI_INPUT,
            border_color=UI_BORDER,
            border_width=1,
            text_color="#E2E8F0",
            font=ctk.CTkFont(family="Consolas", size=12),
        )
        self.preset_preview_box.pack(fill="both", expand=True, padx=14, pady=(6, 14))
        self.preset_preview_box.bind("<KeyRelease>", self._on_preset_json_edited)

    def _on_preset_json_edited(self, _event=None):
        if self._preset_sync_job is not None:
            self.after_cancel(self._preset_sync_job)
        self._preset_sync_job = self.after(350, self._sync_edited_preset_json)

    def _sync_edited_preset_json(self):
        self._preset_sync_job = None
        raw_text = self.preset_preview_box.get("1.0", "end").strip()
        if not raw_text:
            return
        try:
            parsed = json.loads(raw_text)
        except Exception:
            return

        if not isinstance(parsed, dict):
            return

        self._apply_payload(parsed)
        name = self.preset_menu.get()
        presets = self._read_presets()
        if name in presets:
            presets[name] = parsed
            self._write_presets(presets)

    def _build_scheduled_view(self):
        box = ctk.CTkFrame(
            self.view_scheduled,
            fg_color=UI_CARD,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=12,
        )
        box.pack(fill="both", expand=True)

        hdr = ctk.CTkFrame(box, fg_color="transparent")
        hdr.pack(fill="x", padx=14, pady=(12, 8))

        ctk.CTkLabel(
            hdr,
            text="MESSAGES PROGRAMMÉS",
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            text_color=ACCENT_CYAN,
        ).pack(side="left")

        ctk.CTkButton(
            hdr,
            text="Rafraîchir",
            width=96,
            corner_radius=8,
            fg_color=UI_INPUT,
            hover_color=UI_CARD_ALT,
            border_color=UI_BORDER,
            border_width=1,
            command=self._refresh_scheduled_view,
        ).pack(side="right", padx=(6, 0))

        ctk.CTkButton(
            hdr,
            text="Supprimer Envoyés",
            width=136,
            corner_radius=8,
            fg_color="#EF4444",
            hover_color="#DC2626",
            command=self._clear_sent_scheduled,
        ).pack(side="right")

        self.scheduled_scroll = ctk.CTkScrollableFrame(
            box, fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1, corner_radius=10
        )
        self.scheduled_scroll.pack(fill="both", expand=True, padx=14, pady=(0, 14))

    def _schedule_current_message(self):
        dt_str = self.entry_schedule_dt.get().strip()
        try:
            run_dt = datetime.datetime.strptime(dt_str, "%Y-%m-%d %H:%M")
        except ValueError:
            messagebox.showwarning("Format date invalide", "Utilise le format : YYYY-MM-DD HH:MM")
            return

        payload = self._collect_payload()
        if not payload.get("channel_id", "").isdigit():
            messagebox.showwarning("Salon manquant", "Choisis un salon dans la section Serveurs ou renseigne l'ID.")
            return

        entry = {
            "id": int(time.time() * 1000),
            "run_at": run_dt.strftime("%Y-%m-%d %H:%M"),
            "status": "En attente",
            "payload": payload,
        }
        self.scheduled_items.append(entry)
        self._write_scheduled()
        self._refresh_scheduled_view()
        self.log(f"[PROGRAMMÉ] Envoi prévu le {entry['run_at']} dans le salon {payload['channel_id']}.")

    def _tick_scheduler(self):
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        list_updated = False

        for item in self.scheduled_items:
            if item.get("status") == "En attente" and item.get("run_at", "") <= now_str:
                if self.bot.is_running and self.bot.client and self.bot.client.is_ready():
                    item["status"] = "En cours"
                    list_updated = True
                    target_id = item.get("id")
                    payload_copy = json.loads(json.dumps(item.get("payload", {})))

                    def _on_done(ok: bool, sid=target_id):
                        def _ui():
                            for x in self.scheduled_items:
                                if x.get("id") == sid:
                                    x["status"] = "Envoyé" if ok else "Échec"
                            self._write_scheduled()
                            if self.active_nav == "scheduled":
                                self._refresh_scheduled_view()

                        self.after(0, _ui)

                    self.bot.send_message(payload_copy, on_complete=_on_done)
                else:
                    self.log(f"[PROGRAMMÉ] En attente : bot déconnecté pour l'envoi de {item.get('run_at')}.")

        if list_updated:
            self._write_scheduled()
            if self.active_nav == "scheduled":
                self._refresh_scheduled_view()

        self.after(5000, self._tick_scheduler)

    def _refresh_scheduled_view(self):
        for w in self.scheduled_scroll.winfo_children():
            w.destroy()

        if not self.scheduled_items:
            ctk.CTkLabel(
                self.scheduled_scroll,
                text="Aucun message programmé pour le moment.",
                text_color=TEXT_MUTED,
            ).pack(pady=24)
            return

        for item in self.scheduled_items:
            card = ctk.CTkFrame(
                self.scheduled_scroll, fg_color=UI_CARD_ALT, border_color=UI_BORDER, border_width=1, corner_radius=8
            )
            card.pack(fill="x", padx=6, pady=5)

            p = item.get("payload", {})
            title = p.get("title") or p.get("content") or "(Embed sans titre)"
            info_txt = f"[{item.get('status')}]  {item.get('run_at')}  •  Salon: {p.get('channel_id')}  •  {title}"

            ctk.CTkLabel(
                card,
                text=info_txt,
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color=TEXT_PRIMARY,
                anchor="w",
            ).pack(side="left", padx=12, pady=10, fill="x", expand=True)

            item_id = item.get("id")
            ctk.CTkButton(
                card,
                text="Charger",
                width=78,
                height=28,
                corner_radius=6,
                fg_color=ACCENT_PURPLE,
                hover_color=ACCENT_PURPLE_HOVER,
                command=lambda payload=p: (self._apply_payload(payload), self._switch_nav("composer")),
            ).pack(side="left", padx=4)

            ctk.CTkButton(
                card,
                text="Supprimer",
                width=84,
                height=28,
                corner_radius=6,
                fg_color="#EF4444",
                hover_color="#DC2626",
                command=lambda sid=item_id: self._delete_scheduled_item(sid),
            ).pack(side="left", padx=(4, 10))

    def _delete_scheduled_item(self, item_id):
        self.scheduled_items = [x for x in self.scheduled_items if x.get("id") != item_id]
        self._write_scheduled()
        self._refresh_scheduled_view()

    def _clear_sent_scheduled(self):
        self.scheduled_items = [x for x in self.scheduled_items if x.get("status") != "Envoyé"]
        self._write_scheduled()
        self._refresh_scheduled_view()

    def _read_scheduled(self) -> list[dict]:
        if not os.path.isfile(SCHEDULED_FILE):
            return []
        try:
            with open(SCHEDULED_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except Exception:
            return []

    def _write_scheduled(self):
        with open(SCHEDULED_FILE, "w", encoding="utf-8") as f:
            json.dump(self.scheduled_items, f, indent=2, ensure_ascii=False)

    def _build_settings_view(self):
        scroll = ctk.CTkScrollableFrame(
            self.view_settings,
            fg_color=UI_CARD,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=12,
        )
        scroll.pack(fill="both", expand=True)

        sec_bot = ctk.CTkFrame(scroll, fg_color=UI_CARD_ALT, border_color=UI_BORDER, border_width=1, corner_radius=10)
        sec_bot.pack(fill="x", padx=14, pady=(14, 8))

        ctk.CTkLabel(sec_bot, text="CONNEXION DU BOT", font=ctk.CTkFont(size=12, weight="bold"), text_color=ACCENT_CYAN).pack(
            anchor="w", padx=14, pady=(12, 6)
        )

        ctk.CTkLabel(sec_bot, text="Token Discord", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).pack(
            anchor="w", padx=14, pady=(2, 2)
        )
        self.entry_token = ctk.CTkEntry(
            sec_bot, width=520, show="*", fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1, placeholder_text="Token de ton bot"
        )
        self.entry_token.pack(anchor="w", padx=14, pady=(0, 6))

        self.chk_show_token = ctk.CTkCheckBox(
            sec_bot,
            text="Afficher le token",
            command=lambda: self.entry_token.configure(show="" if self.chk_show_token.get() else "*"),
        )
        self.chk_show_token.pack(anchor="w", padx=14, pady=(0, 8))

        ctk.CTkLabel(sec_bot, text="ID Salon par défaut", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).pack(
            anchor="w", padx=14, pady=(2, 2)
        )
        self.entry_default_channel = ctk.CTkEntry(
            sec_bot, width=260, fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1, placeholder_text="123456789012345678"
        )
        self.entry_default_channel.pack(anchor="w", padx=14, pady=(0, 10))

        b_conn = ctk.CTkFrame(sec_bot, fg_color="transparent")
        b_conn.pack(anchor="w", padx=14, pady=(0, 14))

        ctk.CTkButton(
            b_conn,
            text="Enregistrer",
            fg_color=ACCENT_PURPLE,
            hover_color=ACCENT_PURPLE_HOVER,
            corner_radius=8,
            command=self._save_config,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            b_conn,
            text="Connecter",
            fg_color="#22C55E",
            hover_color="#16A34A",
            text_color="#051018",
            font=ctk.CTkFont(weight="bold"),
            corner_radius=8,
            command=self._connect_bot,
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            b_conn,
            text="Déconnecter",
            fg_color="#EF4444",
            hover_color="#DC2626",
            corner_radius=8,
            command=self._disconnect_bot,
        ).pack(side="left", padx=4)

        sec_status = ctk.CTkFrame(scroll, fg_color=UI_CARD_ALT, border_color=UI_BORDER, border_width=1, corner_radius=10)
        sec_status.pack(fill="x", padx=14, pady=8)

        ctk.CTkLabel(
            sec_status,
            text="STATUT & IMAGE DU STATUT",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=ACCENT_CYAN,
        ).pack(anchor="w", padx=14, pady=(12, 6))

        st_row = ctk.CTkFrame(sec_status, fg_color="transparent")
        st_row.pack(fill="x", padx=14, pady=4)

        ctk.CTkLabel(st_row, text="Visibilité :", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).pack(side="left", padx=(0, 8))
        self.status_menu = ctk.CTkOptionMenu(
            st_row,
            values=["En ligne", "Inactif", "Ne pas déranger", "Hors ligne"],
            width=165,
            fg_color=UI_INPUT,
            button_color=ACCENT_CYAN,
            button_hover_color=ACCENT_CYAN_HOVER,
            command=self._on_status_changed,
        )
        self.status_menu.set("En ligne")
        self.status_menu.pack(side="left", padx=(0, 14))

        ctk.CTkLabel(st_row, text="Activité :", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).pack(side="left", padx=(0, 8))
        self.activity_type_menu = ctk.CTkOptionMenu(
            st_row,
            values=["Joue à", "Regarde", "Écoute", "En compétition"],
            width=145,
            fg_color=UI_INPUT,
            button_color=UI_CARD,
            button_hover_color=UI_CARD_ALT,
            command=lambda _v: (self._sync_status_ui(), self._update_live_preview()),
        )
        self.activity_type_menu.set("Joue à")
        self.activity_type_menu.pack(side="left", padx=(0, 8))

        self.entry_activity_text = ctk.CTkEntry(
            st_row, width=250, fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1, placeholder_text="Ex: Mansion Universe"
        )
        self.entry_activity_text.pack(side="left", padx=4)
        self.entry_activity_text.bind("<KeyRelease>", lambda _e: (self._sync_status_ui(), self._update_live_preview()))

        img_st_row = ctk.CTkFrame(sec_status, fg_color="transparent")
        img_st_row.pack(fill="x", padx=14, pady=(8, 4))

        ctk.CTkLabel(img_st_row, text="Image statut :", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).pack(
            side="left", padx=(0, 8)
        )
        self.entry_status_image = ctk.CTkEntry(
            img_st_row,
            width=290,
            fg_color=UI_INPUT,
            border_color=UI_BORDER,
            border_width=1,
            placeholder_text="URL image ou clé asset RPC",
        )
        self.entry_status_image.pack(side="left", padx=(0, 8))
        self.entry_status_image.bind("<KeyRelease>", lambda _e: self._update_live_preview())

        ctk.CTkLabel(img_st_row, text="Texte image :", text_color=TEXT_SECONDARY, font=ctk.CTkFont(size=12)).pack(
            side="left", padx=(6, 6)
        )
        self.entry_status_image_text = ctk.CTkEntry(
            img_st_row,
            width=190,
            fg_color=UI_INPUT,
            border_color=UI_BORDER,
            border_width=1,
            placeholder_text="Optionnel (survol)",
        )
        self.entry_status_image_text.pack(side="left", padx=4)

        act_btns = ctk.CTkFrame(sec_status, fg_color="transparent")
        act_btns.pack(anchor="w", padx=14, pady=(10, 14))

        ctk.CTkButton(
            act_btns,
            text="Appliquer Statut & Image",
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color="#051018",
            font=ctk.CTkFont(weight="bold"),
            corner_radius=8,
            command=self._apply_presence,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            act_btns,
            text="Effacer Activité",
            fg_color=UI_INPUT,
            hover_color=UI_CARD,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=8,
            command=self._clear_activity,
        ).pack(side="left")

        sec_bg = ctk.CTkFrame(scroll, fg_color=UI_CARD_ALT, border_color=UI_BORDER, border_width=1, corner_radius=10)
        sec_bg.pack(fill="x", padx=14, pady=(8, 14))

        ctk.CTkLabel(
            sec_bg,
            text="ARRIÈRE-PLAN IMAGE",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=ACCENT_CYAN,
        ).pack(anchor="w", padx=14, pady=(12, 6))

        bg_row = ctk.CTkFrame(sec_bg, fg_color="transparent")
        bg_row.pack(fill="x", padx=14, pady=(2, 14))

        self.entry_bg_path = ctk.CTkEntry(
            bg_row, fg_color=UI_INPUT, border_color=UI_BORDER, border_width=1, placeholder_text="Chemin image (.png, .jpg, .webp)"
        )
        self.entry_bg_path.pack(side="left", fill="x", expand=True, padx=(0, 8))

        ctk.CTkButton(
            bg_row,
            text="Choisir Image",
            fg_color=ACCENT_PURPLE,
            hover_color=ACCENT_PURPLE_HOVER,
            corner_radius=8,
            command=self._browse_bg_image,
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            bg_row,
            text="Retirer",
            fg_color=UI_INPUT,
            hover_color=UI_CARD,
            border_color=UI_BORDER,
            border_width=1,
            corner_radius=8,
            command=self._clear_bg_image,
        ).pack(side="left", padx=4)

    def _on_status_changed(self, _value: str):
        self._sync_status_ui()

    def _apply_presence(self):
        status_img = self.entry_status_image.get().strip()
        status_img_txt = self.entry_status_image_text.get().strip()
        try:
            self.bot.update_presence(
                status_label=self.status_menu.get(),
                activity_type=self.activity_type_menu.get(),
                activity_text=self.entry_activity_text.get().strip(),
                status_image=status_img,
                status_image_text=status_img_txt,
            )
        except TypeError:
            self.bot.update_presence(
                status_label=self.status_menu.get(),
                activity_type=self.activity_type_menu.get(),
                activity_text=self.entry_activity_text.get().strip(),
            )
        self._save_config()
        self._sync_status_ui()
        self._update_live_preview()

    def _clear_activity(self):
        self.entry_activity_text.delete(0, "end")
        self.entry_status_image.delete(0, "end")
        self.entry_status_image_text.delete(0, "end")
        self._apply_presence()

    def _connect_bot(self):
        try:
            self.bot.start(
                token=self.entry_token.get(),
                status_label=self.status_menu.get(),
                activity_type=self.activity_type_menu.get(),
                activity_text=self.entry_activity_text.get().strip(),
                status_image=self.entry_status_image.get().strip(),
                status_image_text=self.entry_status_image_text.get().strip(),
            )
        except TypeError:
            self.bot.start(
                token=self.entry_token.get(),
                status_label=self.status_menu.get(),
                activity_type=self.activity_type_menu.get(),
                activity_text=self.entry_activity_text.get().strip(),
            )
        self.after(900, self._sync_status_ui)
        self.after(1500, self._refresh_guilds_and_channels)

    def _disconnect_bot(self):
        self.bot.stop()
        self.after(500, self._sync_status_ui)
        self.after(700, self._refresh_guilds_and_channels)

    def _sync_status_ui(self):
        vis = self.status_menu.get()
        color = STATUS_COLORS.get(vis, STATUS_COLORS["Hors ligne"])

        if self.bot.is_running and self.bot.client and self.bot.client.user:
            self.bot_name_lbl.configure(text=str(self.bot.client.user.name))
            self.status_dot.configure(text_color=color)
        else:
            self.bot_name_lbl.configure(text="Bot déconnecté")
            self.status_dot.configure(text_color=STATUS_COLORS["Hors ligne"])

        act_txt = self.entry_activity_text.get().strip()
        if act_txt and vis != "Hors ligne":
            self.bot_presence_lbl.configure(text=f"{vis} • {self.activity_type_menu.get()} {act_txt}")
        else:
            self.bot_presence_lbl.configure(text=f"Visibilité : {vis}")

    def _set_color(self, hex_color: str, sync_only: bool = False):
        self.selected_color = hex_color
        self.color_btn.configure(text=hex_color, fg_color=hex_color)
        if not sync_only:
            self._on_editor_change()

    def _pick_color(self):
        chosen = colorchooser.askcolor(color=self.selected_color, title="Choisir la couleur de l'Embed")
        if chosen and chosen[1]:
            self._set_color(chosen[1].upper())

    def _browse_media(self):
        path = filedialog.askopenfilename(
            title="Choisir une image ou vidéo",
            filetypes=[
                ("Médias supportés", "*.png *.jpg *.jpeg *.gif *.webp *.mp4 *.webm *.mov"),
                ("Tous les fichiers", "*.*"),
            ],
        )
        if path:
            self.entry_media.delete(0, "end")
            self.entry_media.insert(0, path)
            self._on_editor_change()

    def _browse_bg_image(self):
        path = filedialog.askopenfilename(
            title="Choisir une image d'arrière-plan",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp"), ("Tous les fichiers", "*.*")],
        )
        if path:
            self.entry_bg_path.delete(0, "end")
            self.entry_bg_path.insert(0, path)
            self._set_background_image(path)
            self._save_config()

    def _clear_bg_image(self):
        self.entry_bg_path.delete(0, "end")
        self._set_background_image("")
        self._save_config()

    def _render_media_preview(self, media_str: str):
        self.preview_media_ctk = None
        if not media_str:
            self.preview_image_lbl.configure(image="", text="")
            return

        img: Image.Image | None = None
        if os.path.isfile(media_str):
            lower = media_str.lower()
            if lower.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
                try:
                    img = Image.open(media_str).convert("RGB")
                except Exception:
                    img = None
            else:
                self.preview_image_lbl.configure(image="", text=f"[Vidéo jointe : {os.path.basename(media_str)}]")
                return
        elif media_str.startswith(("http://", "https://")):
            lower = media_str.lower().split("?")[0]
            if lower.endswith((".mp4", ".webm", ".mov")):
                self.preview_image_lbl.configure(image="", text=f"[Lien vidéo : {media_str}]")
                return
            try:
                req = urllib.request.Request(media_str, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    data = resp.read()
                img = Image.open(io.BytesIO(data)).convert("RGB")
            except Exception:
                self.preview_image_lbl.configure(image="", text=f"[Image URL : {media_str}]")
                return
        else:
            self.preview_image_lbl.configure(image="", text=f"[Média : {media_str}]")
            return

        if img is not None:
            max_w = 390
            max_h = 200
            ratio = min(max_w / max(img.width, 1), max_h / max(img.height, 1), 1.0)
            new_w = max(int(img.width * ratio), 1)
            new_h = max(int(img.height * ratio), 1)
            resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
            self.preview_media_ctk = ctk.CTkImage(light_image=resized, dark_image=resized, size=(new_w, new_h))
            self.preview_image_lbl.configure(image=self.preview_media_ctk, text="")
        else:
            self.preview_image_lbl.configure(image="", text=f"[Média : {os.path.basename(media_str)}]")

    def _update_live_preview(self):
        self.preview_bot_name_lbl.configure(text=self.bot_display_name)
        self.preview_slot_badge.configure(text=f"Message #{self.editing_index + 1}")
        self.preview_content_lbl.configure(text=self.entry_content.get().strip())

        if not self.switch_use_embed.get():
            self.embed_outer.configure(fg_color=UI_BORDER)
            self.preview_author_lbl.configure(text="")
            self.preview_title_lbl.configure(text="(Embed désactivé)")
            self.preview_desc_lbl.configure(text="")
            self.preview_footer_lbl.configure(text="")
            self._render_media_preview("")
        else:
            self.embed_outer.configure(fg_color=self.selected_color)
            self.preview_author_lbl.configure(text=self.entry_author.get().strip())
            self.preview_title_lbl.configure(text=self.entry_title.get().strip() or "(Sans titre)")

            desc = self.txt_description.get("1.0", "end").strip()
            if self.extra_fields:
                fields_txt = "\n\n" + "\n".join(f"• {f['name']}: {f['value']}" for f in self.extra_fields)
                desc = (desc + fields_txt).strip()
            self.preview_desc_lbl.configure(text=desc)
            self.preview_footer_lbl.configure(text=self.entry_footer.get().strip())
            self._render_media_preview(self.entry_media.get().strip())

        extra_count = len(self.sequence_messages) - 1
        if extra_count > 0:
            self.preview_chain_summary_lbl.configure(
                text=f"+ {extra_count} message(s) suivant(s) dans la séquence"
            )
        else:
            self.preview_chain_summary_lbl.configure(text="")

        if hasattr(self, "preview_status_activity_lbl"):
            act_type = self.activity_type_menu.get()
            act_txt = self.entry_activity_text.get().strip() or "(Aucun titre)"
            self.preview_status_activity_lbl.configure(text=f"{act_type} — {act_txt}")

            st_img = self.entry_status_image.get().strip()
            if st_img:
                self.preview_status_img_lbl.configure(text=f"Image statut : {st_img[:48]}")
                self.preview_status_img_badge.configure(text="SET", text_color="#22C55E")
            else:
                self.preview_status_img_lbl.configure(text="Image statut : aucune")
                self.preview_status_img_badge.configure(text="IMG", text_color=ACCENT_CYAN)

    def _add_field(self):
        name = self.entry_field_name.get().strip()
        val = self.entry_field_val.get().strip()
        inline = bool(self.chk_field_inline.get())
        if not name or not val:
            messagebox.showwarning("Champ incomplet", "Renseigne un nom et une valeur.")
            return
        self.extra_fields.append({"name": name, "value": val, "inline": inline})
        self.entry_field_name.delete(0, "end")
        self.entry_field_val.delete(0, "end")
        self._render_fields_preview()
        self._on_editor_change()

    def _clear_fields(self):
        self.extra_fields.clear()
        self._render_fields_preview()
        self._on_editor_change()

    def _render_fields_preview(self):
        self.fields_listbox.configure(state="normal")
        self.fields_listbox.delete("1.0", "end")
        for i, f in enumerate(self.extra_fields, 1):
            mode = "inline" if f["inline"] else "bloc"
            self.fields_listbox.insert("end", f"{i}. [{mode}] {f['name']} -> {f['value']}\n")
        self.fields_listbox.configure(state="disabled")

    def _collect_payload(self) -> dict:
        if 0 <= self.editing_index < len(self.sequence_messages):
            self.sequence_messages[self.editing_index] = self._read_current_form_dict()

        base = dict(self.sequence_messages[0])
        base["channel_id"] = self.selected_channel_id or self.entry_channel_id.get().strip()
        if len(self.sequence_messages) > 1:
            base["messages"] = [dict(m) for m in self.sequence_messages]
        return base

    def _apply_payload(self, data: dict):
        if "channel_id" in data:
            cid = str(data.get("channel_id", ""))
            self.entry_channel_id.delete(0, "end")
            self.entry_channel_id.insert(0, cid)
            if cid:
                self.selected_channel_id = cid
                self.active_channel_pill_lbl.configure(text=f"Salon : {cid}")

        if isinstance(data.get("messages"), list) and len(data["messages"]) > 0:
            self.sequence_messages = [dict(m) for m in data["messages"]]
        else:
            single = {k: v for k, v in data.items() if k != "channel_id"}
            self.sequence_messages = [single]

        self.editing_index = 0
        self._write_form_from_dict(self.sequence_messages[0])
        self._refresh_sequence_buttons()
        self._update_live_preview()

    def _read_presets(self) -> dict:
        if not os.path.isfile(PRESETS_FILE):
            return {}
        try:
            with open(PRESETS_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                return loaded if isinstance(loaded, dict) else {}
        except Exception as exc:
            self.log(f"[ERREUR JSON] {exc}")
            return {}

    def _write_presets(self, presets: dict):
        with open(PRESETS_FILE, "w", encoding="utf-8") as f:
            json.dump(presets, f, indent=2, ensure_ascii=False)

    def _save_preset_from_compose(self):
        name = self.entry_preset_quick.get().strip()
        if not name:
            messagebox.showwarning("Nom requis", "Entre un nom de preset.")
            return
        presets = self._read_presets()
        presets[name] = self._collect_payload()
        self._write_presets(presets)
        self._refresh_presets_list(selected=name)
        self.log(f"[SAUVEGARDE] '{name}' -> {PRESETS_FILE}")

    def _refresh_presets_list(self, selected: str | None = None):
        presets = self._read_presets()
        names = list(presets.keys())
        if not names:
            self.preset_menu.configure(values=["Aucun preset"])
            self.preset_menu.set("Aucun preset")
            self.preset_preview_box.delete("1.0", "end")
            return
        self.preset_menu.configure(values=names)
        target = selected if selected in names else names[0]
        self.preset_menu.set(target)
        self._show_preset_json(target)

    def _show_preset_json(self, name: str):
        presets = self._read_presets()
        self.preset_preview_box.delete("1.0", "end")
        if name in presets:
            self.preset_preview_box.insert("1.0", json.dumps(presets[name], indent=2, ensure_ascii=False))
            self._apply_payload(presets[name])

    def _load_selected_preset(self):
        name = self.preset_menu.get()
        presets = self._read_presets()
        if name not in presets:
            return
        self._apply_payload(presets[name])
        self.entry_preset_quick.delete(0, "end")
        self.entry_preset_quick.insert(0, name)
        self._switch_nav("composer")
        self.log(f"[CHARGEMENT] Preset '{name}' chargé.")

    def _load_and_send_preset(self):
        name = self.preset_menu.get()
        presets = self._read_presets()
        if name not in presets:
            return
        payload = presets[name]
        self._apply_payload(payload)
        self.bot.send_message(payload)

    def _delete_selected_preset(self):
        name = self.preset_menu.get()
        presets = self._read_presets()
        if name not in presets:
            return
        del presets[name]
        self._write_presets(presets)
        self._refresh_presets_list()
        self.log(f"[SUPPRESSION] Preset '{name}' supprimé.")

    def _save_config(self):
        cfg = {
            "token": self.entry_token.get().strip(),
            "default_channel_id": self.entry_default_channel.get().strip(),
            "status": self.status_menu.get(),
            "activity_type": self.activity_type_menu.get(),
            "activity_text": self.entry_activity_text.get().strip(),
            "status_image": self.entry_status_image.get().strip(),
            "status_image_text": self.entry_status_image_text.get().strip(),
            "bg_image": self.entry_bg_path.get().strip(),
        }
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        if cfg["default_channel_id"] and not self.entry_channel_id.get().strip():
            self.entry_channel_id.insert(0, cfg["default_channel_id"])
            self.selected_channel_id = cfg["default_channel_id"]
            self.active_channel_pill_lbl.configure(text=f"Salon : {cfg['default_channel_id']}")
        self.log(f"[CONFIG] Sauvegardée dans {CONFIG_FILE}")

    def _load_config(self):
        if not os.path.isfile(CONFIG_FILE):
            return
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if cfg.get("token"):
                self.entry_token.insert(0, cfg["token"])
            if cfg.get("default_channel_id"):
                self.entry_default_channel.insert(0, cfg["default_channel_id"])
                self.entry_channel_id.insert(0, cfg["default_channel_id"])
                self.selected_channel_id = cfg["default_channel_id"]
                self.active_channel_pill_lbl.configure(text=f"Salon : {cfg['default_channel_id']}")
            if cfg.get("status") in STATUS_COLORS:
                self.status_menu.set(cfg["status"])
            if cfg.get("activity_type"):
                self.activity_type_menu.set(cfg["activity_type"])
            if cfg.get("activity_text"):
                self.entry_activity_text.insert(0, cfg["activity_text"])
            if cfg.get("status_image"):
                self.entry_status_image.insert(0, cfg["status_image"])
            if cfg.get("status_image_text"):
                self.entry_status_image_text.insert(0, cfg["status_image_text"])
            if cfg.get("bg_image") and os.path.isfile(cfg["bg_image"]):
                self.entry_bg_path.insert(0, cfg["bg_image"])
                self._set_background_image(cfg["bg_image"])
        except Exception as exc:
            self.log(f"[ERREUR CONFIG] {exc}")

    def _on_send_clicked(self):
        self.bot.send_message(self._collect_payload())
        self.after(700, self._sync_status_ui)
        if self.active_nav == "servers":
            self.after(1100, self._load_messages_for_selected_channel)

    def _log_tag_for(self, message: str) -> str:
        upper = message.upper()
        if "[SUCCÈS]" in upper or "[OK]" in upper:
            return "success"
        if "[ERREUR" in upper:
            return "error"
        if "[WARN" in upper:
            return "warn"
        if "[PROGRAMMÉ]" in upper or "[SUITE]" in upper or "[STATUT]" in upper or "[SAUVEGARDE]" in upper or "[ARRIÈRE-PLAN]" in upper or "[DÉMARRAGE]" in upper:
            return "accent"
        return "info"

    def log(self, message: str):
        tag = self._log_tag_for(message)
        try:
            if sys.stdout is not None:
                print(message, file=sys.stdout, flush=True)
        except Exception:
            pass

        def _append():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", message + "\n", tag)
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
            self._sync_status_ui()

        self.after(0, _append)

    def _clear_logs(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")


if __name__ == "__main__":
    app = DiscordStyleControllerApp()
    app.mainloop()