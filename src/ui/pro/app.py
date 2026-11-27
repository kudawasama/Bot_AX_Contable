"""Ventana principal de la UI Pro del Bot AX Contable.

Rediseño completo de la interfaz (CustomTkinter) manteniendo **exactamente** el
mismo contrato con el motor: los eventos ``stop_event``/``pause_event``, la cola
de logs y ``run_bot(log_callback=...)`` se usan igual que en la GUI clásica, de
modo que la lógica de automatización no cambia ni una línea.

Estructura visual:

* Panel lateral (secciones + estado del motor).
* Barra superior (sección activa, reloj, tema).
* Vistas: ``dashboard`` (métricas, control, actividad, consola en vivo),
  ``consola`` (log a pantalla completa con filtros y búsqueda) y ``ajustes``.

Ejecución::

    python -m src.ui.pro
"""

from __future__ import annotations

import os
import queue
import threading
import time
import tkinter as tk
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

import customtkinter as ctk

from src.core.config import BASE_DIR
from src.core.engine import run_bot
from src.core.logger import QueueLogHandler, get_logger
from src.core.version import VERSION_TAG, get_git_short_sha
from src.ui.area_selector import AreaSelector
from src.ui.pro import theme as T
from src.ui.pro.widgets import (
    ActionRow,
    ActivityChart,
    Card,
    KpiCard,
    LogConsole,
    NavItem,
    Skin,
    StatusOrb,
    Toast,
    pill_button,
    thin_separator,
)

logger = get_logger()


class BotAXProApp:
    """Interfaz profesional del bot: orquesta vistas, estado y animaciones."""

    #: Milisegundos entre pulsos de animación (≈20 fps, suficiente y barato).
    TICK_MS = 50

    def __init__(self, root: ctk.CTk, theme_name: str = "dark") -> None:
        """Inicializa ventana, skin, estado y bucle de animación.

        Args:
            root (ctk.CTk): Ventana raíz de CustomTkinter.
            theme_name (str): ``dark`` o ``light``.
        """
        self.root = root
        self.theme_name = theme_name
        self.fams = T.resolve_families(root)
        self.skin = Skin(theme_name, self.fams)

        # ---- Estado de ejecución (idéntico al de la GUI clásica) ----
        self.bot_thread: Optional[threading.Thread] = None
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self.log_queue: queue.Queue = queue.Queue()
        self.ok_count = 0
        self.err_count = 0
        self._session_start: Optional[float] = None
        self._session_paused: float = 0.0
        self._pause_mark: Optional[float] = None
        self._state: str = "idle"  # idle | running | paused
        self._syncing: bool = False

        # Buffer propio del log: permite reconstruir la UI al cambiar de tema.
        self._log_buffer: List[tuple] = []

        # Referencias vivas a widgets (se recrean al reconstruir la interfaz).
        self.orb: Optional[StatusOrb] = None
        self.chart: Optional[ActivityChart] = None
        self.console: Optional[LogConsole] = None
        self.toast: Optional[Toast] = None
        self.kpi_ok: Optional[KpiCard] = None
        self.kpi_err: Optional[KpiCard] = None
        self.kpi_cycle: Optional[KpiCard] = None
        self.kpi_rate: Optional[KpiCard] = None
        self.btn_primary: Optional[ctk.CTkButton] = None
        self.btn_pause: Optional[ctk.CTkButton] = None
        self.lbl_engine: Optional[ctk.CTkLabel] = None
        self.lbl_state_badge: Optional[ctk.CTkLabel] = None
        self.lbl_session: Optional[ctk.CTkLabel] = None
        self.lbl_clock: Optional[ctk.CTkLabel] = None
        self.lbl_last: Optional[ctk.CTkLabel] = None
        self.busy_bar: Optional[ctk.CTkProgressBar] = None
        self._nav_items: Dict[str, NavItem] = {}
        self._search_var: Optional[ctk.StringVar] = None

        self.views: Dict[str, Callable[[ctk.CTkFrame], None]] = {
            "dashboard": self._view_dashboard,
            "consola": self._view_consola,
            "ajustes": self._view_ajustes,
        }
        self.active_view: str = "dashboard"
        self._view_frame: Optional[ctk.CTkFrame] = None

        # Conectar el logging estructurado a la cola de la GUI
        logger.addHandler(QueueLogHandler(self.log_queue))

        self._setup_window()
        self._build_all()
        self._fade_in()
        self.check_queue()
        self.root.after(self.TICK_MS, self._tick)

    # ------------------------------------------------------------------
    # Ventana
    # ------------------------------------------------------------------

    def _setup_window(self) -> None:
        """Configura título, tamaño, centrado y atajos de teclado."""
        self.root.title(f"Bot AX Contable · UI Pro   {VERSION_TAG}")
        self.root.configure(fg_color=self.skin.c("bg"))
        self.root.minsize(T.WINDOW["min_w"], T.WINDOW["min_h"])
        self._center(T.WINDOW["w"], T.WINDOW["h"])

        self.root.bind("<Control-Key-1>", lambda e: self.show_view("dashboard"))
        self.root.bind("<Control-Key-2>", lambda e: self.show_view("consola"))
        self.root.bind("<Control-Key-3>", lambda e: self.show_view("ajustes"))
        self.root.bind("<F5>", lambda e: self.start_bot())
        self.root.bind("<F6>", lambda e: self.stop_bot())
        self.root.bind("<F7>", lambda e: self.toggle_pause())
        self.root.bind("<Control-Key-t>", lambda e: self.toggle_theme())

    def _center(self, w: int, h: int) -> None:
        """Centra la ventana recortando el tamaño al área útil del monitor.

        Evita que la ventana quede parcialmente fuera de pantalla (portátiles de
        1366x768): se reserva espacio para la barra de tareas y los bordes.

        Args:
            w (int): Ancho deseado.
            h (int): Alto deseado.
        """
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        ancho, alto, x, y = T.fit_to_screen(w, h, sw, sh)
        self.root.geometry(f"{ancho}x{alto}+{x}+{y}")

    def _fade_in(self) -> None:
        """Aplica una aparición progresiva de la ventana."""
        try:
            self.root.attributes("-alpha", 0.0)
        except Exception:
            return

        def paso(alpha: float = 0.0) -> None:
            alpha = min(1.0, alpha + 0.12)
            try:
                self.root.attributes("-alpha", alpha)
            except Exception:
                return
            if alpha < 1.0:
                self.root.after(16, paso, alpha)

        paso()

    def toggle_theme(self) -> None:
        """Conmuta entre paleta oscura y clara y reconstruye la interfaz."""
        self.theme_name = "light" if self.theme_name == "dark" else "dark"
        self.skin = Skin(self.theme_name, self.fams)
        ctk.set_appearance_mode(self.theme_name)
        self._build_all()
        if self.toast:
            self.toast.show("Tema cambiado: " + ("Oscuro" if self.theme_name == "dark" else "Claro"), "info")

    # ------------------------------------------------------------------
    # Construcción de la interfaz
    # ------------------------------------------------------------------

    def _build_all(self) -> None:
        """Reconstruye toda la interfaz conservando el estado de la sesión."""
        for w in self.root.winfo_children():
            w.destroy()
        self._nav_items = {}
        self._view_frame = None

        self.root.configure(fg_color=self.skin.c("bg"))

        self._build_sidebar()

        self.main = ctk.CTkFrame(self.root, fg_color="transparent")
        self.main.pack(side="left", fill="both", expand=True, padx=(0, 0), pady=0)

        self._build_topbar()

        self.content = ctk.CTkFrame(self.main, fg_color="transparent")
        self.content.pack(fill="both", expand=True, padx=(T.SPACE["xl"], T.SPACE["xl"]), pady=(0, T.SPACE["lg"]))

        self.toast = Toast(self.root, self.skin)

        self.show_view(self.active_view, animar=False)

        # Sincroniza widgets con el estado actual
        self._refresh_state_widgets()
        if self.console and self._log_buffer:
            self.console.load(self._log_buffer)

    def _build_sidebar(self) -> None:
        """Construye el panel lateral de navegación y estado."""
        sb = ctk.CTkFrame(self.root, fg_color=self.skin.c("surface"), width=T.WINDOW["sidebar"], corner_radius=0)
        sb.pack(side="left", fill="y")
        sb.pack_propagate(False)

        # ---- Marca ----
        marca = ctk.CTkFrame(sb, fg_color="transparent")
        marca.pack(fill="x", padx=T.SPACE["lg"], pady=(T.SPACE["lg"], T.SPACE["md"]))

        logo = ctk.CTkCanvas(marca, width=40, height=40, bg=self.skin.c("surface"), highlightthickness=0)
        logo.pack(side="left")
        logo.create_oval(2, 2, 38, 38, fill=self.skin.c("accent_soft"), outline="")
        logo.create_text(
            20, 20, text="AX", fill=self.skin.c("accent"), font=(self.fams["display"], 13, "bold")
        )

        col = ctk.CTkFrame(marca, fg_color="transparent")
        col.pack(side="left", padx=(T.SPACE["md"], 0))
        ctk.CTkLabel(col, text="Bot AX", font=self.skin.font("h2", "bold"), text_color=self.skin.c("text"), anchor="w").pack(fill="x")
        ctk.CTkLabel(col, text="Contable", font=self.skin.font("tiny"), text_color=self.skin.c("muted"), anchor="w").pack(fill="x")

        # ---- Navegación ----
        nav = ctk.CTkFrame(sb, fg_color="transparent")
        nav.pack(fill="x", padx=T.SPACE["md"])
        for clave, etiqueta, icono in (
            ("dashboard", "Panel", "▤"),
            ("consola", "Consola", "❯"),
            ("ajustes", "Ajustes", "⚙"),
        ):
            item = NavItem(nav, self.skin, etiqueta, lambda c=clave: self.show_view(c), icono)
            item.pack(fill="x", pady=1)
            self._nav_items[clave] = item

        # ---- Espaciador ----
        ctk.CTkFrame(sb, fg_color="transparent").pack(fill="both", expand=True)

        # ---- Estado del motor ----
        estado = ctk.CTkFrame(sb, fg_color=self.skin.c("surface_alt"), corner_radius=T.RADIUS["md"])
        estado.pack(fill="x", padx=T.SPACE["md"], pady=(0, T.SPACE["sm"]))

        fila = ctk.CTkFrame(estado, fg_color="transparent")
        fila.pack(fill="x", padx=T.SPACE["md"], pady=(T.SPACE["sm"], 0))
        self.orb = StatusOrb(fila, self.skin, size=11, bg=self.skin.c("surface_alt"))
        self.orb.pack(side="left")
        self.lbl_engine = ctk.CTkLabel(
            fila, text="EN ESPERA", font=self.skin.font("tiny", "bold"), text_color=self.skin.c("subtext")
        )
        self.lbl_engine.pack(side="left", padx=(T.SPACE["sm"], 0))

        self.lbl_session = ctk.CTkLabel(
            estado, text="00:00:00", font=self.skin.mono(14, "bold"), text_color=self.skin.c("accent"), anchor="w"
        )
        self.lbl_session.pack(fill="x", padx=T.SPACE["md"])

        ctk.CTkLabel(
            estado, text="tiempo de sesión", font=self.skin.font("tiny"), text_color=self.skin.c("muted"), anchor="w"
        ).pack(fill="x", padx=T.SPACE["md"], pady=(0, T.SPACE["sm"]))

        thin_separator(estado, self.skin).pack(fill="x", padx=T.SPACE["md"])

        pie = ctk.CTkFrame(estado, fg_color="transparent")
        pie.pack(fill="x", padx=T.SPACE["md"], pady=(T.SPACE["xs"], T.SPACE["sm"]))
        self.lbl_version_side = ctk.CTkLabel(
            pie, text=VERSION_TAG, font=self.skin.mono(9), text_color=self.skin.c("muted"), anchor="w"
        )
        self.lbl_version_side.pack(side="left")

        self.btn_sync = ctk.CTkButton(
            pie, text="↻", width=26, height=22, corner_radius=T.RADIUS["sm"],
            fg_color="transparent", hover_color=self.skin.c("surface_hi"),
            text_color=self.skin.c("muted"), font=self.skin.font("h3", "bold"),
            command=self._do_sync,
        )
        self.btn_sync.pack(side="right")

    def _build_topbar(self) -> None:
        """Construye la barra superior con título, reloj y selector de tema."""
        bar = ctk.CTkFrame(self.main, fg_color="transparent", height=74)
        bar.pack(fill="x", padx=(T.SPACE["xl"], T.SPACE["xl"]), pady=(T.SPACE["lg"], T.SPACE["md"]))
        bar.pack_propagate(False)

        titulos = {
            "dashboard": ("Panel de control", "Estado del motor, métricas y actividad en tiempo real"),
            "consola": ("Consola de ejecución", "Traza completa del bot con filtros y búsqueda"),
            "ajustes": ("Ajustes y herramientas", "Calibración, archivos y mantenimiento"),
        }
        titulo, subtitulo = titulos.get(self.active_view, ("Panel de control", ""))

        col = ctk.CTkFrame(bar, fg_color="transparent")
        col.pack(side="left")
        self.lbl_view_title = ctk.CTkLabel(
            col, text=titulo, font=self.skin.font("h1", "bold"), text_color=self.skin.c("text"), anchor="w"
        )
        self.lbl_view_title.pack(fill="x")
        self.lbl_view_sub = ctk.CTkLabel(
            col, text=subtitulo, font=self.skin.font("tiny"), text_color=self.skin.c("muted"), anchor="w"
        )
        self.lbl_view_sub.pack(fill="x")

        # Reloj + tema
        der = ctk.CTkFrame(bar, fg_color="transparent")
        der.pack(side="right")

        self.btn_theme = ctk.CTkButton(
            der, text="◐" if self.skin.dark else "◑", width=34, height=34, corner_radius=T.RADIUS["md"],
            fg_color=self.skin.c("surface"), hover_color=self.skin.c("surface_hi"),
            border_width=1, border_color=self.skin.c("border_soft"),
            text_color=self.skin.c("subtext"), font=self.skin.font("h3", "bold"),
            command=self.toggle_theme,
        )
        self.btn_theme.pack(side="right", padx=(T.SPACE["sm"], 0))

        reloj = ctk.CTkFrame(der, fg_color=self.skin.c("surface"), corner_radius=T.RADIUS["md"],
                             border_width=1, border_color=self.skin.c("border_soft"))
        reloj.pack(side="right")
        self.lbl_clock = ctk.CTkLabel(
            reloj, text="00:00:00", font=self.skin.mono(15, "bold"), text_color=self.skin.c("text")
        )
        self.lbl_clock.pack(side="left", padx=(T.SPACE["md"], T.SPACE["xs"]), pady=T.SPACE["sm"])
        ctk.CTkLabel(
            reloj, text=datetime.now().strftime("%d/%m"), font=self.skin.font("tiny"),
            text_color=self.skin.c("muted"),
        ).pack(side="left", padx=(0, T.SPACE["md"]))

    # ------------------------------------------------------------------
    # Vistas
    # ------------------------------------------------------------------

    def show_view(self, clave: str, animar: bool = False) -> None:
        """Muestra una sección, reconstruyendo su contenido.

        Nota: el cambio de vista es instantáneo a propósito. Se probó una entrada
        deslizante con ``place`` y dejaba artefactos de repintado en los canvas de
        CustomTkinter (rectángulos fantasma); el dinamismo se concentra en los
        contadores animados, el orbe, el gráfico y las notificaciones.

        Args:
            clave (str): ``dashboard``, ``consola`` o ``ajustes``.
            animar (bool): Se conserva por compatibilidad; ya no se usa.
        """
        if clave not in self.views:
            return
        self.active_view = clave
        for k, item in self._nav_items.items():
            item.set_active(k == clave)

        if hasattr(self, "lbl_view_title"):
            titulos = {
                "dashboard": ("Panel de control", "Estado del motor, métricas y actividad en tiempo real"),
                "consola": ("Consola de ejecución", "Traza completa del bot con filtros y búsqueda"),
                "ajustes": ("Ajustes y herramientas", "Calibración, archivos y mantenimiento"),
            }
            self.lbl_view_title.configure(text=titulos[clave][0])
            self.lbl_view_sub.configure(text=titulos[clave][1])

        if self._view_frame is not None:
            self._view_frame.destroy()

        # Reinicia referencias de widgets de la vista anterior
        self.console = None
        self.chart = None
        self.kpi_ok = self.kpi_err = self.kpi_cycle = self.kpi_rate = None
        self.btn_primary = self.btn_pause = None
        self.busy_bar = None
        self.lbl_state_badge = None
        self.lbl_last = None
        self._search_var = None

        frame = ctk.CTkFrame(self.content, fg_color="transparent")
        self._view_frame = frame
        self.views[clave](frame)
        if self._log_buffer and self.console is not None:
            self.console.load(self._log_buffer)

        frame.place(x=0, y=0, relwidth=1, relheight=1)

    # -- Vista: panel ------------------------------------------------------

    def _view_dashboard(self, parent: ctk.CTkFrame) -> None:
        """Construye el panel principal: KPIs, control, actividad y consola.

        Args:
            parent (ctk.CTkFrame): Contenedor de la vista.
        """
        parent.grid_columnconfigure(0, weight=3, uniform="dash")
        parent.grid_columnconfigure(1, weight=2, uniform="dash")
        parent.grid_rowconfigure(1, weight=1)

        # ---- Fila de KPIs ----
        kpis = ctk.CTkFrame(parent, fg_color="transparent")
        kpis.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, T.SPACE["md"]))
        for i in range(4):
            kpis.grid_columnconfigure(i, weight=1, uniform="kpi")

        self.kpi_ok = KpiCard(kpis, self.skin, "Éxitos", self.skin.c("green"), hint="registros confirmados")
        self.kpi_ok.grid(row=0, column=0, sticky="nsew", padx=(0, T.SPACE["md"]))

        self.kpi_err = KpiCard(kpis, self.skin, "Errores", self.skin.c("red"), hint="requieren revisión")
        self.kpi_err.grid(row=0, column=1, sticky="nsew", padx=(0, T.SPACE["md"]))

        self.kpi_cycle = KpiCard(kpis, self.skin, "Ciclos", self.skin.c("accent"), hint="iteraciones totales")
        self.kpi_cycle.grid(row=0, column=2, sticky="nsew", padx=(0, T.SPACE["md"]))

        self.kpi_rate = KpiCard(kpis, self.skin, "Efectividad", self.skin.c("violet"), suffix="%", hint="éxitos / ciclos")
        self.kpi_rate.grid(row=0, column=3, sticky="nsew")
        self._update_kpis(animar=False)

        # ---- Columna izquierda: control + actividad ----
        izq = ctk.CTkFrame(parent, fg_color="transparent")
        izq.grid(row=1, column=0, sticky="nsew", padx=(0, T.SPACE["md"]))
        izq.grid_columnconfigure(0, weight=1)
        izq.grid_rowconfigure(1, weight=1)

        self._card_control(izq).grid(row=0, column=0, sticky="ew", pady=(0, T.SPACE["md"]))

        actividad = Card(
            izq, self.skin, "Tasa de éxito", "cada 3 resultados", accent=self.skin.c("violet")
        )
        actividad.grid(row=1, column=0, sticky="nsew")
        self.chart = ActivityChart(actividad.body, self.skin, bucket=3)
        self.chart.pack(fill="both", expand=True, pady=(0, T.SPACE["xs"]))
        self.chart.seed([tag for _, tag in self._log_buffer])

        leyenda = ctk.CTkFrame(actividad.body, fg_color="transparent")
        leyenda.pack(fill="x")
        punto = ctk.CTkFrame(leyenda, fg_color=self.skin.c("green"), width=8, height=8, corner_radius=4)
        punto.pack(side="left", padx=(0, 5))
        punto.pack_propagate(False)
        ctk.CTkLabel(
            leyenda, text="% de registros confirmados", font=self.skin.font("tiny"), text_color=self.skin.c("muted")
        ).pack(side="left")
        self.lbl_last = ctk.CTkLabel(leyenda, text="", font=self.skin.font("tiny"), text_color=self.skin.c("muted"))
        self.lbl_last.pack(side="right")

        # ---- Columna derecha: consola en vivo ----
        derecha = ctk.CTkFrame(parent, fg_color="transparent")
        derecha.grid(row=1, column=1, sticky="nsew")
        derecha.grid_rowconfigure(0, weight=1)
        derecha.grid_columnconfigure(0, weight=1)

        vivo = Card(derecha, self.skin, "Consola en vivo", accent=self.skin.c("amber"))
        vivo.grid(row=0, column=0, sticky="nsew")

        if vivo.actions is not None:
            for etiqueta, cmd in (("Ampliar", lambda: self.show_view("consola")), ("Limpiar", self._clear_log)):
                ctk.CTkButton(
                    vivo.actions, text=etiqueta, width=54, height=22, corner_radius=T.RADIUS["xs"],
                    fg_color="transparent", hover_color=self.skin.c("surface_hi"),
                    text_color=self.skin.c("muted"), font=self.skin.font("tiny"), command=cmd,
                ).pack(side="right", padx=(4, 0))

        self.console = LogConsole(vivo.body, self.skin, height=200, mono_size=9)
        self.console.pack(fill="both", expand=True)
        if self._log_buffer:
            self.console.load(self._log_buffer)

    def _card_control(self, parent: ctk.CTkFrame) -> Card:
        """Construye la tarjeta de control del motor.

        Args:
            parent (ctk.CTkFrame): Contenedor.

        Returns:
            Card: Tarjeta de control ya construida.
        """
        card = Card(parent, self.skin, "Control del motor", accent=self.skin.c("accent"))

        fila = ctk.CTkFrame(card.body, fg_color="transparent")
        fila.pack(fill="x", pady=(0, T.SPACE["sm"]))

        self.lbl_state_badge = ctk.CTkLabel(
            fila, text="  EN ESPERA  ", font=self.skin.font("tiny", "bold"),
            text_color=self.skin.c("subtext"), fg_color=self.skin.c("surface_alt"),
            corner_radius=T.RADIUS["sm"], height=24,
        )
        self.lbl_state_badge.pack(side="left")

        self.busy_bar = ctk.CTkProgressBar(
            card.body, height=4, corner_radius=2, mode="indeterminate",
            progress_color=self.skin.c("accent"), fg_color=self.skin.c("surface_alt"),
        )
        self.busy_bar.pack(fill="x", pady=(0, T.SPACE["md"]))
        self.busy_bar.set(0)

        self.btn_primary = pill_button(
            card.body, self.skin, "▶   Iniciar motor", self._primary_action,
            color=self.skin.c("green"), height=52, font_role="h2",
        )
        self.btn_primary.pack(fill="x", pady=(0, T.SPACE["sm"]))

        fila2 = ctk.CTkFrame(card.body, fg_color="transparent")
        fila2.pack(fill="x")
        self.btn_pause = pill_button(
            fila2, self.skin, "Pausar", self.toggle_pause, variant="ghost",
            color=self.skin.c("amber"), height=38,
        )
        self.btn_pause.pack(side="left", fill="x", expand=True, padx=(0, T.SPACE["sm"]))
        self.btn_pause.configure(state="disabled")

        btn_reset = pill_button(
            fila2, self.skin, "↻  Reiniciar", self.refresh_reset, variant="ghost", height=38,
        )
        btn_reset.pack(side="left", fill="x", expand=True)

        return card

    # -- Vista: consola ----------------------------------------------------

    def _view_consola(self, parent: ctk.CTkFrame) -> None:
        """Construye la vista de consola a pantalla completa.

        Args:
            parent (ctk.CTkFrame): Contenedor de la vista.
        """
        parent.grid_rowconfigure(1, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        barra = ctk.CTkFrame(parent, fg_color="transparent")
        barra.grid(row=0, column=0, sticky="ew", pady=(0, T.SPACE["md"]))
        barra.grid_columnconfigure(0, weight=1)

        self._search_var = ctk.StringVar(value="")
        entrada = ctk.CTkEntry(
            barra, textvariable=self._search_var, placeholder_text="Buscar en la traza…",
            height=34, corner_radius=T.RADIUS["md"],
            fg_color=self.skin.c("surface"), border_color=self.skin.c("border_soft"),
            text_color=self.skin.c("text"), placeholder_text_color=self.skin.c("muted"),
            font=self.skin.font("body"),
        )
        entrada.grid(row=0, column=0, sticky="ew")
        entrada.bind("<KeyRelease>", lambda e: self._apply_search())

        filtros = ctk.CTkSegmentedButton(
            barra, values=["Todo", "Éxitos", "Errores", "Avisos"],
            font=self.skin.font("tiny"), height=32, width=300,
            selected_color=self.skin.c("accent"), selected_hover_color=self.skin.c("accent"),
            unselected_color=self.skin.c("surface"), unselected_hover_color=self.skin.c("surface_hi"),
            text_color=self.skin.c("text"), command=self._apply_filter,
        )
        filtros.grid(row=0, column=1, padx=(T.SPACE["md"], 0))
        filtros.set("Todo")

        acciones = ctk.CTkFrame(barra, fg_color="transparent")
        acciones.grid(row=0, column=2, padx=(T.SPACE["md"], 0))
        for etiqueta, cmd in (
            ("Resaltar", self._show_errors),
            ("Purgar", self._delete_all_errs),
            ("Limpiar", self._clear_log),
        ):
            pill_button(acciones, self.skin, etiqueta, cmd, variant="ghost", height=32, width=84).pack(
                side="left", padx=(T.SPACE["xs"], 0)
            )

        card = Card(parent, self.skin, "")
        card.grid(row=1, column=0, sticky="nsew")
        card.body.pack_configure(padx=T.SPACE["sm"], pady=T.SPACE["sm"])

        self.console = LogConsole(card.body, self.skin, height=520, mono_size=10)
        self.console.pack(fill="both", expand=True)
        if self._log_buffer:
            self.console.load(self._log_buffer)

    # -- Vista: ajustes ----------------------------------------------------

    def _view_ajustes(self, parent: ctk.CTkFrame) -> None:
        """Construye la vista de herramientas, calibración e información.

        Args:
            parent (ctk.CTkFrame): Contenedor de la vista.
        """
        parent.grid_columnconfigure(0, weight=1, uniform="aj")
        parent.grid_columnconfigure(1, weight=1, uniform="aj")
        parent.grid_rowconfigure(1, weight=1)

        herramientas = Card(parent, self.skin, "Herramientas", accent=self.skin.c("accent"))
        herramientas.grid(row=0, column=0, sticky="nsew", padx=(0, T.SPACE["md"]), pady=(0, T.SPACE["md"]))
        for icono, titulo, sub, cmd, color in (
            ("◎", "Ajustar regiones", "Calibrar los sectores de AX en pantalla", self.run_setup, self.skin.c("accent")),
            ("▤", "Ver capturas", "Pantallazos de los errores registrados", self.open_screenshots, self.skin.c("violet")),
            ("↧", "Exportar logs", "Abrir el registro del día en curso", self.open_logs, self.skin.c("green")),
            ("✕", "Limpiar errores", "Resetear contadores y lista negra", self.clear_errors, self.skin.c("red")),
            ("↻", "Reiniciar sesión", "Limpiar base local y llevar AX al inicio", self.refresh_reset, self.skin.c("amber")),
        ):
            ActionRow(herramientas.body, self.skin, titulo, sub, cmd, icono, color).pack(fill="x", pady=(0, 4))

        sesion = Card(parent, self.skin, "Sesión actual", accent=self.skin.c("violet"))
        sesion.grid(row=0, column=1, sticky="nsew", pady=(0, T.SPACE["md"]))
        for etiqueta, valor in (
            ("Estado del motor", self._estado_legible()),
            ("Éxitos", str(self.ok_count)),
            ("Errores", str(self.err_count)),
            ("Ciclos", str(self.ok_count + self.err_count)),
            ("Efectividad", self._efectividad_texto()),
            ("Tiempo de sesión", self._uptime_texto()),
        ):
            self._fila_info(sesion.body, etiqueta, valor)

        ctk.CTkLabel(
            sesion.body,
            text="Atajos:  F5 iniciar · F6 detener · F7 pausar · Ctrl+1/2/3 secciones · Ctrl+T tema",
            font=self.skin.font("tiny"), text_color=self.skin.c("muted"), anchor="w", justify="left",
            wraplength=420,
        ).pack(fill="x", pady=(T.SPACE["md"], 0))

        sistema = Card(parent, self.skin, "Sistema", accent=self.skin.c("green"))
        sistema.grid(row=1, column=0, columnspan=2, sticky="nsew")
        for etiqueta, valor in (
            ("Versión", VERSION_TAG),
            ("Commit", get_git_short_sha() or "—"),
            ("Directorio", BASE_DIR),
            ("Configuración", os.path.join(BASE_DIR, "config_sectores.json")),
            ("Logs", os.path.join(BASE_DIR, "logs")),
        ):
            self._fila_info(sistema.body, etiqueta, valor)

    def _fila_info(self, parent: ctk.CTkFrame, etiqueta: str, valor: str) -> None:
        """Añade una fila etiqueta/valor a una tarjeta de información.

        Args:
            parent (ctk.CTkFrame): Contenedor.
            etiqueta (str): Nombre del dato.
            valor (str): Valor mostrado.
        """
        fila = ctk.CTkFrame(parent, fg_color="transparent")
        fila.pack(fill="x", pady=1)
        ctk.CTkLabel(fila, text=etiqueta, font=self.skin.font("small"), text_color=self.skin.c("subtext"), anchor="w").pack(side="left")
        ctk.CTkLabel(
            fila, text=valor, font=self.skin.mono(10, "bold"), text_color=self.skin.c("text"), anchor="e"
        ).pack(side="right")

    # ------------------------------------------------------------------
    # Estado y métricas
    # ------------------------------------------------------------------

    def _historial_desde_buffer(self) -> List[tuple]:
        """Deriva el histórico del gráfico a partir del buffer de log.

        Returns:
            List[tuple]: Lista de pares ``(ok, err)`` reconstruida.
        """
        puntos: List[tuple] = []
        for mensaje, tag in self._log_buffer[-90:]:
            if tag == "ok":
                puntos.append((1, 0))
            elif tag == "err":
                puntos.append((0, 1))
        return puntos

    def _efectividad(self) -> float:
        """Calcula el porcentaje de efectividad de la sesión.

        Returns:
            float: Porcentaje entre 0 y 100.
        """
        total = self.ok_count + self.err_count
        if total == 0:
            return 0.0
        return self.ok_count * 100.0 / total

    def _efectividad_texto(self) -> str:
        """Devuelve la efectividad formateada.

        Returns:
            str: Cadena tipo ``98.5%``.
        """
        return f"{self._efectividad():.1f}%"

    def _estado_legible(self) -> str:
        """Traduce el estado interno a una etiqueta legible.

        Returns:
            str: ``En espera``, ``Ejecutando`` o ``Pausado``.
        """
        return {"running": "Ejecutando", "paused": "Pausado"}.get(self._state, "En espera")

    def _uptime_texto(self) -> str:
        """Calcula el tiempo de sesión transcurrido.

        Returns:
            str: Cadena ``HH:MM:SS``.
        """
        if self._session_start is None:
            return "00:00:00"
        transcurrido = time.time() - self._session_start - self._session_paused
        h, resto = divmod(int(max(transcurrido, 0)), 3600)
        m, s = divmod(resto, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    def _update_kpis(self, animar: bool = True) -> None:
        """Actualiza las cuatro tarjetas de métricas.

        Args:
            animar (bool): Si ``True`` anima los valores.
        """
        ciclos = self.ok_count + self.err_count
        for card, valor in (
            (self.kpi_ok, self.ok_count),
            (self.kpi_err, self.err_count),
            (self.kpi_cycle, ciclos),
            (self.kpi_rate, self._efectividad()),
        ):
            if card is not None:
                card.set_value(valor, animate=animar)

    def _refresh_state_widgets(self) -> None:
        """Sincroniza orbe, botones y etiquetas con el estado del motor."""
        if self.orb is not None:
            self.orb.set_state(self._state)

        textos = {
            "idle": ("EN ESPERA", self.skin.c("subtext"), "  EN ESPERA  "),
            "running": ("EJECUTANDO", self.skin.c("green"), "  EJECUTANDO  "),
            "paused": ("PAUSADO", self.skin.c("amber"), "  PAUSADO  "),
        }
        etiqueta, color, badge = textos.get(self._state, textos["idle"])
        if self.lbl_engine is not None:
            try:
                self.lbl_engine.configure(text=etiqueta, text_color=color)
            except tk.TclError:
                pass
        if self.lbl_state_badge is not None:
            try:
                self.lbl_state_badge.configure(text=badge, text_color=color)
            except tk.TclError:
                pass

        if self.btn_primary is not None:
            try:
                if self._state == "idle":
                    self.btn_primary.configure(
                        text="▶   Iniciar motor", fg_color=self.skin.c("green"),
                        hover_color=T.shade(self.skin.c("green"), 0.12), state="normal",
                    )
                    if self.busy_bar is not None:
                        self.busy_bar.stop()
                        self.busy_bar.set(0)
                else:
                    self.btn_primary.configure(
                        text="■   Detener motor", fg_color=self.skin.c("red"),
                        hover_color=T.shade(self.skin.c("red"), 0.12), state="normal",
                    )
                    if self.busy_bar is not None:
                        self.busy_bar.start()
            except tk.TclError:
                pass

        if self.btn_pause is not None:
            try:
                if self._state == "idle":
                    self.btn_pause.configure(text="Pausar", state="disabled")
                elif self._state == "paused":
                    self.btn_pause.configure(
                        text="Reanudar", state="normal", text_color=self.skin.c("green"),
                    )
                else:
                    self.btn_pause.configure(
                        text="Pausar", state="normal", text_color=self.skin.c("amber"),
                    )
            except tk.TclError:
                pass

    def _tick(self) -> None:
        """Bucle de animación: reloj, uptime, orbe y métricas."""
        ahora = datetime.now()
        if self.lbl_clock is not None:
            try:
                self.lbl_clock.configure(text=ahora.strftime("%H:%M:%S"))
            except tk.TclError:
                pass
        if self.lbl_session is not None:
            try:
                self.lbl_session.configure(text=self._uptime_texto())
            except tk.TclError:
                pass
        if self.orb is not None:
            self.orb.tick()
        for card in (self.kpi_ok, self.kpi_err, self.kpi_cycle, self.kpi_rate):
            if card is not None:
                card.tick()
        self.root.after(self.TICK_MS, self._tick)

    # ------------------------------------------------------------------
    # Integración con el motor
    # ------------------------------------------------------------------

    def log(self, message: str) -> None:
        """Publica una traza del motor en la consola y en el archivo de log.

        Args:
            message (str): Texto de la traza.
        """
        logger.info(message)

    def check_queue(self) -> None:
        """Vacía la cola de logs y actualiza consola, métricas y gráfico."""
        try:
            while True:
                msg: str = self.log_queue.get_nowait()
                tag = "info"
                if "[RESULT:OK]" in msg:
                    tag = "ok"
                elif "[RESULT:ERROR]" in msg:
                    tag = "err"
                elif "[WARNING]" in msg or "⚠" in msg:
                    tag = "warn"

                self._log_buffer.append((msg, tag))
                if len(self._log_buffer) > 4000:
                    del self._log_buffer[: len(self._log_buffer) - 4000]

                if self.console is not None:
                    self.console.append(msg, tag)

                if tag == "ok":
                    self.ok_count += 1
                elif tag == "err":
                    self.err_count += 1

                self._update_kpis()
                if self.chart is not None:
                    if tag == "ok":
                        self.chart.push(1, 0)
                    elif tag == "err":
                        self.chart.push(0, 1)
                if self.lbl_last is not None:
                    self.lbl_last.configure(text="último: " + datetime.now().strftime("%H:%M:%S"))
        except queue.Empty:
            pass
        except tk.TclError:
            pass
        self.root.after(100, self.check_queue)

    def start_bot(self) -> None:
        """Arranca el motor en un hilo secundario."""
        if self.bot_thread is not None and self.bot_thread.is_alive():
            return
        self.stop_event.clear()
        self.pause_event.clear()
        self._session_start = time.time()
        self._session_paused = 0.0
        self._pause_mark = None
        self._state = "running"
        self._refresh_state_widgets()
        self.log("Engine starting ...")
        if self.toast is not None:
            self.toast.show("Motor iniciado", "ok")
        self.bot_thread = threading.Thread(target=self.run_bot_thread, daemon=True)
        self.bot_thread.start()

    def _primary_action(self) -> None:
        """Ejecuta la acción del botón principal según el estado real del motor.

        El botón cambia de texto (Iniciar / Detener) pero su comando es siempre
        este despachador. Antes estaba cableado a ``start_bot`` y, al pulsar
        "Detener motor", lo único que hacía era volver a llamar a ``start_bot``
        (que retorna si el hilo sigue vivo): el bot seguía trabajando. Reportado
        en producción el 2026-11-27.
        """
        hilo_vivo = self.bot_thread is not None and self.bot_thread.is_alive()
        if hilo_vivo or self._state != "idle":
            self.stop_bot()
        else:
            self.start_bot()

    def stop_bot(self) -> None:
        """Solicita la detención ordenada del motor.

        No fuerza el estado a ``idle``: el hilo del motor puede tardar unos
        segundos en soltar el registro en curso. Es ``run_bot_thread`` quien, en
        su ``finally``, deja la interfaz en reposo cuando el hilo realmente
        termina. Así el botón sigue diciendo "Detener" mientras el bot aún corre
        y no se puede volver a arrancar por error.
        """
        hilo_vivo = self.bot_thread is not None and self.bot_thread.is_alive()
        if not hilo_vivo and self._state == "idle":
            return
        self.stop_event.set()
        self.pause_event.clear()
        if self._pause_mark is not None:
            self._session_paused += time.time() - self._pause_mark
            self._pause_mark = None
        self.log("Stopping engine ...")
        if self.toast is not None:
            self.toast.show("Deteniendo motor…", "warn")

    def toggle_pause(self) -> None:
        """Alterna pausa y reanudación del motor."""
        if self._state == "idle":
            return
        if self.pause_event.is_set():
            self.pause_event.clear()
            if self._pause_mark is not None:
                self._session_paused += time.time() - self._pause_mark
                self._pause_mark = None
            self._state = "running"
            self.log("▶ Reanudando ...")
            if self.toast is not None:
                self.toast.show("Reanudado", "ok")
        else:
            self.pause_event.set()
            self._pause_mark = time.time()
            self._state = "paused"
            self.log("⏸ Pausado — el bot esperará al reanudar")
            if self.toast is not None:
                self.toast.show("Pausado", "warn")
        self._refresh_state_widgets()

    def run_bot_thread(self) -> None:
        """Hilo ejecutor del motor (mismo contrato que la GUI clásica)."""
        try:
            run_bot(log_callback=self.log, stop_event=self.stop_event, pause_event=self.pause_event)
        finally:
            self.pause_event.clear()
            self._pause_mark = None
            self._session_start = None
            self._session_paused = 0.0
            self._state = "idle"
            self.root.after(0, self._refresh_state_widgets)
            self.root.after(0, lambda: self.toast.show("Sesión finalizada", "info") if self.toast else None)

    # ------------------------------------------------------------------
    # Acciones de herramientas
    # ------------------------------------------------------------------

    def run_setup(self) -> None:
        """Abre el selector de regiones minimizando temporalmente la ventana."""
        if self.bot_thread is not None and self.bot_thread.is_alive():
            if self.toast is not None:
                self.toast.show("Detén el motor antes de calibrar regiones", "err")
            return
        self.root.iconify()
        self.root.after(300, self._run_selector)

    def _run_selector(self) -> None:
        """Ejecuta el selector de áreas y restaura la ventana."""
        try:
            AreaSelector().run()
        finally:
            self.root.deiconify()

    def open_screenshots(self) -> None:
        """Abre la carpeta de capturas de error."""
        ruta = os.path.join(BASE_DIR, "logs", "capturas")
        os.makedirs(ruta, exist_ok=True)
        try:
            os.startfile(ruta)
        except Exception as e:
            self._avisar(f"No se pudo abrir la carpeta: {e}", "err")

    def open_logs(self) -> None:
        """Abre el registro del día en el editor predeterminado."""
        nombre = os.path.join(BASE_DIR, f"registro_{datetime.now().strftime('%Y-%m-%d')}.txt")
        if os.path.exists(nombre):
            try:
                os.startfile(nombre)
            except Exception as e:
                self._avisar(f"No se pudo abrir el registro: {e}", "err")
        else:
            self._avisar("Todavía no hay registro para hoy", "warn")

    def clear_errors(self) -> None:
        """Reinicia contadores y elimina la lista negra."""
        self.ok_count = 0
        self.err_count = 0
        self._update_kpis(animar=False)
        if self.chart is not None:
            self.chart.reset()

        ruta_bl = os.path.join(BASE_DIR, "blacklist.json")
        if os.path.exists(ruta_bl):
            try:
                os.remove(ruta_bl)
                self.log("🗑 Blacklist borrada.")
            except Exception as e:
                self.log(f"Error borrando blacklist: {e}")

        eliminadas = self.console.clear_errors() if self.console is not None else 0
        self.log(f"🧹 Contadores reseteados ({eliminadas} errores purgados del visor).")
        self._avisar("Contadores y lista negra reseteados", "ok")

    def refresh_reset(self) -> None:
        """Limpia la base local y sitúa el foco inicial en AX mediante Home."""
        self.ok_count = 0
        self.err_count = 0
        self._update_kpis(animar=False)
        if self.chart is not None:
            self.chart.reset()

        ruta_bl = os.path.join(BASE_DIR, "blacklist.json")
        if os.path.exists(ruta_bl):
            try:
                os.remove(ruta_bl)
            except Exception:
                pass
        try:
            import pyautogui

            pyautogui.press("home")
            self.log("🏠 Lista de AX llevada al inicio.")
        except Exception:
            pass
        self.log("🔄 Reinicio completado. Listo para empezar.")
        self._avisar("Sesión reiniciada", "ok")

    def _avisar(self, texto: str, nivel: str = "info") -> None:
        """Muestra una notificación emergente.

        Args:
            texto (str): Mensaje.
            nivel (str): Nivel visual.
        """
        if self.toast is not None:
            self.toast.show(texto, nivel)
        self.log(texto)

    # ------------------------------------------------------------------
    # Consola: filtros y limpieza
    # ------------------------------------------------------------------

    def _apply_filter(self, valor: str) -> None:
        """Aplica el filtro de nivel del segmentador.

        Args:
            valor (str): Etiqueta seleccionada (``Todo``, ``Éxitos``…).
        """
        if self.console is None:
            return
        mapa = {"Todo": "all", "Éxitos": "ok", "Errores": "err", "Avisos": "warn"}
        self.console.set_filter(mapa.get(valor, "all"))

    def _apply_search(self) -> None:
        """Aplica la búsqueda de texto actual de la consola."""
        if self.console is not None and self._search_var is not None:
            self.console.set_query(self._search_var.get())

    def _clear_log(self) -> None:
        """Vacía la consola y su buffer."""
        self._log_buffer.clear()
        if self.console is not None:
            self.console.clear()

    def _show_errors(self) -> None:
        """Resalta todas las líneas de error en la consola."""
        if self.console is None:
            return
        total = self.console.highlight_errors()
        self._avisar(f"{total} error(es) resaltado(s)" if total else "No hay errores en el log", "info" if total else "ok")

    def _delete_all_errs(self) -> None:
        """Elimina del visor todas las líneas de error."""
        if self.console is None:
            return
        eliminadas = self.console.clear_errors()
        self._log_buffer = [l for l in self._log_buffer if l[1] != "err"]
        self._avisar(f"{eliminadas} error(es) eliminado(s) del visor", "ok")

    # ------------------------------------------------------------------
    # Sincronización con Git
    # ------------------------------------------------------------------

    def _do_sync(self) -> None:
        """Lanza una descarga (git pull) asíncrona del último código."""
        if self._syncing:
            return
        self._syncing = True
        try:
            self.btn_sync.configure(text_color=self.skin.c("amber"))
        except tk.TclError:
            pass
        self.log("↻ Syncing: pulling latest code ...")
        threading.Thread(target=self._sync_thread, daemon=True).start()

    def _sync_thread(self) -> None:
        """Hilo en segundo plano que ejecuta ``git pull --ff-only``."""
        import subprocess

        try:
            resultado = subprocess.run(
                ["git", "pull", "--ff-only"], capture_output=True, text=True, cwd=BASE_DIR, timeout=60
            )
            salida = (resultado.stdout + resultado.stderr).strip()
        except subprocess.TimeoutExpired:
            salida = "Timeout: git pull tardó más de 60s"
        except Exception as e:
            salida = f"Error: {e}"
        self.root.after(0, lambda: self._sync_done(salida))

    def _sync_done(self, salida: str) -> None:
        """Finaliza el pull y refresca la versión mostrada.

        Args:
            salida (str): Texto devuelto por git.
        """
        self._syncing = False
        try:
            self.btn_sync.configure(text_color=self.skin.c("muted"))
        except tk.TclError:
            pass
        self.log(f"↻ Sync result: {salida}")

        import importlib

        try:
            import src.core.version as vmod

            importlib.reload(vmod)
            vtag = vmod.VERSION_TAG
            sha = vmod.get_git_short_sha()
            self.root.title(f"Bot AX Contable · UI Pro   {vtag}")
            self.lbl_version_side.configure(text=vtag)
            self.log(f"↻ Versión actualizada: {vtag} @{sha}")
            self._avisar(f"Versión actualizada: {vtag}", "ok")
        except Exception as e:
            self.log(f"Error recargando versión tras sync: {e}")


def main() -> None:
    """Punto de entrada: crea la ventana y arranca el bucle de eventos."""
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    root = ctk.CTk()
    app = BotAXProApp(root, theme_name="dark")
    root.protocol("WM_DELETE_WINDOW", lambda: (app.stop_bot(), root.destroy()))
    root.mainloop()


if __name__ == "__main__":
    main()
