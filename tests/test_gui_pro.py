"""Pruebas de los tokens y la API pública de la UI Pro (``src/ui/pro``).

No crean ventanas: verifican que los módulos importan sin efectos secundarios y
que las dos paletas exponen exactamente las mismas claves, de modo que el
conmutador de tema nunca deje un color sin resolver.
"""

import inspect
import os
import threading
import types

import pytest

from src.ui.pro import theme as T


class TestPaletas:
    """Coherencia entre la paleta oscura y la clara."""

    def test_mismas_claves_en_ambas_paletas(self):
        """Dark y Light deben declarar el mismo conjunto de tokens."""
        assert set(T.DARK) == set(T.LIGHT)

    def test_paletas_registradas(self):
        """``PALETTES`` debe exponer exactamente ``dark`` y ``light``."""
        assert set(T.PALETTES) == {"dark", "light"}
        assert T.PALETTES["dark"] is T.DARK
        assert T.PALETTES["light"] is T.LIGHT

    @pytest.mark.parametrize("nombre", ["dark", "light"])
    def test_colores_hex_validos(self, nombre):
        """Todos los tokens de color deben ser hexadecimales de 6 dígitos."""
        for clave, valor in T.PALETTES[nombre].items():
            assert isinstance(valor, str), f"{nombre}.{clave} no es str"
            assert len(valor) == 7 and valor.startswith("#"), f"{nombre}.{clave}={valor!r}"
            int(valor[1:], 16)  # Lanza ValueError si no es hexadecimal


class TestUtilidades:
    """Funciones de manipulación de color."""

    def test_mix_extremos(self):
        """``ratio`` 0 y 1 devuelven los colores originales."""
        assert T.mix("#000000", "#ffffff", 0.0) == "#000000"
        assert T.mix("#000000", "#ffffff", 1.0) == "#ffffff"

    def test_mix_intermedio(self):
        """La mezcla a la mitad de negro y blanco es gris."""
        assert T.mix("#000000", "#ffffff", 0.5) == "#7f7f7f"

    def test_shade_aclara_y_oscurece(self):
        """``shade`` positivo aclara y negativo oscurece."""
        assert T.shade("#808080", 0.5) > "#808080"
        assert T.shade("#808080", -0.5) < "#808080"

    def test_parse_hex(self):
        """``parse_hex`` descompone el color en componentes RGB."""
        assert T.parse_hex("#ff8000") == (255, 128, 0)

    def test_escala_tipografica_completa(self):
        """Todos los roles usados por la skin deben existir en la escala."""
        for rol in ("h1", "h2", "h3", "body", "small", "tiny", "metric"):
            assert rol in T.TYPE_SCALE

    def test_ventana_cabe_en_1366x768(self):
        """En 1366x768 la ventana debe quedar completamente dentro del monitor."""
        ancho, alto, x, y = T.fit_to_screen(
            T.WINDOW["w"], T.WINDOW["h"], 1366, 768
        )
        assert x >= 0 and y >= 0
        assert x + ancho <= 1366
        assert y + alto <= 768
        assert alto >= T.WINDOW["min_h"], "el alto útil no puede bajar del mínimo"

    def test_ventana_respeta_tamano_ideal_en_monitor_grande(self):
        """En un monitor grande se conserva el tamaño ideal de diseño."""
        ancho, alto, _, _ = T.fit_to_screen(T.WINDOW["w"], T.WINDOW["h"], 2560, 1440)
        assert (ancho, alto) == (T.WINDOW["w"], T.WINDOW["h"])


class TestContratoConElMotor:
    """La UI Pro debe mantener el mismo contrato que la GUI clásica."""

    def test_app_importable_sin_ventana(self):
        """Importar ``app`` no debe instanciar Tk ni abrir ventanas."""
        from src.ui.pro import app

        assert hasattr(app, "BotAXProApp")
        assert callable(app.main)

    def test_api_compatible_con_gui_classic(self):
        """Métodos que usa el motor/lanzadores existen en ambas clases."""
        from src.ui.gui_classic import BotAXGui
        from src.ui.pro.app import BotAXProApp

        requeridos = (
            "start_bot",
            "stop_bot",
            "toggle_pause",
            "check_queue",
            "log",
            "run_bot_thread",
            "run_setup",
            "open_screenshots",
            "open_logs",
            "clear_errors",
            "refresh_reset",
        )
        for nombre in requeridos:
            assert hasattr(BotAXProApp, nombre), f"UI Pro no expone {nombre}"
            assert hasattr(BotAXGui, nombre), f"GUI clásica no expone {nombre}"

    def test_firma_de_run_bot_thread(self):
        """``run_bot_thread`` no recibe argumentos en ninguna de las dos."""
        from src.ui.gui_classic import BotAXGui
        from src.ui.pro.app import BotAXProApp

        for clase in (BotAXGui, BotAXProApp):
            params = inspect.signature(clase.run_bot_thread).parameters
            assert list(params) == ["self"]


class TestLanzadorUnico:
    """El lanzador debe ser uno solo y elegir interfaz por argumento."""

    RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def _bat(self) -> str:
        with open(os.path.join(self.RAIZ, "Lanzar_Bot.bat"), encoding="utf-8", errors="replace") as fh:
            return fh.read()

    def test_no_existe_un_bat_extra_para_la_ui_pro(self):
        """El rediseño no añade un segundo .bat en la raíz."""
        assert not os.path.exists(os.path.join(self.RAIZ, "Lanzar_Bot_Pro.bat"))

    def test_el_lanzador_conoce_las_dos_interfaces(self):
        """Debe poder arrancar la clásica y la UI Pro."""
        contenido = self._bat()
        assert "src.ui.gui_classic" in contenido
        assert "src.ui.pro" in contenido

    def test_por_defecto_abre_la_clasica(self):
        """Sin argumentos el lanzador sigue apuntando a la GUI de uso diario."""
        contenido = self._bat()
        assert 'set "MODULO=src.ui.gui_classic"' in contenido
        assert contenido.index('set "MODULO=src.ui.gui_classic"') < contenido.index(
            'if /i "%MODO%"=="pro"'
        )

    def test_red_de_seguridad_si_falta_customtkinter(self):
        """Si la UI Pro no puede importar, el lanzador cae a la clásica."""
        contenido = self._bat()
        assert "import customtkinter" in contenido
        assert "if errorlevel 1" in contenido


class _DoblePro:
    """Doble sin ventana para probar el despachador del botón principal."""

    def __init__(self, hilo_vivo: bool, estado: str) -> None:
        self.bot_thread = types.SimpleNamespace(is_alive=lambda: hilo_vivo)
        self._state = estado
        self.llamadas = []

    def start_bot(self) -> None:
        self.llamadas.append("start")

    def stop_bot(self) -> None:
        self.llamadas.append("stop")


class TestBotonPrincipal:
    """El botón Iniciar/Detener debe despachar según el estado real (fallo 2026-11-27).

    El botón cambiaba de texto a «Detener motor» pero seguía cableado a
    ``start_bot``: al pulsarlo, ``start_bot`` retornaba porque el hilo estaba vivo
    y el bot continuaba trabajando. Reportado en producción.
    """

    def _accion(self, hilo_vivo: bool, estado: str):
        from src.ui.pro.app import BotAXProApp

        doble = _DoblePro(hilo_vivo, estado)
        BotAXProApp._primary_action(doble)
        return doble.llamadas

    def test_con_motor_corriendo_detiene(self):
        assert self._accion(True, "running") == ["stop"]

    def test_en_reposo_inicia(self):
        assert self._accion(False, "idle") == ["start"]

    def test_en_pausa_detiene(self):
        assert self._accion(True, "paused") == ["stop"]

    def test_estado_running_sin_hilo_tambien_detiene(self):
        """Si el estado dice corriendo, el botón no debe volver a arrancar."""
        assert self._accion(False, "running") == ["stop"]

    def test_el_boton_usa_el_despachador(self):
        """El comando del botón principal debe ser ``_primary_action``, no ``start_bot``."""
        import inspect

        from src.ui.pro.app import BotAXProApp

        fuente = inspect.getsource(BotAXProApp)
        assert "self._primary_action," in fuente
        assert "\"▶   Iniciar motor\", self.start_bot" not in fuente


class TestStopBot:
    """``stop_bot`` no debe mentir: la interfaz pasa a reposo cuando el hilo muere."""

    def _app(self, estado: str):
        from src.ui.pro.app import BotAXProApp

        class _App(_DoblePro):
            stop_event = threading.Event()
            pause_event = threading.Event()
            _pause_mark = None
            _session_paused = 0.0
            toast = None
            _refresh_state_widgets = lambda self: None

            def log(self, _mensaje: str) -> None:
                pass

        app = _App(hilo_vivo=estado != "idle", estado=estado)
        BotAXProApp.stop_bot(app)
        return app

    def test_activa_el_evento_de_parada(self):
        app = self._app("running")
        assert app.stop_event.is_set() is True

    def test_no_fuerza_el_estado_a_idle(self):
        """El estado lo pone el hilo al terminar, no el botón."""
        app = self._app("running")
        assert app._state == "running"

    def test_en_reposo_no_hace_nada(self):
        app = self._app("idle")
        assert app.stop_event.is_set() is False

    def test_limpia_la_pausa(self):
        app = self._app("paused")
        app.pause_event.set()
        app = self._app("paused")
        app.pause_event.set()
        from src.ui.pro.app import BotAXProApp

        BotAXProApp.stop_bot(app)
        assert app.pause_event.is_set() is False
