# Blinker Care 👁️

App de escritorio para Windows que cuida tus ojos mientras trabajas en el computador.

Vive en un icono junto al reloj de Windows y, cada cierto tiempo, te recuerda:

| Recordatorio | Por defecto | Cómo se ve |
|---|---|---|
| **Parpadear** | cada 2 min | Pop-up pequeño a la derecha con un ojo que parpadea: "2 o 3 veces, con calma" |
| **Pararte y mirar lejos** | cada 20 min, 2 min de pausa | Pausa a **pantalla completa** con cuenta atrás: levántate, mira algo a más de 6 m, muévete |
| **Respirar** | cada 30 min | Pop-up pequeño con un círculo que guía inhalar / mantener / exhalar |

La pausa para pararte avisa 30 segundos antes, se puede posponer 5 minutos **una sola vez**,
y tiene un "Saltar esta vez" para emergencias.

Todo se configura en **Ajustes** (clic derecho en el icono del ojo → Ajustes),
incluida la opción **"Abrir al encender el PC"** para que arranque sola con Windows.

## Recomendaciones en las que se basa

- **Regla 20-20-20:** cada 20 minutos, mirar algo a ~6 metros (20 pies) durante al menos 20 segundos.
- **Pausas activas:** cada 20–30 minutos sentado, levantarse y moverse 1–2 minutos.
- **Parpadeo:** lo normal son 15–20 parpadeos por minuto; frente a una pantalla baja a 5–7.
  Parpadear de forma completa y con calma ayuda a hidratar el ojo.

## Descargar (sin instalar nada)

1. Ve a **[Releases](https://github.com/Claudio-Rain/blinker-care/releases/latest)** y descarga **`BlinkerCare.exe`**.
2. Haz doble clic para abrirla. Busca el icono del ojo junto al reloj.

> **Windows puede mostrar "Windows protegió su PC"** porque la app no está firmada
> (firmarla cuesta dinero). Haz clic en **"Más información" → "Ejecutar de todas formas"**.

Tus ajustes se guardan en `%APPDATA%\BlinkerCare\config.json`.

## Ejecutar desde el código

Requisitos: Windows y Python 3.9 o superior.

```bash
pip install -r requirements.txt
python blinker_care.py
```

O haz doble clic en **`Iniciar Blinker Care.bat`** para abrirla sin ventana de consola.
En este modo los ajustes se guardan en `config.json`, en la misma carpeta.

## Crear el .exe

Haz doble clic en **`build.bat`**. El resultado queda en `dist\BlinkerCare.exe`.
