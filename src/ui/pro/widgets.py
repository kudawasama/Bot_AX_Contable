"""Componentes visuales reutilizables de la UI Pro.

Cada widget es autocontenido: recibe su ``Skin`` (paleta + tipografías resueltas)
y no conoce el estado del motor ni la lógica del bot. La ventana principal
(``app``) los compone y los alimenta.

Convención: al cambiar de tema la ventana se reconstruye por completo, por lo que
ningún widget necesita implementar re-estilizado en caliente.
"""

from __future__ import annotations

import tkinter as tk
from collections import deque
from datetime import datetime
from typing import Any, Callable, Deque, Dict, List, Optional, Sequence, Tuple

import customtkinter as ctk

from src.ui.pro import theme as T

# ---------------------------------------------------------------------------
# Skin (paleta + tipografías)
# ---------------------------------------------------------------------------


class Skin:
    """Contenedor inmutable de los tokens visuales activos.

    Attributes:
        name (str): ``"dark"`` o ``"light"``.
        pal (Dict[str, str]): Paleta de colores activa.
        fams (Dict[str, str]): Familias tipográficas resueltas por rol.
    """

    def __init__(self, name: str, fams: Dict[str, str]) -> None:
        """Inicializa la skin.

        Args:
            name (str): Nombre de la paleta (``dark``/``light``).
            fams (Dict[str, str]): Familias tipográficas resueltas.
        """
        self.name: str = name
        self.pal: Dict[str, str] = T.PALETTES[name]
        self.fams: Dict[str, str] = fams
        self._cache: Dict[Tuple[str, str], ctk.CTkFont] = {}

    @property
    def dark(self) -> bool:
        """bool: ``True`` si la paleta activa es oscura."""
        return self.name == "dark"

    def c(self, key: str) -> str:
        """Devuelve un color de la paleta activa.

        Args:
            key (str): Clave de color (``bg``, ``surface``, ``accent``…).

        Returns:
            str: Color hexadecimal.
        """
        return self.pal[key]

    def font(self, role: str, weight: str = "normal") -> ctk.CTkFont:
        """Crea (o reutiliza) una fuente de la escala tipográfica.

        Args:
            role (str): Rol de tamaño (``h1``, ``body``, ``metric``…).
            weight (str): ``normal``, ``bold`` o ``semibold``.

        Returns:
            ctk.CTkFont: Fuente lista para usar en cualquier widget.
        """
        key = (role, weight)
        if key not in self._cache:
            famil = "mono" if role in ("mono", "monob") else ("display" if role.startswith(("h", "hero", "metric")) else "ui")
            self._cache[key] = ctk.CTkFont(
                family=self.fams[famil],
                size=T.TYPE_SCALE[role if role in T.TYPE_SCALE else "body"],
                weight=weight,
            )
        return self._cache[key]

    def mono(self, size: int = 10, weight: str = "normal") -> ctk.CTkFont:
        """Fuente monoespaciada a medida (consola y métricas numéricas).

        Args:
            size (int): Tamaño en puntos.
            weight (str): Grosor de la fuente.

        Returns:
            ctk.CTkFont: Fuente monoespaciada.
        """
        key = (f"mono@{size}", weight)
        if key not in self._cache:
            self._cache[key] = ctk.CTkFont(family=self.fams["mono"], size=size, weight=weight)
        return self._cache[key]


def ease_out(t: float) -> float:
    """Curva de aceleración estándar (ease-out cúbica) para animaciones.

    Args:
        t (float): Progreso normalizado 0.0–1.0.

    Returns:
        float: Progreso suavizado.
    """
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


# ---------------------------------------------------------------------------
# Contenedores
# ---------------------------------------------------------------------------


class Card(ctk.CTkFrame):
    """Tarjeta de superficie con grosor de borde sutil y cuerpo interior."""

    def __init__(
        self,
        master: Any,
        skin: Skin,
        title: str = "",
        subtitle: str = "",
        accent: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Construye la tarjeta.

        Args:
            master: Widget contenedor.
            skin (Skin): Tokens visuales activos.
            title (str): Título de la sección (opcional).
            subtitle (str): Texto auxiliar bajo el título (opcional).
            accent (Optional[str]): Color del punto indicador del título.
            **kwargs: Argumentos extra para ``CTkFrame``.
        """
        kwargs.setdefault("fg_color", skin.c("surface"))
        kwargs.setdefault("corner_radius", T.RADIUS["lg"])
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("border_color", skin.c("border_soft"))
        super().__init__(master, **kwargs)
        self.skin = skin

        self.header: Optional[ctk.CTkFrame] = None
        self.actions: Optional[ctk.CTkFrame] = None
        if title:
            self.header = ctk.CTkFrame(self, fg_color="transparent")
            self.header.pack(fill="x", padx=T.SPACE["lg"], pady=(T.SPACE["md"], T.SPACE["xs"]))

            if accent:
                dot = ctk.CTkFrame(self.header, fg_color=accent, width=8, height=8, corner_radius=4)
                dot.pack(side="left", padx=(0, T.SPACE["sm"]))
                dot.pack_propagate(False)

            ctk.CTkLabel(
                self.header, text=title, font=skin.font("h3", "bold"), text_color=skin.c("text"), anchor="w"
            ).pack(side="left")

            if subtitle:
                ctk.CTkLabel(
                    self.header, text=subtitle, font=skin.font("tiny"), text_color=skin.c("muted"), anchor="w"
                ).pack(side="left", padx=(T.SPACE["sm"], 0))

            # CTkFrame pide 200x200 por defecto: sin hijos forzaría una cabecera
            # gigante. Un tamaño mínimo hace que crezca solo si se añaden botones.
            self.actions = ctk.CTkFrame(self.header, fg_color="transparent", width=1, height=1)
            self.actions.pack(side="right")

        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=T.SPACE["lg"], pady=(0, T.SPACE["md"]))


class KpiCard(ctk.CTkFrame):
    """Tarjeta de métrica con valor animado, subtítulo y barra de acento."""

    def __init__(
        self,
        master: Any,
        skin: Skin,
        label: str,
        color: str,
        suffix: str = "",
        hint: str = "",
    ) -> None:
        """Construye la métrica.

        Args:
            master: Widget contenedor.
            skin (Skin): Tokens visuales.
            label (str): Nombre de la métrica.
            color (str): Color de acento (hex).
            suffix (str): Sufijo del valor (``%``).
            hint (str): Texto auxiliar inferior.
        """
        super().__init__(
            master, fg_color=skin.c("surface"), corner_radius=T.RADIUS["lg"],
            border_width=1, border_color=skin.c("border_soft"),
        )
        self.skin = skin
        self._suffix = suffix
        self._value = 0.0
        self._target = 0.0

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=T.SPACE["lg"], pady=(T.SPACE["md"], 0))

        ctk.CTkLabel(top, text=label.upper(), font=skin.font("tiny", "bold"), text_color=skin.c("muted")).pack(side="left")
        chip = ctk.CTkFrame(top, fg_color=color, width=26, height=3, corner_radius=2)
        chip.pack(side="right", pady=(6, 0))

        self.lbl = ctk.CTkLabel(self, text="0", font=skin.font("metric", "bold"), text_color=color, anchor="w")
        self.lbl.pack(fill="x", padx=T.SPACE["lg"], pady=(T.SPACE["xs"], 0))

        self.lbl_hint = ctk.CTkLabel(
            self, text=hint, font=skin.font("tiny"), text_color=skin.c("subtext"), anchor="w"
        )
        self.lbl_hint.pack(fill="x", padx=T.SPACE["lg"], pady=(0, T.SPACE["md"]))

    def set_value(self, value: float, animate: bool = True) -> None:
        """Fija el valor objetivo de la métrica.

        Args:
            value (float): Nuevo valor.
            animate (bool): Si ``True`` interpola desde el valor actual.
        """
        self._target = float(value)
        if not animate:
            self._value = self._target
            self._render()

    def set_hint(self, text: str) -> None:
        """Actualiza el texto auxiliar inferior.

        Args:
            text (str): Nuevo texto.
        """
        self.lbl_hint.configure(text=text)

    def tick(self) -> None:
        """Avanza la animación del valor (invocado por el bucle de la ventana)."""
        if abs(self._target - self._value) < 0.01:
            return
        self._value += (self._target - self._value) * 0.22
        if abs(self._target - self._value) < 0.02:
            self._value = self._target
        self._render()

    def _render(self) -> None:
        """Refresca la etiqueta con el valor formateado."""
        if self._suffix == "%":
            texto = f"{self._value:.1f}%"
        elif self._suffix == "s":
            texto = f"{self._value:.0f}s"
        else:
            texto = f"{int(round(self._value))}"
        try:
            self.lbl.configure(text=f"{texto}{self._suffix if self._suffix not in ('%', 's') else ''}")
        except tk.TclError:
            pass


# ---------------------------------------------------------------------------
# Indicador de estado animado
# ---------------------------------------------------------------------------


class StatusOrb(ctk.CTkCanvas):
    """Orbe de estado con anillo pulsante, dibujado en un canvas.

    Estados soportados: ``idle``, ``running``, ``paused``, ``error``.
    """

    _COLOR_KEY: Dict[str, str] = {
        "idle": "muted",
        "running": "green",
        "paused": "amber",
        "error": "red",
    }

    def __init__(self, master: Any, skin: Skin, size: int = 14, bg: Optional[str] = None) -> None:
        """Crea el orbe.

        Args:
            master: Widget contenedor.
            skin (Skin): Tokens visuales.
            size (int): Diámetro del núcleo en píxeles.
            bg (Optional[str]): Color de fondo del canvas (por defecto el del padre).
        """
        fondo = bg or skin.c("surface")
        super().__init__(master, width=size * 2, height=size * 2, bg=fondo, highlightthickness=0, bd=0)
        self.skin = skin
        self.size = size
        self.state = "idle"
        self._phase = 0.0
        self._ring = self.create_oval(0, 0, 0, 0, outline="", fill="")
        self._core = self.create_oval(0, 0, 0, 0, outline="", fill=skin.c("muted"))
        self._layout()

    def set_state(self, state: str) -> None:
        """Cambia el estado representado y reinicia la fase de pulso.

        Args:
            state (str): ``idle``, ``running``, ``paused`` o ``error``.
        """
        if state == self.state:
            return
        self.state = state
        self._phase = 0.0
        try:
            self.itemconfig(self._core, fill=self.skin.c(self._COLOR_KEY.get(state, "muted")))
        except tk.TclError:
            pass

    def tick(self) -> None:
        """Avanza la animación de pulso (solo late en ``running``)."""
        try:
            if self.state != "running":
                self.itemconfig(self._ring, fill="")
                return
            self._phase = (self._phase + 0.09) % 1.0
            escala = 1.0 + 0.55 * ease_out(self._phase)
            opacidad = 1.0 - self._phase
            color = T.mix(self.skin.c("surface"), self.skin.c("green"), 0.12 + 0.55 * opacidad)
            r = self.size / 2 * escala
            cx = cy = self.size
            self.coords(self._ring, cx - r, cy - r, cx + r, cy + r)
            self.itemconfig(self._ring, fill=color)
        except tk.TclError:
            pass

    def _layout(self) -> None:
        """Reubica núcleo y anillo en el centro del canvas."""
        d = self.size
        self.coords(self._ring, d / 2, d / 2, d * 1.5, d * 1.5)
        self.coords(self._core, d * 0.55, d * 0.55, d * 1.45, d * 1.45)


# ---------------------------------------------------------------------------
# Gráfico de actividad
# ---------------------------------------------------------------------------


class ActivityChart(ctk.CTkCanvas):
    """Gráfico de línea de la tasa de éxito por tramos de resultados.

    Cada ``bucket`` resultados completan un punto; la altura representa el
    porcentaje de éxitos (0–100 %). Se dibuja el área bajo la curva con el color
    de acento y la última muestra con un punto resaltado, de modo que el gráfico
    se mueve y comunica algo real (no barras de altura constante).
    """

    def __init__(
        self,
        master: Any,
        skin: Skin,
        max_points: int = 80,
        bucket: int = 3,
        bg: Optional[str] = None,
    ) -> None:
        """Crea el gráfico.

        Args:
            master: Widget contenedor.
            skin (Skin): Tokens visuales.
            max_points (int): Máximo de muestras visibles.
            bucket (int): Resultados necesarios para producir una muestra.
            bg (Optional[str]): Color de fondo del canvas.
        """
        fondo = bg or skin.c("surface")
        super().__init__(master, bg=fondo, highlightthickness=0, bd=0, height=140)
        self.skin = skin
        self.bucket = max(1, bucket)
        self.points: Deque[float] = deque(maxlen=max_points)
        self._ok = 0
        self._err = 0
        self.bind("<Configure>", lambda e: self.redraw())

    def push(self, ok: int = 0, err: int = 0) -> None:
        """Acumula resultados y genera una muestra al completar el tramo.

        Args:
            ok (int): Éxitos a sumar.
            err (int): Errores a sumar.
        """
        self._ok += max(ok, 0)
        self._err += max(err, 0)
        total = self._ok + self._err
        if total >= self.bucket:
            self.points.append(self._ok * 100.0 / total)
            self._ok = self._err = 0
            self.redraw()

    def seed(self, eventos: Sequence[str]) -> None:
        """Reconstruye las muestras a partir de una secuencia de niveles.

        Args:
            eventos (Sequence[str]): Niveles (``ok``/``err``) del histórico.
        """
        self.points.clear()
        self._ok = self._err = 0
        for nivel in eventos:
            if nivel == "ok":
                self._ok += 1
            elif nivel == "err":
                self._err += 1
            total = self._ok + self._err
            if total >= self.bucket:
                self.points.append(self._ok * 100.0 / total)
                self._ok = self._err = 0
        self.redraw()

    def reset(self) -> None:
        """Vacía el histórico y repinta."""
        self.points.clear()
        self._ok = self._err = 0
        self.redraw()

    def redraw(self) -> None:
        """Repinta rejilla, área, curva y última muestra."""
        try:
            self.delete("all")
            w = (self.winfo_width() or 400) - 8
            h = self.winfo_height() or 140
            if w < 20 or h < 20:
                return

            margen_inf = 20
            base_y = h - margen_inf
            top_y = 10
            alto = base_y - top_y

            # Rejilla con etiquetas de porcentaje
            for pct in (100, 50, 0):
                y = top_y + alto * (1 - pct / 100.0)
                self.create_line(0, y, w, y, fill=self.skin.c("border_soft"), dash=(2, 6))
                self.create_text(
                    4, y - 7, text=f"{pct}%", anchor="w",
                    fill=self.skin.c("muted"), font=(self.skin.fams["ui"], 8),
                )

            datos = list(self.points)
            if not datos:
                self.create_text(
                    w / 2, h / 2 - 6, text="Sin actividad todavía",
                    fill=self.skin.c("muted"), font=(self.skin.fams["ui"], 10),
                )
                return

            paso = w / max(len(datos) - 1, 1) if len(datos) > 1 else w
            coords: List[float] = []
            for i, pct in enumerate(datos):
                x = i * paso if len(datos) > 1 else w / 2
                y = top_y + alto * (1 - pct / 100.0)
                coords.extend([x, y])

            # Área bajo la curva (relleno suave) y línea principal
            if len(datos) > 1:
                area = [coords[0], base_y] + coords + [coords[-2], base_y]
                self.create_polygon(area, fill=T.mix(self.skin.c("surface"), self.skin.c("green"), 0.14), outline="")
                self.create_line(*coords, fill=self.skin.c("green"), width=2, smooth=True, splinesteps=18)
            else:
                self.create_line(coords[0], base_y, coords[0], coords[1], fill=self.skin.c("green"), width=2)

            # Última muestra resaltada
            xl, yl = coords[-2], coords[-1]
            self.create_oval(xl - 4, yl - 4, xl + 4, yl + 4, fill=self.skin.c("bg"), outline=self.skin.c("green"), width=2)
            self.create_text(
                min(max(xl, 24), w - 24), max(yl - 14, 8), text=f"{datos[-1]:.0f}%",
                fill=self.skin.c("green"), font=(self.skin.fams["ui"], 9, "bold"),
            )

            self.create_line(0, base_y, w, base_y, fill=self.skin.c("border"))
        except tk.TclError:
            pass


# ---------------------------------------------------------------------------
# Consola de log
# ---------------------------------------------------------------------------


class LogConsole(ctk.CTkFrame):
    """Consola de log de alto rendimiento con filtros, búsqueda y autoscroll."""

    MAX_LINES = 4000

    def __init__(self, master: Any, skin: Skin, height: int = 240, mono_size: int = 10) -> None:
        """Construye la consola.

        Args:
            master: Widget contenedor.
            skin (Skin): Tokens visuales.
            height (int): Alto inicial del área de texto en píxeles.
            mono_size (int): Tamaño de la fuente monoespaciada.
        """
        super().__init__(master, fg_color=skin.c("surface_alt"), corner_radius=T.RADIUS["md"])
        self.skin = skin
        self._lines: List[Tuple[str, str]] = []
        self._filter = "all"
        self._query = ""
        self.autoscroll = True
        self.mono_size = mono_size

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.text = tk.Text(
            self, bg=skin.c("surface_alt"), fg=skin.c("text"), font=(skin.fams["mono"], mono_size),
            bd=0, highlightthickness=0, padx=14, pady=10, wrap="word",
            insertbackground=skin.c("accent"), selectbackground=skin.c("accent_soft"),
            selectforeground=skin.c("text"), height=10, spacing1=1, spacing3=1,
        )
        self.text.grid(row=0, column=0, sticky="nsew", padx=(1, 0), pady=1)
        self.text.configure(state="disabled")

        self.scroll = ctk.CTkScrollbar(self, command=self.text.yview, width=12, fg_color="transparent")
        self.scroll.grid(row=0, column=1, sticky="ns", pady=4, padx=(0, 4))
        self.text.configure(yscrollcommand=self.scroll.set)

        self._tag_styles: Dict[str, Dict[str, str]] = {
            "ok":    {"foreground": skin.c("green")},
            "err":   {"foreground": skin.c("red")},
            "warn":  {"foreground": skin.c("amber")},
            "info":  {"foreground": skin.c("accent")},
            "time":  {"foreground": skin.c("muted")},
            "hit":   {"background": skin.c("accent_soft"), "foreground": skin.c("text")},
            "errsel": {"background": skin.c("red_soft"), "foreground": skin.c("red")},
        }
        for tag, estilo in self._tag_styles.items():
            self.text.tag_config(tag, **estilo)

        self.text.bind("<Button-3>", self._on_right_click)
        self._menu = tk.Menu(
            self, tearoff=0, bg=skin.c("surface"), fg=skin.c("text"),
            activebackground=skin.c("surface_hi"), activeforeground=skin.c("accent"),
            bd=0, font=(skin.fams["ui"], 10),
        )
        self._menu.add_command(label="Copiar selección", command=self._copy_selection)
        self._menu.add_command(label="Copiar todo el log", command=self._copy_all)
        self._menu.add_separator()
        self._menu.add_command(label="Limpiar consola", command=self.clear)

        try:
            self.text.configure(height=max(6, int(height / (mono_size * 1.9))))
        except Exception:
            pass

    # -- API pública -------------------------------------------------------

    @property
    def lines(self) -> List[Tuple[str, str]]:
        """List[Tuple[str, str]]: Copia del buffer interno ``(mensaje, tag)``."""
        return list(self._lines)

    def append(self, message: str, tag: str = "info") -> None:
        """Añade una línea al buffer y, si pasa el filtro, la pinta.

        Args:
            message (str): Texto de la traza.
            tag (str): Nivel visual (``ok``, ``err``, ``warn``, ``info``).
        """
        self._lines.append((message, tag))
        if len(self._lines) > self.MAX_LINES:
            del self._lines[: len(self._lines) - self.MAX_LINES]
        if self._passes_filter(message, tag):
            self._insert_line(message, tag)
        self._apply_highlight()

    def load(self, lineas: Sequence[Tuple[str, str]]) -> None:
        """Reemplaza el contenido completo de la consola.

        Args:
            lineas (Sequence[Tuple[str, str]]): Pares ``(mensaje, tag)``.
        """
        self._lines = list(lineas)
        self.render()

    def render(self) -> None:
        """Repinta todas las líneas desde el buffer aplicando el filtro activo."""
        self.text.configure(state="normal")
        self.text.delete("1.0", tk.END)
        self.text.configure(state="disabled")
        for mensaje, tag in self._lines:
            if self._passes_filter(mensaje, tag):
                self._insert_line(mensaje, tag)
        self._apply_highlight()

    def set_filter(self, nivel: str) -> None:
        """Aplica un filtro de nivel y repinta.

        Args:
            nivel (str): ``all``, ``ok``, ``err``, ``warn`` o ``info``.
        """
        self._filter = nivel
        self.render()

    def set_query(self, texto: str) -> None:
        """Aplica un filtro de búsqueda por subcadena (insensible a mayúsculas).

        Args:
            texto (str): Texto buscado.
        """
        self._query = texto or ""
        self.render()

    def clear(self) -> None:
        """Vacía el buffer y el widget."""
        self._lines.clear()
        self.text.configure(state="normal")
        self.text.delete("1.0", tk.END)
        self.text.configure(state="disabled")

    def highlight_errors(self) -> int:
        """Marca visualmente todas las líneas de error renderizadas.

        Returns:
            int: Cantidad de líneas de error resaltadas.
        """
        self.text.configure(state="normal")
        self.text.tag_remove("errsel", "1.0", tk.END)
        total = 0
        for ln, (mensaje, tag) in enumerate(self._lines, start=1):
            if tag == "err":
                self.text.tag_add("errsel", f"{ln}.0", f"{ln}.end")
                total += 1
        self.text.configure(state="disabled")
        return total

    def clear_errors(self) -> int:
        """Elimina del buffer todas las líneas de error.

        Returns:
            int: Cantidad de líneas eliminadas.
        """
        antes = len(self._lines)
        self._lines = [(m, t) for m, t in self._lines if t != "err"]
        eliminadas = antes - len(self._lines)
        self.render()
        return eliminadas

    # -- Internos ----------------------------------------------------------

    def _passes_filter(self, message: str, tag: str) -> bool:
        """Indica si una línea debe mostrarse con el filtro y la búsqueda activos.

        Args:
            message (str): Texto de la línea.
            tag (str): Nivel de la línea.

        Returns:
            bool: ``True`` si debe mostrarse.
        """
        if self._filter != "all" and tag != self._filter:
            return False
        if self._query and self._query.lower() not in message.lower():
            return False
        return True

    def _insert_line(self, message: str, tag: str) -> None:
        """Inserta una línea formateada al final de la consola.

        Args:
            message (str): Texto de la traza.
            tag (str): Nivel visual.
        """
        icono = {"ok": "  OK  ", "err": " ERR  ", "warn": " WARN ", "info": " INFO "}.get(tag, "      ")
        hora = datetime.now().strftime("%H:%M:%S")
        self.text.configure(state="normal")
        self.text.insert(tk.END, f"{hora} ", ("time",))
        self.text.insert(tk.END, icono, (tag,))
        self.text.insert(tk.END, f" {message}\n", (tag,))
        self.text.configure(state="disabled")
        if self.autoscroll:
            self.text.see(tk.END)

    def _apply_highlight(self) -> None:
        """Resalta las coincidencias de la búsqueda activa."""
        self.text.tag_remove("hit", "1.0", tk.END)
        if not self._query:
            return
        inicio = "1.0"
        while True:
            pos = self.text.search(self._query, inicio, tk.END, nocase=True)
            if not pos:
                break
            fin = f"{pos}+{len(self._query)}c"
            self.text.tag_add("hit", pos, fin)
            inicio = fin

    def _copy_selection(self) -> None:
        """Copia al portapapeles el texto seleccionado en la consola."""
        try:
            datos = self.text.get("sel.first", "sel.last")
            self.clipboard_clear()
            self.clipboard_append(datos)
        except tk.TclError:
            pass

    def _copy_all(self) -> None:
        """Copia todo el contenido visible de la consola al portapapeles."""
        self.clipboard_clear()
        self.clipboard_append(self.text.get("1.0", tk.END))

    def _on_right_click(self, event: tk.Event) -> str:
        """Abre el menú contextual de la consola.

        Args:
            event (tk.Event): Evento del mouse.

        Returns:
            str: ``"break"`` para evitar el comportamiento por defecto.
        """
        try:
            self._menu.tk_popup(event.x_root, event.y_root)
        finally:
            self._menu.grab_release()
        return "break"


# ---------------------------------------------------------------------------
# Botones y utilidades de interacción
# ---------------------------------------------------------------------------


def pill_button(
    master: Any,
    skin: Skin,
    text: str,
    command: Callable[[], None],
    color: Optional[str] = None,
    variant: str = "solid",
    height: int = 40,
    width: int = 0,
    font_role: str = "h3",
) -> ctk.CTkButton:
    """Crea un botón tipo píldora coherente con la skin activa.

    Args:
        master: Widget contenedor.
        skin (Skin): Tokens visuales.
        text (str): Etiqueta.
        command (Callable[[], None]): Acción al pulsar.
        color (Optional[str]): Color base (por defecto el acento).
        variant (str): ``solid`` (relleno) o ``ghost`` (contorno).
        height (int): Alto en píxeles.
        width (int): Ancho fijo; ``0`` deja que se expanda.
        font_role (str): Rol tipográfico de la etiqueta.

    Returns:
        ctk.CTkButton: Botón configurado.
    """
    base = color or skin.c("accent")
    kwargs: Dict[str, Any] = dict(
        text=text,
        command=command,
        height=height,
        corner_radius=T.RADIUS["md"],
        font=skin.font(font_role, "bold"),
        border_width=0,
    )
    if width:
        kwargs["width"] = width

    if variant == "solid":
        kwargs.update(
            fg_color=base,
            hover_color=T.shade(base, 0.12),
            text_color=skin.c("on_accent") if skin.dark else "#ffffff",
        )
    else:
        kwargs.update(
            fg_color="transparent",
            hover_color=skin.c("surface_hi"),
            text_color=base,
            border_width=1,
            border_color=T.mix(skin.c("surface"), base, 0.35),
        )
    return ctk.CTkButton(master, **kwargs)


class NavItem(ctk.CTkFrame):
    """Elemento de navegación del panel lateral, con barra de selección animada."""

    def __init__(
        self,
        master: Any,
        skin: Skin,
        label: str,
        command: Callable[[], None],
        icono: str = "•",
    ) -> None:
        """Construye el elemento de navegación.

        Args:
            master: Widget contenedor.
            skin (Skin): Tokens visuales.
            label (str): Texto visible.
            command (Callable[[], None]): Acción al pulsar.
            icono (str): Glifo decorativo.
        """
        super().__init__(master, fg_color="transparent", corner_radius=T.RADIUS["md"], height=40)
        self.skin = skin
        self.command = command
        self.active = False
        self.pack_propagate(False)

        self.marca = ctk.CTkFrame(self, fg_color="transparent", width=3, corner_radius=2)
        self.marca.pack(side="left", fill="y", padx=(0, 10), pady=8)

        self.lbl_icono = ctk.CTkLabel(self, text=icono, font=skin.font("body"), text_color=skin.c("muted"), width=18)
        self.lbl_icono.pack(side="left")

        self.lbl = ctk.CTkLabel(self, text=label, font=skin.font("body", "bold"), text_color=skin.c("subtext"), anchor="w")
        self.lbl.pack(side="left", padx=(6, 0), fill="x", expand=True)

        for w in (self, self.lbl, self.lbl_icono, self.marca):
            w.bind("<Button-1>", lambda e: self.command())
            w.bind("<Enter>", lambda e: self._hover(True))
            w.bind("<Leave>", lambda e: self._hover(False))

    def set_active(self, active: bool) -> None:
        """Marca o desmarca el elemento como sección actual.

        Args:
            active (bool): ``True`` si es la sección visible.
        """
        self.active = active
        try:
            self.configure(fg_color=self.skin.c("surface_alt") if active else "transparent")
            self.marca.configure(fg_color=self.skin.c("accent") if active else "transparent")
            self.lbl.configure(text_color=self.skin.c("text") if active else self.skin.c("subtext"))
            self.lbl_icono.configure(text_color=self.skin.c("accent") if active else self.skin.c("muted"))
        except tk.TclError:
            pass

    def _hover(self, dentro: bool) -> None:
        """Aplica el estado hover respetando la selección.

        Args:
            dentro (bool): ``True`` cuando el puntero entra.
        """
        if self.active:
            return
        try:
            self.configure(fg_color=self.skin.c("surface_alt") if dentro else "transparent")
            self.lbl.configure(text_color=self.skin.c("text") if dentro else self.skin.c("subtext"))
        except tk.TclError:
            pass


class ActionRow(ctk.CTkFrame):
    """Fila clicable de acción (icono + título + descripción + flecha)."""

    def __init__(
        self,
        master: Any,
        skin: Skin,
        title: str,
        subtitle: str,
        command: Callable[[], None],
        icono: str = "›",
        color: Optional[str] = None,
    ) -> None:
        """Construye la fila de acción.

        Args:
            master: Widget contenedor.
            skin (Skin): Tokens visuales.
            title (str): Texto principal.
            subtitle (str): Descripción breve.
            command (Callable[[], None]): Acción al pulsar.
            icono (str): Glifo del icono.
            color (Optional[str]): Color del icono.
        """
        super().__init__(master, fg_color=skin.c("surface_alt"), corner_radius=T.RADIUS["md"], height=44)
        self.skin = skin
        self.pack_propagate(False)

        self.icono_lbl = ctk.CTkLabel(
            self, text=icono, font=skin.font("h2"), text_color=color or skin.c("accent"), width=30
        )
        self.icono_lbl.pack(side="left", padx=(T.SPACE["md"], 0))

        col = ctk.CTkFrame(self, fg_color="transparent")
        col.pack(side="left", fill="both", expand=True, padx=(T.SPACE["xs"], 0))
        self.lbl_title = ctk.CTkLabel(col, text=title, font=skin.font("body", "bold"), text_color=skin.c("text"), anchor="w")
        self.lbl_title.pack(fill="x", pady=(4, 0))
        self.lbl_sub = ctk.CTkLabel(col, text=subtitle, font=skin.font("tiny"), text_color=skin.c("muted"), anchor="w")
        self.lbl_sub.pack(fill="x")

        self.flecha = ctk.CTkLabel(self, text="›", font=skin.font("h2"), text_color=skin.c("muted"), width=24)
        self.flecha.pack(side="right", padx=(0, T.SPACE["md"]))

        for w in (self, self.icono_lbl, col, self.lbl_title, self.lbl_sub, self.flecha):
            w.bind("<Button-1>", lambda e: command())
            w.bind("<Enter>", lambda e: self._hover(True))
            w.bind("<Leave>", lambda e: self._hover(False))
        self.configure(cursor="hand2")

    def _hover(self, dentro: bool) -> None:
        """Resalta la fila al pasar el puntero.

        Args:
            dentro (bool): ``True`` cuando el puntero entra.
        """
        try:
            self.configure(fg_color=skin_hi(self.skin) if dentro else self.skin.c("surface_alt"))
            self.flecha.configure(text_color=self.skin.c("accent") if dentro else self.skin.c("muted"))
        except tk.TclError:
            pass


def skin_hi(skin: Skin) -> str:
    """Devuelve el color de superficie en estado hover.

    Args:
        skin (Skin): Tokens visuales.

    Returns:
        str: Color de hover.
    """
    return skin.c("surface_hi")


class Toast(ctk.CTkFrame):
    """Notificación efímera superpuesta en la esquina inferior derecha."""

    def __init__(self, master: Any, skin: Skin) -> None:
        """Construye la notificación (oculta hasta ``show``).

        Args:
            master: Widget contenedor (normalmente la ventana raíz).
            skin (Skin): Tokens visuales.
        """
        super().__init__(
            master, fg_color=skin.c("surface"), corner_radius=T.RADIUS["md"],
            border_width=1, border_color=skin.c("border"),
        )
        self.skin = skin
        self._after_id: Optional[str] = None

        self.barra = ctk.CTkFrame(self, fg_color=skin.c("accent"), width=4, height=1, corner_radius=2)
        self.barra.pack(side="left", fill="y", padx=(0, T.SPACE["md"]), pady=T.SPACE["sm"])

        self.lbl = ctk.CTkLabel(
            self, text="", font=skin.font("body", "bold"), text_color=skin.c("text"),
            justify="left", anchor="w", wraplength=320,
        )
        self.lbl.pack(side="left", padx=(0, T.SPACE["lg"]), pady=T.SPACE["md"])

    def show(self, texto: str, nivel: str = "info", duracion: int = 2600) -> None:
        """Muestra la notificación durante un tiempo y la oculta.

        Args:
            texto (str): Mensaje.
            nivel (str): ``info``, ``ok``, ``warn`` o ``err`` (define el color).
            duracion (int): Milisegundos visibles.
        """
        color = {
            "ok": self.skin.c("green"),
            "err": self.skin.c("red"),
            "warn": self.skin.c("amber"),
        }.get(nivel, self.skin.c("accent"))
        try:
            self.barra.configure(fg_color=color)
            self.lbl.configure(text=texto)
            self.place(relx=0.99, rely=0.99, anchor="se", x=-18, y=-18)
            self.lift()
        except tk.TclError:
            return
        if self._after_id:
            try:
                self.after_cancel(self._after_id)
            except Exception:
                pass
        self._after_id = self.after(duracion, self.hide)

    def hide(self) -> None:
        """Oculta la notificación."""
        try:
            self.place_forget()
        except tk.TclError:
            pass


def thin_separator(master: Any, skin: Skin, horizontal: bool = True) -> ctk.CTkFrame:
    """Crea un separador de 1 px.

    Args:
        master: Widget contenedor.
        skin (Skin): Tokens visuales.
        horizontal (bool): Orientación del separador.

    Returns:
        ctk.CTkFrame: Separador listo para empaquetar.
    """
    if horizontal:
        return ctk.CTkFrame(master, fg_color=skin.c("border_soft"), height=1, corner_radius=0)
    return ctk.CTkFrame(master, fg_color=skin.c("border_soft"), width=1, corner_radius=0)
