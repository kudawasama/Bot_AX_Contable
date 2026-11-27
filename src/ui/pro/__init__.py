"""Paquete de la interfaz profesional (UI Pro) del Bot AX Contable.

Convive con la interfaz clásica (``src.ui.gui_classic``) sin sustituirla: la
aplicación de producción sigue lanzándose con el mismo comando y este paquete
solo se activa de forma explícita (``python -m src.ui.pro``).

Arquitectura del paquete (Clean Architecture, convención modular
``modulo/submodulo/archivo.py``):

* ``theme``    — tokens de diseño (color, tipografía, radios, espaciado).
* ``widgets``  — componentes reutilizables (tarjetas, KPI, gráficos, consola).
* ``app``      — ventana principal y orquestación del estado del motor.
"""
