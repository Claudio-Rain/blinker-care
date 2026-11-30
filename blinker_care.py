"""
Blinker Care - recordatorios para cuidar tus ojos: parpadear, pararte y respirar.

Funciona en Windows y macOS:
- Windows: la app vive en el icono junto al reloj (bandeja del sistema).
- macOS:   la app vive en el Dock; clic en su icono para abrir los Ajustes.

Cada cierto tiempo aparece un pop-up pequeño a la derecha, y cada 20 minutos
una pausa a pantalla completa para pararte y mirar lejos.

Además puedes anotar tus propios recordatorios (gotas, pastillas, agua...)
cada X horas o una vez al día, durante los días que quieras.

Ejecutar:  python blinker_care.py
(en Windows también: doble clic en "Iniciar Blinker Care.bat", sin consola)
"""
import ctypes
import datetime as dt
import json
import math
import os
import plistlib
import queue
import subprocess
import sys
import time
import tkinter as tk

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

try:
    import winsound  # solo existe en Windows
except ImportError:
    winsound = None
try:
    import winreg  # solo existe en Windows
except ImportError:
    winreg = None

pystray = None
if IS_WIN:  # icono junto al reloj (en Mac usamos el Dock)
    try:
        import pystray
        from PIL import Image, ImageDraw
    except ImportError:
        pystray = None

# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------
if getattr(sys, "frozen", False):
    # Como app empaquetada (.exe / .app): ajustes en la carpeta del usuario
    if IS_MAC:
        APP_DIR = os.path.expanduser("~/Library/Application Support/BlinkerCare")
    else:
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
    # "abajo" o "arriba" (siempre a la derecha). En Mac, arriba como las notificaciones
    "position": "arriba" if IS_MAC else "abajo",
    "sound": False,           # sonido suave al recordar
    "reminders": [],          # tus recordatorios personales (ver REMINDER_DEFAULTS)
}
POSITIONS = {"abajo": "Abajo a la derecha", "arriba": "Arriba a la derecha"}

# Un recordatorio personal
REMINDER_DEFAULTS = {
    "id": "",
    "name": "",          # "Gotas para los ojos"
    "note": "",          # "1 gota en cada ojo"
    "icon": "gota",      # ver ICONS
    "mode": "horas",     # "horas" (cada X horas) o "diario" (una vez al día)
    "hours": 4.0,        # modo "horas": cada cuántas horas
    "time": "09:00",     # modo "diario": a qué hora
    "until": "",         # último día (AAAA-MM-DD); vacío = para siempre
    "next": 0.0,         # cuándo toca la próxima vez (segundos desde 1970)
}
ICONS = {"gota": "Gotas", "ojo": "Ojos", "pastilla": "Pastilla",
         "agua": "Agua", "sol": "Mañana", "corazon": "Salud"}
MONTHS = ("ene", "feb", "mar", "abr", "may", "jun",
          "jul", "ago", "sep", "oct", "nov", "dic")
SNOOZE_MINUTES = 10
ERROR = "#e5848a"

# Colores (tema oscuro, cómodo para la vista)
BG = "#1e2430"
OVERLAY = "#0d1117"   # fondo de la pausa a pantalla completa
PANEL = "#272f3d"
BORDER = "#3a4458"
FG = "#e8ecf2"
MUTED = "#8a94a6"
ACCENT = "#5ec8b8"
ACCENT_HOVER = "#7fd9cc"

if IS_WIN:
    FONT = "Segoe UI"
elif IS_MAC:
    FONT = "Helvetica Neue"
else:
    FONT = "Helvetica"

# Márgenes de los pop-ups con el borde de la pantalla
MARGIN_TOP = 40 if IS_MAC else 16      # Mac: barra de menú arriba
MARGIN_BOTTOM = 100 if IS_MAC else 60  # Windows: barra de tareas / Mac: Dock


def F(size, style="normal"):
    """Fuente de la app.
    En Mac usamos píxeles (tamaño negativo) para que todo se vea del mismo
    tamaño que en Windows: Tk en Mac mide los puntos a 72 por pulgada y no a 96."""
    if IS_MAC:
        return (FONT, -round(size * 96 / 72), style)
    return (FONT, size, style)


def ui_scale(widget):
    """Factor para pasar tamaños "de diseño" a píxeles.
    Windows: según el escalado de pantalla (125 %, 150 %...).
    Mac: 1, porque macOS ya trabaja en puntos (también en pantallas Retina)."""
    if IS_MAC:
        return 1.0
    return widget.winfo_fpixels("1i") / 96.0


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            saved = json.load(f)
        # solo las opciones que existen (ignora las de versiones antiguas)
        cfg.update({k: v for k, v in saved.items() if k in DEFAULTS})
    except (OSError, ValueError, AttributeError):
        pass
    # recordatorios: completar campos que falten y descartar los dañados
    reminders = []
    for i, r in enumerate(cfg.get("reminders") or []):
        if not isinstance(r, dict) or not r.get("name"):
            continue
        r = {**REMINDER_DEFAULTS, **r}
        try:
            r["next"], r["hours"] = float(r["next"]), float(r["hours"])
        except (TypeError, ValueError):
            continue
        r["id"] = r["id"] or f"r{i}"
        reminders.append(r)
    cfg["reminders"] = reminders
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except OSError:
        pass


def play_sound(kind="soft"):
    """kind: "soft" (aviso suave) o "alert" (la pausa importante)."""
    try:
        if IS_WIN and winsound:
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION if kind == "alert"
                                 else winsound.MB_ICONASTERISK)
        elif IS_MAC:
            name = "Glass" if kind == "alert" else "Tink"
            subprocess.Popen(["afplay", f"/System/Library/Sounds/{name}.aiff"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Abrir al encender el computador
#   Windows: una entrada en el registro (Administrador de tareas → Inicio)
#   macOS:   un archivo en ~/Library/LaunchAgents (Ajustes → Ítems de inicio)
# ---------------------------------------------------------------------------
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "BlinkerCare"
MAC_AGENT_LABEL = "com.blinkercare.app"
MAC_AGENT = os.path.expanduser(f"~/Library/LaunchAgents/{MAC_AGENT_LABEL}.plist")
AUTOSTART_OK = bool(IS_WIN and winreg) or IS_MAC


def startup_args():
    """El comando que hay que ejecutar para abrir esta misma app."""
    script = os.path.abspath(__file__)
    if getattr(sys, "frozen", False):
        if IS_MAC and ".app/" in sys.executable:   # abrir el paquete .app entero
            bundle = sys.executable[:sys.executable.index(".app/") + 4]
            return ["/usr/bin/open", bundle]
        return [sys.executable]
    if IS_WIN:
        pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        return [pythonw, script]
    return [sys.executable, script]


def startup_command():
    args = startup_args()
    if IS_WIN:
        return " ".join(f'"{a}"' for a in args)
    return " ".join(args)


def get_autostart():
    """Devuelve el comando registrado, o None si no abre sola."""
    if IS_WIN and winreg:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                return winreg.QueryValueEx(key, RUN_NAME)[0]
        except OSError:
            return None
    if IS_MAC:
        try:
            with open(MAC_AGENT, "rb") as f:
                return " ".join(plistlib.load(f).get("ProgramArguments", []))
        except (OSError, ValueError):
            return None
    return None


def set_autostart(enabled):
    if IS_WIN and winreg:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, startup_command())
            else:
                try:
                    winreg.DeleteValue(key, RUN_NAME)
                except FileNotFoundError:
                    pass
    elif IS_MAC:
        if enabled:
            os.makedirs(os.path.dirname(MAC_AGENT), exist_ok=True)
            with open(MAC_AGENT, "wb") as f:
                plistlib.dump({"Label": MAC_AGENT_LABEL,
                               "ProgramArguments": startup_args(),
                               "RunAtLoad": True}, f)
        else:
            try:
                os.remove(MAC_AGENT)
            except FileNotFoundError:
                pass


def fmt_time(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def ease(p):
    """Curva suave 0→1 (para que las animaciones no sean bruscas)."""
    return (1 - math.cos(math.pi * p)) / 2


# ---------------------------------------------------------------------------
# Recordatorios personales: cálculo de horarios
# ---------------------------------------------------------------------------
def parse_hhmm(text):
    """'8:30' -> (8, 30). None si no es una hora válida."""
    try:
        h, m = str(text).strip().replace(".", ":").split(":")
        h, m = int(h), int(m)
    except ValueError:
        return None
    return (h, m) if 0 <= h < 24 and 0 <= m < 60 else None


def next_at(hm, after):
    """La próxima vez que el reloj marque hh:mm, después del momento `after`."""
    base = dt.datetime.fromtimestamp(after)
    t = base.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
    if t.timestamp() <= after:
        t += dt.timedelta(days=1)
    return t.timestamp()


def reminder_next(r, now):
    """Cuándo toca de nuevo, si lo acabas de hacer ahora."""
    if r["mode"] == "diario":
        return next_at(parse_hhmm(r["time"]) or (9, 0), now)
    return now + max(0.25, r["hours"]) * 3600


def reminder_active(r):
    """False cuando ya pasó su último día."""
    try:
        last = dt.date.fromisoformat(r["until"]) if r["until"] else None
    except ValueError:
        last = None
    return last is None or dt.date.fromtimestamp(r["next"]) <= last


def short_date(d):
    return f"{d.day} {MONTHS[d.month - 1]}"


def when_text(ts, now=None):
    now = time.time() if now is None else now
    if ts <= now:
        return "ahora"
    d = dt.datetime.fromtimestamp(ts)
    today = dt.date.fromtimestamp(now)
    hm = d.strftime("%H:%M")
    if d.date() == today:
        return f"hoy {hm}"
    if d.date() == today + dt.timedelta(days=1):
        return f"mañana {hm}"
    return f"{short_date(d)} {hm}"


def describe_reminder(r):
    """'Cada 4 h · próxima hoy 14:30 · hasta 14 dic'"""
    if r["mode"] == "diario":
        parts = [f"Todos los días {r['time']}"]
    else:
        parts = [f"Cada {r['hours']:g} h"]
    if not reminder_active(r):
        return parts[0] + " · terminado"
    parts.append("próxima " + when_text(r["next"]))
    if r["until"]:
        try:
            parts.append("hasta el " + short_date(dt.date.fromisoformat(r["until"])))
        except ValueError:
            pass
    return " · ".join(parts)


# ---------------------------------------------------------------------------
# Iconos dibujados (sin emojis: así se ven igual en Windows y Mac)
# ---------------------------------------------------------------------------
def draw_icon(c, kind, cx, cy, size, color=ACCENT, bg=PANEL, tag="icon"):
    """Dibuja un icono de unos `size` píxeles centrado en (cx, cy)."""
    h = size / 2
    lw = max(1, round(size * 0.09))
    if kind == "ojo":
        c.create_oval(cx - h, cy - h * 0.55, cx + h, cy + h * 0.55,
                      outline=color, width=lw, tags=tag)
        r = h * 0.3
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=color, outline="", tags=tag)
    elif kind == "pastilla":
        a = h * 0.5
        c.create_line(cx - a, cy + a, cx + a, cy - a, width=max(2, round(h * 0.7)),
                      capstyle="round", fill=color, tags=tag)
        d = h * 0.3   # raya del medio
        c.create_line(cx - d, cy - d, cx + d, cy + d, width=max(1, round(size * 0.07)),
                      fill=bg, tags=tag)
    elif kind == "agua":
        c.create_polygon(cx - h * 0.62, cy - h * 0.85, cx + h * 0.62, cy - h * 0.85,
                         cx + h * 0.45, cy + h * 0.9, cx - h * 0.45, cy + h * 0.9,
                         outline=color, fill=bg, width=lw, joinstyle="round", tags=tag)
        c.create_polygon(cx - h * 0.48, cy - h * 0.05, cx + h * 0.48, cy - h * 0.05,
                         cx + h * 0.38, cy + h * 0.78, cx - h * 0.38, cy + h * 0.78,
                         fill=color, outline="", tags=tag)
    elif kind == "sol":
        r = h * 0.42
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=color, outline="", tags=tag)
        for i in range(8):
            ang = i * math.pi / 4
            cs, sn = math.cos(ang), math.sin(ang)
            c.create_line(cx + cs * h * 0.62, cy + sn * h * 0.62,
                          cx + cs * h * 0.95, cy + sn * h * 0.95,
                          width=lw, capstyle="round", fill=color, tags=tag)
    elif kind == "corazon":
        r = h * 0.44
        for sx in (-1, 1):
            x = cx + sx * h * 0.4
            c.create_oval(x - r, cy - h * 0.32 - r, x + r, cy - h * 0.32 + r,
                          fill=color, outline="", tags=tag)
        c.create_polygon(cx - h * 0.83, cy - h * 0.2, cx + h * 0.83, cy - h * 0.2,
                         cx, cy + h * 0.85, fill=color, outline="", tags=tag)
    else:   # "gota"
        c.create_polygon(cx, cy - h, cx, cy - h,
                         cx + h * 0.68, cy + h * 0.2, cx + h * 0.68, cy + h * 1.0,
                         cx - h * 0.68, cy + h * 1.0, cx - h * 0.68, cy + h * 0.2,
                         smooth=True, fill=color, outline="", tags=tag)
        r = h * 0.13
        x, y = cx - h * 0.25, cy + h * 0.4
        c.create_oval(x - r, y - r, x + r, y + r, fill=bg, outline="", tags=tag)


# ---------------------------------------------------------------------------
# Botón plano: un Label que se comporta como botón.
# (En Mac, tk.Button ignora los colores y se vería blanco con texto blanco.)
# ---------------------------------------------------------------------------
class FlatButton(tk.Label):
    def __init__(self, parent, text, command, primary=False, size=10, bold=False,
                 padx=12, pady=4):
        self.normal = ACCENT if primary else PANEL
        self.hover = ACCENT_HOVER if primary else BORDER
        super().__init__(parent, text=text, bg=self.normal,
                         fg=BG if primary else FG, cursor="hand2",
                         font=F(size, "bold" if bold else "normal"),
                         padx=padx, pady=pady)
        self.command = command
        self.bind("<Button-1>", lambda e: self.invoke())
        self.bind("<Enter>", lambda e: self.configure(bg=self.hover))
        self.bind("<Leave>", lambda e: self.configure(bg=self.normal))

    def invoke(self):
        self.command()


# ---------------------------------------------------------------------------
# Pop-up base: ventanita sin bordes en la esquina derecha
# ---------------------------------------------------------------------------
class RightPopup(tk.Toplevel):
    W, H = 300, 110
    DURATION = 5.0  # segundos visible

    def __init__(self, master, position, on_closed=None, area=None):
        super().__init__(master)
        self.on_closed = on_closed
        self.closed = False
        self.area = area     # monitor donde aparece (None = el principal)
        self.peers = []      # el mismo pop-up en los otros monitores
        self.overrideredirect(True)          # sin barra de título
        self.attributes("-topmost", True)    # siempre encima
        self.attributes("-alpha", 0.0)
        self.configure(bg=PANEL, highlightthickness=1, highlightbackground=BORDER)

        # Escalado de pantalla (125 %, 150 %...): agrandar todo en proporción
        self.s = ui_scale(self)
        self.position = position
        w, h = self.px(self.W), self.px(self.H)
        self.place_at(h)

        # Izquierda: dibujo animado.  Derecha: textos (centrados en vertical).
        self.canvas = tk.Canvas(self, width=self.px(100), height=h, bg=PANEL,
                                highlightthickness=0)
        self.canvas.place(x=0, y=0)
        self.text_box = tk.Frame(self, bg=PANEL)
        self.text_box.place(x=self.px(100), rely=0.5, anchor="w")
        self.cx, self.cy = self.px(50), h / 2   # centro del dibujo

        close = tk.Label(self, text="×", fg=MUTED, bg=PANEL, font=F(14),
                         cursor="hand2")
        close.place(relx=1.0, x=-self.px(8), y=0, anchor="ne")
        close.bind("<Button-1>", lambda e: self.close())

        if IS_MAC:
            self.lift()
        self.start = time.monotonic()

    def px(self, v):
        """Convierte un tamaño "de diseño" a píxeles reales de la pantalla."""
        return int(round(v * self.s))

    def place_at(self, h):
        w = self.px(self.W)
        ax, ay, aw, ah = self.area or (0, 0, self.winfo_screenwidth(),
                                       self.winfo_screenheight())
        x = ax + aw - w - self.px(16)
        if self.position == "arriba":
            y = ay + self.px(MARGIN_TOP)
        else:
            y = ay + ah - h - self.px(MARGIN_BOTTOM)
        self.geometry(f"{w}x{h}+{x}+{y}")

    def fit_height(self):
        """Agranda el pop-up si el texto no cabe."""
        self.update_idletasks()
        h = max(self.px(self.H), self.text_box.winfo_reqheight() + self.px(24))
        self.place_at(h)
        self.canvas.configure(height=h)
        self.cy = h / 2

    def label(self, text="", size=10, bold=False, color=FG):
        lbl = tk.Label(self.text_box, text=text, fg=color, bg=PANEL, anchor="w",
                       font=F(size, "bold" if bold else "normal"))
        lbl.pack(fill="x")
        return lbl

    def elapsed(self):
        return time.monotonic() - self.start

    def fade(self, t):
        """Aparece y desaparece suavemente. Devuelve False cuando terminó."""
        if self.closed:   # ya se cerró (por ejemplo, desde otro monitor)
            return False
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
            close_peers(self)
            if self.on_closed:
                self.on_closed()


def close_peers(win):
    """Cierra las copias de los otros monitores, sin volver a avisar a la app."""
    for peer in win.peers:
        if not peer.closed:
            peer.closed = True
            peer.destroy()


class MessagePopup(RightPopup):
    """Mensaje simple (por ejemplo, al iniciar la app)."""
    DURATION = 5.0

    def __init__(self, master, position, title, message, area=None):
        super().__init__(master, position, area=area)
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

    def __init__(self, master, position, area=None):
        super().__init__(master, position, area=area)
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


def monitors(win):
    """Rectángulo (x, y, ancho, alto) de cada monitor, el principal primero.
    En Windows los encuentra todos; en otros sistemas, solo la pantalla principal."""
    found = []
    try:
        from ctypes import wintypes
        proc_type = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p,
                                       ctypes.c_void_p,
                                       ctypes.POINTER(wintypes.RECT),
                                       ctypes.c_void_p)

        def add(_mon, _dc, rect, _data):
            r = rect.contents
            found.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
            return 1

        ctypes.windll.user32.EnumDisplayMonitors(None, None, proc_type(add), 0)
    except Exception:
        found = []
    if not found:
        return [(0, 0, win.winfo_screenwidth(), win.winfo_screenheight())]
    # El monitor principal es el que empieza en (0, 0)
    found.sort(key=lambda m: (m[0], m[1]) != (0, 0))
    return found


def on_every_monitor(master, make):
    """Crea la misma ventana en cada monitor (make(area, principal)).
    Si cierras una, se cierran todas. Devuelve la del monitor principal."""
    wins = [make(area, i == 0) for i, area in enumerate(monitors(master))]
    for w in wins:
        w.peers = [o for o in wins if o is not w]
    return wins[0]


class BreakOverlay(tk.Toplevel):
    """Pausa obligatoria a pantalla completa: pararse, mirar lejos y moverse.

    Cubre la pantalla hasta que termina la cuenta atrás y aprietas
    "Volver a trabajar". Se puede posponer UNA vez, o saltar en una emergencia.
    """
    RING = 190  # diámetro del anillo de progreso

    def __init__(self, master, seconds, can_postpone, on_done, on_postpone,
                 area=None, primary=True):
        super().__init__(master)
        self.seconds = max(10, int(seconds))
        self.on_done, self.on_postpone = on_done, on_postpone
        self.closed = False
        self.finished = False
        self.primary = primary
        self.peers = []      # la misma pausa en los otros monitores
        self.s = ui_scale(self)
        p = self.px

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.0)
        self.configure(bg=OVERLAY)
        self.protocol("WM_DELETE_WINDOW", lambda: None)   # Alt+F4 no la cierra
        ax, ay, aw, ah = area or (0, 0, self.winfo_screenwidth(),
                                  self.winfo_screenheight())
        self.geometry(f"{aw}x{ah}+{ax}+{ay}")

        # Tarjeta centrada en este monitor
        card = tk.Frame(self, bg=BG, padx=p(48), pady=p(32),
                        highlightthickness=1, highlightbackground=BORDER)
        card.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(card, text="Hora de pararte", fg=FG, bg=BG,
                 font=F(26, "bold")).pack()
        tk.Label(card, text="Tus ojos y tu cuerpo necesitan un descanso",
                 fg=MUTED, bg=BG, font=F(12)).pack(pady=(0, p(16)))

        d = p(self.RING)
        self.canvas = tk.Canvas(card, width=d, height=d, bg=BG, highlightthickness=0)
        self.canvas.pack()
        w = p(10)
        box = (w, w, d - w, d - w)
        self.canvas.create_oval(*box, outline=PANEL, width=w)
        self.arc = self.canvas.create_arc(*box, start=90, extent=-359.9,
                                          style="arc", outline=ACCENT, width=w)
        self.time_text = self.canvas.create_text(d / 2, d / 2 - p(8), fill=FG,
                                                 font=F(30, "bold"))
        self.sub_text = self.canvas.create_text(d / 2, d / 2 + p(28), fill=MUTED,
                                                font=F(10), text="restante")

        steps = tk.Frame(card, bg=BG)
        steps.pack(pady=(p(18), p(6)))
        for n, text in enumerate((
                "Levántate de la silla",
                "Mira por la ventana o algo a más de 6 metros",
                "Camina un poco, estírate o toma agua"), start=1):
            row = tk.Frame(steps, bg=BG)
            row.pack(anchor="w", pady=p(3))
            tk.Label(row, text=str(n), fg=BG, bg=ACCENT, width=2,
                     font=F(10, "bold")).pack(side="left", padx=(0, p(10)))
            tk.Label(row, text=text, fg=FG, bg=BG, font=F(12)).pack(side="left")

        tk.Label(card, fg=MUTED, bg=BG, font=F(10), justify="center",
                 text="Recomendado: cada 20–30 min, mirar lejos al menos 20 segundos\n"
                      "y moverte 1–2 minutos (regla 20-20-20 y pausas activas)."
                 ).pack(pady=(p(10), p(16)))

        self.buttons = tk.Frame(card, bg=BG)
        self.buttons.pack()
        self.done_btn = FlatButton(self.buttons, "Volver a trabajar",
                                   lambda: self.close(self.on_done), primary=True,
                                   size=12, bold=True, padx=p(20), pady=p(6))
        if can_postpone:
            self.postpone_btn = FlatButton(self.buttons, "Posponer 5 min",
                                           lambda: self.close(self.on_postpone),
                                           size=11, padx=p(16), pady=p(5))
            self.postpone_btn.pack()
        self.skip = tk.Label(card, text="Saltar esta vez", fg=MUTED, bg=BG,
                             font=F(9, "underline"), cursor="hand2")
        self.skip.pack(pady=(p(12), 0))
        self.skip.bind("<Button-1>", lambda e: self.close(self.on_done))

        self.start = time.monotonic()
        self.lift()
        if primary:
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
            if self.primary:   # un solo sonido aunque haya varios monitores
                play_sound("soft")

        if t < 1.0 or not self.finished:
            self.after(50, self.animate)

    def close(self, callback):
        if not self.closed:
            self.closed = True
            self.destroy()
            close_peers(self)
            callback()


class BreathePopup(RightPopup):
    """Un círculo que crece (inhala) y se encoge (exhala)."""
    PHASES = (("Inhala", 4.0), ("Mantén", 2.0), ("Exhala", 6.0))
    R_MIN, R_MAX = 10, 38

    def __init__(self, master, position, cycles, on_closed, area=None):
        self.cycles = max(1, int(cycles))
        self.cycle_len = sum(d for _, d in self.PHASES)
        self.DURATION = self.cycle_len * self.cycles + 1.5
        super().__init__(master, position, on_closed, area=area)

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


class ReminderPopup(RightPopup):
    """Tu recordatorio personal. Se queda en pantalla hasta que respondas."""
    W, H = 320, 120

    def __init__(self, master, position, reminder, on_done, on_snooze, area=None):
        super().__init__(master, position, area=area)
        self.reminder = reminder
        self.on_done, self.on_snooze = on_done, on_snooze
        wrap = self.px(195)
        self.label(reminder["name"], 13, bold=True).configure(wraplength=wrap,
                                                              justify="left")
        if reminder["note"]:
            self.label(reminder["note"], 10, color=MUTED).configure(wraplength=wrap,
                                                                    justify="left")
        row = tk.Frame(self.text_box, bg=PANEL)
        row.pack(anchor="w", pady=(self.px(8), 0))
        self.done_btn = FlatButton(row, "Hecho", lambda: self.close(self.on_done),
                                   primary=True, size=10, bold=True,
                                   padx=self.px(12), pady=self.px(2))
        self.done_btn.pack(side="left")
        self.snooze_btn = FlatButton(row, f"En {SNOOZE_MINUTES} min",
                                     lambda: self.close(self.on_snooze), size=10,
                                     padx=self.px(10), pady=self.px(2))
        self.snooze_btn.configure(bg=BORDER)
        self.snooze_btn.normal = BORDER
        self.snooze_btn.hover = MUTED
        self.snooze_btn.pack(side="left", padx=(self.px(6), 0))
        self.fit_height()
        self.animate()

    def close(self, callback=None):
        """Cerrar con la × (o si otra pausa lo tapa) = recordar en 10 min."""
        if not self.closed:
            super().close()
            (callback or self.on_snooze)()

    def animate(self):
        if self.closed:
            return
        t = self.elapsed()
        self.attributes("-alpha", min(1.0, t / 0.3) * 0.97)
        k = 1 + 0.07 * math.sin(t * 3)   # late suavemente
        self.canvas.delete("icon")
        draw_icon(self.canvas, self.reminder["icon"], self.cx, self.cy,
                  self.px(46) * k)
        self.after(40, self.animate)


class ReminderEditor(tk.Toplevel):
    """Ventana para crear o editar un recordatorio personal."""

    def __init__(self, master, reminder, on_save):
        super().__init__(master)
        self.on_save = on_save
        self.orig = reminder
        r = reminder or dict(REMINDER_DEFAULTS)
        self.s = ui_scale(self)
        self.title("Editar recordatorio" if reminder else "Nuevo recordatorio")
        self.configure(bg=BG, padx=20, pady=16)
        self.resizable(False, False)
        self.transient(master)

        def lbl(row, text):
            tk.Label(self, text=text, fg=FG, bg=BG, font=F(11)
                     ).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=5)

        def entry(parent, var, width):
            return tk.Entry(parent, textvariable=var, width=width, font=F(11),
                            bg=PANEL, fg=FG, insertbackground=FG, relief="flat",
                            highlightthickness=1, highlightbackground=BORDER,
                            highlightcolor=ACCENT)

        def spin(parent, var, lo, hi, inc):
            return tk.Spinbox(parent, from_=lo, to=hi, increment=inc,
                              textvariable=var, width=5, font=F(11),
                              justify="center", relief="flat", bg=PANEL, fg=FG,
                              buttonbackground=PANEL, insertbackground=FG,
                              highlightthickness=0)

        def muted(parent, text):
            return tk.Label(parent, text=text, fg=MUTED, bg=BG, font=F(10))

        tk.Label(self, text="Editar recordatorio" if reminder else "Nuevo recordatorio",
                 fg=FG, bg=BG, font=F(15, "bold")
                 ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))

        lbl(1, "Nombre")
        self.name_var = tk.StringVar(value=r["name"])
        self.name_entry = entry(self, self.name_var, 30)
        self.name_entry.grid(row=1, column=1, sticky="w")
        lbl(2, "Nota")
        self.note_var = tk.StringVar(value=r["note"])
        entry(self, self.note_var, 30).grid(row=2, column=1, sticky="w")
        muted(self, "Ej: 1 gota en cada ojo").grid(row=3, column=1, sticky="w")

        # Iconos para elegir
        lbl(4, "Icono")
        icons = tk.Frame(self, bg=BG)
        icons.grid(row=4, column=1, sticky="w", pady=4)
        self.icon = r["icon"] if r["icon"] in ICONS else "gota"
        self.icon_canvases = {}
        d = int(round(40 * self.s))
        for kind in ICONS:
            c = tk.Canvas(icons, width=d, height=d, bg=PANEL, cursor="hand2",
                          highlightthickness=2)
            c.pack(side="left", padx=(0, 4))
            draw_icon(c, kind, d / 2, d / 2, d * 0.55)
            c.bind("<Button-1>", lambda e, k=kind: self.pick_icon(k))
            self.icon_canvases[kind] = c
        self.pick_icon(self.icon)

        # Cada cuánto
        lbl(5, "Repetir")
        rep = tk.Frame(self, bg=BG)
        rep.grid(row=5, column=1, sticky="w")
        self.mode_var = tk.StringVar(value=r["mode"])
        radio = dict(variable=self.mode_var, command=self.mode_changed, fg=FG, bg=BG,
                     selectcolor=PANEL, activebackground=BG, activeforeground=FG,
                     highlightthickness=0, font=F(11))
        tk.Radiobutton(rep, text="Cada", value="horas", **radio).pack(side="left")
        self.hours_var = tk.StringVar(value=f"{r['hours']:g}")
        spin(rep, self.hours_var, 0.5, 48, 0.5).pack(side="left")
        muted(rep, "horas").pack(side="left", padx=(4, 14))
        tk.Radiobutton(rep, text="Una vez al día", value="diario",
                       **radio).pack(side="left")

        # A qué hora
        self.time_lbl = tk.Label(self, fg=FG, bg=BG, font=F(11))
        self.time_lbl.grid(row=6, column=0, sticky="w", padx=(0, 12), pady=5)
        tf = tk.Frame(self, bg=BG)
        tf.grid(row=6, column=1, sticky="w")
        if reminder and r["mode"] == "horas":
            start = dt.datetime.fromtimestamp(max(r["next"], time.time()))
            hhmm = start.strftime("%H:%M")
        elif reminder:
            hhmm = r["time"]
        else:
            hhmm = self.suggest_time()
        self.time_var = tk.StringVar(value=hhmm)
        self.time_touched = bool(reminder)
        entry(tf, self.time_var, 6).pack(side="left")
        self.time_hint = muted(tf, "")
        self.time_hint.pack(side="left", padx=8)
        self.time_var.trace_add("write", self.time_typed)
        self.hours_var.trace_add("write", lambda *a: self.mode_changed())

        # Por cuántos días
        lbl(7, "Durante")
        df = tk.Frame(self, bg=BG)
        df.grid(row=7, column=1, sticky="w")
        days = 0
        if r["until"]:
            try:
                left = (dt.date.fromisoformat(r["until"]) - dt.date.today()).days + 1
                days = max(1, left)
            except ValueError:
                pass
        self.days_var = tk.StringVar(value=str(days))
        spin(df, self.days_var, 0, 365, 1).pack(side="left")
        muted(df, "días   (0 = siempre)").pack(side="left", padx=4)

        self.error_lbl = tk.Label(self, fg=ERROR, bg=BG, font=F(10))
        self.error_lbl.grid(row=8, column=0, columnspan=2, sticky="w", pady=(6, 0))

        btns = tk.Frame(self, bg=BG)
        btns.grid(row=9, column=0, columnspan=2, sticky="e", pady=(8, 0))
        FlatButton(btns, "Cancelar", self.destroy).pack(side="left", padx=(0, 6))
        self.save_btn = FlatButton(btns, "Guardar", self.save, primary=True, bold=True)
        self.save_btn.pack(side="left")

        self.mode_changed()
        self.bind("<Return>", lambda e: self.save())
        self.bind("<Escape>", lambda e: self.destroy())

        # A la derecha de la ventana de ajustes (sin salirse de la pantalla)
        self.update_idletasks()
        x = master.winfo_rootx() + master.winfo_width() + 12
        x = min(x, self.winfo_screenwidth() - self.winfo_reqwidth() - 12)
        y = max(0, master.winfo_rooty())
        self.geometry(f"+{max(0, x)}+{y}")
        self.lift()
        self.name_entry.focus_set()

    def suggest_time(self):
        """Hora sugerida: si es cada X horas, la próxima toma; si es diario, 09:00."""
        if getattr(self, "mode_var", None) and self.mode_var.get() == "diario":
            return "09:00"
        try:
            hours = float(self.hours_var.get().replace(",", "."))
        except (AttributeError, ValueError):
            hours = REMINDER_DEFAULTS["hours"]
        t = dt.datetime.now() + dt.timedelta(hours=max(0.25, min(hours, 48)))
        t += dt.timedelta(minutes=(5 - t.minute % 5) % 5)   # redondear a 5 min
        return t.strftime("%H:%M")

    def time_typed(self, *_):
        if not self.setting_time:
            self.time_touched = True

    setting_time = False

    def mode_changed(self):
        daily = self.mode_var.get() == "diario"
        self.time_lbl.configure(text="Todos los días a las" if daily
                                else "Primera vez a las")
        self.time_hint.configure(text="(ej: 08:30)" if daily
                                 else "y luego cada X horas")
        if not self.time_touched:
            self.setting_time = True
            self.time_var.set(self.suggest_time())
            self.setting_time = False

    def pick_icon(self, kind):
        self.icon = kind
        for k, c in self.icon_canvases.items():
            c.configure(highlightbackground=ACCENT if k == kind else BG,
                        highlightcolor=ACCENT if k == kind else BG)

    def error(self, text):
        self.error_lbl.configure(text=text)

    def save(self):
        name = self.name_var.get().strip()
        if not name:
            return self.error("Escribe un nombre")
        mode = self.mode_var.get()
        try:
            hours = float(self.hours_var.get().replace(",", "."))
        except ValueError:
            hours = -1
        if mode == "horas" and not 0.25 <= hours <= 48:
            return self.error("Las horas tienen que ir de 0,5 a 48")
        hm = parse_hhmm(self.time_var.get())
        if hm is None:
            return self.error("La hora no es válida (ej: 08:30)")
        try:
            days = int(float(self.days_var.get().replace(",", ".")))
        except ValueError:
            days = -1
        if not 0 <= days <= 365:
            return self.error("Los días tienen que ir de 0 a 365")

        r = dict(self.orig or REMINDER_DEFAULTS)
        r.update(
            id=r["id"] or f"r{int(time.time() * 1000)}",
            name=name,
            note=self.note_var.get().strip(),
            icon=self.icon,
            mode=mode,
            hours=hours if mode == "horas" else r["hours"],
            time=f"{hm[0]:02d}:{hm[1]:02d}",
            until=(dt.date.today() + dt.timedelta(days=days - 1)).isoformat()
            if days else "",
            # si la hora es de hace un par de minutos, avisar ya
            next=next_at(hm, time.time() - 120),
        )
        self.destroy()
        self.on_save(r)


# ---------------------------------------------------------------------------
# Icono de la bandeja del sistema (solo Windows)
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

        # Dónde "vive" la app cuando la ventana de ajustes está cerrada
        if pystray:
            self.home = "tray"      # Windows: icono junto al reloj
        elif IS_MAC:
            self.home = "dock"      # Mac: icono en el Dock
        else:
            self.home = None        # sin eso, la ventana de ajustes queda abierta

        # El icono de la bandeja corre en otro hilo; sus clics llegan por esta
        # cola y los atiende Tkinter (Tkinter solo se puede usar desde su hilo).
        self.actions = queue.Queue()

        root.title("Blinker Care - Ajustes")
        root.configure(bg=BG)
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.hide_settings)
        self.build_ui()

        # Si la app empaquetada se movió de carpeta, actualizar el inicio automático
        current = get_autostart()
        if getattr(sys, "frozen", False) and current and current != startup_command():
            try:
                set_autostart(True)
            except OSError:
                pass

        self.icon = None
        if self.home == "tray":
            self.start_tray()
        elif self.home == "dock":
            self.setup_mac()

        if self.home:
            if first_run:
                save_config(self.cfg)
            else:
                root.withdraw()   # empezar escondida
            where = "el icono del Dock" if self.home == "dock" else \
                    "el icono junto al reloj"
            self.show_popup(MessagePopup, "Blinker Care activo",
                            f"Ajustes en {where}")

        self.tick()
        self.poll_actions()

    # --- Windows: icono junto al reloj ------------------------------------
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

    # --- Mac: Dock y barra de menú ----------------------------------------
    def setup_mac(self):
        r = self.root
        r.createcommand("tk::mac::ReopenApplication", self.show_settings)  # clic en el Dock
        r.createcommand("tk::mac::ShowPreferences", self.show_settings)    # Cmd + ,
        r.createcommand("tk::mac::Quit", self.quit)                        # Cmd + Q

        menubar = tk.Menu(r)
        m = tk.Menu(menubar, tearoff=0)
        m.add_command(label="Ajustes…", command=self.show_settings)
        m.add_separator()
        m.add_command(label="Parpadear ahora", command=self.show_blink)
        m.add_command(label="Pausa para pararme ahora", command=self.show_break)
        m.add_command(label="Respirar ahora", command=self.show_breathe)
        m.add_separator()
        m.add_command(label="Pausar / Reanudar", command=self.toggle_pause)
        menubar.add_cascade(label="Recordatorios", menu=m)
        r.config(menu=menubar)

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
                 font=F(18, "bold")).grid(row=0, column=0, columnspan=3,
                                               pady=(16, 0), padx=20, sticky="w")
        tk.Label(r, text="Cuida tus ojos mientras trabajas", fg=MUTED, bg=BG,
                 font=F(10)).grid(row=1, column=0, columnspan=3,
                                       padx=20, pady=(0, 12), sticky="w")

        self.blink_status = self.add_row(2, "Parpadear cada", "blink_minutes",
                                         0.5, 60, 0.5, "min", self.reset_blink)
        self.break_status = self.add_row(3, "Pararse cada", "break_minutes",
                                         5, 120, 5, "min", self.reset_break)
        self.add_row(4, "   durante", "break_length", 0.5, 15, 0.5, "min", None)
        tk.Label(r, text="   Recomendado: cada 20–30 min, 1–2 min de pausa",
                 fg=MUTED, bg=BG, font=F(9)
                 ).grid(row=5, column=0, columnspan=3, padx=20, pady=(0, 6),
                        sticky="w")
        self.breathe_status = self.add_row(6, "Respirar cada", "breathe_minutes",
                                           1, 240, 1, "min", self.reset_breathe)
        self.add_row(7, "   respiraciones", "breath_cycles", 1, 10, 1, "", None)

        tk.Label(r, text="Posición", fg=FG, bg=BG, font=F(11)
                 ).grid(row=8, column=0, padx=(20, 8), pady=4, sticky="w")
        self.pos_var = tk.StringVar(value=POSITIONS.get(self.cfg["position"],
                                                        POSITIONS["abajo"]))
        pos = tk.OptionMenu(r, self.pos_var, *POSITIONS.values(),
                            command=self.change_position)
        if IS_MAC:   # en Mac este menú es nativo (claro): no le cambiamos colores
            pos.configure(highlightbackground=BG)
        else:
            pos.configure(bg=PANEL, fg=FG, activebackground=BORDER,
                          activeforeground=FG, relief="flat", highlightthickness=0,
                          font=F(10))
            pos["menu"].configure(bg=PANEL, fg=FG, activebackground=ACCENT,
                                  activeforeground=BG, font=F(10))
        pos.grid(row=8, column=1, columnspan=2, sticky="w")

        checks = tk.Frame(r, bg=BG)
        checks.grid(row=9, column=0, columnspan=3, padx=16, pady=(6, 0), sticky="w")
        self.sound_var = tk.BooleanVar(value=self.cfg["sound"])
        self.autostart_var = tk.BooleanVar(value=get_autostart() is not None)
        for text, var, cmd, enabled in (
                ("Sonido suave", self.sound_var, self.toggle_sound, True),
                ("Abrir al encender el computador", self.autostart_var,
                 self.toggle_autostart, AUTOSTART_OK)):
            tk.Checkbutton(checks, text=text, variable=var, command=cmd,
                           fg=FG, bg=BG, selectcolor=PANEL, activebackground=BG,
                           activeforeground=FG, highlightthickness=0,
                           font=F(10),
                           state="normal" if enabled else "disabled"
                           ).pack(anchor="w")

        # Mis recordatorios (gotas, pastillas, agua...)
        head = tk.Frame(r, bg=BG)
        head.grid(row=10, column=0, columnspan=3, padx=20, pady=(18, 6), sticky="we")
        tk.Label(head, text="Mis recordatorios", fg=FG, bg=BG,
                 font=F(12, "bold")).pack(side="left")
        FlatButton(head, "+ Añadir", lambda: self.edit_reminder(None),
                   primary=True, size=9, bold=True).pack(side="right")
        # La lista tiene scroll para que la ventana no crezca más que la pantalla
        box = tk.Frame(r, bg=BG)
        box.grid(row=11, column=0, columnspan=3, padx=20, sticky="we")
        self.rem_canvas = tk.Canvas(box, bg=BG, highlightthickness=0, width=1,
                                    height=1)
        self.rem_scroll = tk.Scrollbar(box, orient="vertical",
                                       command=self.rem_canvas.yview)
        self.rem_canvas.configure(yscrollcommand=self.rem_scroll.set)
        self.rem_canvas.pack(side="left", fill="both", expand=True)
        self.rem_list = tk.Frame(self.rem_canvas, bg=BG)
        win = self.rem_canvas.create_window(0, 0, window=self.rem_list, anchor="nw")
        self.rem_canvas.bind("<Configure>",
                             lambda e: self.rem_canvas.itemconfigure(win, width=e.width))
        self.rem_list.bind("<Configure>", lambda e: self.fit_reminder_list())
        for w in (self.rem_canvas, self.rem_list):
            w.bind("<Enter>", lambda e: r.bind_all("<MouseWheel>", self.scroll_list))
            w.bind("<Leave>", lambda e: r.unbind_all("<MouseWheel>"))
        self.refresh_reminders()

        tests = tk.Frame(r, bg=BG)
        tests.grid(row=12, column=0, columnspan=3, padx=20, pady=(14, 0), sticky="we")
        tk.Label(tests, text="Probar:", fg=MUTED, bg=BG, font=F(10)
                 ).pack(side="left", padx=(0, 6))
        FlatButton(tests, "Parpadeo", self.show_blink).pack(side="left")
        FlatButton(tests, "Pausa", self.show_break).pack(side="left", padx=6)
        FlatButton(tests, "Respiración", self.show_breathe).pack(side="left")

        btns = tk.Frame(r, bg=BG)
        btns.grid(row=13, column=0, columnspan=3, padx=20, pady=(10, 6), sticky="we")
        self.pause_btn = FlatButton(btns, "Pausar", self.toggle_pause, primary=True)
        self.pause_btn.pack(side="left")

        if self.home == "tray":
            hint = ("Al cerrar esta ventana la app sigue funcionando\n"
                    "en el icono junto al reloj.")
        elif self.home == "dock":
            hint = ("Al cerrar esta ventana la app sigue funcionando.\n"
                    "Vuelve a abrirla con el icono del Dock.")
        else:
            hint = "Mantén esta ventana abierta (minimizada) para recibir avisos."
        tk.Label(r, text=hint, fg=MUTED, bg=BG, font=F(9), justify="left"
                 ).grid(row=14, column=0, columnspan=3, padx=20, pady=(0, 14),
                        sticky="w")

    def add_row(self, row, text, key, lo, hi, inc, unit, on_change):
        tk.Label(self.root, text=text, fg=FG, bg=BG, font=F(11)
                 ).grid(row=row, column=0, padx=(20, 8), pady=4, sticky="w")

        frame = tk.Frame(self.root, bg=BG)
        frame.grid(row=row, column=1, sticky="w")
        var = tk.StringVar()
        tk.Spinbox(frame, from_=lo, to=hi, increment=inc, textvariable=var,
                   width=5, font=F(11), justify="center", relief="flat",
                   bg=PANEL, fg=FG, buttonbackground=PANEL,
                   insertbackground=FG, highlightthickness=0).pack(side="left")
        var.set(f"{self.cfg[key]:g}")
        if unit:
            tk.Label(frame, text=unit, fg=MUTED, bg=BG, font=F(10)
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

        status = tk.Label(self.root, fg=ACCENT, bg=BG, font=F(10), width=12,
                          anchor="e")
        status.grid(row=row, column=2, padx=(8, 20), sticky="e")
        return status

    # --- mis recordatorios --------------------------------------------------
    def refresh_reminders(self):
        for w in self.rem_list.winfo_children():
            w.destroy()
        if not self.cfg["reminders"]:
            tk.Label(self.rem_list, fg=MUTED, bg=BG, font=F(10), justify="left",
                     text="Anota gotas, pastillas, agua... lo que necesites\n"
                          "recordar cada X horas o una vez al día."
                     ).pack(anchor="w")
            return
        d = int(round(32 * ui_scale(self.root)))
        wrap = int(round(250 * ui_scale(self.root)))
        for r in self.cfg["reminders"]:
            active = reminder_active(r)
            row = tk.Frame(self.rem_list, bg=PANEL, padx=8, pady=6)
            row.pack(fill="x", pady=2)
            c = tk.Canvas(row, width=d, height=d, bg=PANEL, highlightthickness=0)
            c.pack(side="left", padx=(0, 10))
            draw_icon(c, r["icon"], d / 2, d / 2, d * 0.75,
                      color=ACCENT if active else MUTED)

            actions = tk.Frame(row, bg=PANEL)
            actions.pack(side="right", padx=(8, 0))
            edit = tk.Label(actions, text="Editar", fg=ACCENT, bg=PANEL,
                            font=F(9, "underline"), cursor="hand2")
            edit.pack(anchor="e")
            edit.bind("<Button-1>", lambda e, r=r: self.edit_reminder(r))
            delete = tk.Label(actions, text="Borrar", fg=MUTED, bg=PANEL,
                              font=F(9, "underline"), cursor="hand2")
            delete.pack(anchor="e")
            delete.bind("<Button-1>",
                        lambda e, lbl=delete, rid=r["id"]: self.ask_delete(lbl, rid))

            texts = tk.Frame(row, bg=PANEL)
            texts.pack(side="left", fill="x", expand=True)
            tk.Label(texts, text=r["name"], fg=FG if active else MUTED, bg=PANEL,
                     font=F(11, "bold"), anchor="w", justify="left",
                     wraplength=wrap).pack(fill="x")
            if r["note"]:
                tk.Label(texts, text=r["note"], fg=MUTED, bg=PANEL, font=F(9),
                         anchor="w", justify="left", wraplength=wrap).pack(fill="x")
            tk.Label(texts, text=describe_reminder(r), bg=PANEL, font=F(9),
                     fg=ACCENT if active else MUTED, anchor="w", justify="left",
                     wraplength=wrap).pack(fill="x")

    def fit_reminder_list(self):
        """Alto de la lista: lo que ocupe, hasta un máximo; si no cabe, scroll."""
        need = self.rem_list.winfo_reqheight()
        s = ui_scale(self.root)
        # lo que ocupa el resto de la ventana, para no pasarse del alto de pantalla
        rest = self.root.winfo_reqheight() - self.rem_canvas.winfo_reqheight()
        room = self.root.winfo_screenheight() - rest - int(round(110 * s))
        most = max(int(round(90 * s)), min(int(round(260 * s)), room))
        self.rem_canvas.configure(height=min(need, most),
                                  width=self.rem_list.winfo_reqwidth(),
                                  scrollregion=(0, 0, 0, need))
        if need > most:
            self.rem_scroll.pack(side="right", fill="y", padx=(4, 0))
        else:
            self.rem_scroll.pack_forget()
            self.rem_canvas.yview_moveto(0)

    def scroll_list(self, event):
        if self.rem_list.winfo_reqheight() <= self.rem_canvas.winfo_height():
            return
        step = -1 if event.delta > 0 else 1
        if IS_WIN:
            step *= max(1, abs(event.delta) // 120)
        self.rem_canvas.yview_scroll(step, "units")

    def find_reminder(self, rid):
        for r in self.cfg["reminders"]:
            if r["id"] == rid:
                return r
        return None

    def edit_reminder(self, reminder):
        for w in self.root.winfo_children():   # solo un editor a la vez
            if isinstance(w, ReminderEditor):
                w.destroy()
        ReminderEditor(self.root, reminder, self.save_reminder)

    def save_reminder(self, new):
        rems = self.cfg["reminders"]
        for i, r in enumerate(rems):
            if r["id"] == new["id"]:
                rems[i] = new
                break
        else:
            rems.append(new)
        self.reminders_changed()

    def ask_delete(self, lbl, rid):
        if lbl.cget("text") == "Borrar":
            lbl.configure(text="¿Seguro?", fg=ERROR)
        else:
            self.cfg["reminders"] = [r for r in self.cfg["reminders"]
                                     if r["id"] != rid]
            self.reminders_changed()

    def reminders_changed(self):
        save_config(self.cfg)
        self.refresh_reminders()

    def reminder_open(self):
        return isinstance(self.popup, ReminderPopup) and not self.popup.closed

    def check_reminders(self):
        """Muestra el recordatorio que toque (uno a la vez)."""
        if self.busy or self.reminder_open():
            return
        now = time.time()
        due = [r for r in self.cfg["reminders"]
               if r["next"] <= now and reminder_active(r)]
        if not due:
            return
        r = min(due, key=lambda r: r["next"])
        rid = r["id"]
        play_sound("soft")   # siempre suena: no te lo puedes saltar
        self.replace_popup(self.show_popup(
            ReminderPopup, r,
            on_done=lambda: self.reminder_answered(rid, done=True),
            on_snooze=lambda: self.reminder_answered(rid, done=False)))

    def reminder_answered(self, rid, done):
        r = self.find_reminder(rid)
        if r is None:   # lo borraste mientras estaba en pantalla
            return
        now = time.time()
        r["next"] = reminder_next(r, now) if done else now + SNOOZE_MINUTES * 60
        self.reminders_changed()

    def next_reminder_text(self):
        active = [r for r in self.cfg["reminders"] if reminder_active(r)]
        if not active:
            return ""
        r = min(active, key=lambda r: r["next"])
        return f"\n{r['name'][:30]}: {when_text(r['next'])}"

    def show_settings(self):
        self.refresh_reminders()   # para que "próxima ..." esté al día
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def hide_settings(self):
        if self.home:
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
        if self.cfg["sound"]:
            play_sound("soft")

    def show_popup(self, cls, *args, **kwargs):
        """Muestra el pop-up en todos los monitores; devuelve el del principal."""
        return on_every_monitor(self.root, lambda area, _primary: cls(
            self.root, self.cfg["position"], *args, area=area, **kwargs))

    def replace_popup(self, popup):
        """Solo un pop-up a la vez."""
        old, self.popup = self.popup, None
        if old is not None and not old.closed:
            old.close()
        self.popup = popup

    def show_blink(self):
        if self.busy or self.reminder_open():   # no tapar tu recordatorio
            return
        self.beep()
        self.replace_popup(self.show_popup(BlinkPopup))

    def show_break(self):
        if self.busy:
            return
        play_sound("alert")   # esta siempre suena: es la importante
        self.replace_popup(None)
        self.busy = True
        on_every_monitor(self.root, lambda area, primary: BreakOverlay(
            self.root, self.cfg["break_length"] * 60,
            can_postpone=not self.postponed,
            on_done=self.break_finished, on_postpone=self.break_postponed,
            area=area, primary=primary))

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
        self.popup = self.show_popup(BreathePopup, self.cfg["breath_cycles"],
                                     self.break_done)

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
                if not self.reminder_open():   # si no, espera a que respondas
                    self.reset_breathe()
                    self.show_breathe()
            elif self.blink_left <= 0:
                self.reset_blink()
                self.show_blink()
            elif 29 < self.break_left <= 30 and not self.reminder_open():
                self.replace_popup(self.show_popup(   # aviso previo
                    MessagePopup, "Pausa en 30 segundos",
                    "Termina lo que estás haciendo"))
        # Tus recordatorios siguen aunque pongas en pausa los de los ojos
        self.check_reminders()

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
            # Windows corta el texto del icono a 127 letras
            self.icon.title = (tooltip + self.next_reminder_text())[:127]

        self.root.after(1000, self.tick)

    def quit(self):
        if self.icon:
            self.icon.stop()
        self.root.destroy()


def enable_dpi_awareness():
    """Windows: texto nítido en pantallas con escalado."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def main():
    enable_dpi_awareness()
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
