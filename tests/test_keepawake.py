"""Pruebas del anti-suspensión (``src/core/keepawake.py``).

Contexto del incidente (2026-11-27): el anti-suspensión llamaba a
``pyautogui.moveRel``, que mueve el cursor con ``SetCursorPos`` y **no** reinicia
el temporizador de inactividad de Windows. El equipo se suspendía, el escritorio
remoto caía y el proceso del bot moría. Medido con ``GetLastInputInfo``:
``moveRel`` dejaba la inactividad en 12,0 s (no reiniciaba); ``mouse_event`` la
dejaba en 0,3 s (sí reiniciaba).

Estas pruebas no tocan la pantalla: usan acciones inyectadas.
"""

import sys
import time

import pytest

from src.core import keepawake


class _Contador:
    """Acción inyectada que cuenta cuántas veces se ejecuta."""

    def __init__(self, fallar_en=None) -> None:
        self.llamadas = 0
        self.fallar_en = fallar_en

    def __call__(self) -> None:
        self.llamadas += 1
        if self.fallar_en is not None and self.llamadas == self.fallar_en:
            raise RuntimeError("fallo simulado")


class TestTemblorCursor:
    """El temblor debe usar la vía nativa (mouse_event) en Windows."""

    def test_usa_mouse_event_y_vuelve_al_origen(self, monkeypatch):
        """Se envían dos movimientos opuestos: el cursor termina donde estaba."""
        eventos = []

        class _User32Falso:
            def mouse_event(self, flag, dx, dy, datos, extra):
                eventos.append((flag, dx))

        falso = type("W", (), {"windll": type("D", (), {})()})()
        falso.windll.user32 = _User32Falso()
        monkeypatch.setattr(keepawake.ctypes, "windll", falso.windll)
        monkeypatch.setattr(keepawake, "_es_windows", lambda: True)

        assert keepawake.temblor_cursor(3) is True
        assert [dx for _flag, dx in eventos] == [3, -3]
        assert sum(dx for _flag, dx in eventos) == 0, "el cursor debe volver al origen"

    def test_flag_es_mousemove(self, monkeypatch):
        """La bandera debe ser MOUSEEVENTF_MOVE (evento de entrada real)."""
        eventos = []

        class _User32Falso:
            def mouse_event(self, flag, dx, dy, datos, extra):
                eventos.append(flag)

        falso = type("W", (), {"windll": type("D", (), {})()})()
        falso.windll.user32 = _User32Falso()
        monkeypatch.setattr(keepawake.ctypes, "windll", falso.windll)
        monkeypatch.setattr(keepawake, "_es_windows", lambda: True)

        keepawake.temblor_cursor()
        assert eventos == [0x0001, 0x0001]


class TestPedirNoSuspender:
    """Petición a Windows de no suspender ni apagar la pantalla."""

    def test_sin_windows_devuelve_false(self, monkeypatch):
        """En otros sistemas la petición no aplica."""
        monkeypatch.setattr(keepawake, "_es_windows", lambda: False)
        assert keepawake.pedir_no_suspender() is False

    def test_activo_incluye_sistema_y_pantalla(self, monkeypatch):
        """Activo debe pedir ES_SYSTEM_REQUIRED y ES_DISPLAY_REQUIRED."""
        capturado = {}

        class _Kernel32Falso:
            def SetThreadExecutionState(self, flags):
                capturado["flags"] = flags
                return 1

        falso = type("W", (), {"windll": type("D", (), {})()})()
        falso.windll.kernel32 = _Kernel32Falso()
        monkeypatch.setattr(keepawake.ctypes, "windll", falso.windll)
        monkeypatch.setattr(keepawake, "_es_windows", lambda: True)

        assert keepawake.pedir_no_suspender(True) is True
        flags = capturado["flags"]
        assert flags & keepawake._ES_CONTINUOUS
        assert flags & keepawake._ES_SYSTEM_REQUIRED
        assert flags & keepawake._ES_DISPLAY_REQUIRED

        keepawake.pedir_no_suspender(False)
        assert capturado["flags"] == keepawake._ES_CONTINUOUS


class TestKeepAwake:
    """Hilo vigilante: late mientras la sesión está viva y para al pedirlo."""

    def test_late_al_menos_una_vez_y_para(self):
        """El primer latido es inmediato y ``detener`` corta el hilo."""
        accion = _Contador()
        vigilante = keepawake.KeepAwake(intervalo=1.0, accion=accion).iniciar()
        try:
            limite = time.time() + 2.0
            while accion.llamadas == 0 and time.time() < limite:
                time.sleep(0.02)
            assert accion.llamadas >= 1
            assert vigilante.esta_vivo() is True
        finally:
            vigilante.detener()

        assert vigilante.esta_vivo() is False
        assert vigilante.latidos >= 1

    def test_iniciar_es_idempotente(self):
        """Dos llamadas a ``iniciar`` no crean dos hilos."""
        accion = _Contador()
        vigilante = keepawake.KeepAwake(intervalo=30.0, accion=accion)
        try:
            vigilante.iniciar()
            primero = vigilante._hilo
            vigilante.iniciar()
            assert vigilante._hilo is primero
        finally:
            vigilante.detener()

    def test_no_propaga_errores_de_la_accion(self):
        """Un fallo del temblor no puede tumbar la sesión del bot."""
        accion = _Contador(fallar_en=1)
        mensajes = []
        vigilante = keepawake.KeepAwake(
            intervalo=1.0, accion=accion, log=mensajes.append
        ).iniciar()
        try:
            limite = time.time() + 2.0
            while not mensajes and time.time() < limite:
                time.sleep(0.02)
        finally:
            vigilante.detener()

        assert any("Fallo en el latido" in m for m in mensajes)
        assert vigilante.latidos == 0

    def test_gestor_de_contexto(self):
        """``with`` arranca y detiene el vigilante."""
        vigilante = keepawake.KeepAwake(intervalo=30.0, accion=_Contador())
        with vigilante:
            assert vigilante.esta_vivo() is True
        assert vigilante.esta_vivo() is False

    def test_intervalo_minimo_de_un_segundo(self):
        """Un intervalo absurdo no debe convertir el vigilante en un bucle loco."""
        assert keepawake.KeepAwake(intervalo=0.01)._accion is not None
        assert keepawake.KeepAwake(intervalo=0.01).intervalo == 1.0

    def test_crear_vigilante(self):
        """El helper devuelve una instancia sin arrancar."""
        vigilante = keepawake.crear_vigilante(intervalo=5.0)
        assert isinstance(vigilante, keepawake.KeepAwake)
        assert vigilante.esta_vivo() is False
        assert vigilante.intervalo == 5.0
