"""keepawake.py — Evita que el PC se suspenda (y que muera la sesión) mientras el bot trabaja.

Motivo (incidente 2026-11-27): el anti-suspensión anterior usaba
``pyautogui.moveRel`` cada 12 s. En Windows esa función mueve el cursor con
``SetCursorPos``, que **no genera eventos de entrada**: ``GetLastInputInfo`` sigue
contando inactividad. Medido en el equipo de producción
(``GetLastInputInfo`` antes/después del "temblor"):

    idle antes            : 11.5 s
    tras pyautogui.moveRel: 12.0 s  -> NO reinicia
    tras mouse_event      :  0.3 s  -> SÍ reinicia

Consecuencia real: el equipo se suspendía, el escritorio remoto caía y el proceso
del bot moría a mitad de sesión.

Este módulo aplica dos defensas complementarias:

1. ``SetThreadExecutionState`` con ``ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED``
   mientras el hilo vigilante siga vivo: petición explícita al sistema de "no
   suspendas ni apagues la pantalla".
2. Temblor del cursor con ``mouse_event(MOUSEEVENTF_MOVE)`` cada ``intervalo``
   segundos. A diferencia de ``SetCursorPos``, ``mouse_event`` **sí** genera
   eventos de entrada y reinicia ``GetLastInputInfo``, que es lo que vigilan el
   protector de pantalla y las políticas de inactividad del dominio. El
   desplazamiento es de ida y vuelta (±3 px), así que el cursor termina donde
   estaba y no interfiere con el bot.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from typing import Callable, Optional

#: Cada cuántos segundos se refresca la inactividad por defecto.
INTERVALO_POR_DEFECTO: float = 25.0

#: Píxeles que se mueve el cursor (ida y vuelta) en cada temblor.
DESPLAZAMIENTO: int = 3

#: ``MOUSEEVENTF_MOVE`` de Win32: movimiento relativo que sí cuenta como entrada.
_MOUSEEVENTF_MOVE: int = 0x0001
_ES_CONTINUOUS: int = 0x80000000
_ES_SYSTEM_REQUIRED: int = 0x00000001
_ES_DISPLAY_REQUIRED: int = 0x00000002


def _es_windows() -> bool:
    """Indica si se está ejecutando sobre Windows.

    Returns:
        bool: ``True`` en Windows, ``False`` en cualquier otro sistema.
    """
    return sys.platform.startswith("win")


def pedir_no_suspender(activo: bool = True) -> bool:
    """Solicita al sistema que no suspenda ni apague la pantalla.

    La marca es **por hilo**: debe llamarse desde el hilo que permanecerá vivo
    (el vigilante). Al terminar ese hilo el sistema recupera su política normal.

    Args:
        activo (bool): ``True`` para pedir el bloqueo, ``False`` para liberarlo.

    Returns:
        bool: ``True`` si la llamada fue aceptada por el sistema.
    """
    if not _es_windows():
        return False
    try:
        flags = _ES_CONTINUOUS
        if activo:
            flags |= _ES_SYSTEM_REQUIRED | _ES_DISPLAY_REQUIRED
        return bool(ctypes.windll.kernel32.SetThreadExecutionState(flags))
    except Exception:
        return False


def temblor_cursor(desplazamiento: int = DESPLAZAMIENTO) -> bool:
    """Mueve el cursor ±``desplazamiento`` px generando un evento de entrada real.

    Se usa ``mouse_event`` porque ``pyautogui.moveRel`` (``SetCursorPos``) **no**
    reinicia el temporizador de inactividad de Windows. Si la llamada nativa
    falla (o no es Windows) se recurre a ``pyautogui.moveRel`` como último
    recurso, que al menos mueve el cursor.

    Args:
        desplazamiento (int): Píxeles de ida y vuelta (por defecto 3).

    Returns:
        bool: ``True`` si el temblor se ejecutó por la vía nativa.
    """
    if _es_windows():
        try:
            ctypes.windll.user32.mouse_event(
                _MOUSEEVENTF_MOVE, desplazamiento, 0, 0, 0
            )
            ctypes.windll.user32.mouse_event(
                _MOUSEEVENTF_MOVE, -desplazamiento, 0, 0, 0
            )
            return True
        except Exception:
            pass
    try:  # pragma: no cover - reserva para entornos sin mouse_event
        import pyautogui

        pyautogui.moveRel(desplazamiento, 0)
        pyautogui.moveRel(-desplazamiento, 0)
    except Exception:
        return False
    return False


class KeepAwake:
    """Hilo vigilante que mantiene el equipo despierto durante una sesión.

    Ejemplo:
        >>> vigilante = KeepAwake().iniciar()
        >>> ...  # trabajo largo
        >>> vigilante.detener()

    Attributes:
        intervalo (float): Segundos entre temblores.
        latidos (int): Número de temblores ejecutados (útil para diagnóstico).
    """

    def __init__(
        self,
        intervalo: float = INTERVALO_POR_DEFECTO,
        accion: Optional[Callable[[], object]] = None,
        log: Optional[Callable[[str], None]] = None,
    ) -> None:
        """Inicializa el vigilante sin arrancar el hilo.

        Args:
            intervalo (float): Segundos entre temblores (mínimo 1 s).
            accion (Optional[Callable]): Acción a ejecutar en cada latido; por
                defecto ``temblor_cursor``. Se inyecta en las pruebas.
            log (Optional[Callable[[str], None]]): Receptor de mensajes.
        """
        self.intervalo: float = max(float(intervalo), 1.0)
        self._accion: Callable[[], object] = accion or temblor_cursor
        self._log = log or (lambda _msg: None)
        self._stop: threading.Event = threading.Event()
        self._hilo: Optional[threading.Thread] = None
        self._lock: threading.Lock = threading.Lock()
        self.latidos: int = 0
        self.proteccion_so: bool = False

    # -- ciclo de vida -----------------------------------------------------

    def iniciar(self) -> "KeepAwake":
        """Arranca el hilo vigilante (idempotente).

        Returns:
            KeepAwake: La propia instancia, para encadenar.
        """
        with self._lock:
            if self._hilo is not None and self._hilo.is_alive():
                return self
            self._stop.clear()
            self._hilo = threading.Thread(
                target=self._bucle, name="keepawake", daemon=True
            )
            self._hilo.start()
        return self

    def detener(self, timeout: float = 2.0) -> None:
        """Detiene el hilo vigilante y libera la petición al sistema.

        Args:
            timeout (float): Segundos máximos de espera a que el hilo termine.
        """
        self._stop.set()
        hilo = self._hilo
        if hilo is not None and hilo.is_alive():
            hilo.join(timeout=timeout)
        self._hilo = None
        if self.proteccion_so:
            pedir_no_suspender(False)
            self.proteccion_so = False

    def esta_vivo(self) -> bool:
        """Indica si el hilo vigilante está activo.

        Returns:
            bool: ``True`` si el hilo existe y sigue vivo.
        """
        return self._hilo is not None and self._hilo.is_alive()

    def __enter__(self) -> "KeepAwake":
        """Permite usar el vigilante como gestor de contexto."""
        return self.iniciar()

    def __exit__(self, *_exc) -> None:
        """Detiene el vigilante al salir del bloque ``with``."""
        self.detener()

    # -- interno -----------------------------------------------------------

    def _bucle(self) -> None:
        """Bucle del hilo: pide no suspender y late hasta que se le pida parar."""
        self.proteccion_so = pedir_no_suspender(True)
        if self.proteccion_so:
            self._log("[Anti-suspensión] El sistema no suspenderá ni apagará la pantalla.")
        else:
            self._log("[Anti-suspensión] Aviso: el sistema rechazó la petición; "
                      "se usará solo el temblor del cursor.")
        # Primer latido inmediato: confirma que la vía elegida funciona.
        self._latir()
        while not self._stop.wait(self.intervalo):
            self._latir()

    def _latir(self) -> None:
        """Ejecuta una acción anti-inactividad y actualiza el contador."""
        try:
            self._accion()
            self.latidos += 1
        except Exception as exc:  # nunca tumbar la sesión por el vigilante
            self._log(f"[Anti-suspensión] Fallo en el latido: {exc}")


def crear_vigilante(
    intervalo: float = INTERVALO_POR_DEFECTO,
    log: Optional[Callable[[str], None]] = None,
) -> KeepAwake:
    """Crea un ``KeepAwake`` listo para usarse pero sin arrancar.

    Args:
        intervalo (float): Segundos entre temblores.
        log (Optional[Callable[[str], None]]): Receptor de mensajes.

    Returns:
        KeepAwake: Instancia configurada.
    """
    return KeepAwake(intervalo=intervalo, log=log)


if __name__ == "__main__":  # pragma: no cover - utilidad manual
    vigilante = crear_vigilante(5.0, log=print).iniciar()
    try:
        time.sleep(20)
    finally:
        vigilante.detener()
    print(f"Latidos: {vigilante.latidos} · protección del SO: {vigilante.proteccion_so}")
