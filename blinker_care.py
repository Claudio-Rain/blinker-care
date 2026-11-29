"""
Blinker Care - recordatorios para cuidar tus ojos: parpadear, pararte y respirar.

La app vive en el icono junto al reloj de Windows (bandeja del sistema).
Cada cierto tiempo aparece un pop-up pequeño en la esquina derecha, y cada
20 minutos una pausa a pantalla completa para pararte y mirar lejos.

Ejecutar:  python blinker_care.py
(o doble clic en "Iniciar Blinker Care.bat" para abrirla sin consola)
"""
import ctypes
import json
import math
import os
import queue
import sys
import time
import tkinter as tk

try:
    import winsound  # solo existe en Windows
    import winreg
except ImportError:
    winsound = winreg = None

try:
    import pystray
    from PIL import Image, ImageDraw
except ImportError:  # sin icono de bandeja: la ventana de ajustes queda visible
    pystray = None

# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------
if getattr(sys, "frozen", False):
    # Como .exe (PyInstaller): guardar ajustes en %APPDATA%\BlinkerCare
    APP_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                           "BlinkerCare")
    os.makedirs(APP_DIR, exist_ok=True)
else:
    # Como script: guardar ajustes junto al código
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(APP_DIR, "config.json")

DEFAULTS = {
    "blink_minutes": 2.0,     # cada cuánto recordar parpadear
    "break_minutes": 20.0,    # cada cuánto la pausa obligatoria para pararse
    "break_length": 2.0,      # cuántos minutos dura esa pausa
    "breathe_minutes": 30.0,  # cada cuánto hacer una pausa de respiración
    "breath_cycles": 3,       # cuántas respiraciones guiadas
    "position": "abajo",      # "abajo" o "arriba" (siempre a la derecha)
    "sound": False,           # sonido suave al recordar
}
POSITIONS = {"abajo": "Abajo a la derecha", "arriba": "Arriba a la derecha"}

# Colores (tema oscuro, cómodo para la vista)
BG = "#1e2430"
OVERLAY = "#0d1117"   # fondo de la pausa a pantalla completa
PANEL = "#272f3d"
BORDER = "#3a4458"
FG = "#e8ecf2"
MUTED = "#8a94a6"
ACCENT = "#5ec8b8"
FONT = "Segoe UI"


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            saved = json.load(f)
        # solo las opciones que existen (ignora las de versiones antiguas)
        cfg.update({k: v for k, v in saved.items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Abrir al encender el PC: Windows lanza lo que esté en esta clave del registro
# (la misma lista que ves en Administrador de tareas → Aplicaciones de inicio)
# ---------------------------------------------------------------------------
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "BlinkerCare"


def startup_command():
    if getattr(sys, "frozen", False):          # .exe
        return f'"{sys.executable}"'
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{pythonw}" "{os.path.abspath(__file__)}"'


def get_autostart():
    """Devuelve el comando registrado, o None si no abre sola."""
    if not winreg:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, RUN_NAME)[0]
    except OSError:
        return None


def set_autostart(enabled):
    if not winreg:
        return
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                        winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass


def fmt_time(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def ease(p):
    """Curva suave 0→1 (para que las animaciones no sean bruscas)."""
    return (1 - math.cos(math.pi * p)) / 2


# ---------------------------------------------------------------------------
# Pop-up base: ventanita sin bordes en la esquina derecha
# ---------------------------------------------------------------------------
class RightPopup(tk.Toplevel):
    W, H = 300, 110
    DURATION = 5.0  # segundos visible

    def __init__(self, master, position, on_closed=None):
        super().__init__(master)
        self.on_closed = on_closed
        self.closed = False
        self.overrideredirect(True)          # sin barra de título
        self.attributes("-topmost", True)    # siempre encima
        self.attributes("-alpha", 0.0)
        self.configure(bg=PANEL, highlightthickness=1, highlightbackground=BORDER)

        # Escalado de Windows (125 %, 150 %...): agrandar todo en proporción
        self.s = self.winfo_fpixels("1i") / 96.0
        w, h = self.px(self.W), self.px(self.H)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x = sw - w - self.px(16)
        y = self.px(16) if position == "arriba" else sh - h - self.px(60)  # barra de tareas
        self.geometry(f"{w}x{h}+{x}+{y}")

        # Izquierda: dibujo animado.  Derecha: textos (centrados en vertical).
        self.canvas = tk.Canvas(self, width=self.px(100), height=h, bg=PANEL,
                                highlightthickness=0)
        self.canvas.place(x=0, y=0)
        self.text_box = tk.Frame(self, bg=PANEL)
        self.text_box.place(x=self.px(100), rely=0.5, anchor="w")
        self.cx, self.cy = self.px(50), h / 2   # centro del dibujo

        close = tk.Label(self, text="×", fg=MUTED, bg=PANEL, font=(FONT, 14),
                         cursor="hand2")
        close.place(relx=1.0, x=-self.px(8), y=0, anchor="ne")
        close.bind("<Button-1>", lambda e: self.close())

        self.start = time.monotonic()

    def px(self, v):
        """Convierte un tamaño "de diseño" a píxeles reales de la pantalla."""
        return int(round(v * self.s))

    def label(self, text="", size=10, bold=False, color=FG):
        lbl = tk.Label(self.text_box, text=text, fg=color, bg=PANEL, anchor="w",
                       font=(FONT, size, "bold" if bold else "normal"))
        lbl.pack(fill="x")
        return lbl

    def elapsed(self):
        return time.monotonic() - self.start

    def fade(self, t):
        """Aparece y desaparece suavemente. Devuelve False cuando terminó."""
        if t >= self.DURATION:
            self.close()
            return False
        alpha = min(1.0, t / 0.3, (self.DURATION - t) / 0.4)
        self.attributes("-alpha", max(0.0, alpha) * 0.96)
        return True

    def close(self):
        if not self.closed:
            self.closed = True
            self.destroy()
            if self.on_closed:
                self.on_closed()


class MessagePopup(RightPopup):
    """Mensaje simple (por ejemplo, al iniciar la app)."""
    DURATION = 5.0

    def __init__(self, master, position, title, message):
        super().__init__(master, position)
        self.label(title, 12, bold=True)
        self.label(message, 9, color=MUTED).configure(wraplength=self.px(165),
                                                       justify="left")
        cx, cy, p = self.cx, self.cy, self.px
        self.canvas.create_oval(cx - p(30), cy - p(13), cx + p(30), cy + p(13),
                                outline=ACCENT, width=p(3))
        self.canvas.create_oval(cx - p(8), cy - p(8), cx + p(8), cy + p(8),
                                fill=ACCENT, outline="")
        self.animate()

    def animate(self):
        if self.fade(self.elapsed()):
            self.after(30, self.animate)


class BlinkPopup(RightPopup):
    """Un ojo que parpadea: te invita a hacer lo mismo."""
    DURATION = 4.5
    BLINKS = (0.7, 1.9, 3.1)   # momentos en que el ojo parpadea
    BLINK_LEN = 0.4

    def __init__(self, master, position):
        super().__init__(master, position)
        self.label("Parpadea", 14, bold=True)
        self.label("2 o 3 veces, con calma", 10, color=MUTED)

        self.eye = self.canvas.create_oval(0, 0, 0, 0, outline=ACCENT,
                                           width=self.px(3))
        self.iris = self.canvas.create_oval(0, 0, 0, 0, fill=ACCENT, outline="")
        self.animate()

    def openness(self, t):
        for s in self.BLINKS:
            if s <= t <= s + self.BLINK_LEN:
                return abs(math.cos(math.pi * (t - s) / self.BLINK_LEN))
        return 1.0

    def animate(self):
        t = self.elapsed()
        if not self.fade(t):
            return
        cx, cy, p = self.cx, self.cy, self.px
        h = p(16) * self.openness(t)
        self.canvas.coords(self.eye, cx - p(32), cy - h, cx + p(32), cy + h)
        ih = min(p(9), h * 0.9)
        self.canvas.coords(self.iris, cx - p(9), cy - ih, cx + p(9), cy + ih)
        self.after(16, self.animate)


def virtual_screen(win):
    """Rectángulo que cubre TODOS los monitores: (x, y, ancho, alto)."""
    try:
        m = ctypes.windll.user32.GetSystemMetrics
        return m(76), m(77), m(78), m(79)
    except Exception:
        return 0, 0, win.winfo_screenwidth(), win.winfo_screenheight()


class BreakOverlay(tk.Toplevel):
    """Pausa obligatoria a pantalla completa: pararse, mirar lejos y moverse.

    Cubre todas las pantallas hasta que termina la cuenta atrás y aprietas
    "Volver a trabajar". Se puede posponer UNA vez, o saltar en una emergencia.
    """
    RING = 190  # diámetro del anillo de progreso

    def __init__(self, master, seconds, can_postpone, on_done, on_postpone):
        super().__init__(master)
        self.seconds = max(10, int(seconds))
        self.on_done, self.on_postpone = on_done, on_postpone
        self.closed = False
        self.finished = False
        self.s = self.winfo_fpixels("1i") / 96.0
        p = self.px

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.0)
        self.configure(bg=OVERLAY)
        self.protocol("WM_DELETE_WINDOW", lambda: None)   # Alt+F4 no la cierra
        vx, vy, vw, vh = virtual_screen(self)
        self.geometry(f"{vw}x{vh}+{vx}+{vy}")

        # Tarjeta centrada en la pantalla principal
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        card = tk.Frame(self, bg=BG, padx=p(48), pady=p(32),
                        highlightthickness=1, highlightbackground=BORDER)
        card.place(x=sw / 2 - vx, y=sh / 2 - vy, anchor="center")

        tk.Label(card, text="Hora de pararte", fg=FG, bg=BG,
                 font=(FONT, 26, "bold")).pack()
        tk.Label(card, text="Tus ojos y tu cuerpo necesitan un descanso",
                 fg=MUTED, bg=BG, font=(FONT, 12)).pack(pady=(0, p(16)))

        d = p(self.RING)
        self.canvas = tk.Canvas(card, width=d, height=d, bg=BG, highlightthickness=0)
        self.canvas.pack()
        w = p(10)
        box = (w, w, d - w, d - w)
        self.canvas.create_oval(*box, outline=PANEL, width=w)
        self.arc = self.canvas.create_arc(*box, start=90, extent=-359.9,
                                          style="arc", outline=ACCENT, width=w)
        self.time_text = self.canvas.create_text(d / 2, d / 2 - p(8), fill=FG,
                                                 font=(FONT, 30, "bold"))
        self.sub_text = self.canvas.create_text(d / 2, d / 2 + p(28), fill=MUTED,
                                                font=(FONT, 10), text="restante")

        steps = tk.Frame(card, bg=BG)
        steps.pack(pady=(p(18), p(6)))
        for n, text in enumerate((
                "Levántate de la silla",
                "Mira por la ventana o algo a más de 6 metros",
                "Camina un poco, estírate o toma agua"), start=1):
            row = tk.Frame(steps, bg=BG)
            row.pack(anchor="w", pady=p(3))
            tk.Label(row, text=str(n), fg=BG, bg=ACCENT, width=2,
                     font=(FONT, 10, "bold")).pack(side="left", padx=(0, p(10)))
            tk.Label(row, text=text, fg=FG, bg=BG, font=(FONT, 12)).pack(side="left")

        tk.Label(card, fg=MUTED, bg=BG, font=(FONT, 10), justify="center",
                 text="Recomendado: cada 20–30 min, mirar lejos al menos 20 segundos\n"
                      "y moverte 1–2 minutos (regla 20-20-20 y pausas activas)."
                 ).pack(pady=(p(10), p(16)))

        self.buttons = tk.Frame(card, bg=BG)
        self.buttons.pack()
        self.done_btn = tk.Button(self.buttons, text="Volver a trabajar",
                                  command=lambda: self.close(self.on_done),
                                  relief="flat", bg=ACCENT, fg=BG,
                                  activebackground=ACCENT, activeforeground=BG,
                                  cursor="hand2", font=(FONT, 12, "bold"),
                                  padx=p(20), pady=p(6))
        if can_postpone:
            self.postpone_btn = tk.Button(
                self.buttons, text="Posponer 5 min",
                command=lambda: self.close(self.on_postpone), relief="flat",
                bg=PANEL, fg=FG, activebackground=BORDER, activeforeground=FG,
                cursor="hand2", font=(FONT, 11), padx=p(16), pady=p(5))
            self.postpone_btn.pack()
        self.skip = tk.Label(card, text="Saltar esta vez", fg=MUTED, bg=BG,
                             font=(FONT, 9, "underline"), cursor="hand2")
        self.skip.pack(pady=(p(12), 0))
        self.skip.bind("<Button-1>", lambda e: self.close(self.on_done))

        self.start = time.monotonic()
        self.focus_force()
        self.animate()

    def px(self, v):
        return int(round(v * self.s))

    def animate(self):
        if self.closed:
            return
        t = time.monotonic() - self.start
        self.attributes("-alpha", min(1.0, t / 0.6) * 0.97)
        left = self.seconds - t

        if left > 0:
            secs = math.ceil(left)
            self.canvas.itemconfigure(self.time_text,
                                      text=f"{secs // 60}:{secs % 60:02d}")
            self.canvas.itemconfigure(self.arc, extent=-359.9 * left / self.seconds)
        elif not self.finished:
            self.finished = True
            self.canvas.itemconfigure(self.time_text, text="¡Listo!")
            self.canvas.itemconfigure(self.sub_text, text="buen descanso")
            self.canvas.itemconfigure(self.arc, extent=-359.9)
            for child in self.buttons.winfo_children():
                child.pack_forget()
            self.skip.pack_forget()
            self.done_btn.pack(pady=(0, self.px(4)))
            if winsound:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)

        if t < 1.0 or not self.finished:
            self.after(50, self.animate)

    def close(self, callback):
        if not self.closed:
            self.closed = True
            self.destroy()
            callback()


class BreathePopup(RightPopup):
    """Un círculo que crece (inhala) y se encoge (exhala)."""
    PHASES = (("Inhala", 4.0), ("Mantén", 2.0), ("Exhala", 6.0))
    R_MIN, R_MAX = 10, 38

    def __init__(self, master, position, cycles, on_closed):
        self.cycles = max(1, int(cycles))
        self.cycle_len = sum(d for _, d in self.PHASES)
        self.DURATION = self.cycle_len * self.cycles + 1.5
        super().__init__(master, position, on_closed)

        self.phase_lbl = self.label("", 15, bold=True)
        self.count_lbl = self.label("", 10, color=ACCENT)
        self.cycle_lbl = self.label("", 9, color=MUTED)

        cx, cy, rmax = self.cx, self.cy, self.px(self.R_MAX)
        self.canvas.create_oval(cx - rmax, cy - rmax, cx + rmax, cy + rmax,
                                outline=BORDER, width=1)
        self.circle = self.canvas.create_oval(0, 0, 0, 0, fill=ACCENT, outline="")
        self.animate()

    def animate(self):
        t = self.elapsed()
        if not self.fade(t):
            return
        total = self.cycle_len * self.cycles

        if t >= total:
            name, size, extra = "¡Bien hecho!", 0.0, ""
            self.cycle_lbl.configure(text="Vuelve cuando quieras")
        else:
            cycle = int(t // self.cycle_len)
            tc = t - cycle * self.cycle_len
            for name, dur in self.PHASES:   # ¿en qué fase estamos?
                if tc < dur:
                    break
                tc -= dur
            p = tc / dur
            size = {"Inhala": ease(p), "Mantén": 1.0}.get(name, 1 - ease(p))
            extra = f"{math.ceil(dur - tc)} s"
            self.cycle_lbl.configure(text=f"Respiración {cycle + 1} de {self.cycles}")

        self.phase_lbl.configure(text=name)
        self.count_lbl.configure(text=extra)
        cx, cy = self.cx, self.cy
        r = self.px(self.R_MIN + (self.R_MAX - self.R_MIN) * size)
        self.canvas.coords(self.circle, cx - r, cy - r, cx + r, cy + r)
        self.after(30, self.animate)


# ---------------------------------------------------------------------------
# Icono de la bandeja del sistema
# ---------------------------------------------------------------------------
def make_tray_image():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, 62, 62), fill=BG)
    d.ellipse((9, 20, 55, 44), outline=ACCENT, width=4)
    d.ellipse((24, 24, 40, 40), fill=ACCENT)
    return img


# ---------------------------------------------------------------------------
# La app: temporizadores + ventana de ajustes
# ---------------------------------------------------------------------------
class App:
    def __init__(self, root):
        self.root = root
        first_run = not os.path.exists(CONFIG_PATH)
        self.cfg = load_config()
        self.running = True
        self.busy = False       # True mientras hay una pausa larga (pararse / respirar)
        self.postponed = False  # la pausa para pararse solo se puede posponer 1 vez
        self.popup = None
        self.reset_blink()
        self.reset_break()
        self.reset_breathe()

        # El icono de la bandeja corre en otro hilo; sus clics llegan por esta
        # cola y los atiende Tkinter (Tkinter solo se puede usar desde su hilo).
        self.actions = queue.Queue()

        root.title("Blinker Care - Ajustes")
        root.configure(bg=BG)
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.hide_settings)
        self.build_ui()

        # Si el .exe se movió de carpeta, actualizar la ruta de inicio automático
        current = get_autostart()
        if getattr(sys, "frozen", False) and current and current != startup_command():
            try:
                set_autostart(True)
            except OSError:
                pass

        self.icon = None
        if pystray:
            self.start_tray()
            if first_run:
                save_config(self.cfg)
            else:
                root.withdraw()   # empezar escondida, solo en la bandeja
            MessagePopup(root, self.cfg["position"], "Blinker Care activo",
                         "Ajustes en el icono junto al reloj")

        self.tick()
        self.poll_actions()

    # --- bandeja ----------------------------------------------------------
    def start_tray(self):
        def do(fn):
            return lambda icon, item: self.actions.put(fn)

        menu = pystray.Menu(
            pystray.MenuItem("Ajustes", do(self.show_settings), default=True),
            pystray.MenuItem("Parpadear ahora", do(self.show_blink)),
            pystray.MenuItem("Pausa para pararme ahora", do(self.show_break)),
            pystray.MenuItem("Respirar ahora", do(self.show_breathe)),
            pystray.MenuItem("Pausar", do(self.toggle_pause),
                             checked=lambda item: not self.running),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Salir", do(self.quit)),
        )
        self.icon = pystray.Icon("blinker_care", make_tray_image(),
                                 "Blinker Care", menu)
        self.icon.run_detached()

    def poll_actions(self):
        try:
            while True:
                self.actions.get_nowait()()
        except queue.Empty:
            pass
        self.root.after(100, self.poll_actions)

    # --- ventana de ajustes -----------------------------------------------
    def build_ui(self):
        r = self.root
        tk.Label(r, text="Blinker Care", fg=FG, bg=BG,
                 font=(FONT, 18, "bold")).grid(row=0, column=0, columnspan=3,
                                               pady=(16, 0), padx=20, sticky="w")
        tk.Label(r, text="Cuida tus ojos mientras trabajas", fg=MUTED, bg=BG,
                 font=(FONT, 10)).grid(row=1, column=0, columnspan=3,
                                       padx=20, pady=(0, 12), sticky="w")

        self.blink_status = self.add_row(2, "Parpadear cada", "blink_minutes",
                                         0.5, 60, 0.5, "min", self.reset_blink)
        self.break_status = self.add_row(3, "Pararse cada", "break_minutes",
                                         5, 120, 5, "min", self.reset_break)
        self.add_row(4, "   durante", "break_length", 0.5, 15, 0.5, "min", None)
        tk.Label(r, text="   Recomendado: cada 20–30 min, 1–2 min de pausa",
                 fg=MUTED, bg=BG, font=(FONT, 9)
                 ).grid(row=5, column=0, columnspan=3, padx=20, pady=(0, 6),
                        sticky="w")
        self.breathe_status = self.add_row(6, "Respirar cada", "breathe_minutes",
                                           1, 240, 1, "min", self.reset_breathe)
        self.add_row(7, "   respiraciones", "breath_cycles", 1, 10, 1, "", None)

        tk.Label(r, text="Posición", fg=FG, bg=BG, font=(FONT, 11)
                 ).grid(row=8, column=0, padx=(20, 8), pady=4, sticky="w")
        self.pos_var = tk.StringVar(value=POSITIONS.get(self.cfg["position"],
                                                        POSITIONS["abajo"]))
        pos = tk.OptionMenu(r, self.pos_var, *POSITIONS.values(),
                            command=self.change_position)
        pos.configure(bg=PANEL, fg=FG, activebackground=BORDER, activeforeground=FG,
                      relief="flat", highlightthickness=0, font=(FONT, 10))
        pos["menu"].configure(bg=PANEL, fg=FG, activebackground=ACCENT,
                              activeforeground=BG, font=(FONT, 10))
        pos.grid(row=8, column=1, columnspan=2, sticky="w")

        checks = tk.Frame(r, bg=BG)
        checks.grid(row=9, column=0, columnspan=3, padx=16, pady=(6, 0), sticky="w")
        self.sound_var = tk.BooleanVar(value=self.cfg["sound"])
        self.autostart_var = tk.BooleanVar(value=get_autostart() is not None)
        for text, var, cmd in (("Sonido suave", self.sound_var, self.toggle_sound),
                               ("Abrir al encender el PC", self.autostart_var,
                                self.toggle_autostart)):
            tk.Checkbutton(checks, text=text, variable=var, command=cmd,
                           fg=FG, bg=BG, selectcolor=PANEL, activebackground=BG,
                           activeforeground=FG, font=(FONT, 10)).pack(anchor="w")
        if not winreg:
            self.autostart_var.set(False)

        tests = tk.Frame(r, bg=BG)
        tests.grid(row=10, column=0, columnspan=3, padx=20, pady=(14, 0), sticky="we")
        tk.Label(tests, text="Probar:", fg=MUTED, bg=BG, font=(FONT, 10)
                 ).pack(side="left", padx=(0, 6))
        self.button(tests, "Parpadeo", self.show_blink).pack(side="left")
        self.button(tests, "Pausa", self.show_break).pack(side="left", padx=6)
        self.button(tests, "Respiración", self.show_breathe).pack(side="left")

        btns = tk.Frame(r, bg=BG)
        btns.grid(row=11, column=0, columnspan=3, padx=20, pady=(10, 6), sticky="we")
        self.pause_btn = self.button(btns, "Pausar", self.toggle_pause, primary=True)
        self.pause_btn.pack(side="left")

        hint = ("Al cerrar esta ventana la app sigue funcionando\n"
                "en el icono junto al reloj.") if pystray else \
               ("Mantén esta ventana abierta (minimizada) para recibir avisos.")
        tk.Label(r, text=hint, fg=MUTED, bg=BG, font=(FONT, 9), justify="left"
                 ).grid(row=12, column=0, columnspan=3, padx=20, pady=(0, 14),
                        sticky="w")

    def button(self, parent, text, cmd, primary=False):
        return tk.Button(parent, text=text, command=cmd, relief="flat",
                         bg=ACCENT if primary else PANEL,
                         fg=BG if primary else FG,
                         activebackground=ACCENT, activeforeground=BG,
                         cursor="hand2", font=(FONT, 10), padx=12, pady=4)

    def add_row(self, row, text, key, lo, hi, inc, unit, on_change):
        tk.Label(self.root, text=text, fg=FG, bg=BG, font=(FONT, 11)
                 ).grid(row=row, column=0, padx=(20, 8), pady=4, sticky="w")

        frame = tk.Frame(self.root, bg=BG)
        frame.grid(row=row, column=1, sticky="w")
        var = tk.StringVar()
        tk.Spinbox(frame, from_=lo, to=hi, increment=inc, textvariable=var,
                   width=5, font=(FONT, 11), justify="center", relief="flat",
                   bg=PANEL, fg=FG, buttonbackground=PANEL,
                   insertbackground=FG).pack(side="left")
        var.set(f"{self.cfg[key]:g}")
        if unit:
            tk.Label(frame, text=unit, fg=MUTED, bg=BG, font=(FONT, 10)
                     ).pack(side="left", padx=4)

        def changed(*_):
            try:
                value = float(var.get().replace(",", "."))
            except ValueError:
                return
            if not lo <= value <= hi:
                return
            self.cfg[key] = int(value) if key == "breath_cycles" else value
            save_config(self.cfg)
            if on_change:
                on_change()

        var.trace_add("write", changed)

        status = tk.Label(self.root, fg=ACCENT, bg=BG, font=(FONT, 10), width=12,
                          anchor="e")
        status.grid(row=row, column=2, padx=(8, 20), sticky="e")
        return status

    def show_settings(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def hide_settings(self):
        if self.icon:
            self.root.withdraw()
        else:
            self.quit()

    # --- lógica -----------------------------------------------------------
    def reset_blink(self):
        self.blink_left = self.cfg["blink_minutes"] * 60

    def reset_break(self):
        self.break_left = self.cfg["break_minutes"] * 60

    def reset_breathe(self):
        self.breathe_left = self.cfg["breathe_minutes"] * 60

    def change_position(self, label):
        for key, text in POSITIONS.items():
            if text == label:
                self.cfg["position"] = key
        save_config(self.cfg)
        self.show_blink()   # vista previa en la nueva posición

    def toggle_sound(self):
        self.cfg["sound"] = self.sound_var.get()
        save_config(self.cfg)

    def toggle_autostart(self):
        try:
            set_autostart(self.autostart_var.get())
        except OSError:
            self.autostart_var.set(get_autostart() is not None)

    def toggle_pause(self):
        self.running = not self.running
        self.pause_btn.configure(text="Pausar" if self.running else "Reanudar")
        if self.icon:
            self.icon.update_menu()

    def beep(self):
        if self.cfg["sound"] and winsound:
            winsound.MessageBeep(winsound.MB_ICONASTERISK)

    def replace_popup(self, popup):
        """Solo un pop-up a la vez."""
        old, self.popup = self.popup, None
        if old is not None and not old.closed:
            old.close()
        self.popup = popup

    def show_blink(self):
        if self.busy:
            return
        self.beep()
        self.replace_popup(BlinkPopup(self.root, self.cfg["position"]))

    def show_break(self):
        if self.busy:
            return
        if winsound:   # esta siempre suena: es la importante
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        self.replace_popup(None)
        self.busy = True
        BreakOverlay(self.root, self.cfg["break_length"] * 60,
                     can_postpone=not self.postponed,
                     on_done=self.break_finished, on_postpone=self.break_postponed)

    def break_finished(self):
        self.postponed = False
        self.reset_break()
        self.break_done()

    def break_postponed(self):
        self.postponed = True
        self.busy = False
        self.break_left = 5 * 60
        self.reset_blink()

    def show_breathe(self):
        if self.busy:
            return
        self.beep()
        self.replace_popup(None)
        self.busy = True
        self.popup = BreathePopup(self.root, self.cfg["position"],
                                  self.cfg["breath_cycles"], self.break_done)

    def break_done(self):
        """Terminó una pausa larga (pararse o respirar)."""
        self.busy = False
        self.reset_blink()
        # Si la otra pausa larga tocaba en menos de 2 min, ya descansaste:
        # la reiniciamos para no encadenar dos pausas seguidas.
        if self.break_left < 120 and not self.postponed:
            self.reset_break()
        if self.breathe_left < 120:
            self.reset_breathe()

    def tick(self):
        """Se ejecuta una vez por segundo."""
        if self.running and not self.busy:
            self.blink_left -= 1
            self.break_left -= 1
            self.breathe_left -= 1
            if self.break_left <= 0:      # la pausa para pararse va primero
                self.show_break()
            elif self.breathe_left <= 0:
                self.reset_breathe()
                self.show_breathe()
            elif self.blink_left <= 0:
                self.reset_blink()
                self.show_blink()
            elif 29 < self.break_left <= 30:   # aviso previo
                self.replace_popup(MessagePopup(
                    self.root, self.cfg["position"], "Pausa en 30 segundos",
                    "Termina lo que estás haciendo"))

        statuses = (self.blink_status, self.break_status, self.breathe_status)
        if self.running:
            blink, brk, breathe = (fmt_time(self.blink_left),
                                   fmt_time(self.break_left),
                                   fmt_time(self.breathe_left))
            for lbl, txt in zip(statuses, (blink, brk, breathe)):
                lbl.configure(text=f"en {txt}", fg=ACCENT)
            tooltip = (f"Blinker Care\nParpadeo en {blink}\n"
                       f"Pararte en {brk}\nRespiración en {breathe}")
        else:
            for lbl in statuses:
                lbl.configure(text="En pausa", fg=MUTED)
            tooltip = "Blinker Care (en pausa)"
        if self.icon:
            self.icon.title = tooltip

        self.root.after(1000, self.tick)

    def quit(self):
        if self.icon:
            self.icon.stop()
        self.root.destroy()


def main():
    # Texto nítido en pantallas con escalado (Windows)
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
