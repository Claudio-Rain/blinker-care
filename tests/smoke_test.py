"""
Prueba rápida: abre la app ~38 segundos, muestra cada recordatorio y se cierra sola.
Sale con código 1 si algo falla.

Uso:
    python tests/smoke_test.py                       # solo probar
    python tests/smoke_test.py --screenshots carpeta # y guardar capturas

¡Ojo! Abre ventanas de verdad (incluida la pausa a pantalla completa).
GitHub Actions la corre en Windows y Mac en cada versión.
"""
import os
import datetime
import subprocess
import sys
import tempfile
import time
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import blinker_care as bc  # noqa: E402


def main():
    shots = None
    if "--screenshots" in sys.argv:
        shots = sys.argv[sys.argv.index("--screenshots") + 1]
        os.makedirs(shots, exist_ok=True)

    bc.CONFIG_PATH = os.path.join(tempfile.mkdtemp(), "config.json")  # 1ª vez
    errors = []

    bc.enable_dpi_awareness()
    root = tk.Tk()
    root.report_callback_exception = lambda *a: errors.append(repr(a[1]))
    app = bc.App(root)
    app.cfg["breath_cycles"] = 1    # 13,5 s
    app.cfg["break_length"] = 0.2   # 12 s

    # Recordatorios de ejemplo (el primero toca a los 4 s)
    later = time.time() + 3600
    app.cfg["reminders"] = [
        dict(bc.REMINDER_DEFAULTS, id="t1", name="Gotas para los ojos",
             note="1 gota en cada ojo", icon="gota", hours=4.0, next=later,
             until=(datetime.date.today() + datetime.timedelta(days=13)).isoformat()),
        dict(bc.REMINDER_DEFAULTS, id="t2", name="Vitamina", note="Con el desayuno",
             icon="pastilla", mode="diario", time="09:00",
             next=bc.next_at((9, 0), time.time())),
        dict(bc.REMINDER_DEFAULTS, id="t3", name="Tomar agua", icon="agua",
             hours=1.0, next=later),
    ]
    app.refresh_reminders()
    app.show_settings()

    def child(cls):
        found = [w for w in root.winfo_children() if isinstance(w, cls)]
        return found[0] if found else None

    def open_editor():
        app.edit_reminder(app.cfg["reminders"][0])

    def close_editor():
        e = child(bc.ReminderEditor)
        if e is None:
            errors.append("el editor de recordatorios no se abrió")
        else:
            e.save()   # guardar sin cambios no debe fallar
        if child(bc.ReminderEditor) is not None:
            errors.append("el editor no se cerró al guardar: "
                          + e.error_lbl.cget("text"))

    def make_due():
        app.cfg["reminders"][0]["next"] = time.time() - 1

    def answer_reminder():
        if not isinstance(app.popup, bc.ReminderPopup) or app.popup.closed:
            errors.append("el recordatorio no apareció")
            return
        app.popup.done_btn.invoke()
        nxt = app.cfg["reminders"][0]["next"] - time.time()
        if not 3.9 * 3600 < nxt <= 4 * 3600:
            errors.append(f"después de 'Hecho' no quedó en 4 h: {nxt}")

    def shot(name):
        if not shots:
            return
        root.update()
        path = os.path.join(shots, f"{name}.png")
        try:
            if bc.IS_MAC:
                subprocess.run(["screencapture", "-x", path], check=True, timeout=20)
            else:
                from PIL import ImageGrab
                ImageGrab.grab(all_screens=True).save(path)
            print("captura:", path)
        except Exception as e:   # las capturas no son parte de la prueba
            print("no se pudo capturar", name, e)

    def overlay():
        found = [w for w in root.winfo_children() if isinstance(w, bc.BreakOverlay)]
        return found[0] if found else None

    def check_break_done():
        o = overlay()
        if o is None:
            errors.append("la pausa a pantalla completa no apareció")
            return
        if not o.finished:
            errors.append("la pausa no terminó su cuenta atrás")
        o.done_btn.invoke()

    def finish():
        if app.busy:
            errors.append("la app quedó 'ocupada' después de la pausa")
        if overlay() is not None:
            errors.append("la pausa sigue abierta")
        app.quit()

    root.after(500, open_editor)
    root.after(1500, lambda: shot("1-ajustes-y-editor"))
    root.after(1800, close_editor)
    root.after(2000, app.show_blink)
    root.after(3000, lambda: shot("2-parpadeo"))
    root.after(3200, make_due)
    root.after(5500, lambda: shot("3-recordatorio"))
    root.after(6000, answer_reminder)
    root.after(7000, app.show_breathe)
    root.after(10000, lambda: shot("4-respiracion"))
    root.after(22500, app.show_break)
    root.after(26000, lambda: shot("5-pausa"))
    root.after(36000, lambda: shot("6-pausa-terminada"))
    root.after(36500, check_break_done)
    root.after(37500, finish)
    root.after(60000, lambda: (errors.append("tiempo agotado"), root.destroy()))
    root.mainloop()

    print("errores:", errors or "ninguno")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
