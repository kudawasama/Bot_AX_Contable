import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import pyautogui
import pytesseract
from PIL import Image

from src.core.config import TESSERACT_CMD
from src.core.event_log import event_log
from src.core.keepawake import temblor_cursor
from src.core.logger import get_logger

logger = get_logger()

# Nombres cortos de imágenes de patrones para formateo de trazas en consola
NOMBRES_IMAGENES: Dict[str, str] = {
    "btn_registrar_menu.png": "Menu",
    "btn_registrar_confirm.png": "Confirmar",
    "checkbox_vacio.png": "Checkbox",
    "check_usuario_marcado.png": "Check-Marcado",
    "Error_Registro.png": "Error-Ventana",
    "Avanzar_Abajo.png": "Scroll",
    "Formularios_Abiertos.png": "FormAbierto",
    "msg_exito_asiento_1.png": "Exito-Ventana",
    "btn_cerrar_info.png": "Cerrar",
    "infolog_exito.png": "Aviso-Exito",
    "infolog_error.png": "Aviso-Error",
}

# Umbral para los avisos del Infolog (texto fijo recortado, sin hora ni conteos).
UMBRAL_AVISO_RESULTADO: float = 0.8

# B1: el ID de diario de AX tiene EXACTAMENTE 8 dígitos. Los límites (?<!\d) / (?!\d)
# evitan que una lectura corrida (9 dígitos) entregue por error los primeros 8.
PATRON_ID_AX: re.Pattern = re.compile(r"(?<!\d)\d{8}(?!\d)")


def nombre_corto(ruta: str) -> str:
    """Devuelve el nombre corto de un archivo de patrón para simplificar logs.

    Args:
        ruta (str): Ruta completa o nombre del archivo patrón.

    Returns:
        str: Nombre descriptivo asignado o el nombre base del archivo.
    """
    base: str = os.path.basename(ruta)
    return NOMBRES_IMAGENES.get(base, base)


# Establecer ruta del binario de Tesseract OCR
pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD

# Configurar el retardo por comando nativo de PyAutoGUI
pyautogui.PAUSE = 0.1


def buscar_y_clickear(
    ruta_imagen: str,
    sector_region: Optional[Tuple[int, int, int, int]] = None,
    confidencialidad: float = 0.8,
    timeout: int = 10,
    mover_hacia_abajo: bool = False,
    wait_only: bool = False,
    stop_event: Optional[threading.Event] = None
) -> Union[Tuple[int, int], bool]:
    """Busca una plantilla de imagen en pantalla y realiza un clic.

    Busca de forma prioritaria en la región especificada y realiza un fallback
    a pantalla completa si no la encuentra.

    Args:
        ruta_imagen (str): Ruta al archivo de imagen patrón.
        sector_region (Optional[Tuple[int, int, int, int]]): Región (x, y, w, h) de búsqueda acotada.
        confidencialidad (float): Confianza mínima de similitud (0.0 a 1.0).
        timeout (int): Tiempo máximo de espera en segundos.
        mover_hacia_abajo (bool): Si es True, presiona la tecla de flecha hacia abajo tras hacer clic.
        wait_only (bool): Si es True, solo localiza el elemento y retorna coordenadas sin clickear.
        stop_event (Optional[threading.Event]): Evento para interrumpir la espera.

    Returns:
        Union[Tuple[int, int], bool]: Coordenadas (x, y) de detección, o False si falla o se cancela.
    """
    if not os.path.exists(ruta_imagen):
        logger.error(f"No se encuentra la imagen: {ruta_imagen}")
        return False

    inicio: float = time.time()

    while time.time() - inicio < timeout:
        if stop_event and stop_event.is_set():
            return False

        try:
            ubicacion: Any = None
            if sector_region:
                # Validar que la región sea más grande que la imagen a buscar
                try:
                    img = Image.open(ruta_imagen)
                    iw, ih = img.size
                    region_efectiva = sector_region
                    if iw > sector_region[2] or ih > sector_region[3]:
                        # Ensanchar la región alrededor de su centro en vez de saltar a pantalla
                        # completa: con sector_b a 1 px de menos, el bot buscaba el botón en toda
                        # la pantalla (814 eventos sector_b_fallback y clics fuera de sitio).
                        region_efectiva = _expandir_region(sector_region, iw, ih)
                        logger.warning(
                            f"Region {sector_region} pequeña para {nombre_corto(ruta_imagen)} ({iw}x{ih}). "
                            f"Ampliando a {region_efectiva}."
                        )
                    try:
                        ubicacion = pyautogui.locateCenterOnScreen(
                            ruta_imagen,
                            region=region_efectiva,
                            confidence=confidencialidad,
                            grayscale=True
                        )
                    except pyautogui.ImageNotFoundException:
                        pass
                except Exception:
                    # Fallback robusto ante error de lectura
                    try:
                        ubicacion = pyautogui.locateCenterOnScreen(
                            ruta_imagen,
                            region=sector_region,
                            confidence=confidencialidad,
                            grayscale=True
                        )
                    except pyautogui.ImageNotFoundException:
                        pass

            # Si no se encontró en la región o no se especificó, buscar en pantalla completa
            if not ubicacion:
                try:
                    ubicacion = pyautogui.locateCenterOnScreen(
                        ruta_imagen,
                        confidence=max(0.7, confidencialidad - 0.1),
                        grayscale=True
                    )
                    if ubicacion and sector_region:
                        # Solo es un fallback de verdad si el punto cae FUERA del sector.
                        # Antes se avisaba siempre, aunque el punto estuviera dentro: el
                        # sector acierta pero la búsqueda regional no alcanza el umbral.
                        dentro = (
                            sector_region[0] <= int(ubicacion[0]) <= sector_region[0] + sector_region[2]
                            and sector_region[1] <= int(ubicacion[1]) <= sector_region[1] + sector_region[3]
                        )
                        if not dentro:
                            logger.warning(f"{nombre_corto(ruta_imagen)} fuera de sector B")
                            event_log("sector_b_fallback", elemento=nombre_corto(ruta_imagen))
                except pyautogui.ImageNotFoundException:
                    pass

            if ubicacion:
                coords: Tuple[int, int] = (int(ubicacion[0]), int(ubicacion[1]))
                if wait_only:
                    logger.info(f"Detectado: {nombre_corto(ruta_imagen)}")
                    return coords

                logger.info(f"Click: {nombre_corto(ruta_imagen)} @ ({coords[0]},{coords[1]})")

                # Desplazar mouse y clickear de manera inmediata
                pyautogui.moveTo(coords[0], coords[1])
                pyautogui.click()

                if mover_hacia_abajo:
                    logger.info("Presionando FLECHA ABAJO para pasar al siguiente registro.")
                    time.sleep(0.3)
                    pyautogui.press('down')

                return coords

        except pyautogui.ImageNotFoundException:
            pass
        except Exception as e:
            logger.error(f"Error durante la búsqueda de imagen: {e}")
            if "fail-safe" in str(e).lower():
                event_log("failsafe_triggered", detalle_error=str(e))

        time.sleep(0.5)

    logger.warning(f"Timeout: {nombre_corto(ruta_imagen)} no encontrado ({timeout}s).")
    return False


def buscar_estado_checkbox(
    ruta_obj_inicial: str,
    ruta_obj_final: str,
    sector_region: Tuple[int, int, int, int],
    timeout: int = 30,
    stop_event: Optional[threading.Event] = None
) -> bool:
    """Espera a que un checkbox cambie visualmente a un estado final (marcado).

    Args:
        ruta_obj_inicial (str): Patrón de origen.
        ruta_obj_final (str): Patrón objetivo.
        sector_region (Tuple[int, int, int, int]): Región de búsqueda del checkbox.
        timeout (int): Límite de tiempo en segundos.
        stop_event (Optional[threading.Event]): Señalizador para interrumpir.

    Returns:
        bool: True si cambia de estado, False si expira el tiempo.
    """
    inicio: float = time.time()
    logger.info(f"Esperando a que aparezca {nombre_corto(ruta_obj_final)}...")

    while time.time() - inicio < timeout:
        if stop_event and stop_event.is_set():
            return False

        try:
             ubicacion = pyautogui.locateCenterOnScreen(
                ruta_obj_final,
                region=sector_region,
                confidence=0.8,
                grayscale=True
             )
             if ubicacion:
                 logger.info("Cambio de estado detectado correctamente.")
                 return True
        except pyautogui.ImageNotFoundException:
             pass

        time.sleep(0.5)

    logger.warning("Timeout esperando cambio de estado en el checkbox.")
    return False


def _mejor_coincidencia(pantalla_gris: Any, ruta_patron: str) -> float:
    """Devuelve la mejor similitud (0.0-1.0) de un patrón sobre una pantalla en gris.

    Usa la misma métrica que PyAutoGUI (``TM_CCOEFF_NORMED``) para que los umbrales
    signifiquen lo mismo que en el resto del módulo. Nunca levanta excepción: un patrón
    ilegible o más grande que la pantalla devuelve 0.0.

    Args:
        pantalla_gris (Any): Imagen de la pantalla en escala de grises (numpy array).
        ruta_patron (str): Ruta del patrón a buscar.

    Returns:
        float: Mejor coincidencia encontrada, entre 0.0 y 1.0.
    """
    try:
        import cv2

        patron = cv2.imread(ruta_patron, cv2.IMREAD_GRAYSCALE)
        if patron is None or pantalla_gris is None:
            return 0.0
        alto, ancho = patron.shape[:2]
        if alto > pantalla_gris.shape[0] or ancho > pantalla_gris.shape[1]:
            return 0.0
        resultado = cv2.matchTemplate(pantalla_gris, patron, cv2.TM_CCOEFF_NORMED)
        return float(resultado.max())
    except Exception as error:  # pragma: no cover - salvaguarda
        logger.warning(f"No se pudo comparar {nombre_corto(ruta_patron)}: {error}")
        return 0.0


def _expandir_region(region: Tuple[int, int, int, int], ancho: int, alto: int) -> Tuple[int, int, int, int]:
    """Amplía una región de búsqueda para que quepa un patrón, sin salirse de la pantalla.

    Conserva el centro de la región y crece lo justo (más un margen de 6 px), de modo que
    una calibración corta por 1-3 px sigue funcionando en su zona y no degrada a una
    búsqueda en pantalla completa.

    Args:
        region (Tuple[int, int, int, int]): Región original (x, y, ancho, alto).
        ancho (int): Ancho del patrón a contener.
        alto (int): Alto del patrón a contener.

    Returns:
        Tuple[int, int, int, int]: Región ampliada que contiene el patrón.
    """
    margen = 6
    x, y, w, h = region
    nuevo_w = max(w, ancho + margen * 2)
    nuevo_h = max(h, alto + margen * 2)
    nuevo_x = int(x - (nuevo_w - w) / 2)
    nuevo_y = int(y - (nuevo_h - h) / 2)
    nuevo_x = max(0, nuevo_x)
    nuevo_y = max(0, nuevo_y)
    return (nuevo_x, nuevo_y, nuevo_w, nuevo_h)


def _captura_pantalla_gris() -> Any:
    """Captura la pantalla actual en escala de grises (sólo lectura)."""
    import cv2
    import numpy as np

    return cv2.cvtColor(np.array(pyautogui.screenshot()), cv2.COLOR_RGB2GRAY)


def scores_aviso_resultado(pantalla_gris: Any = None) -> Dict[str, float]:
    """Devuelve la similitud de cada aviso del Infolog sobre la pantalla actual.

    Se usa para diagnóstico: si el bot vuelve a quedarse esperando, el log muestra los
    números reales en vez de obligar a inferirlos.

    Args:
        pantalla_gris (Any): Imagen en grises; si es ``None`` se captura la pantalla.

    Returns:
        Dict[str, float]: ``{'error': score, 'exito': score}``.
    """
    from src.core.config import INFOLOG_ERROR, INFOLOG_EXITO

    if pantalla_gris is None:
        pantalla_gris = _captura_pantalla_gris()
    return {
        'error': _mejor_coincidencia(pantalla_gris, INFOLOG_ERROR),
        'exito': _mejor_coincidencia(pantalla_gris, INFOLOG_EXITO),
    }


def clasificar_aviso_resultado(pantalla_gris: Any = None) -> Optional[str]:
    """Dice si el Infolog de AX está mostrando un aviso de ÉXITO o de ERROR.

    POR QUÉ EXISTE (incidente 2026-11-17): el fin de ciclo se detectaba comparando
    capturas completas del Infolog (``msg_exito_asiento_1.png`` 340x162 y
    ``Error_Registro.png`` 341x101). Esas capturas incluyen **texto que cambia en cada
    registro**: la hora del mensaje (``Mensaje (14:01:02)``) y el número de asientos
    (``... en el diario: 1``). Resultado medido: con el aviso real en pantalla la
    similitud caía a 0.69 / 0.31, por debajo del umbral (0.8 / 0.9), y el bot se quedaba
    esperando hasta el timeout de 60 minutos con el ciclo ya terminado.

    La solución es comparar sólo fragmentos de texto **fijo**:
      * error  -> "Uno o más errores de DETENCIÓN críticos. Utilice los siguientes..."
      * éxito  -> "Número de asientos registrados en el diario:" (sin los dígitos)

    El error se evalúa primero: si el Infolog mezcla avisos, un error NO debe pasar por
    éxito (marcaría como registrado un diario que falló).

    Args:
        pantalla_gris (Any): Imagen en escala de grises. Si es ``None`` se captura la
            pantalla actual (sólo lectura: no mueve mouse ni teclado).

    Returns:
        Optional[str]: ``'error'``, ``'exito'`` o ``None`` si no hay aviso reconocible.
    """
    try:
        similitudes = scores_aviso_resultado(pantalla_gris)
        if similitudes['error'] >= UMBRAL_AVISO_RESULTADO:
            return 'error'
        if similitudes['exito'] >= UMBRAL_AVISO_RESULTADO:
            return 'exito'
        return None
    except Exception as error:
        logger.warning(f"No se pudo clasificar el aviso de resultado: {error}")
        return None


def esperar_resultado_registro(
    ruta_obj_exito: str,
    ruta_obj_error: str,
    sector_region: Tuple[int, int, int, int],
    timeout: int = 300,
    stop_event: Optional[threading.Event] = None
) -> Optional[str]:
    """Monitorea la pantalla hasta detectar éxito o un pop-up de error de registro en AX.

    Args:
        ruta_obj_exito (str): Patrón de éxito (no utilizado directamente en la lógica interna).
        ruta_obj_error (str): Patrón visual de la ventana de error.
        sector_region (Tuple[int, int, int, int]): Región del Sector A.
        timeout (int): Límite de espera en segundos (hasta 1 hora).
        stop_event (Optional[threading.Event]): Interrupción de la interfaz.

    Returns:
        Optional[str]: 'exito', 'error', 'cancelado' o None si ocurre timeout.
    """
    inicio: float = time.time()
    logger.info(f"Esperando resultado (timeout: {timeout/60:.0f}min)...")

    ultimo_mensaje: float = inicio
    ultimo_jiggle: float = inicio
    captura_aviso: bool = False
    while time.time() - inicio < timeout:
        if stop_event and stop_event.is_set():
            return 'cancelado'

        ahora = time.time()
        # Temblor del cursor cada 12 s: mantiene despierta la pantalla durante las esperas
        # largas (registros de hasta 824 s medidos).
        #
        # IMPORTANTE (incidente 2026-11-27): el temblor DEBE usar mouse_event, no
        # pyautogui.moveRel. Medido con GetLastInputInfo: tras moveRel (SetCursorPos) la
        # inactividad seguía subiendo (11,5 s -> 12,0 s), o sea que NO reiniciaba el
        # temporizador; con mouse_event bajó a 0,3 s. Por eso el equipo se suspendía y el
        # escritorio remoto mataba la sesión. `temblor_cursor` encapsula la vía correcta.
        #
        # NO sustituir esto por SetThreadExecutionState/ctypes sueltos: el vigilante de la
        # sesión (src/core/keepawake.py) ya lo pide; aquí solo se refuerza la inactividad.
        if ahora - ultimo_jiggle > 12:
            temblor_cursor()
            ultimo_jiggle = ahora

        # Captura única por iteración: se reutiliza para clasificar el aviso y para las
        # trazas de diagnóstico (antes se capturaba la pantalla varias veces por vuelta).
        try:
            pantalla_gris = _captura_pantalla_gris()
        except Exception:
            pantalla_gris = None

        # Loguear progreso cada 30 segundos, con las similitudes reales de los avisos
        if ahora - ultimo_mensaje > 30:
            similitudes = scores_aviso_resultado(pantalla_gris)
            logger.info(
                f"...esperando ({int(ahora - inicio)}s) "
                f"aviso: exito={similitudes['exito']:.2f} error={similitudes['error']:.2f}"
            )
            ultimo_mensaje = ahora

        # Diagnóstico: a los 90 s sin ningún aviso reconocible se guarda una captura.
        # Sin ella no se puede saber qué quedó en pantalla cuando el registro no arrancó
        # (el 2026-11-18 la sesión esperó 60 min y no había ni un aviso visible).
        if not captura_aviso and ahora - inicio > 90:
            captura_aviso = True
            _ruta_diag = capturar_pantalla_error("resultado_sin_aviso")
            event_log("resultado_sin_aviso", segundos=int(ahora - inicio), captura_path=_ruta_diag)
            logger.warning(
                f"Sin aviso reconocible tras {int(ahora - inicio)}s: captura guardada en {_ruta_diag}"
            )

        # 0. Aviso del Infolog por texto FIJO (solución del incidente 2026-11-17).
        #    Va antes que los patrones completos porque éstos incluyen la hora y el
        #    número de asientos, que cambian en cada registro.
        aviso = clasificar_aviso_resultado(pantalla_gris)
        if aviso == 'error':
            logger.warning("-> ERROR de Registro AX! (aviso del Infolog)")
            event_log("result_error_ax", origen="infolog")
            return 'error'
        if aviso == 'exito':
            logger.info("-> EXITO! (aviso del Infolog confirmado)")
            event_log("result_exito_popup", origen="infolog")
            pyautogui.press('esc')
            time.sleep(0.3)
            pyautogui.press('enter')
            time.sleep(0.5)
            return 'exito'

        # 1. Buscar ventana modal de éxito en toda la pantalla
        try:
             from src.core.config import MSG_EXITO_ASIENTO
             ubi_popup = pyautogui.locateCenterOnScreen(
                MSG_EXITO_ASIENTO,
                confidence=0.8,
                grayscale=True
             )
             if ubi_popup:
                 logger.info("-> EXITO! (pop-up confirmado)")
                 event_log("result_exito_popup")
                 pyautogui.press('esc')
                 time.sleep(0.3)
                 pyautogui.press('enter')
                 time.sleep(0.5)
                 return 'exito'
        except pyautogui.ImageNotFoundException:
             pass

        # 2. Buscar ventana de error en pantalla completa
        try:
             ubi_error = pyautogui.locateCenterOnScreen(
                ruta_obj_error,
                confidence=0.9,
                grayscale=True
             )
             if ubi_error:
                 logger.warning("-> ERROR de Registro AX!")
                 event_log("result_error_ax")
                 return 'error'
        except pyautogui.ImageNotFoundException:
             pass

        time.sleep(1)

    return None


ESCALA_OCR: int = 2


def _escalar_para_ocr(imagen: Image.Image, factor: int = ESCALA_OCR) -> Image.Image:
    """Amplía el recorte del ID antes de pasarlo a Tesseract.

    POR QUÉ (v-00.42.00): con la región de 110x28 px tal cual, Tesseract devolvía
    cadena vacía en filas cuyo ID es perfectamente legible, y el motor saltaba la
    casilla como "ID ilegible". Medido sobre 4 capturas reales del 2026-11-19
    (80 casillas con fila de diario): sin escalar 5/80 (6 %), con ampliación x2
    76/80 (95 %), y los 76 IDs leídos coinciden con los del recorte original
    (0 discrepancias, así que ampliar no inventa dígitos). Las 4 lecturas que
    siguen fallando tampoco se leen a x6: son filas sin diario.

    Args:
        imagen (Image.Image): Recorte en escala de grises de la región del ID.
        factor (int): Multiplicador del tamaño (2 por defecto).

    Returns:
        Image.Image: La imagen ampliada, o la original si ``factor <= 1``.
    """
    if factor <= 1:
        return imagen
    return imagen.resize((imagen.width * factor, imagen.height * factor), Image.LANCZOS)


def leer_id_diario(coord_checkbox: Tuple[int, int]) -> str:
    """Extrae mediante Tesseract OCR el identificador de diario a la derecha del checkbox.

    Args:
        coord_checkbox (Tuple[int, int]): Centro (x, y) de la casilla de origen.

    Returns:
        str: Los 8 dígitos del ID de AX, o ``"ERROR_LECTURA"`` si la lectura es dudosa
        (no hay un único número de 8 dígitos). Ya no devuelve texto arbitrario del OCR:
        procesar un identificador dudoso registraría un diario equivocado.
    """
    cx, cy = coord_checkbox
    from src.core.config import obtener_offset_ocr
    ox, oy, ow, oh = obtener_offset_ocr()
    region_texto: Tuple[int, int, int, int] = (int(cx) + ox, int(cy) + oy, ow, oh)

    try:
        # Captura de pantalla en la sección derecha del checkbox
        screenshot = pyautogui.screenshot(region=region_texto)
        screenshot = screenshot.convert('L')  # Convertir a escala de grises
        # v-00.42.00: ampliar antes del OCR. Sin esto Tesseract devolvía '' en filas
        # cuyo ID sí es legible y la casilla se saltaba como "ID ilegible".
        screenshot = _escalar_para_ocr(screenshot)

        # Modo 7 de Tesseract: tratar la imagen como una línea de texto
        texto: str = pytesseract.image_to_string(screenshot, config='--psm 7').strip()
        # Filtrar caracteres de texto alfanuméricos y guiones
        texto = "".join(c for c in texto if c.isalnum() or c == '-')

        # B1: validar ANTES de usar. Si el OCR devuelve basura, un ID de 7 dígitos, una
        # lectura corrida o dos números distintos, se devuelve "ERROR_LECTURA" y el motor
        # (B1b) salta la casilla: no se registra ni se lista un diario equivocado.
        coincidencias: List[str] = PATRON_ID_AX.findall(texto)
        if len(set(coincidencias)) == 1:
            return coincidencias[0]

        logger.warning(
            f"OCR dudoso en {coord_checkbox}: {texto!r}. El ID de AX tiene 8 dígitos; "
            "no se procesa el diario para no registrar un identificador equivocado."
        )
        return "ERROR_LECTURA"
    except Exception as e:
        logger.error(f"Error en OCR: {e}")
        return "ERROR_LECTURA"


MAX_CAPTURAS_ERROR: int = 50


def _rotar_capturas(directorio: Path, max_archivos: int = MAX_CAPTURAS_ERROR) -> None:
    """Elimina las capturas de error más antiguas cuando se supera el máximo.

    POR QUÉ (tarea B3 del plan): cada error guarda una captura de pantalla completa
    (≈0,5 MB) bajo ``logs/capturas/`` en Google Drive. Tras meses de operación se acumulan
    cientos de archivos y el disco no es infinito. Se conservan las ``max_archivos`` más
    recientes (FIFO por fecha de modificación) y se borra el resto.

    Nunca levanta excepción: la captura es evidencia de diagnóstico y su limpieza no debe
    interrumpir al bot.

    Args:
        directorio (Path): Carpeta de capturas.
        max_archivos (int): Cuántas capturas conservar (50 por defecto).
    """
    try:
        archivos: List[Path] = sorted(
            directorio.glob("error_*.png"), key=lambda archivo: archivo.stat().st_mtime
        )
        sobrantes: int = max(0, len(archivos) - max_archivos)
        for archivo in archivos[:sobrantes]:
            archivo.unlink(missing_ok=True)
        if sobrantes:
            logger.info(f"Retención de capturas: {sobrantes} archivo(s) antiguo(s) eliminado(s).")
    except Exception as e:
        logger.warning(f"No se pudieron rotar las capturas de error: {e}")


def capturar_pantalla_error(id_diario: str = "global") -> Optional[str]:
    """Captura una snapshot de la pantalla completa ante fallas críticas y la guarda.

    Args:
        id_diario (str): Identificador del diario asociado a la captura.

    Returns:
        Optional[str]: Ruta completa del archivo PNG guardado, o None si falla.
    """
    try:
        # Ruta de destino de capturas bajo logs/capturas/ en la raíz del proyecto
        from src.core.config import BASE_DIR
        carpeta_capturas: str = os.path.join(BASE_DIR, "logs", "capturas")
        os.makedirs(carpeta_capturas, exist_ok=True)

        ahora: datetime = datetime.now()
        timestamp: str = ahora.strftime("%Y-%m-%d_%H%M%S")
        nombre_archivo: str = f"error_{id_diario}_{timestamp}.png"
        ruta_completa: str = os.path.join(carpeta_capturas, nombre_archivo)

        screenshot = pyautogui.screenshot()
        screenshot.save(ruta_completa)
        logger.info(f"Captura de pantalla guardada en: {ruta_completa}")
        _rotar_capturas(Path(carpeta_capturas))
        return ruta_completa
    except Exception as e:
        logger.error(f"No se pudo realizar la captura de pantalla: {e}")
        return None


def normalizar_id_diario(id_ocr: str) -> str:
    """Extrae y normaliza el ID de diario leído por OCR a su forma canónica (dígitos).

    Args:
        id_ocr (str): Texto en bruto decodificado por OCR.

    Returns:
        str: ID numérico normalizado de al menos 6 dígitos, o el texto limpio.
    """
    digitos = re.findall(r'\d{6,}', id_ocr)
    if digitos:
        return digitos[0]
    return id_ocr.strip().upper()
