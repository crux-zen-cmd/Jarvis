"""
Jarvis GUI — Ultra-futuristic dark sci-fi interface with particle system,
waveform visualiser, holographic rings, hexagonal grid, glitch effects,
and an animated pulsing orb.
"""

import tkinter as tk
import math
import threading
import queue
import time
import random

try:
    import psutil

    HAS_PSUTIL = True
except ImportError:
    HAS_PSUTIL = False


class JarvisGUI:
    """Animated Jarvis assistant window — futuristic edition."""

    # ── Colour Palette ────────────────────────────────────────────────────
    BG = "#020408"
    PANEL_BG = "#060c18"
    ACCENT = "#00e5ff"
    ACCENT_DIM = "#003844"
    ACCENT_GLOW = "#00ffff"
    ACCENT2 = "#7b2fff"        # Purple accent
    ACCENT3 = "#ff00c8"        # Magenta accent
    TEXT_PRIMARY = "#d0f0ff"
    TEXT_MUTED = "#3a6070"
    SUCCESS = "#00ff88"
    DANGER = "#ff003c"
    GRID_COLOR = "#0a1822"
    SCAN_COLOR = "#00e5ff"
    RING_COLORS = ["#00e5ff", "#7b2fff", "#ff00c8", "#00ff88"]

    WIDTH = 1000
    HEIGHT = 780

    def __init__(self, on_start_callback=None, on_stop_callback=None):
        self.on_start = on_start_callback
        self.on_stop = on_stop_callback

        self._listening = False
        self._angle = 0
        self._pulse = 0
        self._scan_y = 0
        self._glitch_timer = 0
        self._waveform_phase = 0
        self._msg_queue: queue.Queue = queue.Queue()

        # Particle system
        self._particles = []
        for _ in range(60):
            self._particles.append(self._new_particle())

        # Attach process and thread to interactive desktop if running on Windows
        try:
            import ctypes, sys
            if sys.platform == "win32":
                u32 = ctypes.windll.user32
                hwinsta = u32.OpenWindowStationW("WinSta0", False, 0x37F)
                if hwinsta:
                    u32.SetProcessWindowStation(hwinsta)
                hdesk = u32.OpenDesktopW("Default", 0, False, 0x1FF)
                if hdesk:
                    u32.SetThreadDesktop(hdesk)
        except Exception:
            pass

        # ── Root Window ───────────────────────────────────────────────────
        self.root = tk.Tk()
        self.root.title("J.A.R.V.I.S — Neural Interface v3.0")

        # Center on screen
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        pos_x = max(0, (screen_w - self.WIDTH) // 2)
        pos_y = max(0, (screen_h - self.HEIGHT) // 2 - 25)
        self.root.geometry(f"{self.WIDTH}x{self.HEIGHT}+{pos_x}+{pos_y}")
        self.root.configure(bg=self.BG)
        self.root.resizable(False, False)

        # Force window to front
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(800, lambda: self.root.attributes("-topmost", False))
        self.root.focus_force()

        try:
            self.root.iconbitmap("assets/jarvis.ico")
        except Exception:
            pass

        self._build_ui()
        self._animate()
        self._update_stats()
        self.root.after(100, self._process_queue)

    # ── Particle helpers ──────────────────────────────────────────────────

    @staticmethod
    def _new_particle():
        return {
            "x": random.randint(0, 1000),
            "y": random.randint(0, 240),
            "vx": random.uniform(-0.3, 0.3),
            "vy": random.uniform(-0.5, -0.05),
            "r": random.uniform(1, 2.5),
            "life": random.randint(80, 250),
            "max_life": 250,
            "color_idx": random.randint(0, 3),
        }

    # ── UI Construction ───────────────────────────────────────────────────

    def _build_ui(self):
        # ── Top Bar (system-style) ────────────────────────────────────────
        topbar = tk.Frame(self.root, bg="#040810", height=32)
        topbar.pack(fill="x")
        topbar.pack_propagate(False)

        tk.Label(
            topbar,
            text="◆ SYSTEM ONLINE",
            font=("Consolas", 8),
            fg=self.SUCCESS,
            bg="#040810",
        ).pack(side="left", padx=12, pady=6)

        self.clock_var = tk.StringVar(value="00:00:00")
        tk.Label(
            topbar,
            textvariable=self.clock_var,
            font=("Consolas", 8),
            fg=self.TEXT_MUTED,
            bg="#040810",
        ).pack(side="right", padx=12, pady=6)

        tk.Label(
            topbar,
            text="▪ NEURAL LINK v3.0",
            font=("Consolas", 8),
            fg=self.ACCENT_DIM,
            bg="#040810",
        ).pack(side="right", padx=12, pady=6)

        # ── Accent Line ──────────────────────────────────────────────────
        gradient_canvas = tk.Canvas(
            self.root, width=self.WIDTH, height=2, bg=self.BG, highlightthickness=0
        )
        gradient_canvas.pack(fill="x")
        # Draw gradient line
        for x in range(self.WIDTH):
            ratio = x / self.WIDTH
            if ratio < 0.33:
                color = self.ACCENT
            elif ratio < 0.66:
                color = self.ACCENT2
            else:
                color = self.ACCENT3
            gradient_canvas.create_line(x, 0, x, 2, fill=color)

        # ── Title ─────────────────────────────────────────────────────────
        title_frame = tk.Frame(self.root, bg=self.BG, pady=10)
        title_frame.pack(fill="x")

        self.title_label = tk.Label(
            title_frame,
            text="J . A . R . V . I . S",
            font=("Orbitron", 28, "bold"),
            fg=self.ACCENT,
            bg=self.BG,
        )
        self.title_label.pack()

        self.subtitle_label = tk.Label(
            title_frame,
            text="◈  NEURAL INTERFACE  ◈  QUANTUM CORE ACTIVE  ◈",
            font=("Consolas", 9),
            fg=self.ACCENT2,
            bg=self.BG,
        )
        self.subtitle_label.pack(pady=(2, 0))

        # ── Main Canvas (orb + particles + waveform) ──────────────────────
        self.canvas = tk.Canvas(
            self.root,
            width=self.WIDTH,
            height=240,
            bg=self.BG,
            highlightthickness=0,
        )
        self.canvas.pack(pady=(2, 0))

        self._cx = self.WIDTH // 2
        self._cy = 120

        # ── Status + Command area ─────────────────────────────────────────
        info_frame = tk.Frame(self.root, bg=self.BG)
        info_frame.pack(fill="x", padx=60, pady=(10, 0))

        # Status with indicator dot
        status_row = tk.Frame(info_frame, bg=self.BG)
        status_row.pack(fill="x")

        self.status_dot = tk.Canvas(
            status_row, width=10, height=10, bg=self.BG, highlightthickness=0
        )
        self.status_dot.pack(side="left", padx=(0, 8), pady=4)
        self._dot_id = self.status_dot.create_oval(1, 1, 9, 9, fill=self.TEXT_MUTED, outline="")

        self.status_var = tk.StringVar(value="SYSTEM READY — SAY 'JARVIS' TO ACTIVATE")
        self.status_label = tk.Label(
            status_row,
            textvariable=self.status_var,
            font=("Consolas", 12, "bold"),
            fg=self.TEXT_PRIMARY,
            bg=self.BG,
            anchor="w",
        )
        self.status_label.pack(side="left", fill="x")

        # Command echo
        self.cmd_var = tk.StringVar(value="")
        self.cmd_label = tk.Label(
            info_frame,
            textvariable=self.cmd_var,
            font=("Consolas", 10),
            fg=self.ACCENT3,
            bg=self.BG,
            wraplength=800,
            anchor="w",
        )
        self.cmd_label.pack(fill="x", pady=(4, 0))

        # ── Separator ────────────────────────────────────────────────────
        sep = tk.Canvas(self.root, width=self.WIDTH, height=1, bg=self.BG, highlightthickness=0)
        sep.pack(fill="x", padx=60, pady=(12, 0))
        for x in range(0, self.WIDTH - 120, 3):
            sep.create_line(x, 0, x + 1, 0, fill=self.ACCENT_DIM)

        # ── Live Background Activity Panel (ChatGPT / Antigravity style) ───
        activity_outer = tk.Frame(self.root, bg=self.ACCENT_DIM, padx=1, pady=1)
        activity_outer.pack(fill="x", padx=60, pady=(8, 0))

        activity_inner = tk.Frame(activity_outer, bg="#040a14")
        activity_inner.pack(fill="both", expand=True)

        act_header = tk.Frame(activity_inner, bg="#040a14")
        act_header.pack(fill="x", padx=10, pady=(4, 0))

        tk.Label(
            act_header,
            text="◈ BACKGROUND THINKING & TOOL ACTIVITY",
            font=("Consolas", 9, "bold"),
            fg=self.ACCENT2,
            bg="#040a14",
        ).pack(side="left")

        self.activity_state_var = tk.StringVar(value="IDLE")
        self.activity_state_label = tk.Label(
            act_header,
            textvariable=self.activity_state_var,
            font=("Consolas", 8, "bold"),
            fg=self.TEXT_MUTED,
            bg="#040a14",
        )
        self.activity_state_label.pack(side="right")

        self.activity_text = tk.Text(
            activity_inner,
            height=5,
            width=80,
            font=("Consolas", 8),
            fg=self.TEXT_PRIMARY,
            bg="#040a14",
            bd=0,
            highlightthickness=0,
            state="disabled",
            padx=10,
            pady=3,
        )
        self.activity_text.tag_config("running", foreground=self.ACCENT)
        self.activity_text.tag_config("done", foreground=self.SUCCESS)
        self.activity_text.tag_config("error", foreground=self.DANGER)
        self.activity_text.tag_config("info", foreground="#b388ff")
        self.activity_text.tag_config("dim", foreground=self.TEXT_MUTED)
        self.activity_text.pack(fill="x")

        # Subscribe to global ActivityTracker for real-time background streaming
        try:
            from engine.activity import activity_tracker
            activity_tracker.subscribe(self.add_activity_event)
        except Exception:
            pass

        # ── Command History Panel ─────────────────────────────────────────
        history_outer = tk.Frame(self.root, bg=self.ACCENT_DIM, padx=1, pady=1)
        history_outer.pack(fill="x", padx=60, pady=(8, 0))

        history_inner = tk.Frame(history_outer, bg=self.PANEL_BG)
        history_inner.pack(fill="both", expand=True)

        header_row = tk.Frame(history_inner, bg=self.PANEL_BG)
        header_row.pack(fill="x", padx=10, pady=(6, 0))

        tk.Label(
            header_row,
            text="◆ COMMAND LOG",
            font=("Consolas", 9, "bold"),
            fg=self.ACCENT,
            bg=self.PANEL_BG,
        ).pack(side="left")

        self.log_count_var = tk.StringVar(value="[0 entries]")
        tk.Label(
            header_row,
            textvariable=self.log_count_var,
            font=("Consolas", 8),
            fg=self.TEXT_MUTED,
            bg=self.PANEL_BG,
        ).pack(side="right")

        self.history_text = tk.Text(
            history_inner,
            height=3,
            width=80,
            font=("Consolas", 9),
            fg=self.ACCENT_GLOW,
            bg=self.PANEL_BG,
            bd=0,
            highlightthickness=0,
            insertbackground=self.ACCENT,
            selectbackground=self.ACCENT_DIM,
            state="disabled",
            padx=10,
            pady=4,
        )
        self.history_text.pack(fill="x")
        self._history = []
        self._load_previous_memory()

        # ── Buttons ───────────────────────────────────────────────────────
        btn_frame = tk.Frame(self.root, bg=self.BG)
        btn_frame.pack(pady=(14, 0))

        # Start button with custom look
        self.start_btn = tk.Button(
            btn_frame,
            text="⟡  ACTIVATE NEURAL LINK",
            font=("Consolas", 11, "bold"),
            fg="#000000",
            bg=self.ACCENT,
            activebackground=self.ACCENT_GLOW,
            activeforeground="#000",
            bd=0,
            padx=30,
            pady=10,
            cursor="hand2",
            command=self._on_start_click,
            relief="flat",
        )
        self.start_btn.pack(side="left", padx=10)

        self.stop_btn = tk.Button(
            btn_frame,
            text="⊘  TERMINATE",
            font=("Consolas", 11, "bold"),
            fg="#ffffff",
            bg=self.DANGER,
            activebackground="#ff4466",
            activeforeground="#000",
            bd=0,
            padx=30,
            pady=10,
            cursor="hand2",
            command=self._on_stop_click,
            state="disabled",
            relief="flat",
        )
        self.stop_btn.pack(side="left", padx=10)

        # ── Text Command Input (Type or Speak) ───────────────────────────
        input_outer = tk.Frame(self.root, bg=self.ACCENT_DIM, padx=1, pady=1)
        input_outer.pack(fill="x", padx=60, pady=(10, 0))

        input_frame = tk.Frame(input_outer, bg=self.PANEL_BG)
        input_frame.pack(fill="x")

        tk.Label(
            input_frame,
            text="⌨ COMMAND:",
            font=("Consolas", 9, "bold"),
            fg=self.ACCENT,
            bg=self.PANEL_BG,
        ).pack(side="left", padx=(10, 5), pady=5)

        self.input_entry = tk.Entry(
            input_frame,
            font=("Consolas", 10),
            fg=self.TEXT_PRIMARY,
            bg="#020408",
            insertbackground=self.ACCENT,
            bd=0,
            relief="flat",
        )
        self.input_entry.pack(side="left", fill="x", expand=True, padx=5, pady=5)
        self.input_entry.bind("<Return>", lambda event: self._on_text_submit())

        self.send_btn = tk.Button(
            input_frame,
            text="EXECUTE ↵",
            font=("Consolas", 9, "bold"),
            fg="#000000",
            bg=self.ACCENT,
            activebackground=self.ACCENT_GLOW,
            activeforeground="#000",
            bd=0,
            padx=12,
            pady=3,
            cursor="hand2",
            command=self._on_text_submit,
            relief="flat",
        )
        self.send_btn.pack(side="right", padx=(5, 10), pady=5)

        # ── Footer ────────────────────────────────────────────────────────
        footer_sep = tk.Canvas(
            self.root, width=self.WIDTH, height=1, bg=self.BG, highlightthickness=0
        )
        footer_sep.pack(fill="x", padx=0, pady=(12, 0), side="bottom")
        for x in range(0, self.WIDTH, 2):
            footer_sep.create_line(x, 0, x + 1, 0, fill=self.GRID_COLOR)

        footer = tk.Frame(self.root, bg="#040810", height=30)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)

        self.ai_status_var = tk.StringVar(value="◆ AI: STANDBY")
        tk.Label(
            footer,
            textvariable=self.ai_status_var,
            font=("Consolas", 8, "bold"),
            fg=self.ACCENT,
            bg="#040810",
        ).pack(side="left", padx=12, pady=6)

        self.cpu_var = tk.StringVar(value="CPU: —%")
        tk.Label(
            footer,
            textvariable=self.cpu_var,
            font=("Consolas", 8),
            fg=self.TEXT_MUTED,
            bg="#040810",
        ).pack(side="left", padx=10, pady=6)

        self.ram_var = tk.StringVar(value="RAM: —%")
        tk.Label(
            footer,
            textvariable=self.ram_var,
            font=("Consolas", 8),
            fg=self.TEXT_MUTED,
            bg="#040810",
        ).pack(side="left", padx=10, pady=6)

        self.perf_var = tk.StringVar(value="PERF: READY")
        tk.Label(
            footer,
            textvariable=self.perf_var,
            font=("Consolas", 8),
            fg=self.ACCENT2,
            bg="#040810",
        ).pack(side="left", padx=10, pady=6)

        self.uptime_var = tk.StringVar(value="UPTIME: 0s")
        tk.Label(
            footer,
            textvariable=self.uptime_var,
            font=("Consolas", 8),
            fg=self.TEXT_MUTED,
            bg="#040810",
        ).pack(side="right", padx=12, pady=6)

        self._start_time = time.time()

    # ── Animation Loop ────────────────────────────────────────────────────

    def _animate(self):
        self.canvas.delete("all")
        self._angle += 1.5
        self._pulse += 0.05
        self._scan_y = (self._scan_y + 1.2) % 240
        self._waveform_phase += 0.12
        self._glitch_timer += 1

        W, H = self.WIDTH, 240

        # ── Hexagonal Grid Background ─────────────────────────────────────
        hex_size = 40
        for row in range(-1, H // (hex_size) + 2):
            for col in range(-1, W // (hex_size * 2) + 2):
                cx = col * hex_size * 1.75
                cy = row * hex_size * 1.5 + (hex_size * 0.75 if col % 2 else 0)
                # Distance from orb center
                dist = math.sqrt((cx - self._cx) ** 2 + (cy - self._cy) ** 2)
                if dist < 250:
                    alpha = max(0, 1 - dist / 250) * 0.3
                    # Simulate brightness via color
                    val = int(10 + alpha * 30)
                    color = f"#{val:02x}{val + 8:02x}{val + 15:02x}"
                    pts = []
                    for i in range(6):
                        angle_deg = 60 * i - 30
                        angle_rad = math.radians(angle_deg)
                        pts.extend([
                            cx + hex_size * 0.4 * math.cos(angle_rad),
                            cy + hex_size * 0.4 * math.sin(angle_rad),
                        ])
                    if len(pts) >= 6:
                        self.canvas.create_polygon(pts, outline=color, fill="", width=1)

        # ── Scanline ──────────────────────────────────────────────────────
        self.canvas.create_line(
            0, self._scan_y, W, self._scan_y,
            fill=self.SCAN_COLOR, width=1, stipple="gray25",
        )

        # ── Particles ─────────────────────────────────────────────────────
        for p in self._particles:
            p["x"] += p["vx"]
            p["y"] += p["vy"]
            p["life"] -= 1

            if p["life"] <= 0 or p["y"] < -10 or p["x"] < -10 or p["x"] > W + 10:
                new = self._new_particle()
                p.update(new)

            brightness = max(0.1, p["life"] / p["max_life"])
            colors = ["#00e5ff", "#7b2fff", "#ff00c8", "#00ff88"]
            c = colors[p["color_idx"] % 4]

            r = p["r"] * brightness
            self.canvas.create_oval(
                p["x"] - r, p["y"] - r,
                p["x"] + r, p["y"] + r,
                fill=c, outline="",
            )

        # ── Orb ───────────────────────────────────────────────────────────
        base_radius = 48
        pulse = math.sin(self._pulse) * 7 if self._listening else math.sin(self._pulse * 0.5) * 2
        R = base_radius + pulse

        # Outer glow layers (concentric fading rings)
        for i in range(8, 0, -1):
            gr = R + i * 15
            val = max(0, 20 - i * 2)
            if self._listening:
                glow_color = f"#{0:02x}{val + 15:02x}{val + 20:02x}"
            else:
                glow_color = f"#{0:02x}{val:02x}{val + 5:02x}"
            self.canvas.create_oval(
                self._cx - gr, self._cy - gr,
                self._cx + gr, self._cy + gr,
                outline=glow_color, width=1,
            )

        # Main orb fill (gradient effect via layered circles)
        layers = 12
        for i in range(layers, 0, -1):
            lr = R * (i / layers)
            ratio = i / layers
            if self._listening:
                r_val = int(0 + ratio * 0)
                g_val = int(60 + ratio * 169)
                b_val = int(80 + ratio * 175)
            else:
                r_val = int(0 + ratio * 0)
                g_val = int(20 + ratio * 56)
                b_val = int(30 + ratio * 68)
            color = f"#{r_val:02x}{g_val:02x}{b_val:02x}"
            self.canvas.create_oval(
                self._cx - lr, self._cy - lr,
                self._cx + lr, self._cy + lr,
                fill=color, outline="",
            )

        # Inner core bright spot
        core_r = R * 0.25
        core_pulse = math.sin(self._pulse * 2) * 3
        cr = core_r + core_pulse
        core_color = "#ffffff" if self._listening else self.ACCENT
        self.canvas.create_oval(
            self._cx - cr, self._cy - cr,
            self._cx + cr, self._cy + cr,
            fill=core_color, outline="",
        )

        # ── Rotating Ring System ──────────────────────────────────────────
        ring_configs = [
            {"r": R + 25, "speed": 1.0, "extent": 80, "width": 2, "color": self.ACCENT},
            {"r": R + 25, "speed": -1.5, "extent": 50, "width": 2, "color": self.ACCENT2},
            {"r": R + 40, "speed": 0.7, "extent": 120, "width": 1.5, "color": self.ACCENT},
            {"r": R + 40, "speed": -0.4, "extent": 40, "width": 1.5, "color": self.ACCENT3},
            {"r": R + 55, "speed": 0.3, "extent": 90, "width": 1, "color": self.ACCENT_DIM},
            {"r": R + 55, "speed": -0.8, "extent": 60, "width": 1, "color": self.ACCENT2},
        ]

        for cfg in ring_configs:
            rr = cfg["r"]
            start_angle = self._angle * cfg["speed"]
            c = cfg["color"] if self._listening else self.ACCENT_DIM
            self.canvas.create_arc(
                self._cx - rr, self._cy - rr,
                self._cx + rr, self._cy + rr,
                start=start_angle,
                extent=cfg["extent"],
                style="arc",
                outline=c,
                width=cfg["width"],
            )
            # Opposite arc
            self.canvas.create_arc(
                self._cx - rr, self._cy - rr,
                self._cx + rr, self._cy + rr,
                start=start_angle + 180,
                extent=cfg["extent"],
                style="arc",
                outline=c,
                width=cfg["width"],
            )

        # ── Orbiting Dots ─────────────────────────────────────────────────
        num_dots = 6
        for i in range(num_dots):
            angle = (360 / num_dots) * i + self._angle * 0.8
            orbit_r = R + 35
            dx = self._cx + math.cos(math.radians(angle)) * orbit_r
            dy = self._cy + math.sin(math.radians(angle)) * orbit_r
            dot_r = 3 if self._listening else 1.5
            dot_c = self.RING_COLORS[i % len(self.RING_COLORS)]
            if not self._listening:
                dot_c = self.ACCENT_DIM
            self.canvas.create_oval(
                dx - dot_r, dy - dot_r,
                dx + dot_r, dy + dot_r,
                fill=dot_c, outline="",
            )

        # ── Centre Label ──────────────────────────────────────────────────
        if self._listening:
            # Pulsing mic icon
            self.canvas.create_text(
                self._cx, self._cy,
                text="◉",
                font=("Consolas", 20, "bold"),
                fill="#ffffff",
            )
        else:
            self.canvas.create_text(
                self._cx, self._cy,
                text="J",
                font=("Orbitron", 26, "bold"),
                fill="#ffffff",
            )

        # ── Waveform Visualiser ───────────────────────────────────────────
        wave_y = H - 40
        points_top = []
        points_bot = []
        for x in range(0, W, 3):
            dist_from_center = abs(x - self._cx) / (W / 2)
            envelope = max(0, 1 - dist_from_center * 1.2) ** 2

            if self._listening:
                amp = 18 * envelope
                freq1 = 0.02
                freq2 = 0.035
                y_off = (
                    math.sin(x * freq1 + self._waveform_phase) * amp
                    + math.sin(x * freq2 + self._waveform_phase * 1.5) * amp * 0.5
                    + random.uniform(-2, 2) * envelope
                )
            else:
                amp = 4 * envelope
                y_off = math.sin(x * 0.015 + self._waveform_phase * 0.3) * amp

            points_top.append(x)
            points_top.append(wave_y + y_off)
            points_bot.append(x)
            points_bot.append(wave_y - y_off)

        if len(points_top) >= 4:
            wave_c = self.ACCENT if self._listening else self.ACCENT_DIM
            self.canvas.create_line(
                points_top, fill=wave_c, width=1.5, smooth=True,
            )
            wave_c2 = self.ACCENT2 if self._listening else self.ACCENT_DIM
            self.canvas.create_line(
                points_bot, fill=wave_c2, width=1, smooth=True,
            )

        # ── Corner Brackets (HUD overlay) ─────────────────────────────────
        bk = 20  # bracket size
        bk_c = self.ACCENT if self._listening else self.ACCENT_DIM
        # Top-left
        self.canvas.create_line(5, 5, 5, 5 + bk, fill=bk_c, width=1.5)
        self.canvas.create_line(5, 5, 5 + bk, 5, fill=bk_c, width=1.5)
        # Top-right
        self.canvas.create_line(W - 5, 5, W - 5, 5 + bk, fill=bk_c, width=1.5)
        self.canvas.create_line(W - 5, 5, W - 5 - bk, 5, fill=bk_c, width=1.5)
        # Bottom-left
        self.canvas.create_line(5, H - 5, 5, H - 5 - bk, fill=bk_c, width=1.5)
        self.canvas.create_line(5, H - 5, 5 + bk, H - 5, fill=bk_c, width=1.5)
        # Bottom-right
        self.canvas.create_line(W - 5, H - 5, W - 5, H - 5 - bk, fill=bk_c, width=1.5)
        self.canvas.create_line(W - 5, H - 5, W - 5 - bk, H - 5, fill=bk_c, width=1.5)

        # ── HUD Labels ────────────────────────────────────────────────────
        hud_c = self.ACCENT if self._listening else self.ACCENT_DIM
        self.canvas.create_text(
            50, 18, text="◆ AUDIO INPUT", font=("Consolas", 7), fill=hud_c, anchor="w"
        )
        self.canvas.create_text(
            W - 50, 18, text="SIGNAL: ACTIVE ◆" if self._listening else "SIGNAL: IDLE ◆",
            font=("Consolas", 7), fill=hud_c, anchor="e"
        )

        # Update status dot color
        dot_color = self.SUCCESS if self._listening else self.TEXT_MUTED
        self.status_dot.itemconfig(self._dot_id, fill=dot_color)

        # Update clock
        self.clock_var.set(time.strftime("%H:%M:%S"))

        # ── Glitch title effect (occasional) ──────────────────────────────
        if self._glitch_timer % 180 < 3 and self._listening:
            glitch_texts = [
                "J . Δ . R . V . I . 5",
                "J . A . Я . V . ¡ . S",
                "J̴ . A . R . V . I . S",
            ]
            self.title_label.config(text=random.choice(glitch_texts), fg=self.ACCENT3)
        elif self._glitch_timer % 180 == 3:
            self.title_label.config(text="J . A . R . V . I . S", fg=self.ACCENT)

        speed = 25 if self._listening else 50
        self.root.after(speed, self._animate)

    # ── System Stats ──────────────────────────────────────────────────────

    def _update_stats(self):
        if HAS_PSUTIL:
            cpu = psutil.cpu_percent(interval=0)
            ram = psutil.virtual_memory().percent
            self.cpu_var.set(f"CPU: {cpu:.0f}%")
            self.ram_var.set(f"RAM: {ram:.0f}%")

        try:
            from engine.perf import perf_monitor
            self.perf_var.set(perf_monitor.format_compact_badge())
        except Exception:
            pass

        elapsed = int(time.time() - self._start_time)
        mins, secs = divmod(elapsed, 60)
        hrs, mins = divmod(mins, 60)
        if hrs:
            self.uptime_var.set(f"UPTIME: {hrs}h {mins}m {secs}s")
        elif mins:
            self.uptime_var.set(f"UPTIME: {mins}m {secs}s")
        else:
            self.uptime_var.set(f"UPTIME: {secs}s")

        self.root.after(2000, self._update_stats)

    # ── Button Handlers ───────────────────────────────────────────────────

    def activate_neural_link(self):
        """Programmatically activate listening loop (used for auto-start)."""
        if not self._listening:
            self._on_start_click()

    def _on_start_click(self):
        self._listening = True
        self.start_btn.config(state="disabled", bg=self.ACCENT_DIM)
        self.stop_btn.config(state="normal")
        self.ai_status_var.set("◆ AI: ONLINE")
        self.set_status("NEURAL LINK ACTIVE — LISTENING …")
        if self.on_start:
            threading.Thread(target=self.on_start, daemon=True).start()

    def _on_stop_click(self):
        self._listening = False
        self.start_btn.config(state="normal", bg=self.ACCENT)
        self.stop_btn.config(state="disabled")
        self.ai_status_var.set("◆ AI: STANDBY")
        self.set_status("SYSTEM IDLE — AWAITING ACTIVATION")
        self.set_command("")
        if self.on_stop:
            self.on_stop()

    def _on_text_submit(self):
        cmd = self.input_entry.get().strip()
        if not cmd:
            return
        self.input_entry.delete(0, "end")
        self.set_command(f'You entered: "{cmd}"')
        self.set_status("⚙  Processing …")

        def _execute():
            from engine.activity import activity_tracker
            try:
                from engine.commands import process_command
                process_command(cmd)
            except Exception as e:
                activity_tracker.step_error("EXEC", str(e))
                self.set_status(f"Error: {e}")
            finally:
                if self._listening:
                    self.set_status("🎤  Listening …")
                else:
                    try:
                        from engine.actions import DialogState
                        from engine.commands import conversation_manager
                        if conversation_manager.state != DialogState.IDLE:
                            self.set_status(f"💬 Waiting: {conversation_manager.state.value} (type or speak reply)")
                        else:
                            self.set_status("SYSTEM READY — SAY 'JARVIS' TO ACTIVATE")
                    except Exception:
                        self.set_status("SYSTEM READY — SAY 'JARVIS' TO ACTIVATE")

        threading.Thread(target=_execute, daemon=True).start()

    # ── Public helpers (thread-safe via queue) ────────────────────────────

    def _load_previous_memory(self):
        """Restore previous conversation history into the GUI log."""
        try:
            from engine.memory import memory
            turns = memory.get_recent_turns(limit=6)
            if turns:
                self.history_text.config(state="normal")
                self.history_text.insert("end", "─── PREVIOUS CONVERSATION RESTORED ───\n")
                for t in turns:
                    u = t.get("user", "")
                    s = t.get("summary", "") or t.get("assistant", "")[:80]
                    if u:
                        self.history_text.insert("end", f"▶ You: {u}\n")
                        self._history.append(f"You: {u}")
                    if s:
                        self.history_text.insert("end", f"◆ Jarvis: {s}\n")
                        self._history.append(f"Jarvis: {s}")
                self.history_text.insert("end", "───────────────────────────────────────\n")
                self.history_text.see("end")
                self.history_text.config(state="disabled")
                self.log_count_var.set(f"[{len(turns)} turns remembered]")
        except Exception:
            pass

    def add_activity_event(self, event) -> None:
        """Thread-safe callback from ActivityTracker to render background steps live."""
        self._msg_queue.put(("activity", event))

    def add_history_entry(self, sender: str, text: str):
        """Thread-safe method to append dialogue turn to history log."""
        self._msg_queue.put(("history_entry", (sender, text)))

    def set_status(self, text: str):
        self._msg_queue.put(("status", text))

    def set_command(self, text: str):
        self._msg_queue.put(("cmd", text))

    def mark_stopped(self):
        """Called from worker thread when listening loop ends."""
        self._msg_queue.put(("stopped", None))

    def _process_queue(self):
        while not self._msg_queue.empty():
            kind, value = self._msg_queue.get_nowait()
            if kind == "status":
                self.status_var.set(value)
            elif kind == "activity":
                try:
                    ev = value
                    icons = {"running": "⟳", "done": "✓", "error": "✗", "info": "•"}
                    icon = icons.get(ev.status, "•")
                    line = f"[{ev.timestamp}] {icon} [{ev.stage}] {ev.message}\n"

                    state_text = {
                        "running": f"⟳ {ev.stage}",
                        "done": "✓ READY",
                        "error": "✗ ERROR",
                        "info": f"• {ev.stage}",
                    }.get(ev.status, "ACTIVE")
                    state_color = {
                        "running": self.ACCENT,
                        "done": self.SUCCESS,
                        "error": self.DANGER,
                        "info": "#b388ff",
                    }.get(ev.status, self.TEXT_MUTED)
                    self.activity_state_var.set(state_text)
                    self.activity_state_label.config(fg=state_color)

                    self.activity_text.config(state="normal")
                    self.activity_text.insert("end", line, ev.status)
                    # Keep widget light by trimming oldest lines beyond 120
                    if int(self.activity_text.index("end-1c").split(".")[0]) > 120:
                        self.activity_text.delete("1.0", "20.0")
                    self.activity_text.see("end")
                    self.activity_text.config(state="disabled")
                except Exception:
                    pass
            elif kind == "cmd":
                self.cmd_var.set(value)
                # Add to history
                if value and value.strip():
                    ts = time.strftime("%H:%M:%S")
                    entry = f"[{ts}] {value}"
                    self._history.append(entry)
                    self.log_count_var.set(f"[{len(self._history)} entries]")
                    self.history_text.config(state="normal")
                    self.history_text.insert("end", entry + "\n")
                    self.history_text.see("end")
                    self.history_text.config(state="disabled")
            elif kind == "history_entry":
                sender, text = value
                if text and text.strip():
                    ts = time.strftime("%H:%M:%S")
                    entry = f"[{ts}] {sender}: {text}"
                    self._history.append(entry)
                    self.log_count_var.set(f"[{len(self._history)} entries]")
                    self.history_text.config(state="normal")
                    self.history_text.insert("end", entry + "\n")
                    self.history_text.see("end")
                    self.history_text.config(state="disabled")
            elif kind == "stopped":
                self._listening = False
                self.start_btn.config(state="normal", bg=self.ACCENT)
                self.stop_btn.config(state="disabled")
                self.ai_status_var.set("◆ AI: STANDBY")
                self.status_var.set("SYSTEM IDLE — AWAITING ACTIVATION")
        self.root.after(100, self._process_queue)

    @property
    def is_listening(self) -> bool:
        return self._listening

    def run(self):
        self.root.mainloop()
