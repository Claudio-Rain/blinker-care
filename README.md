# Blinker Care 👁️

App de escritorio para **Windows y Mac** que cuida tus ojos mientras trabajas en el computador.

Cada cierto tiempo te recuerda:

| Recordatorio | Por defecto | Cómo se ve |
|---|---|---|
| **Parpadear** | cada 2 min | Pop-up pequeño a la derecha con un ojo que parpadea: "2 o 3 veces, con calma" |
| **Pararte y mirar lejos** | cada 20 min, 2 min de pausa | Pausa a **pantalla completa** con cuenta atrás: levántate, mira algo a más de 6 m, muévete |
| **Respirar** | cada 30 min | Pop-up pequeño con un círculo que guía inhalar / mantener / exhalar |

La pausa para pararte avisa 30 segundos antes, se puede posponer 5 minutos **una sola vez**,
y tiene un "Saltar esta vez" para emergencias.

### Mis recordatorios

Además puedes anotar tus propios recordatorios (gotas, pastillas, agua, lo que sea) en
**Ajustes → Mis recordatorios → + Añadir**:
- Nombre, una nota (ej: "1 gota en cada ojo") y un icono.
- **Cada X horas** o **una vez al día** a una hora fija.
- **Durante X días** (0 = siempre); al terminar quedan marcados como "terminado".

El aviso se queda en pantalla hasta que pulses **Hecho** (el siguiente se cuenta desde ahí)
o **En 10 min**. Siguen funcionando aunque pongas en pausa los avisos de los ojos.

Todo se configura en **Ajustes**, incluida la opción **"Abrir al encender el computador"**:
- **Windows:** clic derecho en el icono del ojo junto al reloj → Ajustes.
- **Mac:** clic en el icono de la app en el Dock (o `Cmd + ,`).

## Recomendaciones en las que se basa

- **Regla 20-20-20:** cada 20 minutos, mirar algo a ~6 metros (20 pies) durante al menos 20 segundos.
- **Pausas activas:** cada 20–30 minutos sentado, levantarse y moverse 1–2 minutos.
- **Parpadeo:** lo normal son 15–20 parpadeos por minuto; frente a una pantalla baja a 5–7.
  Parpadear de forma completa y con calma ayuda a hidratar el ojo.

## Descargar

Ve a **[Releases](https://github.com/Claudio-Rain/blinker-care/releases/latest)** y descarga el archivo de tu sistema.

### Windows
1. Descarga **`BlinkerCare-windows.exe`** y haz doble clic.
2. Si aparece **"Windows protegió su PC"** (la app no está firmada): **Más información → Ejecutar de todas formas**.

Ajustes guardados en `%APPDATA%\BlinkerCare\config.json`.

### Mac (chip Apple: M1, M2, M3, M4)
1. Descarga **`BlinkerCare-mac.zip`**, descomprímelo y arrastra **BlinkerCare** a **Aplicaciones**.
2. Ábrela. Como no está firmada por Apple, macOS dirá que *no se pudo verificar*: pulsa **Listo**.
3. Ve a **Ajustes del Sistema → Privacidad y seguridad**, baja hasta *"Se bloqueó BlinkerCare"*
   y pulsa **Abrir igualmente**. Solo hace falta la primera vez.

   (Alternativa desde la Terminal: `xattr -cr /Applications/BlinkerCare.app`)

Ajustes guardados en `~/Library/Application Support/BlinkerCare/config.json`.

## Ejecutar desde el código

Requisitos: Python 3.9 o superior (con Tkinter).

```bash
pip install -r requirements.txt
python blinker_care.py
```

En Windows también puedes hacer doble clic en **`Iniciar Blinker Care.bat`** (sin ventana de consola).
En este modo los ajustes se guardan en `config.json`, en la misma carpeta.

## Desarrollo

- **Prueba rápida:** `python tests/smoke_test.py` abre la app ~35 s, muestra cada recordatorio
  (incluida la pausa a pantalla completa) y se cierra sola.
- **Crear el .exe en Windows:** doble clic en `build.bat` → `dist\BlinkerCare.exe`.
- **Publicar una versión:** GitHub Actions ([build.yml](.github/workflows/build.yml)) prueba y construye
  la app en Windows y Mac. Al subir una etiqueta (`git tag v1.3.0 && git push --tags`) la publica en
  Releases con las notas de `release-notes/<etiqueta>.md`.
