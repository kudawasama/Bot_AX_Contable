"""Tokens de diseño de la UI Pro del Bot AX Contable.

Centraliza la identidad visual (paletas, tipografías, radios y espaciados) para
que ninguna vista escriba colores literales: cambiar un token aquí cambia toda la
aplicación de forma coherente.

Se exponen dos paletas (``DARK`` y ``LIGHT``) con las mismas claves, de modo que
el conmutador de tema solo tiene que intercambiar el diccionario activo.
"""

from __future__ import annotations

import tkinter.font as tkfont
from typing import Dict, List, Tuple

# ---------------------------------------------------------------------------
# Paletas
# ---------------------------------------------------------------------------

DARK: Dict[str, str] = {
    "bg":          "#0A0D14",   # Fondo de la ventana
    "surface":     "#111621",   # Superficie base (tarjetas)
    "surface_alt": "#161C29",   # Superficie elevada (filas, inputs)
    "surface_hi":  "#1D2534",   # Hover de superficie
    "border":      "#232C3D",   # Bordes sutiles
    "border_soft": "#1A2130",   # Separadores internos
    "accent":      "#4C8DFF",   # Azul de marca
    "accent_soft": "#1E3A6B",   # Azul apagado (fondos de acento)
    "violet":      "#8B5CF6",   # Acento secundario
    "green":       "#34D399",   # Éxito
    "green_soft":  "#0F3D2E",
    "red":         "#F87171",   # Error
    "red_soft":    "#3D1620",
    "amber":       "#FBBF24",   # Advertencia / pausa
    "amber_soft":  "#3D2E10",
    "text":        "#E9EEF7",   # Texto principal
    "subtext":     "#9AA8BF",   # Texto secundario
    "muted":       "#5B6A82",   # Texto deshabilitado
    "on_accent":   "#04101F",   # Texto sobre botón de acento
    "shadow":      "#070A10",   # Sombra / profundidad
}

LIGHT: Dict[str, str] = {
    "bg":          "#F4F6FB",
    "surface":     "#FFFFFF",
    "surface_alt": "#F7F9FD",
    "surface_hi":  "#EDF1F9",
    "border":      "#DCE3F0",
    "border_soft": "#EAEFF7",
    "accent":      "#2563EB",
    "accent_soft": "#DCE7FD",
    "violet":      "#7C3AED",
    "green":       "#0E9F6E",
    "green_soft":  "#DCF5EA",
    "red":         "#DC2626",
    "red_soft":    "#FBE0E0",
    "amber":       "#B45309",
    "amber_soft":  "#FCEFD5",
    "text":        "#0F172A",
    "subtext":     "#5A6B85",
    "muted":       "#93A2B8",
    "on_accent":   "#FFFFFF",
    "shadow":      "#E4E9F2",
}

PALETTES: Dict[str, Dict[str, str]] = {"dark": DARK, "light": LIGHT}

# ---------------------------------------------------------------------------
# Geometría y ritmo (misma escala para toda la app: 4 px)
# ---------------------------------------------------------------------------

RADIUS = {"xs": 6, "sm": 8, "md": 12, "lg": 16, "xl": 22, "pill": 999}
SPACE = {"xs": 4, "sm": 8, "md": 12, "lg": 18, "xl": 26, "xxl": 34}

# Ventana: tamaño ideal y mínimo. El tamaño real se recorta al área útil del
# monitor (ver ``BotAXProApp._center``) para que nunca quede parte fuera de
# pantalla en portátiles de 1366x768 con barra de tareas.
WINDOW = {"w": 1300, "h": 730, "min_w": 1024, "min_h": 620, "sidebar": 232}

#: Margen reservado al monitor (barra de tareas, bordes y título).
SAFE_MARGIN = {"x": 60, "y": 90}

# ---------------------------------------------------------------------------
# Tipografía — familias resueltas en tiempo de ejecución
# ---------------------------------------------------------------------------

#: Orden de preferencia de familias por rol; se usa la primera instalada.
FAMILY_PREF: Dict[str, List[str]] = {
    "display": ["Segoe UI Variable Display", "Segoe UI Semibold", "Segoe UI", "Helvetica"],
    "ui":      ["Segoe UI", "Segoe UI Variable Text", "Helvetica"],
    "mono":    ["Cascadia Code", "Consolas", "Courier New"],
}

#: Escala tipográfica (rol → tamaño en puntos).
TYPE_SCALE: Dict[str, int] = {
    "hero":   26,
    "h1":     18,
    "h2":     14,
    "h3":     12,
    "body":   11,
    "small":  10,
    "tiny":   9,
    "metric": 28,
    "clock":  17,
}


def resolve_families(root) -> Dict[str, str]:
    """Resuelve las familias tipográficas realmente instaladas en el sistema.

    Args:
        root: Ventana Tk/CTk ya creada (necesaria para consultar las fuentes).

    Returns:
        Dict[str, str]: Mapa ``rol → familia`` con la primera preferencia
        disponible; si ninguna existe se cae a la última de la lista.
    """
    try:
        disponibles = set(tkfont.families(root))
    except Exception:
        disponibles = set()

    resueltas: Dict[str, str] = {}
    for rol, candidatas in FAMILY_PREF.items():
        elegida = next((f for f in candidatas if f in disponibles), candidatas[-1])
        resueltas[rol] = elegida
    return resueltas


def mix(color_a: str, color_b: str, ratio: float) -> str:
    """Interpola dos colores hexadecimales (``#rrggbb``).

    Args:
        color_a (str): Color inicial.
        color_b (str): Color final.
        ratio (float): Proporción de ``color_b`` (0.0 → ``color_a``, 1.0 → ``color_b``).

    Returns:
        str: Color interpolado en formato ``#rrggbb``.
    """
    ratio = max(0.0, min(1.0, ratio))
    a = tuple(int(color_a[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(color_b[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(int(x + (y - x) * ratio) for x, y in zip(a, b))


def shade(color: str, ratio: float) -> str:
    """Aclara (``ratio > 0``) u oscurece (``ratio < 0``) un color.

    Args:
        color (str): Color base ``#rrggbb``.
        ratio (float): Intensidad del ajuste, entre -1.0 y 1.0.

    Returns:
        str: Color ajustado.
    """
    destino = "#ffffff" if ratio >= 0 else "#000000"
    return mix(color, destino, abs(ratio))


def fit_to_screen(
    w: int, h: int, screen_w: int, screen_h: int
) -> Tuple[int, int, int, int]:
    """Calcula el rectángulo final de la ventana dentro del monitor.

    Recorta el tamaño al área útil (descontando ``SAFE_MARGIN``) y centra la
    ventana. En pantallas pequeñas (1366x768) evita que queden controles fuera
    de la vista.

    Args:
        w (int): Ancho deseado.
        h (int): Alto deseado.
        screen_w (int): Ancho del monitor en píxeles.
        screen_h (int): Alto del monitor en píxeles.

    Returns:
        Tuple[int, int, int, int]: ``(ancho, alto, x, y)``.
    """
    ancho = max(min(w, screen_w - SAFE_MARGIN["x"]), 480)
    alto = max(min(h, screen_h - SAFE_MARGIN["y"]), 400)
    x = max((screen_w - ancho) // 2, 0)
    y = max((screen_h - alto) // 3, 0)
    return ancho, alto, x, y


def parse_hex(color: str) -> Tuple[int, int, int]:
    """Convierte un color ``#rrggbb`` en su tupla ``(r, g, b)``.

    Args:
        color (str): Color hexadecimal.

    Returns:
        Tuple[int, int, int]: Componentes RGB.
    """
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]
