"""
Prueba rápida: abre la app ~35 segundos, muestra cada recordatorio y se cierra sola.
Sale con código 1 si algo falla.

Uso:
    python tests/smoke_test.py                       # solo probar
    python tests/smoke_test.py --screenshots carpeta # y guardar capturas

¡Ojo! Abre ventanas de verdad (incluida la pausa a pantalla completa).
GitHub Actions la corre en Windows y Mac en cada versión.
"""
import os
import subprocess
import sys
import tempfile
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
    bc.setup_root(root)
    root.report_callback_exception = lambda *a: errors.append(repr(a[1]))
    app = bc.App(root)
    app.cfg["breath_cycles"] = 1    # 13,5 s
    app.cfg["break_length"] = 0.2   # 12 s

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

    root.after(1500, lambda: shot("1-ajustes-y-inicio"))
    root.after(2000, app.show_blink)
    root.after(3500, lambda: shot("2-parpadeo"))
    root.after(6500, app.show_breathe)
    root.after(9500, lambda: shot("3-respiracion"))
    root.after(21500, app.show_break)
    root.after(25000, lambda: shot("4-pausa"))
    root.after(35000, lambda: shot("5-pausa-terminada"))
    root.after(35500, check_break_done)
    root.after(36500, finish)
    root.after(60000, lambda: (errors.append("tiempo agotado"), root.destroy()))
    root.mainloop()

    print("errores:", errors or "ninguno")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
