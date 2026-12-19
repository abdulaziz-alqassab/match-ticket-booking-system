"""
main.py
=======
EE367 Final Project - Match Ticket Booking System (v2)
King Abdulaziz University - Electrical & Computer Engineering Dept.

Run with:
    python main.py

Screen flow
-----------
    Fan path:
        1. MatchSelectionScreen  - pick a fixture (2 matches)
        2. LoginScreen           - enter Fan ID (auto-register if unknown)
        3. BookingScreen         - interactive stadium seat map, tier countdowns,
                                   cart, KPI panel, benchmarks.
    Admin path (separate Toplevel window):
        MatchSelectionScreen -> "ADMIN DASHBOARD" button
        -> AdminDashboardScreen opens as a second window
           Live seat map, per-match session control, queue with wait-times,
           activity log, dual KPI panel (current match + tournament totals),
           auto-simulation with speed slider.
"""

from __future__ import annotations

import time
import datetime
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Dict, List, Optional, Set, Tuple

from modules import (
    BookingSystem, Match, PriorityTier, SeatGrid, User, Zone,
    TIER_WINDOW_SECONDS, MAX_TICKETS_PER_USER_PER_MATCH,
    merge_sort, bubble_sort, binary_search,
)


# ======================================================================
# Theme
# ======================================================================
THEME = {
    "bg":            "#0a1f12",
    "bg_panel":      "#0f2a1a",
    "bg_panel_alt":  "#143521",
    "border":        "#1f4a30",
    "field_green":   "#1d5a2e",
    "field_stripe":  "#23682f",
    "seat_empty":    "#2a3a30",
    "seat_vip":      "#e8b14a",
    "seat_high":     "#3aa6e0",
    "seat_general":  "#8a8a8a",
    "seat_hover":    "#f8e3ad",
    "seat_selected": "#f06a8c",
    "seat_taken":    "#3a2530",
    "seat_flash":    "#f0c674",
    "accent":        "#f06a8c",
    "accent_dim":    "#7d3a4d",
    "text":          "#e8f0e8",
    "text_dim":      "#7d9a82",
    "text_muted":    "#4f6b56",
    "good":          "#5dd39e",
    "warn":          "#f0c674",
    "bad":           "#ef6f6c",
    "admin_bg":      "#080f1a",
    "admin_panel":   "#0d1a2a",
    "admin_border":  "#1a3050",
    "admin_accent":  "#4a9eff",
}

FONT_TITLE   = ("Georgia", 26, "bold")
FONT_HEADING = ("Georgia", 16, "bold")
FONT_LABEL   = ("Helvetica", 11)
FONT_LABEL_B = ("Helvetica", 11, "bold")
FONT_SMALL   = ("Consolas", 9)
FONT_BODY    = ("Consolas", 10)
FONT_BIG_NUM = ("Consolas", 22, "bold")

TIER_COLOR = {
    PriorityTier.VIP:             THEME["seat_vip"],
    PriorityTier.HIGH_ATTENDANCE: THEME["seat_high"],
    PriorityTier.GENERAL:         THEME["seat_general"],
}


# ======================================================================
# Reusable widgets
# ======================================================================
class SectionCard(tk.Frame):
    def __init__(self, master: tk.Widget, title: str, **kwargs) -> None:
        super().__init__(master, bg=THEME["bg_panel"],
                         highlightbackground=THEME["border"],
                         highlightthickness=1, **kwargs)
        head = tk.Frame(self, bg=THEME["bg_panel_alt"])
        head.pack(fill="x")
        tk.Label(head, text=title.upper(), font=FONT_LABEL_B,
                 fg=THEME["text_dim"], bg=THEME["bg_panel_alt"]
                 ).pack(side="left", padx=12, pady=6)
        self.body = tk.Frame(self, bg=THEME["bg_panel"])
        self.body.pack(fill="both", expand=True)


class AdminCard(tk.Frame):
    def __init__(self, master: tk.Widget, title: str, **kwargs) -> None:
        super().__init__(master, bg=THEME["admin_panel"],
                         highlightbackground=THEME["admin_border"],
                         highlightthickness=1, **kwargs)
        head = tk.Frame(self, bg=THEME["admin_bg"])
        head.pack(fill="x")
        tk.Label(head, text=title.upper(), font=FONT_LABEL_B,
                 fg=THEME["admin_accent"], bg=THEME["admin_bg"]
                 ).pack(side="left", padx=12, pady=6)
        self.body = tk.Frame(self, bg=THEME["admin_panel"])
        self.body.pack(fill="both", expand=True)


class AccentButton(tk.Button):
    def __init__(self, master, **kwargs) -> None:
        super().__init__(master, bg=THEME["accent"], fg="#1a0a10",
                         activebackground=THEME["accent_dim"],
                         activeforeground=THEME["text"],
                         relief="flat", borderwidth=0, font=FONT_LABEL_B,
                         cursor="hand2", padx=14, pady=8, **kwargs)


class SecondaryButton(tk.Button):
    def __init__(self, master, **kwargs) -> None:
        super().__init__(master, bg=THEME["bg_panel_alt"], fg=THEME["text"],
                         activebackground=THEME["border"],
                         activeforeground=THEME["text"],
                         relief="flat", borderwidth=0, font=FONT_LABEL,
                         cursor="hand2", padx=10, pady=6, **kwargs)


class AdminButton(tk.Button):
    def __init__(self, master, **kwargs) -> None:
        kwargs.setdefault("font", FONT_LABEL_B)
        super().__init__(master, bg=THEME["admin_accent"], fg=THEME["admin_bg"],
                         activebackground="#2a7acc",
                         activeforeground=THEME["text"],
                         relief="flat", borderwidth=0,
                         cursor="hand2", padx=10, pady=6, **kwargs)


class GhostButton(tk.Button):
    def __init__(self, master, **kwargs) -> None:
        super().__init__(master, bg=THEME["bg"], fg=THEME["text_dim"],
                         activebackground=THEME["bg_panel"],
                         activeforeground=THEME["text"],
                         relief="flat", borderwidth=0, font=FONT_LABEL,
                         cursor="hand2", padx=10, pady=4, **kwargs)


# ======================================================================
# StadiumCanvas - seats arranged around a central pitch (top-down view)
# ======================================================================
class StadiumCanvas(tk.Canvas):
    """
    Draws three seat zones around a central pitch rectangle:

        [         VIP BOX  (top)           ]
    [PREM left] [   PITCH   ] [PREM right]
        [    GENERAL ADMISSION  (bottom)   ]
    """

    _PITCH_W   = 150
    _PREM_HALF = 9
    _VIP_COLS  = 12
    _GEN_COLS  = 20
    _MARGIN    = 16

    def __init__(self, master, system: BookingSystem, match: Match,
                 cell: int = 15,
                 interactive: bool = False,
                 on_seat_click=None,
                 on_seat_hover=None,
                 **kwargs):
        c = cell
        m = self._MARGIN

        zone_map = {z.zone_id: z for z in system.zones}
        vip_rows  = zone_map["VIP"].rows
        prem_rows = zone_map["HIGH"].rows
        gen_rows  = zone_map["GEN"].rows

        prem_half_w = self._PREM_HALF * c
        cw = 2 * m + 2 * prem_half_w + self._PITCH_W

        lbl = c
        gap = c

        vip_y  = m + lbl
        prem_y = vip_y  + vip_rows  * c + gap
        gen_y  = prem_y + prem_rows * c + gap
        ch     = gen_y  + gen_rows  * c + m

        super().__init__(master, width=cw, height=ch,
                         bg=THEME["bg_panel_alt"],
                         highlightthickness=0, **kwargs)

        self._c   = c
        self._s   = c - 2
        self._cw  = cw
        self._ch  = ch
        self.system = system
        self._match = match
        self.interactive = interactive
        self.on_seat_click     = on_seat_click
        self._on_seat_hover_cb = on_seat_hover

        self._vip_x        = (cw - self._VIP_COLS * c) // 2
        self._vip_y        = vip_y
        self._prem_left_x  = m
        self._prem_right_x = m + prem_half_w + self._PITCH_W
        self._prem_y       = prem_y
        self._gen_x        = (cw - self._GEN_COLS * c) // 2
        self._gen_y        = gen_y
        self._pitch_x      = m + prem_half_w
        self._pitch_y      = prem_y
        self._pitch_h      = prem_rows * c

        self.item_map: Dict[str, Dict[Tuple[int, int], int]] = {}

        self._draw_pitch()
        for zone in system.zones:
            self._draw_zone(zone)

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------
    def _draw_pitch(self) -> None:
        x, y = self._pitch_x, self._pitch_y
        w, h = self._PITCH_W, self._pitch_h
        self.create_rectangle(x, y, x + w, y + h,
                              fill=THEME["field_green"], outline="")
        my = y + h // 2
        self.create_line(x, my, x + w, my,
                         fill=THEME["field_stripe"], width=1)
        cx = x + w // 2
        r  = min(w, h) // 5
        self.create_oval(cx - r, my - r, cx + r, my + r,
                         outline=THEME["field_stripe"], width=1)
        bw, bh = w // 5, h // 3
        self.create_rectangle(x, my - bh // 2, x + bw, my + bh // 2,
                               outline=THEME["field_stripe"], fill="", width=1)
        self.create_rectangle(x + w - bw, my - bh // 2, x + w, my + bh // 2,
                               outline=THEME["field_stripe"], fill="", width=1)
        self.create_text(cx, my, text="PITCH",
                         fill=THEME["field_stripe"],
                         font=("Helvetica", 8, "bold"))

    def _seat_xy(self, zone_id: str, row: int, col: int) -> Tuple[int, int]:
        c = self._c
        if zone_id == "VIP":
            return self._vip_x + col * c, self._vip_y + row * c
        if zone_id == "HIGH":
            if col < self._PREM_HALF:
                return self._prem_left_x + col * c, self._prem_y + row * c
            return (self._prem_right_x + (col - self._PREM_HALF) * c,
                    self._prem_y + row * c)
        return self._gen_x + col * c, self._gen_y + row * c

    def _draw_zone(self, zone: Zone) -> None:
        c, s = self._c, self._s
        items: Dict[Tuple[int, int], int] = {}

        if zone.zone_id == "VIP":
            self.create_text(
                self._vip_x + self._VIP_COLS * c // 2,
                self._vip_y - c // 2,
                text=f"VIP BOX  •  {zone.rows}x{zone.cols}",
                fill=zone.color, font=("Helvetica", 7, "bold"))
        elif zone.zone_id == "HIGH":
            for lx in (self._prem_left_x  + self._PREM_HALF * c // 2,
                       self._prem_right_x + self._PREM_HALF * c // 2):
                self.create_text(lx, self._prem_y - c // 2,
                                 text="PREMIUM",
                                 fill=zone.color, font=("Helvetica", 7, "bold"))
        elif zone.zone_id == "GEN":
            self.create_text(
                self._gen_x + self._GEN_COLS * c // 2,
                self._gen_y - c // 2,
                text=f"GENERAL ADMISSION  •  {zone.rows}x{zone.cols}",
                fill=zone.color, font=("Helvetica", 7, "bold"))

        for row in range(zone.rows):
            for col in range(zone.cols):
                x0, y0 = self._seat_xy(zone.zone_id, row, col)
                rect = self.create_rectangle(
                    x0, y0, x0 + s, y0 + s,
                    fill=THEME["seat_empty"], outline="", width=0)
                items[(row, col)] = rect
                if self.interactive:
                    self.tag_bind(
                        rect, "<Button-1>",
                        lambda e, z=zone, r=row, cc=col:
                        self.on_seat_click and self.on_seat_click(z, r, cc))
                    self.tag_bind(
                        rect, "<Enter>",
                        lambda e, z=zone, r=row, cc=col:
                        self._on_seat_hover_cb
                        and self._on_seat_hover_cb(z, r, cc, True))
                    self.tag_bind(
                        rect, "<Leave>",
                        lambda e, z=zone, r=row, cc=col:
                        self._on_seat_hover_cb
                        and self._on_seat_hover_cb(z, r, cc, False))
        self.item_map[zone.zone_id] = items

    # ------------------------------------------------------------------
    # Public refresh API
    # ------------------------------------------------------------------
    def refresh(self, selected: Optional[Set[str]] = None,
                user: Optional[User] = None) -> None:
        """Repaint every seat based on current grid state."""
        now = time.time()
        mid = self._match.match_id
        ms = self.system.state(mid)
        session_active = ms.is_running

        for zone in self.system.zones:
            grid = self.system.grid(mid, zone.zone_id)
            for (row, col), item_id in self.item_map.get(zone.zone_id, {}).items():
                holder = grid.get(row, col)
                code   = grid.seat_code(row, col)

                if user and holder == user.user_id:
                    color = THEME["seat_selected"]
                elif holder is not None:
                    age = now - ms.recent_bookings.get(code, 0)
                    color = (THEME["seat_flash"] if age < 1.5
                             else THEME["seat_taken"])
                elif selected and code in selected:
                    color = THEME["seat_selected"]
                elif session_active:
                    color = THEME["seat_empty"]
                else:
                    color = THEME["seat_taken"]

                self.itemconfig(item_id, fill=color)

    def hover_seat(self, zone_id: str, row: int, col: int,
                   hover: bool) -> None:
        item = self.item_map.get(zone_id, {}).get((row, col))
        if item is not None:
            self.itemconfig(item,
                            fill=THEME["seat_hover"] if hover
                            else THEME["seat_empty"])

    def update_match(self, match: Match) -> None:
        self._match = match
        self.refresh()


# ======================================================================
# Top-level container (fan flow)
# ======================================================================
class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("KAU Stadium - Match Ticket Booking | EE367")
        self.configure(bg=THEME["bg"])
        self.geometry("1400x900")
        self.minsize(1280, 820)
        self._configure_ttk_styles()
        self.system = BookingSystem()
        self._current_screen: Optional[tk.Frame] = None
        self._admin_window: Optional[tk.Toplevel] = None
        self.show_match_selection()

    def _configure_ttk_styles(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Treeview",
                         background=THEME["bg_panel"],
                         fieldbackground=THEME["bg_panel"],
                         foreground=THEME["text"],
                         rowheight=22, borderwidth=0, font=FONT_SMALL)
        style.map("Treeview",
                  background=[("selected", THEME["accent_dim"])],
                  foreground=[("selected", THEME["text"])])
        style.configure("Treeview.Heading",
                         background=THEME["bg_panel_alt"],
                         foreground=THEME["text_dim"],
                         font=FONT_LABEL_B, relief="flat", borderwidth=0)
        style.map("Treeview.Heading",
                  background=[("active", THEME["border"])])
        style.configure("Admin.Treeview",
                         background=THEME["admin_panel"],
                         fieldbackground=THEME["admin_panel"],
                         foreground=THEME["text"],
                         rowheight=20, borderwidth=0, font=FONT_SMALL)
        style.map("Admin.Treeview",
                  background=[("selected", "#1a3a5a")],
                  foreground=[("selected", THEME["text"])])
        style.configure("Admin.Treeview.Heading",
                         background=THEME["admin_bg"],
                         foreground=THEME["admin_accent"],
                         font=FONT_LABEL_B, relief="flat", borderwidth=0)

    def _swap(self, frame: tk.Frame) -> None:
        if self._current_screen is not None:
            self._current_screen.destroy()
        self._current_screen = frame
        frame.pack(fill="both", expand=True)

    def show_match_selection(self) -> None:
        self._swap(MatchSelectionScreen(
            self,
            on_pick=self.show_login,
            on_admin=self.show_admin_dashboard,
        ))

    def show_login(self, match: Match) -> None:
        self._swap(LoginScreen(self, match=match,
                               on_login=self.show_booking,
                               on_back=self.show_match_selection))

    def show_booking(self, match: Match, user: User, was_new: bool) -> None:
        self._swap(BookingScreen(self, match=match, user=user,
                                 was_new=was_new,
                                 on_back=self.show_match_selection))

    def show_admin_dashboard(self) -> None:
        if self._admin_window and self._admin_window.winfo_exists():
            self._admin_window.lift()
            return
        win = tk.Toplevel(self)
        win.title("KAU Stadium - Admin Dashboard | EE367")
        win.configure(bg=THEME["admin_bg"])
        win.geometry("1300x880")
        win.minsize(1200, 800)
        self._admin_window = win
        dash = AdminDashboardScreen(win, system=self.system)
        dash.pack(fill="both", expand=True)


# ======================================================================
# SCREEN 1 - Match selection
# ======================================================================
class MatchSelectionScreen(tk.Frame):
    def __init__(self, master: App, on_pick, on_admin) -> None:
        super().__init__(master, bg=THEME["bg"])
        self.app = master
        self.on_pick = on_pick

        hdr = tk.Frame(self, bg=THEME["bg"])
        hdr.pack(fill="x", padx=40, pady=(28, 8))
        tk.Label(hdr, text="KAU STADIUM",
                 font=FONT_TITLE, fg=THEME["text"], bg=THEME["bg"]
                 ).pack(side="left")
        tk.Label(hdr, text="Tiered Priority Booking  ·  EE367 Project",
                 font=("Georgia", 12, "italic"),
                 fg=THEME["text_dim"], bg=THEME["bg"]
                 ).pack(side="left", padx=16, pady=(14, 0))

        tk.Button(hdr, text="⚙  ADMIN DASHBOARD",
                  command=on_admin,
                  bg=THEME["admin_bg"], fg=THEME["admin_accent"],
                  activebackground=THEME["admin_panel"],
                  activeforeground=THEME["text"],
                  relief="flat", borderwidth=1,
                  highlightbackground=THEME["admin_border"],
                  highlightthickness=1,
                  font=FONT_LABEL_B, cursor="hand2",
                  padx=14, pady=7,
                  ).pack(side="right")

        tk.Label(self, text="Select a match to continue",
                 font=FONT_HEADING, fg=THEME["text"], bg=THEME["bg"]
                 ).pack(anchor="w", padx=42, pady=(4, 16))

        grid = tk.Frame(self, bg=THEME["bg"])
        grid.pack(fill="both", expand=True, padx=40, pady=(0, 28))
        for i, m in enumerate(self.app.system.matches):
            r, c = divmod(i, 2)
            card = self._build_match_card(grid, m)
            card.grid(row=r, column=c, sticky="nsew", padx=10, pady=10)
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)
        for r in range((len(self.app.system.matches) + 1) // 2):
            grid.rowconfigure(r, weight=1)

        ftr = tk.Frame(self, bg=THEME["bg"])
        ftr.pack(fill="x", side="bottom", padx=40, pady=12)
        tk.Label(ftr,
                 text=f"Database: {len(list(self.app.system.users))} mock fans  "
                      f"·  Hash table load factor "
                      f"{self.app.system.users.load_factor():.2f}  "
                      f"·  Tier windows: {TIER_WINDOW_SECONDS}s each",
                 font=FONT_SMALL, fg=THEME["text_muted"], bg=THEME["bg"]
                 ).pack(side="left")

    def _build_match_card(self, parent: tk.Widget, m: Match) -> tk.Frame:
        card = tk.Frame(parent, bg=THEME["bg_panel"],
                        highlightbackground=THEME["border"],
                        highlightthickness=1)
        card.bind("<Enter>", lambda e: card.config(
            highlightbackground=THEME["accent"]))
        card.bind("<Leave>", lambda e: card.config(
            highlightbackground=THEME["border"]))

        inner = tk.Frame(card, bg=THEME["bg_panel"])
        inner.pack(fill="both", expand=True, padx=22, pady=18)

        comp = tk.Label(inner, text=m.competition.upper(),
                        font=("Helvetica", 9, "bold"),
                        fg=THEME["accent"], bg=THEME["bg_panel"])
        comp.pack(anchor="w")
        title = tk.Label(inner, text=m.title,
                         font=("Georgia", 20, "bold"),
                         fg=THEME["text"], bg=THEME["bg_panel"])
        title.pack(anchor="w", pady=(4, 12))
        for line in (f"  {m.date_str}", f"  {m.kickoff}", f"  {m.venue}"):
            tk.Label(inner, text=line, font=FONT_LABEL,
                     fg=THEME["text_dim"], bg=THEME["bg_panel"]
                     ).pack(anchor="w", pady=1)

        bottom = tk.Frame(inner, bg=THEME["bg_panel"])
        bottom.pack(fill="x", pady=(16, 0))
        tk.Label(bottom, text=f"From SAR {m.base_price}",
                 font=("Georgia", 13, "bold"),
                 fg=THEME["good"], bg=THEME["bg_panel"]
                 ).pack(side="left")
        AccentButton(bottom, text="BUY TICKETS  →",
                     command=lambda mm=m: self.on_pick(mm)
                     ).pack(side="right")
        for w in (card, inner, comp, title):
            w.bind("<Button-1>", lambda e, mm=m: self.on_pick(mm))
        return card


# ======================================================================
# SCREEN 2 - Login
# ======================================================================
class LoginScreen(tk.Frame):
    def __init__(self, master: App, match: Match, on_login, on_back) -> None:
        super().__init__(master, bg=THEME["bg"])
        self.app = master
        self.match = match
        self.on_login = on_login
        self.on_back = on_back

        hdr = tk.Frame(self, bg=THEME["bg"])
        hdr.pack(fill="x", padx=40, pady=(20, 8))
        GhostButton(hdr, text="←  Back to matches",
                    command=on_back).pack(side="left")

        body_wrap = tk.Frame(self, bg=THEME["bg"])
        body_wrap.pack(expand=True)
        center = tk.Frame(body_wrap, bg=THEME["bg"])
        center.pack(expand=True, pady=(20, 0))

        tk.Label(center, text=match.competition.upper(),
                 font=("Helvetica", 10, "bold"),
                 fg=THEME["accent"], bg=THEME["bg"]).pack()
        tk.Label(center, text=match.title,
                 font=("Georgia", 30, "bold"),
                 fg=THEME["text"], bg=THEME["bg"]).pack(pady=(4, 0))
        tk.Label(center,
                 text=f"{match.date_str}  ·  {match.kickoff}  ·  {match.venue}",
                 font=FONT_LABEL, fg=THEME["text_dim"],
                 bg=THEME["bg"]).pack(pady=(4, 28))

        card = tk.Frame(center, bg=THEME["bg_panel"],
                        highlightbackground=THEME["border"],
                        highlightthickness=1)
        card.pack()
        inner = tk.Frame(card, bg=THEME["bg_panel"])
        inner.pack(padx=42, pady=32)

        tk.Label(inner, text="FAN LOGIN",
                 font=("Helvetica", 10, "bold"),
                 fg=THEME["text_dim"], bg=THEME["bg_panel"]).pack(anchor="w")
        tk.Label(inner, text="Enter your Fan ID",
                 font=("Georgia", 18, "bold"),
                 fg=THEME["text"], bg=THEME["bg_panel"]
                 ).pack(anchor="w", pady=(4, 12))

        self.var_fan_id = tk.StringVar()
        entry = tk.Entry(inner, textvariable=self.var_fan_id,
                         bg=THEME["bg_panel_alt"], fg=THEME["text"],
                         insertbackground=THEME["text"],
                         borderwidth=0, font=("Consolas", 16),
                         relief="flat", width=22)
        entry.pack(ipady=8, ipadx=10, pady=(0, 4))
        entry.bind("<Return>", lambda e: self._on_continue())
        entry.focus_set()

        self.hint = tk.Label(
            inner,
            text="Examples: VIP001, HA005, GP010  ·  unknown IDs are "
                 "auto-registered as General fans.",
            font=("Helvetica", 9),
            fg=THEME["text_muted"], bg=THEME["bg_panel"],
            wraplength=380, justify="left")
        self.hint.pack(anchor="w", pady=(8, 18))
        AccentButton(inner, text="CONTINUE  →",
                     command=self._on_continue).pack(fill="x")

        cheat = tk.Frame(self, bg=THEME["bg"])
        cheat.pack(side="bottom", fill="x", padx=40, pady=14)
        sample_ids = [u.user_id for u in list(self.app.system.users)[:8]]
        tk.Label(cheat,
                 text="Sample IDs: " + "  ".join(sample_ids),
                 font=FONT_SMALL, fg=THEME["text_muted"], bg=THEME["bg"]
                 ).pack(side="left")

    def _on_continue(self) -> None:
        fan_id = self.var_fan_id.get().strip()
        if not fan_id:
            self.hint.config(text="Please enter a Fan ID first.",
                             fg=THEME["bad"])
            return
        user, was_new, lookup_ms = self.app.system.login(fan_id)
        self._show_welcome_popup(user, was_new, lookup_ms)

    def _show_welcome_popup(self, user: User, was_new: bool,
                             lookup_ms: float) -> None:
        win = tk.Toplevel(self)
        win.title("Login Successful")
        win.configure(bg=THEME["bg_panel"])
        win.resizable(False, False)
        win.transient(self.winfo_toplevel())
        win.grab_set()

        self.update_idletasks()
        pw = self.winfo_toplevel().winfo_width()
        ph = self.winfo_toplevel().winfo_height()
        px = self.winfo_toplevel().winfo_x()
        py = self.winfo_toplevel().winfo_y()
        dw, dh = 540, 460
        win.geometry(f"{dw}x{dh}+{px + (pw - dw)//2}+{py + (ph - dh)//2}")

        body = tk.Frame(win, bg=THEME["bg_panel"])
        body.pack(fill="both", expand=True, padx=34, pady=26)

        tk.Label(body, text="✓  LOGIN SUCCESSFUL",
                 font=("Helvetica", 10, "bold"),
                 fg=THEME["good"], bg=THEME["bg_panel"]).pack(anchor="w")
        tk.Label(body, text=f"Welcome, {user.name}",
                 font=("Georgia", 22, "bold"),
                 fg=THEME["text"], bg=THEME["bg_panel"]
                 ).pack(anchor="w", pady=(6, 2))

        badge = tk.Frame(body, bg=TIER_COLOR[user.tier])
        badge.pack(anchor="w", pady=(4, 14))
        tk.Label(badge,
                 text=f"  TIER {int(user.tier)}  ·  {user.tier.label.upper()}  ",
                 font=("Helvetica", 9, "bold"),
                 fg="#1a0a10", bg=TIER_COLOR[user.tier]
                 ).pack(padx=2, pady=2)

        tk.Frame(body, bg=THEME["border"], height=1).pack(fill="x", pady=(0, 12))

        ds_status = ("New fan — auto-registered as General tier"
                     if was_new else "Existing fan — record found in hash table")
        for label, value, highlight in [
            ("Data Structure", "Custom Chaining Hash Table",        False),
            ("Lookup Method",  "Polynomial Rolling Hash  O(1) avg", False),
            ("Lookup Time",    f"{lookup_ms:.4f} ms",               True),
            ("Fan ID",         user.user_id,                        False),
            ("Status",         ds_status,                           False),
        ]:
            row = tk.Frame(body, bg=THEME["bg_panel"])
            row.pack(fill="x", pady=1)
            tk.Label(row, text=f"{label}:",
                     font=("Consolas", 9), fg=THEME["text_dim"],
                     bg=THEME["bg_panel"], width=16, anchor="w"
                     ).pack(side="left")
            tk.Label(row, text=value,
                     font=("Consolas", 9, "bold"),
                     fg=THEME["good"] if highlight else THEME["text"],
                     bg=THEME["bg_panel"]
                     ).pack(side="left", padx=(8, 0))

        def _proceed():
            win.destroy()
            self.on_login(self.match, user, was_new)

        AccentButton(body, text="OK  —  Enter Booking Session",
                     command=_proceed).pack(fill="x", pady=(18, 0))
        win.bind("<Return>", lambda e: _proceed())
        win.focus_set()


# ======================================================================
# SCREEN 3 - Booking screen (fan view)
# ======================================================================
class BookingScreen(tk.Frame):
    def __init__(self, master: App, match: Match, user: User,
                 was_new: bool, on_back) -> None:
        super().__init__(master, bg=THEME["bg"])
        self.app    = master
        self.match  = match
        self.user   = user
        self.was_new = was_new
        self.on_back = on_back
        self.system = master.system

        self.selected: Set[str] = set()
        self.stadium_canvas: Optional[StadiumCanvas] = None
        self._tick_job: Optional[str] = None
        self._last_activity_idx: int = 0

        self._build_layout()

        mid = self.match.match_id
        if not self.system.state(mid).is_running:
            self.system.start_session(mid)
            w = int(self.system.effective_window)
            self.log_info(
                f"Session started. "
                f"VIP window: {w}s | "
                f"HIGH at +{w}s | "
                f"GEN at +{w * 2}s")

        # Sync index past any pre-existing activity_log entries so _tick
        # only surfaces entries produced after this screen opens.
        self._last_activity_idx = len(self.system.state(mid).activity_log)

        self._refresh_all()
        self._tick()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------
    def _build_layout(self) -> None:
        hdr = tk.Frame(self, bg=THEME["bg"])
        hdr.pack(fill="x", padx=18, pady=(14, 6))

        left = tk.Frame(hdr, bg=THEME["bg"])
        left.pack(side="left")
        GhostButton(left, text="←  Change match",
                    command=self.on_back).pack(anchor="w")
        tk.Label(left, text=self.match.title,
                 font=("Georgia", 18, "bold"),
                 fg=THEME["text"], bg=THEME["bg"]
                 ).pack(anchor="w", pady=(4, 0))
        tk.Label(left,
                 text=f"{self.match.competition}  ·  {self.match.date_str}",
                 font=FONT_SMALL, fg=THEME["text_dim"], bg=THEME["bg"]
                 ).pack(anchor="w")

        self.status_panel = TierStatusPanel(hdr, bg=THEME["bg"])
        self.status_panel.pack(side="right")

        body = tk.Frame(self, bg=THEME["bg"])
        body.pack(fill="both", expand=True, padx=18, pady=8)
        body.columnconfigure(0, weight=0)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        left_col = tk.Frame(body, bg=THEME["bg"], width=300)
        left_col.grid(row=0, column=0, sticky="ns", padx=(0, 8))
        left_col.grid_propagate(False)
        self._build_left_column(left_col)

        center = tk.Frame(body, bg=THEME["bg"])
        center.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self._build_center_column(center)

        self.log = LogPanel(self, bg=THEME["bg"])
        self.log.pack(side="bottom", fill="x", padx=18, pady=(4, 12))

    # ------------------------------------------------------------------
    # Left column - identity + cart
    # ------------------------------------------------------------------
    def _build_left_column(self, parent: tk.Frame) -> None:
        card = SectionCard(parent, title="Logged In Fan")
        card.pack(fill="x", pady=(0, 8))
        body = tk.Frame(card.body, bg=THEME["bg_panel"])
        body.pack(fill="x", padx=14, pady=12)

        tk.Label(body, text=self.user.name,
                 font=("Georgia", 16, "bold"),
                 fg=THEME["text"], bg=THEME["bg_panel"]).pack(anchor="w")
        tk.Label(body, text=f"ID: {self.user.user_id}",
                 font=FONT_BODY, fg=THEME["text_dim"],
                 bg=THEME["bg_panel"]).pack(anchor="w")

        badge = tk.Frame(body, bg=TIER_COLOR[self.user.tier])
        badge.pack(anchor="w", pady=(8, 6))
        tk.Label(badge,
                 text=f"  TIER {int(self.user.tier)}  ·  "
                      f"{self.user.tier.label.upper()}  ",
                 font=("Helvetica", 9, "bold"),
                 fg="#1a0a10", bg=TIER_COLOR[self.user.tier]
                 ).pack(padx=2, pady=2)

        if self.user.tier == PriorityTier.VIP:
            access_text = "Tier 1 — books first 2 min"
        elif self.user.tier == PriorityTier.HIGH_ATTENDANCE:
            access_text = "Tier 2 — queued until 2 min"
        else:
            access_text = "Tier 3 — queued until 4 min"
        stats = (f"Attendance : {self.user.attendance:.0f} %\n"
                 f"Status     : {'VIP member' if self.user.is_vip else 'Regular fan'}\n"
                 f"Access     : {access_text}\n"
                 f"Seats      : any zone (price varies)")
        tk.Label(body, text=stats, font=FONT_BODY, justify="left",
                 fg=THEME["text"], bg=THEME["bg_panel"]
                 ).pack(anchor="w", pady=(6, 0))
        if self.was_new:
            tk.Label(body, text="(Auto-registered new fan)",
                     font=("Helvetica", 9, "italic"),
                     fg=THEME["accent"], bg=THEME["bg_panel"]
                     ).pack(anchor="w", pady=(4, 0))

        card2 = SectionCard(parent, title="Your Selection")
        card2.pack(fill="both", expand=True, pady=8)
        b2 = tk.Frame(card2.body, bg=THEME["bg_panel"])
        b2.pack(fill="both", expand=True, padx=14, pady=12)

        self.selection_label = tk.Label(
            b2, text="No seats selected yet.\nClick any free seat.",
            font=FONT_BODY, justify="left",
            fg=THEME["text_dim"], bg=THEME["bg_panel"])
        self.selection_label.pack(anchor="w", pady=(0, 10))

        self.total_label = tk.Label(b2, text="Total: SAR 0",
                                    font=("Georgia", 14, "bold"),
                                    fg=THEME["good"], bg=THEME["bg_panel"])
        self.total_label.pack(anchor="w", pady=(0, 12))

        self.confirm_btn = AccentButton(b2, text="CONFIRM BOOKING",
                                        command=self._on_confirm)
        self.confirm_btn.pack(fill="x")
        SecondaryButton(b2, text="Clear selection",
                        command=self._on_clear).pack(fill="x", pady=(6, 0))

        self.booked_label = tk.Label(b2, text="", font=FONT_SMALL,
                                     justify="left", fg=THEME["text_muted"],
                                     bg=THEME["bg_panel"])
        self.booked_label.pack(anchor="w", pady=(12, 0))

    # ------------------------------------------------------------------
    # Center column - StadiumCanvas
    # ------------------------------------------------------------------
    def _build_center_column(self, parent: tk.Frame) -> None:
        card = SectionCard(parent, title="Stadium Seat Map - click to select")
        card.pack(fill="both", expand=True)

        wrap = tk.Frame(card.body, bg=THEME["bg_panel"])
        wrap.pack(fill="both", expand=True, padx=12, pady=12)

        self.stadium_canvas = StadiumCanvas(
            wrap,
            system=self.system,
            match=self.match,
            cell=15,
            interactive=True,
            on_seat_click=self._on_seat_click,
            on_seat_hover=self._on_seat_hover,
        )
        self.stadium_canvas.pack(anchor="center")

        legend = tk.Frame(card.body, bg=THEME["bg_panel"])
        legend.pack(fill="x", padx=12, pady=(0, 12))
        for color, lbl in [
            (THEME["seat_empty"],    "Available"),
            (THEME["seat_selected"], "Selected / yours"),
            (THEME["seat_taken"],    "Taken / session closed"),
        ]:
            chip = tk.Frame(legend, bg=color, width=14, height=14)
            chip.pack(side="left", padx=(0, 6))
            chip.pack_propagate(False)
            tk.Label(legend, text=lbl, font=FONT_SMALL,
                     fg=THEME["text_dim"], bg=THEME["bg_panel"]
                     ).pack(side="left", padx=(0, 14))
        tk.Label(legend,
                 text="Priority controls WHEN you can book, not WHERE.",
                 font=("Helvetica", 9, "italic"),
                 fg=THEME["text_muted"], bg=THEME["bg_panel"]
                 ).pack(side="right")

    # ==================================================================
    # Event handlers
    # ==================================================================
    def _on_seat_click(self, zone: Zone, r: int, c: int) -> None:
        mid = self.match.match_id
        grid   = self.system.grid(mid, zone.zone_id)
        code   = grid.seat_code(r, c)
        holder = grid.get(r, c)

        if holder is not None and holder != self.user.user_id:
            self.log_warn(f"Seat {code} is already taken.")
            return
        if not self.system.state(mid).is_running:
            self.log_warn("No booking session is running yet.")
            return

        if code in self.selected:
            self.selected.remove(code)
        else:
            already = self.system.user_seats_for_match(self.user.user_id, mid)
            if (len(already) + len(self.selected)
                    >= MAX_TICKETS_PER_USER_PER_MATCH):
                self.log_warn(
                    f"Max {MAX_TICKETS_PER_USER_PER_MATCH} tickets per match.")
                return
            self.selected.add(code)

        self._refresh_seats()
        self._refresh_selection_card()

    def _on_seat_hover(self, zone: Zone, r: int, c: int,
                       entering: bool) -> None:
        mid    = self.match.match_id
        grid   = self.system.grid(mid, zone.zone_id)
        code   = grid.seat_code(r, c)
        holder = grid.get(r, c)
        if holder is not None or code in self.selected:
            return
        if not self.system.state(mid).is_running:
            return
        self.stadium_canvas.hover_seat(zone.zone_id, r, c, entering)

    def _on_clear(self) -> None:
        self.selected.clear()
        self._refresh_seats()
        self._refresh_selection_card()

    def _on_confirm(self) -> None:
        if not self.selected:
            self.log_warn("Pick at least one seat first.")
            return
        mid = self.match.match_id
        ok, msg = self.system.submit_booking(
            self.user, mid, list(self.selected))
        if not ok:
            self.log_warn(msg)
            return
        self.log_info(msg)
        for ok2, msg2, _ in self.system.process_all_ready(mid):
            (self.log_info if ok2 else self.log_warn)(msg2)
        self.selected.clear()
        self._refresh_all()
        # Advance past activity_log entries already surfaced above so
        # _sync_activity_log won't repeat them on the next tick.
        self._last_activity_idx = len(self.system.state(mid).activity_log)

        confirmed = self.system.user_seats_for_match(self.user.user_id, mid)
        if confirmed:
            self._show_ticket_popup(confirmed)

    def _show_ticket_popup(self, seat_codes: List[str]) -> None:
        sorted_users = sorted(self.system.users, key=lambda u: u.user_id)
        t0 = time.perf_counter()
        found = binary_search(sorted_users, self.user.user_id)
        binary_ms = (time.perf_counter() - t0) * 1000.0

        win = tk.Toplevel(self)
        win.title("Booking Confirmed")
        win.configure(bg=THEME["bg_panel"])
        win.resizable(False, False)
        win.transient(self.winfo_toplevel())
        win.grab_set()

        self.update_idletasks()
        pw = self.winfo_toplevel().winfo_width()
        ph = self.winfo_toplevel().winfo_height()
        px = self.winfo_toplevel().winfo_x()
        py = self.winfo_toplevel().winfo_y()
        dw, dh = 540, 420
        win.geometry(f"{dw}x{dh}+{px + (pw - dw)//2}+{py + (ph - dh)//2}")

        body = tk.Frame(win, bg=THEME["bg_panel"])
        body.pack(fill="both", expand=True, padx=34, pady=26)

        tk.Label(body, text="✓  BOOKING CONFIRMED",
                 font=("Helvetica", 10, "bold"),
                 fg=THEME["good"], bg=THEME["bg_panel"]).pack(anchor="w")
        tk.Label(body, text=self.match.title,
                 font=("Georgia", 20, "bold"),
                 fg=THEME["text"], bg=THEME["bg_panel"]
                 ).pack(anchor="w", pady=(6, 2))

        tk.Frame(body, bg=THEME["border"], height=1).pack(fill="x", pady=(8, 10))

        ticket_frame = tk.Frame(body, bg=THEME["bg_panel"])
        ticket_frame.pack(anchor="w", pady=(0, 10))
        for code in seat_codes:
            zone_id = SeatGrid.parse_code(code)[0]
            if zone_id == "VIP":
                col = THEME["seat_vip"]
            elif zone_id == "HIGH":
                col = THEME["seat_high"]
            else:
                col = THEME["seat_general"]
            tk.Label(ticket_frame, text=f"  {code}  ",
                     font=("Consolas", 13, "bold"),
                     fg="#1a0a10", bg=col).pack(side="left", padx=(0, 6))

        tk.Frame(body, bg=THEME["border"], height=1).pack(fill="x", pady=(0, 10))

        for label, value, highlight in [
            ("Search Method", "Binary Search  O(log n)",             False),
            ("Dataset",       f"{len(sorted_users)} registered fans", False),
            ("Lookup Time",   f"{binary_ms:.4f} ms",                 True),
            ("Fan ID",        self.user.user_id,                     False),
            ("Record Found",  "Yes" if found else "No",              False),
        ]:
            row = tk.Frame(body, bg=THEME["bg_panel"])
            row.pack(fill="x", pady=1)
            tk.Label(row, text=f"{label}:",
                     font=("Consolas", 9), fg=THEME["text_dim"],
                     bg=THEME["bg_panel"], width=16, anchor="w"
                     ).pack(side="left")
            tk.Label(row, text=value,
                     font=("Consolas", 9, "bold"),
                     fg=THEME["good"] if highlight else THEME["text"],
                     bg=THEME["bg_panel"]
                     ).pack(side="left", padx=(8, 0))

        AccentButton(body, text="CLOSE",
                     command=win.destroy).pack(fill="x", pady=(18, 0))
        win.bind("<Return>", lambda _: win.destroy())
        win.focus_set()

    # ==================================================================
    # Refresh helpers
    # ==================================================================
    def _refresh_all(self) -> None:
        self._refresh_seats()
        self._refresh_selection_card()

    def _refresh_seats(self) -> None:
        self.stadium_canvas.refresh(selected=self.selected, user=self.user)

    def _refresh_selection_card(self) -> None:
        mid = self.match.match_id
        already = self.system.user_seats_for_match(self.user.user_id, mid)
        zone_price = {z.zone_id: int(self.match.base_price * z.price_multiplier)
                      for z in self.system.zones}
        total = 0
        breakdown = []
        for code in sorted(self.selected):
            zone_id, _, _ = SeatGrid.parse_code(code)
            price = zone_price[zone_id]
            total += price
            breakdown.append(f"  • {code}   SAR {price}")

        self.selection_label.config(
            text=("Selected:\n" + "\n".join(breakdown))
                 if self.selected
                 else "No seats selected yet.\nClick any free seat.")
        self.total_label.config(text=f"Total: SAR {total}")
        self.booked_label.config(
            text=(f"Already booked:\n  " + ", ".join(already))
                 if already else "")

    # ==================================================================
    # Tick loop
    # ==================================================================
    def _sync_activity_log(self) -> None:
        """Push any new activity_log entries (written by automatic queue
        processing) into the fan-facing log panel."""
        mid = self.match.match_id
        log = self.system.state(mid).activity_log
        while self._last_activity_idx < len(log):
            entry = log[self._last_activity_idx]
            (self.log_info if entry.level == "info" else self.log_warn)(
                entry.message)
            self._last_activity_idx += 1

    def _tick(self) -> None:
        try:
            mid = self.match.match_id
            transitioned = self.system.advance_window_if_due(mid)
            ms = self.system.state(mid)
            if transitioned:
                if ms.is_running:
                    self.log_info(f"Window: {ms.current_tier.label} now open")
                else:
                    self.log_info("All tier windows closed.")
            # Surface seat-assignment messages from automatic queue processing.
            self._sync_activity_log()
            # Always refresh so auto-sim bookings appear live
            self._refresh_seats()
            # Auto-deselect seats taken by simulation
            taken = [c for c in list(self.selected)
                     if self.system.grid(mid, SeatGrid.parse_code(c)[0]
                         ).get(*SeatGrid.parse_code(c)[1:]) not in (None, self.user.user_id)]
            if taken:
                for c in taken:
                    self.selected.discard(c)
                self.log_warn(f"Seat(s) {', '.join(taken)} taken — removed from selection.")
                self._refresh_selection_card()
            self.status_panel.update_status(self.system, self.user, mid)
        finally:
            self._tick_job = self.after(200, self._tick)

    def log_info(self, msg: str) -> None:
        self.log.info(msg)

    def log_warn(self, msg: str) -> None:
        self.log.warn(msg)


# ======================================================================
# SCREEN 4 - Admin Dashboard (opens as separate Toplevel)
# ======================================================================
class AdminDashboardScreen(tk.Frame):
    """
    Live admin view.  Shares the BookingSystem with the fan window.

    Layout
    ------
    Header  : title + session clock chips
    Left    : session control + queue (Fan ID | Tier | Wait | Seats)
    Center  : match tabs + StadiumCanvas (live, read-only)
    Right   : tier schedule + current-match KPIs + global totals + fan DB
    Footer  : activity log (reads from MatchSimState.activity_log)
    """

    _REFRESH_MS = 300

    def __init__(self, master: tk.Widget, system: BookingSystem) -> None:
        super().__init__(master, bg=THEME["admin_bg"])
        self.system = system
        self._current_match = system.matches[0]
        self._stadium: Optional[StadiumCanvas] = None
        self._tick_job: Optional[str] = None
        # Per-match activity-log tracking
        self._last_activity_idx: Dict[str, int] = {}
        # Auto-simulation state
        self._sim_running: bool = False
        self._sim_job: Optional[str] = None
        self._speed_var: Optional[tk.IntVar] = None
        self._sim_btn: Optional[tk.Button] = None
        self._speed_lbl: Optional[tk.Label] = None
        self._dsa_window: Optional[DsaAnalyticsWindow] = None
        self._fan_sort_col: str = "Att%"
        self._fan_sort_rev: bool = True
        self._sort_info_lbl: Optional[tk.Label] = None
        self._std_mode_btn: Optional[tk.Button] = None
        self._opt_mode_btn: Optional[tk.Button] = None
        self._session_speed_btns: List[tk.Button] = []

        self._build_layout()
        self._refresh()
        self._tick()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------
    def _build_layout(self) -> None:
        hdr = tk.Frame(self, bg=THEME["admin_bg"])
        hdr.pack(fill="x", padx=20, pady=(14, 6))
        tk.Label(hdr, text="⚙  ADMIN DASHBOARD",
                 font=("Georgia", 20, "bold"),
                 fg=THEME["admin_accent"], bg=THEME["admin_bg"]
                 ).pack(side="left")
        tk.Label(hdr, text="Live session monitoring & analytics",
                 font=("Georgia", 11, "italic"),
                 fg=THEME["text_dim"], bg=THEME["admin_bg"]
                 ).pack(side="left", padx=16, pady=(8, 0))

        tk.Button(hdr, text="DSA PERF", command=self._on_open_dsa,
                  bg=THEME["admin_panel"], fg=THEME["admin_accent"],
                  relief="flat", borderwidth=1,
                  highlightbackground=THEME["admin_border"], highlightthickness=1,
                  font=FONT_LABEL_B, cursor="hand2", padx=10, pady=5,
                  ).pack(side="right", padx=(0, 8))

        self._session_clock = tk.Label(
            hdr, text="", font=("Consolas", 11, "bold"),
            fg=THEME["admin_accent"], bg=THEME["admin_bg"])
        self._session_clock.pack(side="right")

        body = tk.Frame(self, bg=THEME["admin_bg"])
        body.pack(fill="both", expand=True, padx=20, pady=6)
        body.columnconfigure(0, weight=0)
        body.columnconfigure(1, weight=1)
        body.columnconfigure(2, weight=0)
        body.rowconfigure(0, weight=1)

        left = tk.Frame(body, bg=THEME["admin_bg"], width=265)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 8))
        left.grid_propagate(False)
        self._build_left(left)

        center = tk.Frame(body, bg=THEME["admin_bg"])
        center.grid(row=0, column=1, sticky="nsew", padx=8)
        self._build_center(center)

        right = tk.Frame(body, bg=THEME["admin_bg"], width=300)
        right.grid(row=0, column=2, sticky="ns", padx=(8, 0))
        right.grid_propagate(False)
        self._build_right(right)

        self._log = LogPanel(self, bg=THEME["admin_bg"],
                             panel_bg=THEME["admin_panel"],
                             border=THEME["admin_border"])
        self._log.pack(side="bottom", fill="x", padx=20, pady=(4, 12))

    def _build_left(self, parent: tk.Frame) -> None:
        # Session Status
        sc = AdminCard(parent, title="Session Status")
        sc.pack(fill="x", pady=(0, 6))
        f = tk.Frame(sc.body, bg=THEME["admin_panel"])
        f.pack(fill="x", padx=12, pady=10)

        self._status_lbl = tk.Label(f, text="NOT STARTED",
                                    font=("Helvetica", 11, "bold"),
                                    fg=THEME["bad"], bg=THEME["admin_panel"])
        self._status_lbl.pack(anchor="w")
        self._sched_lbl = tk.Label(f, text="",
                                   font=FONT_SMALL, fg=THEME["text_dim"],
                                   bg=THEME["admin_panel"], justify="left")
        self._sched_lbl.pack(anchor="w", pady=(4, 0))

        # Session Control
        cc = AdminCard(parent, title="Session Control")
        cc.pack(fill="x", pady=6)
        cf = tk.Frame(cc.body, bg=THEME["admin_panel"])
        cf.pack(fill="x", padx=12, pady=10)

        AdminButton(cf, text="▶  START SESSION NOW",
                    command=self._on_start).pack(fill="x", pady=3)
        tk.Button(cf, text="⏩  Skip Current Tier",
                  command=self._on_skip,
                  bg=THEME["admin_panel"], fg=THEME["text_dim"],
                  activebackground=THEME["admin_border"],
                  activeforeground=THEME["text"],
                  relief="flat", borderwidth=1,
                  highlightbackground=THEME["admin_border"],
                  highlightthickness=1,
                  font=FONT_LABEL, cursor="hand2", padx=8, pady=5,
                  ).pack(fill="x", pady=3)
        tk.Button(cf, text="↺  Restart Session",
                  command=self._on_restart,
                  bg=THEME["admin_panel"], fg=THEME["text_dim"],
                  activebackground=THEME["admin_border"],
                  activeforeground=THEME["text"],
                  relief="flat", borderwidth=1,
                  highlightbackground=THEME["admin_border"],
                  highlightthickness=1,
                  font=FONT_LABEL, cursor="hand2", padx=8, pady=5,
                  ).pack(fill="x", pady=3)

        tk.Frame(cf, bg=THEME["admin_border"], height=1).pack(fill="x", pady=4)
        tk.Button(cf, text="⚠  MASTER RESET", command=self._on_reset,
                  bg="#3a1a0a", fg="#ef6f6c", relief="flat", borderwidth=1,
                  highlightbackground="#5a2a1a", highlightthickness=1,
                  font=FONT_LABEL_B, cursor="hand2", padx=8, pady=5,
                  ).pack(fill="x", pady=(0, 3))

        # Execution Mode toggle
        tk.Frame(cf, bg=THEME["admin_border"], height=1).pack(fill="x", pady=6)
        tk.Label(cf, text="EXECUTION MODE",
                 font=("Helvetica", 8, "bold"),
                 fg=THEME["admin_accent"], bg=THEME["admin_panel"]
                 ).pack(anchor="w", pady=(0, 3))
        mode_row = tk.Frame(cf, bg=THEME["admin_panel"])
        mode_row.pack(fill="x", pady=(0, 4))
        self._std_mode_btn = tk.Button(
            mode_row, text="Standard",
            command=lambda: self._on_set_mode("standard"),
            bg=THEME["admin_panel"], fg=THEME["text_dim"],
            relief="flat", borderwidth=1,
            highlightbackground=THEME["admin_border"], highlightthickness=1,
            font=("Helvetica", 9), cursor="hand2", padx=6, pady=4)
        self._std_mode_btn.pack(side="left", fill="x", expand=True, padx=(0, 2))
        self._opt_mode_btn = tk.Button(
            mode_row, text="Optimized",
            command=lambda: self._on_set_mode("optimized"),
            bg=THEME["admin_accent"], fg=THEME["admin_bg"],
            relief="flat", borderwidth=1,
            highlightbackground=THEME["admin_accent"], highlightthickness=1,
            font=("Helvetica", 9, "bold"), cursor="hand2", padx=6, pady=4)
        self._opt_mode_btn.pack(side="left", fill="x", expand=True, padx=(2, 0))

        tk.Frame(cf, bg=THEME["admin_border"], height=1).pack(fill="x", pady=6)

        # Session Speed (tier window multiplier)
        tk.Label(cf, text="SESSION SPEED",
                 font=("Helvetica", 8, "bold"),
                 fg=THEME["admin_accent"], bg=THEME["admin_panel"]
                 ).pack(anchor="w", pady=(0, 3))
        tk.Label(cf, text="Speeds up tier window expiry (not simulation rate)",
                 font=("Helvetica", 7), fg=THEME["text_muted"],
                 bg=THEME["admin_panel"]).pack(anchor="w", pady=(0, 4))
        speed_btns_row = tk.Frame(cf, bg=THEME["admin_panel"])
        speed_btns_row.pack(fill="x", pady=(0, 2))
        self._session_speed_btns = []
        for sp in (1, 2, 3, 4, 5):
            btn = tk.Button(
                speed_btns_row, text=f"x{sp}",
                command=lambda s=sp: self._on_set_session_speed(s),
                bg=THEME["admin_accent"] if sp == 1 else THEME["admin_panel"],
                fg=THEME["admin_bg"] if sp == 1 else THEME["text_dim"],
                relief="flat", borderwidth=1,
                highlightbackground=THEME["admin_accent"] if sp == 1 else THEME["admin_border"],
                highlightthickness=1,
                font=("Helvetica", 9, "bold") if sp == 1 else ("Helvetica", 9),
                cursor="hand2", padx=4, pady=3)
            btn.pack(side="left", fill="x", expand=True, padx=1)
            self._session_speed_btns.append(btn)

        tk.Frame(cf, bg=THEME["admin_border"], height=1).pack(fill="x", pady=8)

        # Auto-simulation
        tk.Label(cf, text="AUTO SIMULATION",
                 font=("Helvetica", 8, "bold"),
                 fg=THEME["admin_accent"], bg=THEME["admin_panel"]
                 ).pack(anchor="w", pady=(0, 4))

        speed_row = tk.Frame(cf, bg=THEME["admin_panel"])
        speed_row.pack(fill="x")
        tk.Label(speed_row, text="Speed:",
                 font=FONT_SMALL, fg=THEME["text_dim"],
                 bg=THEME["admin_panel"]).pack(side="left")
        self._speed_lbl = tk.Label(speed_row, text="1.0 s / booking",
                                   font=("Consolas", 8, "bold"),
                                   fg=THEME["admin_accent"],
                                   bg=THEME["admin_panel"])
        self._speed_lbl.pack(side="right")

        self._speed_var = tk.IntVar(value=1000)
        tk.Scale(cf, from_=3000, to=200,
                 variable=self._speed_var,
                 orient="horizontal", showvalue=False,
                 bg=THEME["admin_panel"], fg=THEME["text_dim"],
                 troughcolor=THEME["admin_bg"],
                 highlightthickness=0,
                 command=self._on_speed_change,
                 ).pack(fill="x", pady=(2, 0))

        lrow = tk.Frame(cf, bg=THEME["admin_panel"])
        lrow.pack(fill="x", pady=(0, 6))
        tk.Label(lrow, text="SLOW", font=("Helvetica", 7),
                 fg=THEME["text_muted"], bg=THEME["admin_panel"]
                 ).pack(side="left")
        tk.Label(lrow, text="FAST", font=("Helvetica", 7),
                 fg=THEME["text_muted"], bg=THEME["admin_panel"]
                 ).pack(side="right")

        self._sim_btn = tk.Button(
            cf, text="▶  START AUTO-SIMULATION",
            command=self._on_toggle_sim,
            bg="#1a3a1a", fg=THEME["good"],
            activebackground="#1f4a1f",
            activeforeground=THEME["text"],
            relief="flat", borderwidth=1,
            highlightbackground="#2a5a2a",
            highlightthickness=1,
            font=FONT_LABEL_B, cursor="hand2", padx=8, pady=7)
        self._sim_btn.pack(fill="x", pady=(0, 2))

        tk.Button(cf, text="Simulate Once",
                  command=self._on_simulate,
                  bg=THEME["admin_panel"], fg=THEME["text_dim"],
                  activebackground=THEME["admin_border"],
                  activeforeground=THEME["text"],
                  relief="flat", borderwidth=0,
                  font=("Helvetica", 8), cursor="hand2",
                  padx=6, pady=3,
                  ).pack(anchor="e", pady=(0, 4))

        # Booking Queue
        qc = AdminCard(parent, title="Booking Queue")
        qc.pack(fill="both", expand=True, pady=6)
        qf = tk.Frame(qc.body, bg=THEME["admin_panel"])
        qf.pack(fill="both", expand=True, padx=8, pady=8)

        cols = ("Fan ID", "Tier", "Wait", "Status")
        self._queue_tree = ttk.Treeview(qf, columns=cols, show="headings",
                                        style="Admin.Treeview", height=8)
        for col, w in zip(cols, (68, 36, 42, 58)):
            self._queue_tree.heading(col, text=col)
            self._queue_tree.column(col, width=w, anchor="w")
        vsb = ttk.Scrollbar(qf, orient="vertical",
                            command=self._queue_tree.yview)
        self._queue_tree.configure(yscrollcommand=vsb.set)
        self._queue_tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

    def _build_center(self, parent: tk.Frame) -> None:
        tabs = tk.Frame(parent, bg=THEME["admin_bg"])
        tabs.pack(fill="x", pady=(0, 6))
        tk.Label(tabs, text="MATCH:", font=FONT_LABEL_B,
                 fg=THEME["text_dim"], bg=THEME["admin_bg"]
                 ).pack(side="left", padx=(0, 8))
        self._match_btns: Dict[str, tk.Button] = {}
        for m in self.system.matches:
            short = m.home.split()[0] + " vs " + m.away.split()[0]
            btn = tk.Button(
                tabs, text=short,
                command=lambda mm=m: self._on_match_change(mm),
                bg=THEME["admin_panel"], fg=THEME["text_dim"],
                activebackground=THEME["admin_border"],
                activeforeground=THEME["text"],
                relief="flat", borderwidth=1,
                highlightbackground=THEME["admin_border"],
                highlightthickness=1,
                font=FONT_SMALL, cursor="hand2", padx=8, pady=4)
            btn.pack(side="left", padx=3)
            self._match_btns[m.match_id] = btn
        self._highlight_match_btn()

        mc = AdminCard(parent, title="Live Seat Map  (auto-refreshes)")
        mc.pack(fill="both", expand=True)
        canvas_wrap = tk.Frame(mc.body, bg=THEME["admin_panel"])
        canvas_wrap.pack(fill="both", expand=True, padx=12, pady=12)

        self._stadium = StadiumCanvas(
            canvas_wrap,
            system=self.system,
            match=self._current_match,
            cell=17,
            interactive=False,
        )
        self._stadium.pack(anchor="center")

        legend = tk.Frame(mc.body, bg=THEME["admin_panel"])
        legend.pack(fill="x", padx=12, pady=(0, 10))
        for color, lbl in [
            (THEME["seat_empty"],  "Free"),
            (THEME["seat_flash"],  "Just booked"),
            (THEME["seat_taken"],  "Taken"),
        ]:
            chip = tk.Frame(legend, bg=color, width=12, height=12)
            chip.pack(side="left", padx=(0, 5))
            chip.pack_propagate(False)
            tk.Label(legend, text=lbl, font=FONT_SMALL,
                     fg=THEME["text_dim"], bg=THEME["admin_panel"]
                     ).pack(side="left", padx=(0, 12))

    def _build_right(self, parent: tk.Frame) -> None:
        # Tier schedule
        tc = AdminCard(parent, title="Tier Schedule")
        tc.pack(fill="x", pady=(0, 5))
        tf = tk.Frame(tc.body, bg=THEME["admin_panel"])
        tf.pack(fill="x", padx=12, pady=8)
        self._tier_schedule_lbl = tk.Label(
            tf, text="Start session to see schedule.",
            font=FONT_SMALL, fg=THEME["text_dim"],
            bg=THEME["admin_panel"], justify="left")
        self._tier_schedule_lbl.pack(anchor="w")

        # Current match KPIs
        kc = AdminCard(parent, title="Current Match Stats")
        kc.pack(fill="x", pady=5)
        kf = tk.Frame(kc.body, bg=THEME["admin_panel"])
        kf.pack(fill="x", padx=12, pady=8)
        self._kpi_match_lbl = tk.Label(kf, text="",
                                        font=FONT_SMALL, fg=THEME["text"],
                                        bg=THEME["admin_panel"], justify="left")
        self._kpi_match_lbl.pack(anchor="w")

        # Global totals
        gc = AdminCard(parent, title="Tournament Totals")
        gc.pack(fill="x", pady=5)
        gf = tk.Frame(gc.body, bg=THEME["admin_panel"])
        gf.pack(fill="x", padx=12, pady=8)
        self._kpi_global_lbl = tk.Label(gf, text="",
                                         font=FONT_SMALL, fg=THEME["text"],
                                         bg=THEME["admin_panel"], justify="left")
        self._kpi_global_lbl.pack(anchor="w")

        # Fan Lookup
        lc = AdminCard(parent, title="Fan Lookup")
        lc.pack(fill="x", pady=5)
        lf = tk.Frame(lc.body, bg=THEME["admin_panel"])
        lf.pack(fill="x", padx=12, pady=8)
        self._lookup_var = tk.StringVar()
        lookup_row = tk.Frame(lf, bg=THEME["admin_panel"])
        lookup_row.pack(fill="x", pady=(0, 4))
        tk.Label(lookup_row, text="Fan ID:", font=FONT_SMALL,
                 fg=THEME["text_dim"], bg=THEME["admin_panel"]
                 ).pack(side="left")
        tk.Entry(lookup_row, textvariable=self._lookup_var,
                 bg=THEME["admin_bg"], fg=THEME["text"],
                 insertbackground=THEME["text"],
                 borderwidth=0, font=FONT_BODY, relief="flat", width=10
                 ).pack(side="left", padx=(6, 6), ipady=3, ipadx=4)
        tk.Button(lookup_row, text="Find",
                  command=self._on_admin_find,
                  bg=THEME["admin_panel"], fg=THEME["admin_accent"],
                  activebackground=THEME["admin_border"],
                  activeforeground=THEME["text"],
                  relief="flat", borderwidth=1,
                  highlightbackground=THEME["admin_border"],
                  highlightthickness=1,
                  font=FONT_SMALL, cursor="hand2", padx=8, pady=3,
                  ).pack(side="left")
        self._lookup_result_lbl = tk.Label(
            lf, text="Enter a Fan ID and click Find.",
            font=FONT_SMALL, fg=THEME["text_dim"],
            bg=THEME["admin_panel"], justify="left", wraplength=260)
        self._lookup_result_lbl.pack(anchor="w")

        # Fan Database
        fc = AdminCard(parent, title="Fan Database")
        fc.pack(fill="both", expand=True, pady=5)
        ff = tk.Frame(fc.body, bg=THEME["admin_panel"])
        ff.pack(fill="both", expand=True, padx=8, pady=(8, 0))

        fan_cols = ("ID", "Tier", "Att%", "Tickets")
        self._fan_tree = ttk.Treeview(ff, columns=fan_cols, show="headings",
                                       style="Admin.Treeview", height=9)
        widths = (72, 44, 44, 55)
        for col, w in zip(fan_cols, widths):
            self._fan_tree.heading(col, text=col,
                command=lambda c=col: self._sort_fan_table(c))
            self._fan_tree.column(col, width=w, anchor="w")
        vsb2 = ttk.Scrollbar(ff, orient="vertical",
                             command=self._fan_tree.yview)
        self._fan_tree.configure(yscrollcommand=vsb2.set)
        self._fan_tree.pack(side="left", fill="both", expand=True)
        vsb2.pack(side="right", fill="y")

        self._sort_info_lbl = tk.Label(
            fc.body,
            text="Click a column header to sort  ·  mode-aware",
            font=("Consolas", 8), fg=THEME["text_muted"],
            bg=THEME["admin_panel"], anchor="w")
        self._sort_info_lbl.pack(fill="x", padx=8, pady=(2, 5))
        self._populate_fan_table()

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------
    def _on_start(self) -> None:
        mid = self._current_match.match_id
        ms = self.system.state(mid)
        if ms.is_running:
            self._log.warn("A session is already running for this match.")
            return
        self.system.start_session(mid)
        t = datetime.datetime.fromtimestamp(ms.session_start).strftime("%H:%M:%S")
        self._log.info(f"Session started at {t}. VIP window open now.")
        self._refresh_tier_schedule()

    def _on_skip(self) -> None:
        mid = self._current_match.match_id
        ms = self.system.state(mid)
        if not ms.is_running:
            self._log.warn("No session running.")
            return
        prev = ms.current_tier
        self.system.force_advance(mid)
        ms = self.system.state(mid)
        if ms.is_running:
            self._log.info(f"Tier skipped: {prev.label} → {ms.current_tier.label}")
        else:
            self._log.info("All tier windows closed.")

    def _on_restart(self) -> None:
        mid = self._current_match.match_id
        ms = self.system.state(mid)
        if ms.is_running:
            self._log.warn("Session already running. Skip tiers first.")
            return
        self.system.start_session(mid)
        t = datetime.datetime.fromtimestamp(ms.session_start).strftime("%H:%M:%S")
        self._log.info(f"Session restarted at {t}.")
        self._refresh_tier_schedule()

    def _on_simulate(self) -> None:
        mid = self._current_match.match_id
        ok, msg = self.system.auto_enqueue_fan(mid)
        (self._log.info if ok else self._log.warn)(f"Simulate: {msg}")

    def _on_open_dsa(self) -> None:
        if self._dsa_window and self._dsa_window.win.winfo_exists():
            self._dsa_window.win.lift()
            return
        self._dsa_window = DsaAnalyticsWindow(self, self.system)

    def _on_reset(self) -> None:
        if not messagebox.askyesno("Master Reset",
                "Clear ALL bookings, queues, and session data?", parent=self):
            return
        self._stop_auto_sim()
        self.system.reset_all()
        self._populate_fan_table()
        self._last_activity_idx.clear()
        self._status_lbl.config(text="SESSION CLOSED", fg=THEME["bad"])
        self._sched_lbl.config(text="Click 'Start Session Now' to begin.")
        self._session_clock.config(text="")
        self._tier_schedule_lbl.config(text="No session started yet.")
        self._kpi_match_lbl.config(text="")
        self._kpi_global_lbl.config(text="")
        if self._sort_info_lbl:
            self._sort_info_lbl.config(
                text="Click a column header to sort  ·  mode-aware",
                fg=THEME["text_muted"])
        self._log.info("System reset. All bookings cleared.")

    def _on_set_mode(self, mode: str) -> None:
        self.system.mode = mode
        self._update_mode_buttons()
        label = ("Standard — Linear O(n) / Bubble O(n²) / List O(n)"
                 if mode == "standard"
                 else "Optimized — Hash O(1) / Merge O(n log n) / Heap O(log n)")
        self._log.info(f"Mode: {label}")

    def _update_mode_buttons(self) -> None:
        mode = self.system.mode
        if self._std_mode_btn:
            if mode == "standard":
                self._std_mode_btn.config(
                    bg=THEME["warn"], fg="#1a0a00",
                    highlightbackground=THEME["warn"],
                    font=("Helvetica", 9, "bold"))
            else:
                self._std_mode_btn.config(
                    bg=THEME["admin_panel"], fg=THEME["text_dim"],
                    highlightbackground=THEME["admin_border"],
                    font=("Helvetica", 9))
        if self._opt_mode_btn:
            if mode == "optimized":
                self._opt_mode_btn.config(
                    bg=THEME["admin_accent"], fg=THEME["admin_bg"],
                    highlightbackground=THEME["admin_accent"],
                    font=("Helvetica", 9, "bold"))
            else:
                self._opt_mode_btn.config(
                    bg=THEME["admin_panel"], fg=THEME["text_dim"],
                    highlightbackground=THEME["admin_border"],
                    font=("Helvetica", 9))

    def _on_set_session_speed(self, speed: int) -> None:
        self.system.session_speed = speed
        for i, btn in enumerate(self._session_speed_btns):
            active = (i + 1) == speed
            btn.config(
                bg=THEME["admin_accent"] if active else THEME["admin_panel"],
                fg=THEME["admin_bg"] if active else THEME["text_dim"],
                highlightbackground=THEME["admin_accent"] if active else THEME["admin_border"],
                font=("Helvetica", 9, "bold") if active else ("Helvetica", 9))
        self._log.info(f"Session speed set to x{speed} "
                       f"(tier window = {self.system.effective_window:.0f}s)")

    # ------------------------------------------------------------------
    # Auto-simulation controls
    # ------------------------------------------------------------------
    def _on_speed_change(self, val) -> None:
        ms = int(float(val))
        if self._speed_lbl:
            self._speed_lbl.config(text=f"{ms / 1000:.1f} s / booking")

    def _on_toggle_sim(self) -> None:
        if self._sim_running:
            self._stop_auto_sim()
        else:
            self._start_auto_sim()

    def _start_auto_sim(self) -> None:
        mid = self._current_match.match_id
        if not self.system.state(mid).is_running:
            self._log.warn("Start a session first before running auto-simulation.")
            return
        self._sim_running = True
        if self._sim_btn:
            self._sim_btn.config(
                text="⏹  STOP AUTO-SIMULATION",
                bg="#3a1a1a", fg=THEME["bad"],
                highlightbackground="#5a2a2a")
        self._log.info("Auto-simulation started.")
        self._auto_sim_tick()

    def _stop_auto_sim(self) -> None:
        self._sim_running = False
        if self._sim_job:
            self.after_cancel(self._sim_job)
            self._sim_job = None
        if self._sim_btn:
            self._sim_btn.config(
                text="▶  START AUTO-SIMULATION",
                bg="#1a3a1a", fg=THEME["good"],
                highlightbackground="#2a5a2a")
        self._log.info("Auto-simulation stopped.")

    def _auto_sim_tick(self) -> None:
        if not self._sim_running:
            return
        mid = self._current_match.match_id
        ms = self.system.state(mid)
        if not ms.is_running:
            self._stop_auto_sim()
            self._log.warn("Auto-simulation stopped: session ended.")
            return
        if self.system._is_stadium_full(mid):
            self._stop_auto_sim()
            total = sum(z.rows * z.cols for z in self.system.zones)
            self._log.info(
                f"Stadium fully booked! All {total} seats taken. "
                f"Simulation complete.")
            return
        ok, msg = self.system.auto_enqueue_fan(mid)
        (self._log.info if ok else self._log.warn)(f"[auto] {msg}")
        interval = self._speed_var.get() if self._speed_var else 1000
        self._sim_job = self.after(interval, self._auto_sim_tick)

    def _on_admin_find(self) -> None:
        uid = self._lookup_var.get().strip().upper()
        if not uid:
            self._lookup_result_lbl.config(
                text="Enter a Fan ID and click Find.", fg=THEME["text_dim"])
            return
        u = self.system.users.search(uid)
        if u is None:
            self._lookup_result_lbl.config(
                text=f"No fan '{uid}' found in database.", fg=THEME["bad"])
            return
        tickets_total = len(u.tickets)
        self._lookup_result_lbl.config(
            text=(f"Name    : {u.name}\n"
                  f"Tier    : {u.tier.label}\n"
                  f"Attend  : {u.attendance:.0f}%\n"
                  f"Tickets : {tickets_total}"),
            fg=THEME["good"])

    def _on_match_change(self, match: Match) -> None:
        self._stop_auto_sim()
        prev = self._current_match.match_id
        self._current_match = match
        if self._stadium:
            self._stadium.update_match(match)
        self._highlight_match_btn()
        # Freeze activity-log pointer so we don't replay old entries
        mid = match.match_id
        self._last_activity_idx[mid] = len(self.system.state(mid).activity_log)
        self._log.info(f"--- Switched view: {match.title} ---")

    def _highlight_match_btn(self) -> None:
        for mid, btn in self._match_btns.items():
            if mid == self._current_match.match_id:
                btn.config(bg=THEME["admin_accent"],
                           fg=THEME["admin_bg"],
                           highlightbackground=THEME["admin_accent"])
            else:
                btn.config(bg=THEME["admin_panel"],
                           fg=THEME["text_dim"],
                           highlightbackground=THEME["admin_border"])

    # ------------------------------------------------------------------
    # Refresh helpers
    # ------------------------------------------------------------------
    def _refresh(self) -> None:
        self._refresh_stadium()
        self._refresh_session_status()
        self._refresh_tier_schedule()
        self._refresh_kpi()
        self._refresh_queue()
        self._check_new_activity()
        self._populate_fan_table()

    def _refresh_stadium(self) -> None:
        if self._stadium:
            self._stadium.refresh()

    def _refresh_session_status(self) -> None:
        mid = self._current_match.match_id
        ms = self.system.state(mid)
        if not ms.is_running:
            self._status_lbl.config(text="SESSION CLOSED", fg=THEME["bad"])
            self._sched_lbl.config(text="Click 'Start Session Now' to begin.")
            self._session_clock.config(text="")
            return

        tier = ms.current_tier
        remain = int(self.system.time_remaining(mid))
        tier_names = {PriorityTier.VIP: "VIP",
                      PriorityTier.HIGH_ATTENDANCE: "HIGH",
                      PriorityTier.GENERAL: "GENERAL"}
        self._status_lbl.config(
            text=f"TIER {int(tier)} ({tier_names.get(tier, '?')}) OPEN",
            fg=TIER_COLOR.get(tier, THEME["good"]))
        self._sched_lbl.config(
            text=f"Time remaining in this window: {remain}s",
            fg=THEME["text_dim"])
        elapsed = 0 if ms.session_start is None else (
            int(time.time() - ms.session_start))
        m, s = divmod(elapsed, 60)
        self._session_clock.config(text=f"Session  {m:02d}:{s:02d}")

    def _refresh_tier_schedule(self) -> None:
        mid = self._current_match.match_id
        ms = self.system.state(mid)
        if ms.session_start is None:
            self._tier_schedule_lbl.config(text="No session started yet.")
            return
        lines = []
        for tier in (PriorityTier.VIP,
                     PriorityTier.HIGH_ATTENDANCE,
                     PriorityTier.GENERAL):
            ts = self.system.tier_open_time(tier, mid)
            t  = datetime.datetime.fromtimestamp(ts).strftime("%H:%M:%S")
            now = time.time()
            if ts > now:
                delta = int(ts - now)
                status = f"opens in {delta}s"
            else:
                status = "OPEN" if self.system.tier_is_open(tier, mid) else "closed"
            lines.append(
                f"  Tier {int(tier)} {tier.short_label:4s}  {t}   {status}")
        self._tier_schedule_lbl.config(text="\n".join(lines), fg=THEME["text"])

    def _refresh_kpi(self) -> None:
        mid = self._current_match.match_id
        ms  = self.system.state(mid)
        k   = ms.kpis

        def occ(zone_id: str) -> str:
            g     = self.system.grid(mid, zone_id)
            total = g.rows * g.cols
            taken = g.occupied_count()
            pct   = 100 * taken // total if total else 0
            return f"{taken}/{total} ({pct}%)"

        # Current match section
        q_by_tier = self.system.queue_by_tier(mid)
        q_depth   = len(self.system.queue_snapshot(mid))
        match_lines = [
            f"  Match : {self._current_match.home[:12]} vs",
            f"          {self._current_match.away[:12]}",
            f"  bookings   : {k.bookings_processed}",
            f"  revenue    : SAR {k.total_revenue:.0f}",
            f"  avg wait   : {k.avg_wait_seconds:.1f}s",
            f"  queue depth: {q_depth}",
            f"  tier VIP  : {k.tier_counts.get(1, 0):3d} booked | {q_by_tier.get(1, 0):2d} queued",
            f"  tier HIGH : {k.tier_counts.get(2, 0):3d} booked | {q_by_tier.get(2, 0):2d} queued",
            f"  tier GEN  : {k.tier_counts.get(3, 0):3d} booked | {q_by_tier.get(3, 0):2d} queued",
            f"  VIP  zone  : {occ('VIP')}",
            f"  HIGH zone  : {occ('HIGH')}",
            f"  GEN  zone  : {occ('GEN')}",
        ]
        self._kpi_match_lbl.config(text="\n".join(match_lines))

        # Global section
        g = self.system.global_kpis
        global_lines = [
            f"  total bookings: {g['total_bookings']}",
            f"  total revenue : SAR {g['total_revenue']:.0f}",
            f"  avg wait time : {g['avg_wait_s']:.1f}s",
            f"  tier VIP  : {g['tier_counts'].get(1, 0)}  "
            f"HIGH: {g['tier_counts'].get(2, 0)}  "
            f"GEN: {g['tier_counts'].get(3, 0)}",
        ]
        for i, m in enumerate(self.system.matches, 1):
            stats = g["match_stats"].get(m.match_id, {})
            global_lines.append(
                f"  Match {i}: {stats.get('occupancy', '0/392 (0%)')}"
            )
        ht = self.system.users.stats()
        global_lines += [
            f"  fans in DB : {ht['size']}",
            f"  load factor: {ht['load_factor']}",
        ]
        self._kpi_global_lbl.config(text="\n".join(global_lines))

    def _refresh_queue(self) -> None:
        for row in self._queue_tree.get_children():
            self._queue_tree.delete(row)
        mid = self._current_match.match_id
        ms  = self.system.state(mid)
        now = time.time()
        for req in self.system.queue_snapshot(mid):
            tier_lbl  = {1: "VIP", 2: "HIGH", 3: "GEN"}.get(req.tier, "?")
            arrival   = ms.arrival_times.get(req.user_id, req.timestamp)
            wait_s    = max(0, int(now - arrival))
            tier_open = self.system.tier_is_open(PriorityTier(req.tier), mid)
            status    = "READY" if tier_open else "WAIT"
            self._queue_tree.insert(
                "", "end",
                values=(req.user_id, tier_lbl, f"{wait_s}s", status))

    def _populate_fan_table(self, show_timing: bool = False) -> None:
        for row in self._fan_tree.get_children():
            self._fan_tree.delete(row)
        users  = list(self.system.users)
        col    = self._fan_sort_col
        rev    = self._fan_sort_rev
        key_fn = {
            "ID":      lambda u: u.user_id,
            "Tier":    lambda u: int(u.tier),
            "Att%":    lambda u: u.attendance,
            "Tickets": lambda u: len(u.tickets),
        }.get(col, lambda u: u.attendance)

        t0 = time.perf_counter()
        if self.system.mode == "standard":
            sorted_users = bubble_sort(users, key=key_fn, descending=rev)
        else:
            sorted_users = merge_sort(users, key=key_fn, descending=rev)
        sort_ms = (time.perf_counter() - t0) * 1000.0

        if show_timing and self._sort_info_lbl:
            n = len(users)
            if self.system.mode == "standard":
                self._sort_info_lbl.config(
                    text=f"Sorted using Bubble Sort  O(n²)  in {sort_ms:.4f} ms  (n={n})",
                    fg=THEME["warn"])
            else:
                self._sort_info_lbl.config(
                    text=f"Sorted using Merge Sort  O(n log n)  in {sort_ms:.4f} ms  (n={n})",
                    fg=THEME["good"])

        for u in sorted_users:
            self._fan_tree.insert(
                "", "end",
                values=(u.user_id, u.tier.short_label,
                        f"{u.attendance:.0f}", len(u.tickets)))

    def _sort_fan_table(self, col: str) -> None:
        if col == self._fan_sort_col:
            self._fan_sort_rev = not self._fan_sort_rev
        else:
            self._fan_sort_col = col
            self._fan_sort_rev = (col == "Att%")
        self._populate_fan_table(show_timing=True)

    def _check_new_activity(self) -> None:
        """Append newly-added activity_log entries to the log panel."""
        mid  = self._current_match.match_id
        log  = self.system.state(mid).activity_log
        idx  = self._last_activity_idx.get(mid, 0)
        while idx < len(log):
            entry = log[idx]
            (self._log.info if entry.level == "info" else self._log.warn)(
                entry.message)
            idx += 1
        self._last_activity_idx[mid] = idx

    # ------------------------------------------------------------------
    # Tick loop
    # ------------------------------------------------------------------
    def _tick(self) -> None:
        try:
            # Advance all active match sessions
            for m in self.system.matches:
                ms = self.system.match_states.get(m.match_id)
                if ms and ms.is_running:
                    self.system.advance_window_if_due(m.match_id)
            self._refresh()
        finally:
            self._tick_job = self.after(self._REFRESH_MS, self._tick)


# ======================================================================
# DSA Analytics Window  (Standard vs Optimized side-by-side)
# ======================================================================
class DsaAnalyticsWindow:
    """Toplevel window: 10-run averaged benchmarks comparing Standard vs Optimized modes."""

    _SEARCH_ID = "VIP001"
    _SEARCH_N  = 2000
    _SORT_N    = 200
    _RUNS      = 10

    def __init__(self, master: tk.Widget, system: BookingSystem) -> None:
        self.system = system
        self.win = tk.Toplevel(master)
        self.win.title("DSA Performance Analytics | EE367")
        self.win.configure(bg=THEME["admin_bg"])
        self.win.geometry("1200x780")
        self.win.resizable(True, True)
        self.win.minsize(1100, 720)
        self.win.transient(master.winfo_toplevel())

        self._std_lbls: Dict[str, tk.Label] = {}
        self._opt_lbls: Dict[str, tk.Label] = {}
        self._spd_lbls: Dict[str, tk.Label] = {}
        self._canvas_search: Optional[tk.Canvas] = None
        self._canvas_sort:   Optional[tk.Canvas] = None
        self._stats_lbl:     Optional[tk.Label]  = None

        self._build()

    def _build(self) -> None:
        hdr = tk.Frame(self.win, bg=THEME["admin_bg"])
        hdr.pack(fill="x", padx=20, pady=(14, 6))
        tk.Label(hdr, text="DSA PERFORMANCE ANALYTICS",
                 font=("Georgia", 20, "bold"),
                 fg=THEME["admin_accent"], bg=THEME["admin_bg"]
                 ).pack(side="left")
        AdminButton(hdr, text="  RUN BENCHMARK  ",
                    font=("Helvetica", 12, "bold"),
                    command=self._run_benchmarks).pack(side="right")

        body = tk.Frame(self.win, bg=THEME["admin_bg"])
        body.pack(fill="both", expand=True, padx=20, pady=(0, 12))

        # ── Performance comparison table ──────────────────────────────
        tc = AdminCard(body, title="Performance Comparison  (Standard vs Optimized)")
        tc.pack(fill="x", pady=5)
        tbl = tk.Frame(tc.body, bg=THEME["admin_panel"])
        tbl.pack(fill="x", padx=14, pady=10)

        COL_W = [14, 46, 44, 12]
        hdr_cols = ["Metric", "Standard (Unoptimized)", "Optimized", "Speedup"]
        for ci, (txt, w) in enumerate(zip(hdr_cols, COL_W)):
            tk.Label(tbl, text=txt, font=("Helvetica", 11, "bold"),
                     fg=THEME["admin_accent"], bg=THEME["admin_panel"],
                     width=w, anchor="w",
                     ).grid(row=0, column=ci, sticky="w", padx=6, pady=4)

        # Divider under header
        sep = tk.Frame(tbl, bg=THEME["admin_border"], height=1)
        sep.grid(row=1, column=0, columnspan=4, sticky="ew", padx=2, pady=2)

        rows = [
            ("search", "Search",
             f"Linear Search  O(n)",   THEME["warn"],
             f"Hash Table  O(1) avg",  THEME["good"]),
            ("binary", "Fan Lookup",
             f"Linear Search  O(n)  (up to {self._SEARCH_N} checks)", THEME["warn"],
             f"Binary Search  O(log n)  (≤11 checks)", THEME["good"]),
            ("sort",   "Sort",
             f"Bubble Sort  O(n²)",    THEME["warn"],
             f"Merge Sort  O(n log n)", THEME["good"]),
            ("queue",  "Queue Op",
             "List scan  O(n)",        THEME["warn"],
             "Priority Queue  O(log n)", THEME["good"]),
            ("lookup", "Lookup",
             "Linear Search  O(n)",    THEME["warn"],
             "Hash Function  O(1) avg",   THEME["good"]),
        ]
        ROW_FONT = ("Consolas", 10)
        for ri, (key, label, std_txt, std_color, opt_txt, opt_color) in enumerate(rows, 2):
            row_bg = THEME["admin_panel"] if ri % 2 == 0 else "#0f2035"
            tk.Label(tbl, text=label, font=("Helvetica", 10, "bold"),
                     fg=THEME["text"], bg=row_bg, width=COL_W[0], anchor="w"
                     ).grid(row=ri, column=0, sticky="w", padx=6, pady=5)
            s_lbl = tk.Label(tbl, text=f"–  {std_txt}",
                             font=ROW_FONT, fg=std_color,
                             bg=row_bg, width=COL_W[1], anchor="w")
            s_lbl.grid(row=ri, column=1, sticky="w", padx=6, pady=5)
            self._std_lbls[key] = s_lbl
            o_lbl = tk.Label(tbl, text=f"–  {opt_txt}",
                             font=ROW_FONT, fg=opt_color,
                             bg=row_bg, width=COL_W[2], anchor="w")
            o_lbl.grid(row=ri, column=2, sticky="w", padx=6, pady=5)
            self._opt_lbls[key] = o_lbl
            sp_lbl = tk.Label(tbl, text="—",
                              font=("Consolas", 11, "bold"),
                              fg="#ffffff",
                              bg=row_bg, width=COL_W[3], anchor="w")
            sp_lbl.grid(row=ri, column=3, sticky="w", padx=6, pady=5)
            self._spd_lbls[key] = sp_lbl

        # ── Visual comparison charts ──────────────────────────────────
        vc = AdminCard(body, title="Visual Comparison  (Standard  vs  Optimized)")
        vc.pack(fill="x", pady=5)
        charts = tk.Frame(vc.body, bg=THEME["admin_panel"])
        charts.pack(fill="x", padx=14, pady=10)

        lf = tk.Frame(charts, bg=THEME["admin_panel"])
        lf.pack(side="left", fill="x", expand=True, padx=(0, 8))
        tk.Label(lf, text=f"Search  (n={self._SEARCH_N}, {self._RUNS}-run avg)",
                 font=("Helvetica", 10, "bold"), fg=THEME["text"], bg=THEME["admin_panel"]
                 ).pack(anchor="w", pady=(0, 4))
        self._canvas_search = tk.Canvas(lf, width=490, height=110,
                                         bg="#07121e", highlightthickness=1,
                                         highlightbackground=THEME["admin_border"])
        self._canvas_search.pack()
        self._canvas_search.create_text(245, 55, text="Click  RUN BENCHMARK  to load",
                                         fill=THEME["text_dim"], font=("Consolas", 10))

        rf = tk.Frame(charts, bg=THEME["admin_panel"])
        rf.pack(side="left", fill="x", expand=True)
        tk.Label(rf, text=f"Sort  (n={self._SORT_N}, {self._RUNS}-run avg)",
                 font=("Helvetica", 10, "bold"), fg=THEME["text"], bg=THEME["admin_panel"]
                 ).pack(anchor="w", pady=(0, 4))
        self._canvas_sort = tk.Canvas(rf, width=490, height=110,
                                       bg="#07121e", highlightthickness=1,
                                       highlightbackground=THEME["admin_border"])
        self._canvas_sort.pack()
        self._canvas_sort.create_text(245, 55, text="Click  RUN BENCHMARK  to load",
                                       fill=THEME["text_dim"], font=("Consolas", 10))

        # ── Session stats ─────────────────────────────────────────────
        sc = AdminCard(body, title="Current Session Stats")
        sc.pack(fill="x", pady=(5, 0))
        sf = tk.Frame(sc.body, bg=THEME["admin_panel"])
        sf.pack(fill="x", padx=14, pady=10)
        self._stats_lbl = tk.Label(sf,
                                    text="Click 'RUN BENCHMARK' to populate.",
                                    font=("Consolas", 10),
                                    fg=THEME["text_dim"],
                                    bg=THEME["admin_panel"], justify="left")
        self._stats_lbl.pack(anchor="w")

    def _run_benchmarks(self) -> None:
        r = self.system.benchmark_extended(
            search_id=self._SEARCH_ID,
            search_n=self._SEARCH_N,
            sort_n=self._SORT_N,
            runs=self._RUNS,
        )
        # Update search row
        self._std_lbls["search"].config(
            text=f"{r['linear_ms']:.4f} ms  (Linear O(n))")
        self._opt_lbls["search"].config(
            text=f"{r['hash_ms']:.4f} ms  (Hash O(1) avg)")
        self._spd_lbls["search"].config(
            text=f"{r['search_speedup']:.1f}x")

        # Update binary search row
        self._std_lbls["binary"].config(
            text=f"{r['linear_ms']:.4f} ms  (Linear O(n), up to {r['n_search']} checks)")
        self._opt_lbls["binary"].config(
            text=f"{r['binary_ms']:.4f} ms  (Binary O(log n), ≤11 checks)")
        self._spd_lbls["binary"].config(
            text=f"{r['binary_speedup']:.1f}x")

        # Update sort row
        self._std_lbls["sort"].config(
            text=f"{r['bubble_ms']:.4f} ms  (Bubble O(n²))")
        self._opt_lbls["sort"].config(
            text=f"{r['merge_ms']:.4f} ms  (Merge O(n log n))")
        self._spd_lbls["sort"].config(
            text=f"{r['sort_speedup']:.1f}x")

        # Queue row: no timed benchmark, just complexity labels
        self._std_lbls["queue"].config(text="List append/scan  O(n)")
        self._opt_lbls["queue"].config(text="Priority Queue push/pop  O(log n)")
        self._spd_lbls["queue"].config(text="—")

        # Update lookup row
        self._std_lbls["lookup"].config(
            text=f"{r['linear_ms']:.4f} ms  (Linear O(n))")
        self._opt_lbls["lookup"].config(
            text=f"{r['hash_ms']:.4f} ms  (Hash O(1) avg)")
        self._spd_lbls["lookup"].config(
            text=f"{r['search_speedup']:.1f}x")

        # Draw charts: Standard (warn) vs Optimized (good)
        self._draw_bars(self._canvas_search,
                        "Standard", r["linear_ms"], THEME["warn"],
                        "Optimized", r["hash_ms"],  THEME["good"])
        self._draw_bars(self._canvas_sort,
                        "Standard", r["bubble_ms"], THEME["warn"],
                        "Optimized", r["merge_ms"],  THEME["good"])

        # Session stats
        g = self.system.global_kpis
        total_q = sum(
            len(self.system.queue_snapshot(m.match_id))
            for m in self.system.matches
        )
        n_fans = len(list(self.system.users))
        self._stats_lbl.config(
            text=(f"  avg wait time :  {g['avg_wait_s']:.1f} s\n"
                  f"  total booked  :  {g['total_bookings']}\n"
                  f"  queue depth   :  {total_q}\n"
                  f"  fans in DB    :  {n_fans}\n"
                  f"  session speed :  x{self.system.session_speed} "
                  f"(tier window = {self.system.effective_window:.0f}s)\n"
                  f"  benchmark n   :  {r['n_search']} (search)   |   "
                  f"{r['n_sort']} (sort)"),
            font=("Consolas", 10), fg=THEME["text"])

    def _draw_bars(self, canvas: tk.Canvas,
                   label_a: str, val_a: float, color_a: str,
                   label_b: str, val_b: float, color_b: str) -> None:
        canvas.delete("all")
        LABEL_W = 90
        BAR_H   = 38
        SPACING = 14
        USABLE  = 370
        max_val = max(val_a, val_b, 0.0001)

        for i, (label, val, color) in enumerate(
                [(label_a, val_a, color_a), (label_b, val_b, color_b)]):
            y      = SPACING + i * (BAR_H + SPACING)
            bar_px = max(6, int(USABLE * val / max_val))
            canvas.create_text(
                LABEL_W - 8, y + BAR_H // 2,
                text=label, anchor="e",
                fill=THEME["text"], font=("Helvetica", 10, "bold"))
            canvas.create_rectangle(
                LABEL_W, y, LABEL_W + bar_px, y + BAR_H,
                fill=color, outline="")
            val_text = f"{val:.4f} ms"
            if bar_px >= 80:
                canvas.create_text(
                    LABEL_W + bar_px - 6, y + BAR_H // 2,
                    text=val_text, anchor="e",
                    fill="#0a0a0a", font=("Consolas", 9, "bold"))
            else:
                canvas.create_text(
                    LABEL_W + bar_px + 6, y + BAR_H // 2,
                    text=val_text, anchor="w",
                    fill=THEME["text"], font=("Consolas", 9, "bold"))


# ======================================================================
# Tier-status countdown chips (fan view header)
# ======================================================================
class TierStatusPanel(tk.Frame):
    TIERS = (PriorityTier.VIP, PriorityTier.HIGH_ATTENDANCE,
             PriorityTier.GENERAL)

    def __init__(self, master: tk.Widget, **kwargs) -> None:
        super().__init__(master, **kwargs)
        self.chips: Dict[PriorityTier, Dict[str, tk.Widget]] = {}
        for t in self.TIERS:
            chip = tk.Frame(self, bg=THEME["bg_panel"],
                            highlightbackground=THEME["border"],
                            highlightthickness=1)
            chip.pack(side="left", padx=4)
            dot = tk.Label(chip, text="●", fg=THEME["text_muted"],
                           bg=THEME["bg_panel"], font=("Helvetica", 14))
            dot.pack(side="left", padx=(8, 4), pady=4)
            inner = tk.Frame(chip, bg=THEME["bg_panel"])
            inner.pack(side="left", padx=(0, 8), pady=2)
            label = tk.Label(inner, text=f"TIER {int(t)} · {t.label}",
                             fg=THEME["text_dim"], bg=THEME["bg_panel"],
                             font=("Helvetica", 9, "bold"))
            label.pack(anchor="w")
            count = tk.Label(inner, text="-- s",
                             fg=THEME["text"], bg=THEME["bg_panel"],
                             font=("Consolas", 12, "bold"))
            count.pack(anchor="w")
            self.chips[t] = {"frame": chip, "dot": dot,
                             "label": label, "count": count}

    def update_status(self, system: BookingSystem, user: User,
                      match_id: str) -> None:
        ms = system.state(match_id)
        for t, parts in self.chips.items():
            is_user_tier = (t == user.tier)
            parts["frame"].config(
                highlightbackground=(THEME["accent"] if is_user_tier
                                     else THEME["border"]),
                highlightthickness=(2 if is_user_tier else 1))

            if not ms.is_running:
                parts["dot"].config(fg=THEME["text_muted"])
                parts["count"].config(text="-- s", fg=THEME["text_dim"])
            elif ms.current_tier is None:
                parts["dot"].config(fg=THEME["text_muted"])
                parts["count"].config(text="closed", fg=THEME["text_dim"])
            elif t == ms.current_tier:
                remain = int(system.time_remaining(match_id))
                parts["dot"].config(fg=THEME["accent"])
                parts["count"].config(text=f"{remain:02d} s",
                                      fg=THEME["accent"])
            elif int(t) < int(ms.current_tier):
                parts["dot"].config(fg=THEME["good"])
                parts["count"].config(text="open", fg=THEME["good"])
            else:
                parts["dot"].config(fg=THEME["text_muted"])
                waiting = ((int(t) - int(ms.current_tier))
                           * system.effective_window
                           + system.time_remaining(match_id))
                parts["count"].config(text=f"in {int(waiting):03d}s",
                                      fg=THEME["text_dim"])


# ======================================================================
# Activity log panel
# ======================================================================
class LogPanel(tk.Frame):
    def __init__(self, master: tk.Widget,
                 panel_bg: str = THEME["bg_panel"],
                 border:   str = THEME["border"],
                 **kwargs) -> None:
        super().__init__(master, **kwargs)
        bg = kwargs.get("bg", THEME["bg"])
        head = tk.Frame(self, bg=bg)
        head.pack(fill="x")
        tk.Label(head, text="ACTIVITY LOG", font=FONT_LABEL_B,
                 fg=THEME["text_dim"], bg=bg).pack(side="left")
        self.text = tk.Text(self, height=4, bg=panel_bg,
                            fg=THEME["text"], font=FONT_SMALL,
                            borderwidth=0, highlightthickness=1,
                            highlightbackground=border, wrap="word")
        self.text.pack(fill="x", pady=(4, 0))
        self.text.tag_config("info", foreground=THEME["text"])
        self.text.tag_config("warn", foreground=THEME["warn"])
        self.text.config(state="disabled")

    def _append(self, msg: str, tag: str) -> None:
        ts = time.strftime("%H:%M:%S")
        self.text.config(state="normal")
        self.text.insert("end", f"[{ts}] {msg}\n", tag)
        self.text.see("end")
        self.text.config(state="disabled")

    def info(self, msg: str) -> None:
        self._append(msg, "info")

    def warn(self, msg: str) -> None:
        self._append(msg, "warn")


# ======================================================================
# Entry point
# ======================================================================
def main() -> None:
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
