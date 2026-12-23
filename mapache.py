"""Mapache: ordena tus carpetas desde la bandeja del sistema. Interfaz y arranque."""
from __future__ import annotations

import json
import math
import os
import queue
import re
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QAbstractAnimation, QEasingCurve, QFile, QObject, QPoint, QPointF, QSize, QStandardPaths, Qt, QThread,
    QTimer, QUrl, QVariantAnimation, Signal)
from PySide6.QtGui import QAction, QColor, QCursor, QDesktopServices, QIcon, QPainter, QPen, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket, QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
    QFormLayout, QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QSystemTrayIcon, QTableWidget, QTableWidgetItem,
    QTabWidget, QVBoxLayout, QWidget)

import actualizar
from motor import Motor, Regla, carpeta_peligrosa, es_mas_nueva, leer_horas

NOMBRE = "Mapache"
VERSION = "2.1"         # tiene que coincidir con la etiqueta de la versión (v2.1)
REPO = "hectoormv/Mapache"
CONGELADO = bool(getattr(sys, "frozen", False))     # True en el .exe
AQUI = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
MODOS = [("revisar", "Revisar antes de mover"), ("auto", "Automático"), ("pausa", "En pausa")]
CLAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"

ESTILO = """
* { font-family: "Segoe UI", "Noto Sans", sans-serif; font-size: 10pt; color: #f5f5f4; }
QMainWindow, QDialog, QMessageBox { background: #0a0a0a; }
QTabWidget::pane { border: 0; }
QTabBar::tab { padding: 10px 16px; color: #a8a29e; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: #ffffff; border-bottom-color: #fbbf24; }
QTabBar::tab:hover { color: #ffffff; }
QTableWidget { background: #141210; alternate-background-color: #1a1512; border: 1px solid #2b2723;
  border-radius: 6px; selection-background-color: #4a3710; selection-color: #ffffff; }
QTableWidget::item { padding: 4px 8px; }
QHeaderView::section { background: #141210; color: #a8a29e; border: 0;
  border-bottom: 1px solid #2b2723; padding: 8px; }
QPushButton { background: #1c1917; border: 1px solid #3a342e; border-radius: 6px; padding: 7px 14px; }
QPushButton:hover { background: #292420; }
QPushButton:focus { border-color: #fbbf24; }
QPushButton:disabled { color: #78716c; background: #12100e; border-color: #2b2723; }
QPushButton#principal { background: #fbbf24; border-color: #fbbf24; color: #1a1305; font-weight: 600; }
QPushButton#principal:hover { background: #fcd34d; }
QPushButton#principal:disabled { background: #12100e; border-color: #2b2723; color: #78716c; }
QLineEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox { background: #0f0d0c; border: 1px solid #3a342e;
  border-radius: 6px; padding: 6px 8px; selection-background-color: #4a3710; }
QLineEdit:focus, QPlainTextEdit:focus, QAbstractSpinBox:focus, QComboBox:focus { border-color: #fbbf24; }
QComboBox QAbstractItemView, QMenu { background: #141210; border: 1px solid #3a342e;
  selection-background-color: #4a3710; }
QMenu::item { padding: 6px 20px; } QMenu::item:selected { background: #4a3710; }
QMenu::separator { height: 1px; background: #3a342e; margin: 4px 0; }
QToolTip { background: #1c1917; border: 1px solid #3a342e; }
QCheckBox::indicator, QTableView::indicator { width: 16px; height: 16px; border-radius: 4px;
  border: 1px solid #6f675f; background: #0f0d0c; }
QCheckBox::indicator:checked, QTableView::indicator:checked { background: #fbbf24;
  border-color: #fbbf24; image: url("%MARCA%"); }
QCheckBox::indicator:disabled, QTableView::indicator:disabled { border-color: #3a342e; }
QCheckBox:disabled { color: #78716c; }
QLabel#titulo { font-size: 13pt; font-weight: 600; } QLabel#suave { color: #a8a29e; }
"""


# Tema claro: cada color oscuro y su pareja.
CLARO = dict(zip(
    "f5f5f4 0a0a0a a8a29e ffffff fbbf24 141210 1a1512 2b2723 4a3710 1c1917 3a342e 292420"
    " 78716c 12100e 1a1305 fcd34d 0f0d0c 6f675f a3cf8a fb923c".split(),
    "1c1917 faf8f5 6b645c 0c0a09 d97706 ffffff f7f4ef e7e0d6 fde9b8 f1ece4 d6cdc0 e8e1d6"
    " a39a8f f5f1eb 1a1305 f59e0b ffffff a09587 3f7a26 b4460a".split()))
_claro = False


def tono(color: str) -> str:
    return "#" + CLARO[color[1:]] if _claro else color


def poner_tema(app: QApplication, tema: str) -> None:
    global _claro
    _claro = tema == "claro" or (tema == "auto" and app.styleHints().colorScheme() == Qt.ColorScheme.Light)
    estilo = re.sub(r"#[0-9a-f]{6}\b", lambda m: tono(m[0]), ESTILO)
    app.setStyleSheet(estilo.replace("%MARCA%", (AQUI / "marca.png").as_posix()))


def a_papelera(ruta: str) -> None:
    f = QFile(ruta)
    if not f.moveToTrash():
        raise OSError(f.errorString())


# El panel de la bandeja tiene colores propios y es oscuro con cualquier tema.
ESTILO_PANEL = """
* { color: #f5f5f4; }
QFrame#panel { background: #0a0a0a; border: 1px solid #2b2723; }
QFrame#cabecera { background: #1a1512; border: 0; }
QFrame#raya { background: #2b2723; border: 0; }
QLabel { background: transparent; }
QLabel#nombre { font-size: 11pt; font-weight: 600; }
QLabel#seccion { color: #a8a29e; font-size: 9pt; font-weight: 600; }
QLabel#dato { color: #a8a29e; font-size: 9pt; }
QLabel#version { font-size: 9pt; font-weight: 600; }
QPushButton { background: transparent; border: 1px solid #2f2b27; border-radius: 8px; padding: 0 12px;
  font-size: 10.5pt; font-weight: 600; }
QPushButton:hover { background: #1c1917; }
QPushButton:focus { border-color: #fbbf24; }
QPushButton#principal { background: #fbbf24; border-color: #fbbf24; color: #1a1305; }
QPushButton#principal:hover { background: #fcd34d; border-color: #fcd34d; }
QPushButton#principal:focus { border-color: #ffffff; }
QPushButton#principal:disabled { background: #fbbf24; border-color: #fbbf24; color: #1a1305; }
QPushButton#bajar { background: #fbbf24; border: 1px solid #fbbf24; border-radius: 6px; color: #1a1305;
  font-size: 9pt; }
QPushButton#bajar:disabled { background: #4a3710; border-color: #4a3710; color: #f5f5f4; }
QPushButton#bajar:hover:enabled { background: #fcd34d; }
QPushButton#cabeza { border-color: transparent; border-radius: 6px; padding: 0; }
QPushButton#cabeza:hover { background: #2b2723; }
QPushButton#cabeza:focus { border-color: #fbbf24; }
QFrame#nueva { background: #1d170a; border: 1px solid #6b4f12; border-radius: 8px; }
QProgressBar { background: #292524; border: 0; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: #fbbf24; border-radius: 3px; }
QToolTip { background: #1a1512; border: 1px solid #2b2723; }
"""


_animar = True


def poner_animaciones(si: bool) -> None:
    """Se apagan también si en Windows están quitados los efectos de animación."""
    global _animar
    if si and os.name == "nt":
        import ctypes
        activas = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(activas), 0)
        si = bool(activas.value)
    _animar = si


def animar(dueno: QObject, desde, hasta, ms: int, paso, fin=None, espera: int = 0,
           curva=QEasingCurve.OutCubic) -> QVariantAnimation | None:
    """Llama a paso(valor) de «desde» a «hasta». Sin animaciones, va directo al final."""
    if not _animar:
        paso(hasta)
        if fin:
            fin()
        return None
    a = QVariantAnimation(dueno)
    a.setStartValue(desde)
    a.setEndValue(hasta)
    a.setDuration(ms)
    a.setEasingCurve(curva)
    a.valueChanged.connect(paso)
    if fin:
        a.finished.connect(fin)
    paso(desde)
    if espera:
        QTimer.singleShot(espera, a, lambda: a.start(QAbstractAnimation.DeleteWhenStopped))
    else:
        a.start(QAbstractAnimation.DeleteWhenStopped)
    return a


def dibujo(cual: str, color: str, giro: float = 0) -> QIcon:
    """Iconos de línea del panel, en una cuadrícula de 24x24."""
    im = QPixmap(96, 96)
    im.fill(Qt.transparent)
    p = QPainter(im)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(4, 4)
    p.translate(12, 12)
    p.rotate(giro)
    p.translate(-12, -12)
    p.setPen(QPen(QColor(color), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if cual == "huella":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        for x, y in ((4.5, 11), (9, 6), (15, 6), (19.5, 11)):
            p.drawEllipse(QPointF(x, y), 2.1, 2.8)
        p.drawEllipse(QPointF(12, 16.5), 5.2, 4.3)
    elif cual == "carpeta":
        p.drawPolyline([QPointF(*q) for q in ((3, 19), (3, 5), (9, 5), (11, 8), (21, 8), (21, 19), (3, 19))])
    elif cual == "ventana":
        p.drawRoundedRect(3, 4, 18, 16, 2, 2)
        p.drawLine(3, 9, 21, 9)
    elif cual == "hecho":
        p.setPen(QPen(QColor(color), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(5, 12.5), QPointF(10, 17.5), QPointF(19.5, 7)])
    elif cual == "cerrar":
        p.drawLine(6, 6, 18, 18)
        p.drawLine(18, 6, 6, 18)
    p.end()
    icono = QIcon(im)
    icono.addPixmap(im, QIcon.Disabled)     # sin esto, Qt lo pondría gris
    return icono


def carpeta_datos() -> Path:
    if os.environ.get("MAPACHE_DATOS"):
        return Path(os.environ["MAPACHE_DATOS"])
    return Path(os.environ.get("APPDATA") or Path.home() / ".config") / NOMBRE


def abrir(ruta: str) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(ruta))


def corta(ruta: str) -> str:
    casa = str(Path.home())
    return "~" + ruta[len(casa):] if ruta.startswith(casa + os.sep) else ruta


# ---------- arranque con Windows ----------
def orden(argumentos: str) -> str:
    if CONGELADO:
        return f'"{sys.executable}" {argumentos}'
    exe = Path(sys.executable).with_name("pythonw.exe")
    return f'"{exe}" "{Path(__file__).resolve()}" {argumentos}'


def orden_arranque() -> str:
    return orden("--bandeja")


def arranque_activo() -> bool:
    if os.name != "nt":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLAVE_RUN) as k:
            return winreg.QueryValueEx(k, NOMBRE)[0] == orden_arranque()
    except OSError:
        return False


def poner_arranque(si: bool) -> None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CLAVE_RUN) as k:
        if si:
            winreg.SetValueEx(k, NOMBRE, 0, winreg.REG_SZ, orden_arranque())
        else:
            try:
                winreg.DeleteValue(k, NOMBRE)
            except FileNotFoundError:
                pass


CLAVE_MENU = r"Software\Classes\Directory\shell\Mapache"


def menu_activo() -> bool:
    if os.name != "nt":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLAVE_MENU + r"\command") as k:
            return winreg.QueryValueEx(k, "")[0] == orden('--vigilar "%V"')
    except OSError:
        return False


def poner_menu(si: bool) -> None:
    """Añade o quita «Vigilar con Mapache» al hacer clic derecho en una carpeta."""
    import winreg
    if si:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CLAVE_MENU) as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "Vigilar con Mapache")
            icono = sys.executable if CONGELADO else str(AQUI / "mapache.ico")
            winreg.SetValueEx(k, "Icon", 0, winreg.REG_SZ, icono)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CLAVE_MENU + r"\command") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, orden('--vigilar "%V"'))
    else:
        for clave in (CLAVE_MENU + r"\command", CLAVE_MENU):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, clave)
            except FileNotFoundError:
                pass


def traer_de_urraca(datos: Path) -> None:
    """La primera versión se llamaba Urraca: conserva sus reglas, historial y arranque."""
    vieja = datos.parent / "Urraca" / "urraca.db"
    nueva = datos / "mapache.db"
    if vieja.is_file() and not nueva.exists():
        datos.mkdir(parents=True, exist_ok=True)
        shutil.copy2(vieja, nueva)
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLAVE_RUN, 0, winreg.KEY_ALL_ACCESS) as k:
                winreg.DeleteValue(k, "Urraca")
            poner_arranque(True)
        except OSError:
            pass                        # no estaba puesto


class Trabajador(QThread):
    """Único hilo que toca archivos, para que la ventana no se congele al mover algo grande."""
    pendientes = Signal(list)
    hecho = Signal(list)            # [(regla, ruta final)]
    fallos = Signal(list)
    historial = Signal()
    importado = Signal(int, list)
    terminado = Signal(int)         # fin de «Ordenar ahora»: cuántos

    def __init__(self, motor: Motor):
        super().__init__()
        self.motor, self.cola = motor, queue.Queue()

    def pedir(self, tarea: str, dato=None) -> None:
        self.cola.put((tarea, dato))

    def run(self) -> None:
        while True:
            try:
                tarea, dato = self.cola.get(timeout=2)
            except queue.Empty:
                tarea, dato = "ciclo", None
            if tarea == "fin":
                return
            try:
                self._hacer(tarea, dato)
            except Exception as e:      # el vigilante no debe morir en silencio
                if tarea != "ciclo":
                    self.fallos.emit([f"Error inesperado: {e}"])
                else:
                    print("Error en el ciclo:", repr(e), file=sys.stderr)
                    self.msleep(2000)

    def _hacer(self, tarea, dato) -> None:
        fallos, hechos = [], []
        if tarea == "importar":
            try:
                self.importado.emit(*self.motor.importar_archivo(*dato))
            except (ValueError, OSError) as e:
                self.importado.emit(0, [str(e)])
            self.historial.emit()
        if tarea == "ordenar":
            hechos, fallos = self.motor.ordenar_varios(dato)
        elif tarea == "deshacer":
            for id_ in dato:
                try:
                    self.motor.deshacer(id_)
                except ValueError as e:
                    fallos.append(str(e))
            self.historial.emit()
        automaticos = []
        try:
            pendientes, automaticos = self.motor.ciclo(todo=tarea == "todo")
        finally:
            if tarea == "todo":
                self.terminado.emit(len(automaticos))
        self.pendientes.emit(pendientes)
        if hechos or automaticos:
            self.historial.emit()
            self.hecho.emit(hechos + automaticos)
        if fallos:
            self.fallos.emit(fallos)


class DialogoRegla(QDialog):
    def __init__(self, padre, regla: Regla):
        super().__init__(padre)
        self.regla = regla
        self.setWindowTitle("Editar regla" if regla.id else "Nueva regla")
        self.setMinimumWidth(500)
        self.nombre = QLineEdit(regla.nombre)
        self.ext = QLineEdit(regla.extensiones)
        self.ext.setPlaceholderText("pdf docx txt   (* = cualquiera)")
        self.patron = QLineEdit(regla.patron)
        self.patron.setPlaceholderText("Opcional. Ejemplo: factura|recibo")
        self.accion = QComboBox()
        self.accion.addItem("Mover a una carpeta", "mover")
        self.accion.addItem("Cambiarle el nombre", "renombrar")
        self.accion.addItem("Mandar a la Papelera", "papelera")
        self.accion.addItem("Dejar donde está", "ignorar")
        self.accion.setCurrentIndex(self.accion.findData(regla.accion))
        self.destino = QLineEdit(regla.destino)
        self.destino.setPlaceholderText("Documentos/{año}/{mes}")
        self.examinar = QPushButton("Elegir…")
        self.examinar.clicked.connect(self.elegir)
        fila = QHBoxLayout()
        fila.addWidget(self.destino)
        fila.addWidget(self.examinar)
        self.w_destino = QWidget()
        self.w_destino.setLayout(fila)
        fila.setContentsMargins(0, 0, 0, 0)
        self.plantilla = QLineEdit(regla.plantilla)
        self.plantilla.setPlaceholderText("{año}-{mes}-{dia} {nombre}")
        self.dias = QSpinBox()
        self.dias.setRange(0, 36500)
        self.dias.setValue(regla.dias)
        self.dias.setSuffix(" días")
        self.min_mb, self.max_mb = QDoubleSpinBox(), QDoubleSpinBox()
        for caja_mb, valor in ((self.min_mb, regla.min_mb), (self.max_mb, regla.max_mb)):
            caja_mb.setRange(0, 10_000_000)
            caja_mb.setDecimals(1)
            caja_mb.setValue(valor)
            caja_mb.setSuffix(" MB")
        for x in (self.dias, self.min_mb, self.max_mb):
            x.setButtonSymbols(QSpinBox.NoButtons)
            x.setSpecialValueText("Da igual")
        self.ayuda = QLabel()
        self.ayuda.setObjectName("suave")
        self.ayuda.setWordWrap(True)
        self.ayuda.setMinimumHeight(56)
        self.ayuda.setAlignment(Qt.AlignTop)
        self.form = form = QFormLayout()
        form.setSpacing(10)
        form.addRow("Nombre", self.nombre)
        form.addRow("Extensiones", self.ext)
        form.addRow("El nombre contiene (regex)", self.patron)
        form.addRow("Sin modificar desde hace", self.dias)
        form.addRow("Tamaño mínimo", self.min_mb)
        form.addRow("Tamaño máximo", self.max_mb)
        form.addRow("Acción", self.accion)
        form.addRow("Destino", self.w_destino)
        form.addRow("Nombre nuevo", self.plantilla)
        form.addRow("", self.ayuda)
        botones = QDialogButtonBox()
        guardar = botones.addButton("Guardar regla", QDialogButtonBox.AcceptRole)
        guardar.setObjectName("principal")
        botones.addButton("Cancelar", QDialogButtonBox.RejectRole)
        botones.accepted.connect(self.guardar)
        botones.rejected.connect(self.reject)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(20, 20, 20, 20)
        caja.setSpacing(16)
        caja.addLayout(form)
        caja.addWidget(botones)
        self.accion.currentIndexChanged.connect(self.actualizar)
        self.actualizar()

    def actualizar(self) -> None:
        a = self.accion.currentData()
        self.form.setRowVisible(self.w_destino, a == "mover")
        self.form.setRowVisible(self.plantilla, a == "renombrar")
        self.ayuda.setText({
            "mover": "Una carpeta sin ruta se crea dentro de la que se vigila. "
                     "Puedes usar {año}, {mes}, {dia} y {extension}.",
            "renombrar": "El archivo se queda en su carpeta y conserva la extensión. "
                         "Puedes usar {nombre}, {año}, {mes} y {dia}.",
            "papelera": "Si pones días, también cuenta los archivos que Mapache ya ordenó y "
                        "no has tocado desde entonces.",
            "ignorar": "Ninguna regla de más abajo tocará estos archivos."}[a])

    def elegir(self) -> None:
        if ruta := QFileDialog.getExistingDirectory(self, "Carpeta de destino"):
            self.destino.setText(os.path.normpath(ruta))

    def guardar(self) -> None:
        r = Regla(self.nombre.text(), self.ext.text(), self.patron.text(), self.destino.text(),
                  self.accion.currentData(), self.regla.activa, self.regla.id, self.regla.orden,
                  self.min_mb.value(), self.max_mb.value(), self.dias.value(), self.plantilla.text())
        if problema := r.validar():
            QMessageBox.warning(self, NOMBRE, problema)
            return
        self.regla = r
        self.accept()


def tabla(columnas: list[str], estirar: int) -> QTableWidget:
    t = QTableWidget(0, len(columnas))
    t.setHorizontalHeaderLabels(columnas)
    t.verticalHeader().hide()
    t.verticalHeader().setDefaultSectionSize(36)
    t.setShowGrid(False)
    t.setAlternatingRowColors(True)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setWordWrap(False)
    cab = t.horizontalHeader()
    cab.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    cab.setHighlightSections(False)
    for i in range(len(columnas)):
        cab.setSectionResizeMode(i, QHeaderView.Stretch if i == estirar else QHeaderView.Interactive)
    return t


def celda(texto: str, pista: str = "") -> QTableWidgetItem:
    c = QTableWidgetItem(texto)
    c.setToolTip(pista or texto)
    return c


def boton(texto: str, accion, principal=False) -> QPushButton:
    b = QPushButton(texto)
    b.clicked.connect(lambda *_: accion())
    if principal:
        b.setObjectName("principal")
    return b


class Ventana(QMainWindow):
    def __init__(self, motor: Motor, trabajador: Trabajador):
        super().__init__()
        self.motor, self.trabajador = motor, trabajador
        self.pend, self.firma = [], None
        self.setWindowTitle(NOMBRE)
        self.resize(940, 600)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._pag_pendientes(), "Pendientes")
        self.tabs.addTab(self._pag_historial(), "Historial")
        self.tabs.addTab(self._pag_reglas(), "Reglas")
        self.tabs.addTab(self._pag_ajustes(), "Carpetas")
        self.tabs.addTab(self._pag_opciones(), "Ajustes")
        self.tabs.currentChanged.connect(self._entrar_pagina)
        self.setCentralWidget(self.tabs)
        trabajador.pendientes.connect(self.ver_pendientes)
        trabajador.historial.connect(self.ver_historial)
        trabajador.importado.connect(self._importado)
        self.ver_pendientes([])
        self.ver_historial()
        self.ver_reglas()
        self.ver_carpetas()

    def _entrar_pagina(self) -> None:
        pagina = self.tabs.currentWidget()
        if not _animar or not self.isVisible():
            return
        efecto = QGraphicsOpacityEffect(pagina)
        pagina.setGraphicsEffect(efecto)        # borra el anterior, y con él su animación
        animar(efecto, 0.0, 1.0, 180, efecto.setOpacity, lambda: pagina.setGraphicsEffect(None))

    @staticmethod
    def _pagina(*partes) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(20, 16, 20, 20)
        v.setSpacing(12)
        for p in partes:
            if isinstance(p, list):
                h = QHBoxLayout()
                for x in p:
                    h.addStretch() if x is None else h.addWidget(x)
                v.addLayout(h)
            else:
                v.addWidget(p)
        return w

    # ---------- pendientes ----------
    def _pag_pendientes(self) -> QWidget:
        self.resumen = QLabel()
        self.resumen.setObjectName("titulo")
        self.t_pend = tabla(["Archivo", "Regla", "Irá a", "Estado"], 0)
        for col, ancho in ((1, 200), (2, 200), (3, 190)):
            self.t_pend.setColumnWidth(col, ancho)
        self.t_pend.itemChanged.connect(self._contar)
        self.b_ordenar = boton("Ordenar", self.ordenar, True)
        self.b_todos = boton("Marcar todos", lambda: self._marcar(True))
        self.b_ninguno = boton("Desmarcar", lambda: self._marcar(False))
        return self._pagina([self.resumen, None, self.b_todos, self.b_ninguno, self.b_ordenar],
                            self.t_pend)

    def ver_pendientes(self, pend: list) -> None:
        firma = [(p.ruta, p.destino, p.nombre, p.regla, p.lista, p.aviso) for p in pend]
        if firma == self.firma:
            return                      # nada nuevo: no se pierde la selección
        quitados = {self.pend[f].ruta for f in range(self.t_pend.rowCount())
                    if self.pend[f].lista and not self.pend[f].aviso
                    and self.t_pend.item(f, 0).checkState() != Qt.Checked}
        self.firma, self.pend = firma, pend
        self.t_pend.blockSignals(True)
        self.t_pend.setRowCount(len(pend))
        for f, p in enumerate(pend):
            c = celda(os.path.basename(p.ruta), p.ruta)
            c.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable
                       | (Qt.ItemIsUserCheckable if p.lista else Qt.NoItemFlags))
            marcado = p.lista and not p.aviso and p.ruta not in quitados
            c.setCheckState(Qt.Checked if marcado else Qt.Unchecked)
            self.t_pend.setItem(f, 0, c)
            self.t_pend.setItem(f, 1, celda(p.regla))
            carpeta = os.path.dirname(p.ruta)
            if p.accion == "papelera":
                ira, pista = "Papelera", "Se puede recuperar desde la Papelera de Windows"
            elif p.accion == "renombrar":
                ira = pista = f"Se llamará {p.nombre}"
            else:
                dentro = p.destino.startswith(carpeta + os.sep)
                ira, pista = os.path.relpath(p.destino, carpeta) if dentro else corta(p.destino), p.destino
            self.t_pend.setItem(f, 2, celda(ira, pista))
            e = celda(p.aviso or ("Listo" if p.lista else "Esperando a que termine"))
            e.setForeground(QColor(tono("#fb923c" if p.aviso else "#a3cf8a" if p.lista else "#a8a29e")))
            self.t_pend.setItem(f, 3, e)
        self.t_pend.blockSignals(False)
        n = len(pend)
        self.resumen.setText("Todo en su sitio" if not n else
                             "1 archivo por ordenar" if n == 1 else f"{n} archivos por ordenar")
        self._contar()

    def _marcados(self) -> list:
        return [p for f, p in enumerate(self.pend)
                if p.lista and self.t_pend.item(f, 0).checkState() == Qt.Checked]

    def _contar(self, *_) -> None:
        n = len(self._marcados())
        self.b_ordenar.setText(f"Ordenar {n}" if n else "Ordenar")
        self.b_ordenar.setEnabled(n > 0)
        self.b_todos.setEnabled(bool(self.pend))
        self.b_ninguno.setEnabled(n > 0)

    def _marcar(self, si: bool) -> None:
        for f, p in enumerate(self.pend):
            if p.lista:
                self.t_pend.item(f, 0).setCheckState(Qt.Checked if si else Qt.Unchecked)

    def ordenar(self) -> None:
        self.b_ordenar.setEnabled(False)
        self.trabajador.pedir("ordenar", self._marcados())

    # ---------- historial ----------
    def _pag_historial(self) -> QWidget:
        self.t_hist = tabla(["Cuándo", "Archivo", "Ahora está en", "Regla"], 1)
        for col, ancho in ((0, 150), (2, 270), (3, 200)):
            self.t_hist.setColumnWidth(col, ancho)
        self.t_hist.itemSelectionChanged.connect(self._sel_hist)
        self.t_hist.doubleClicked.connect(lambda *_: self.abrir_hist())
        self.b_abrir = boton("Abrir carpeta", self.abrir_hist)
        self.b_deshacer = boton("Deshacer", self.deshacer, True)
        t = QLabel("Movimientos")
        t.setObjectName("titulo")
        return self._pagina([t, None, self.b_abrir, self.b_deshacer], self.t_hist)

    def ver_historial(self) -> None:
        filas = self.motor.historial()
        self.t_hist.setRowCount(len(filas))
        for f, h in enumerate(filas):
            tirado = h["accion"] == "papelera"
            donde = os.path.dirname(h["origen"] if h["deshecho"] else h["destino"])
            datos = (f"{datetime.fromisoformat(h['fecha']):%d/%m/%Y %H:%M}",
                     os.path.basename(h["destino"]), "Papelera de Windows" if tirado else corta(donde),
                     "Deshecho" if h["deshecho"] else h["regla"])
            for c, texto in enumerate(datos):
                it = celda(texto)
                if h["deshecho"]:
                    it.setForeground(QColor(tono("#a8a29e")))
                it.setData(Qt.UserRole, (h["id"], bool(h["deshecho"]) or tirado, donde))
                self.t_hist.setItem(f, c, it)
        self._sel_hist()

    def _elegidos(self) -> list[tuple]:
        return [self.t_hist.item(i.row(), 0).data(Qt.UserRole)
                for i in self.t_hist.selectionModel().selectedRows()]

    def _sel_hist(self) -> None:
        e = self._elegidos()
        self.b_abrir.setEnabled(len(e) == 1)
        n = sum(not x[1] for x in e)
        self.b_deshacer.setEnabled(n > 0)
        self.b_deshacer.setText(f"Deshacer {n}" if n > 1 else "Deshacer")

    def abrir_hist(self) -> None:
        if e := self._elegidos():
            if e[0][2] == "Papelera":
                if os.name == "nt":
                    os.startfile("shell:RecycleBinFolder")
            else:
                abrir(e[0][2])

    def deshacer(self) -> None:
        self.trabajador.pedir("deshacer", [x[0] for x in self._elegidos() if not x[1]])

    # ---------- reglas ----------
    def _pag_reglas(self) -> QWidget:
        self.t_reglas = tabla(["Regla", "Extensiones", "Condiciones", "Qué hace"], 1)
        self.t_reglas.setSelectionMode(QAbstractItemView.SingleSelection)
        for col, ancho in ((0, 220), (2, 190), (3, 200)):
            self.t_reglas.setColumnWidth(col, ancho)
        self.t_reglas.itemChanged.connect(self._activar)
        self.t_reglas.itemSelectionChanged.connect(self._sel_regla)
        self.t_reglas.doubleClicked.connect(lambda *_: self.editar())
        self.b_regla = [boton("Subir", lambda: self.mover_regla(-1)),
                        boton("Bajar", lambda: self.mover_regla(1)),
                        boton("Editar", self.editar), boton("Borrar", self.borrar)]
        mas = QPushButton("Más")
        menu = QMenu(mas)
        menu.addAction("Exportar reglas…", self.exportar)
        menu.addAction("Importar reglas…", self.importar)
        mas.setMenu(menu)
        t = QLabel("Se aplica la primera regla que coincida")
        t.setObjectName("suave")
        return self._pagina([t, None, *self.b_regla, mas, boton("Nueva regla", self.nueva, True)],
                            self.t_reglas)

    def ver_reglas(self, elegir: int | None = None) -> None:
        self.reglas = self.motor.reglas()
        self.t_reglas.blockSignals(True)
        self.t_reglas.clearSelection()
        self.t_reglas.setRowCount(len(self.reglas))
        for f, r in enumerate(self.reglas):
            c = celda(r.nombre)
            c.setFlags(c.flags() | Qt.ItemIsUserCheckable)
            c.setCheckState(Qt.Checked if r.activa else Qt.Unchecked)
            self.t_reglas.setItem(f, 0, c)
            self.t_reglas.setItem(f, 1, celda(r.extensiones))
            cond = [r.patron, r.dias and f"más de {r.dias} días", r.min_mb and f"desde {r.min_mb:g} MB",
                    r.max_mb and f"hasta {r.max_mb:g} MB"]
            self.t_reglas.setItem(f, 2, celda(", ".join(c for c in cond if c)))
            self.t_reglas.setItem(f, 3, celda({
                "mover": corta(r.destino), "renombrar": f"Renombrar: {r.plantilla}",
                "papelera": "Mandar a la Papelera", "ignorar": "Dejar donde está"}[r.accion]))
        self.t_reglas.blockSignals(False)
        for f, r in enumerate(self.reglas):
            if r.id == elegir:
                self.t_reglas.selectRow(f)
        self._sel_regla()

    def _regla(self) -> Regla | None:
        filas = self.t_reglas.selectionModel().selectedRows()
        return self.reglas[filas[0].row()] if filas else None

    def _sel_regla(self) -> None:
        for b in self.b_regla:
            b.setEnabled(self._regla() is not None)

    def _activar(self, c: QTableWidgetItem) -> None:
        if c.column() == 0:
            r = self.reglas[c.row()]
            r.activa = c.checkState() == Qt.Checked
            self.motor.guardar_regla(r)
            self.trabajador.pedir("ciclo")

    def mover_regla(self, pasos: int) -> None:
        if r := self._regla():
            self.motor.subir_regla(r.id, pasos)
            self.ver_reglas(r.id)
            self.trabajador.pedir("ciclo")

    def _dialogo(self, regla: Regla) -> None:
        d = DialogoRegla(self, regla)
        if d.exec():
            self.motor.guardar_regla(d.regla)
            self.ver_reglas(d.regla.id)
            self.trabajador.pedir("ciclo")

    def exportar(self) -> None:
        ruta, _ = QFileDialog.getSaveFileName(self, "Exportar reglas", "reglas-mapache.json", "Reglas (*.json)")
        if ruta:
            try:
                self.motor.exportar_reglas(ruta)
            except OSError as e:
                QMessageBox.warning(self, NOMBRE, f"No se ha podido guardar: {e.strerror}")

    def importar(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(self, "Importar reglas", "", "Reglas (*.json)")
        if not ruta:
            return
        que = elegir(self, "¿Qué hacemos con las reglas que ya tienes?",
                     ["Conservarlas y añadir", "Sustituirlas"])
        if que is None:
            return
        try:
            self.motor.importar_reglas(ruta, que == 1)
        except ValueError as e:
            QMessageBox.warning(self, NOMBRE, str(e))
        self.ver_reglas()
        self.trabajador.pedir("ciclo")

    def nueva(self) -> None:
        self._dialogo(Regla(""))

    def editar(self) -> None:
        if r := self._regla():
            self._dialogo(r)

    def borrar(self) -> None:
        r = self._regla()
        if r and preguntar(self, f"¿Borrar la regla «{r.nombre}»?", "Borrar regla"):
            self.motor.borrar_regla(r.id)
            self.ver_reglas()
            self.trabajador.pedir("ciclo")

    # ---------- carpetas y ajustes ----------
    def _pag_ajustes(self) -> QWidget:
        self.t_carp = tabla(["Carpeta vigilada", "Modo"], 0)
        self.t_carp.setColumnWidth(1, 230)
        self.t_carp.setSelectionMode(QAbstractItemView.SingleSelection)
        self.t_carp.verticalHeader().setDefaultSectionSize(44)
        self.t_carp.itemSelectionChanged.connect(
            lambda: self.b_quitar.setEnabled(bool(self.t_carp.selectedItems())))
        self.b_quitar = boton("Dejar de vigilar", self.quitar_carpeta)
        self.b_quitar.setEnabled(False)
        self.b_importar = boton("Importar comprimido", self.importar_zip)
        self.b_importar.setToolTip("Extrae un .zip o .tar.gz, como los de Google Takeout, y ordena lo de dentro")
        t = QLabel("Carpetas")
        t.setObjectName("titulo")
        return self._pagina([t, None, self.b_quitar, self.b_importar,
                             boton("Vigilar otra carpeta", self.nueva_carpeta, True)], self.t_carp)

    def _pag_opciones(self) -> QWidget:
        espera = QSpinBox()
        espera.setRange(3, 86400)
        espera.setSuffix(" segundos")
        espera.setButtonSymbols(QSpinBox.NoButtons)
        espera.setMaximumWidth(140)
        espera.setValue(int(self.motor.ajuste("espera")))
        espera.valueChanged.connect(lambda v: self.motor.poner_ajuste("espera", str(v)))
        avisos = QCheckBox("Avisar cuando ordene algo en automático")
        avisos.setChecked(self.motor.ajuste("avisos") == "1")
        avisos.toggled.connect(lambda v: self.motor.poner_ajuste("avisos", str(int(v))))
        nuevas = QCheckBox("Avisar cuando haya una versión nueva (consulta GitHub una vez al día)")
        nuevas.setChecked(self.motor.ajuste("actualizaciones") == "1")
        nuevas.toggled.connect(lambda v: self.motor.poner_ajuste("actualizaciones", str(int(v))))
        self.c_arranque = QCheckBox("Abrir al iniciar Windows")
        self.c_arranque.setEnabled(os.name == "nt")
        self.c_arranque.setChecked(arranque_activo())
        self.c_arranque.toggled.connect(self._arranque)
        ignorar = QPlainTextEdit(self.motor.ajuste("ignorar"))
        ignorar.setFixedHeight(84)
        ignorar.setPlaceholderText("Uno por línea: *.torrent, no-tocar*")
        ignorar.textChanged.connect(
            lambda: self.motor.poner_ajuste("ignorar", ignorar.toPlainText()))
        self.horas = QLineEdit(self.motor.ajuste("horas"))
        self.horas.setPlaceholderText("Nunca. Ejemplo: 14:00, 21:30")
        self.horas.setToolTip("A esas horas se ordenan también las carpetas en modo revisar")
        self.horas.editingFinished.connect(self._horas)
        tema = QComboBox()
        for k, texto in (("auto", "Como Windows"), ("oscuro", "Oscuro"), ("claro", "Claro")):
            tema.addItem(texto, k)
        tema.setCurrentIndex(tema.findData(self.motor.ajuste("tema")))
        tema.activated.connect(lambda *_: self._tema(tema.currentData()))
        for x in (self.horas, tema):
            x.setMaximumWidth(300)
        self.c_menu = QCheckBox("Añadir «Vigilar con Mapache» al clic derecho en las carpetas")
        self.c_menu.setEnabled(os.name == "nt")
        self.c_menu.setChecked(menu_activo())
        self.c_menu.toggled.connect(self._menu)
        ajustes = QWidget()
        form = QFormLayout(ajustes)
        form.setContentsMargins(0, 8, 0, 0)
        form.setSpacing(12)
        form.addRow("Esperar sin cambios durante", espera)
        form.addRow("Ordenar lo pendiente a las", self.horas)
        form.addRow("No tocar nunca", ignorar)
        form.addRow("Tema", tema)
        anim = QCheckBox("Animaciones")
        anim.setChecked(self.motor.ajuste("animaciones") == "1")
        anim.toggled.connect(lambda v: (self.motor.poner_ajuste("animaciones", str(int(v))),
                                        poner_animaciones(v)))
        form.addRow("", anim)
        form.addRow("", avisos)
        form.addRow("", nuevas)
        form.addRow("", self.c_arranque)
        form.addRow("", self.c_menu)
        version = QLabel(f"{NOMBRE} {VERSION}")
        version.setObjectName("suave")
        form.addRow("", version)
        pagina = self._pagina(ajustes)
        pagina.layout().addStretch()
        return pagina

    def _horas(self) -> None:
        try:
            texto = ", ".join(leer_horas(self.horas.text()))
        except ValueError:
            texto = self.motor.ajuste("horas")
            QMessageBox.warning(self, NOMBRE, "Escribe las horas así: 14:00, 21:30")
        self.horas.setText(texto)
        self.motor.poner_ajuste("horas", texto)

    def _tema(self, tema: str) -> None:
        self.motor.poner_ajuste("tema", tema)
        self.repintar()

    def repintar(self) -> None:
        poner_tema(QApplication.instance(), self.motor.ajuste("tema"))
        self.firma = None
        self.ver_pendientes(self.pend)
        self.ver_historial()

    def _menu(self, si: bool) -> None:
        try:
            poner_menu(si)
        except OSError as e:
            QMessageBox.warning(self, NOMBRE, f"Windows no ha dejado cambiar el menú: {e}")

    def importar_zip(self) -> None:
        carpetas = list(self.motor.carpetas())
        if not carpetas:
            QMessageBox.information(self, NOMBRE, "Primero elige una carpeta que vigilar.")
            return
        f = self.t_carp.currentRow()
        destino = self.t_carp.item(f, 0).data(Qt.UserRole) if f >= 0 else carpetas[0]
        ruta, _ = QFileDialog.getOpenFileName(self, f"Se ordenará en {corta(destino)}", destino,
                                              "Comprimidos (*.zip *.tgz *.tar.gz *.tar)")
        if ruta:
            self.b_importar.setEnabled(False)
            self.b_importar.setText("Importando…")
            self.trabajador.pedir("importar", (ruta, destino))

    def _importado(self, n: int, fallos: list) -> None:
        self.b_importar.setEnabled(True)
        self.b_importar.setText("Importar comprimido")
        texto = f"{n} archivos importados y ordenados." if n != 1 else "1 archivo importado y ordenado."
        if fallos:
            texto = (texto + "\n\nNo se pudieron importar:\n" if n else "") + "\n".join(fallos[:10])
            if len(fallos) > 10:
                texto += f"\n…y {len(fallos) - 10} más"
        QMessageBox.information(self, NOMBRE, texto)

    def _arranque(self, si: bool) -> None:
        try:
            poner_arranque(si)
        except OSError as e:
            QMessageBox.warning(self, NOMBRE, f"Windows no ha dejado cambiar el arranque: {e}")

    def ver_carpetas(self) -> None:
        carpetas = self.motor.carpetas()
        self.t_carp.setRowCount(len(carpetas))
        for f, (ruta, modo) in enumerate(carpetas.items()):
            existe = os.path.isdir(ruta)
            c = celda(corta(ruta) if existe else f"{corta(ruta)}  (no se encuentra)", ruta)
            c.setData(Qt.UserRole, ruta)
            self.t_carp.setItem(f, 0, c)
            combo = QComboBox()
            for k, texto in MODOS:
                combo.addItem(texto, k)
            combo.setCurrentIndex(combo.findData(modo))
            combo.activated.connect(lambda _, r=ruta, x=combo: self.cambiar_modo(r, x))
            self.t_carp.setCellWidget(f, 1, combo)

    def cambiar_modo(self, ruta: str, combo: QComboBox) -> None:
        if not self.aplicar_modo(ruta, combo.currentData()):
            combo.setCurrentIndex(combo.findData(self.motor.carpetas()[ruta]))

    def aplicar_modo(self, ruta: str, modo: str) -> bool:
        """Cambia el modo. Al pasar a automático pregunta qué hacer con lo que ya hay."""
        n = sum(os.path.dirname(p.ruta) == ruta for p in self.pend)
        try:
            if modo == "auto" and self.motor.carpetas().get(ruta) != "auto":
                que = 0
                if n:
                    que = elegir(self, f"En {corta(ruta)} ya hay {n} "
                                 f"{'archivo' if n == 1 else 'archivos'} por ordenar. ¿Qué hacemos con ellos?"
                                 "\n\nLo que se mueva se puede deshacer desde el Historial.",
                                 ["Ordenarlos ahora", "Solo los nuevos"])
                    if que is None:
                        return False
                self.motor.solo_nuevos(ruta, que == 1)
            elif modo == "revisar":
                self.motor.solo_nuevos(ruta, False)
        except OSError as e:
            QMessageBox.warning(self, NOMBRE, f"No se puede leer esa carpeta: {e.strerror}")
            return False
        self.motor.poner_carpeta(ruta, modo)
        self.trabajador.pedir("ciclo")
        return True

    def preguntar_modo(self) -> None:
        """La primera vez, ofrece que trabaje solo."""
        if self.motor.ajuste("preguntado"):
            return
        self.motor.poner_ajuste("preguntado", "1")
        carpeta = next((c for c, m in self.motor.carpetas().items() if m == "revisar"), None)
        if carpeta and elegir(self, f"¿Cómo quieres que ordene {corta(carpeta)}?\n\n"
                              "En automático mueve cada archivo en cuanto llega. En modo revisar te enseña "
                              "el plan y espera a que lo apruebes. Puedes cambiarlo en Carpetas.",
                              ["Automático", "Revisar"], cancelar=False) == 0:
            self.aplicar_modo(carpeta, "auto")
            self.ver_carpetas()

    def nueva_carpeta(self) -> None:
        if ruta := QFileDialog.getExistingDirectory(self, "Carpeta que quieres vigilar"):
            self.vigilar(ruta)

    def vigilar(self, ruta: str) -> None:
        ruta = os.path.abspath(ruta)
        if not os.path.isdir(ruta):
            return
        if carpeta_peligrosa(ruta):
            QMessageBox.warning(self, NOMBRE, f"{ruta} es un disco entero o una carpeta del sistema. "
                                "Ordenarla podría romper programas, así que elige otra.")
            return
        if ruta not in self.motor.carpetas():
            self.motor.poner_carpeta(ruta, "revisar")
            self.trabajador.pedir("ciclo")
        self.ver_carpetas()
        self.tabs.setCurrentIndex(3)

    def quitar_carpeta(self) -> None:
        f = self.t_carp.currentRow()
        if f >= 0:
            self.motor.quitar_carpeta(self.t_carp.item(f, 0).data(Qt.UserRole))
            self.t_carp.clearSelection()
            self.ver_carpetas()
            self.trabajador.pedir("ciclo")

    def mostrar(self) -> None:
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()


def preguntar(padre, texto: str, accion: str) -> bool:
    m = QMessageBox(QMessageBox.Question, NOMBRE, texto, parent=padre)
    si = m.addButton(accion, QMessageBox.AcceptRole)
    no = m.addButton("Cancelar", QMessageBox.RejectRole)
    m.setDefaultButton(no)
    m.exec()
    return m.clickedButton() is si


def elegir(padre, texto: str, opciones: list[str], cancelar=True) -> int | None:
    """Pregunta con un botón por opción. Devuelve la elegida, o None si se cancela."""
    m = QMessageBox(QMessageBox.Question, NOMBRE, texto, parent=padre)
    botones = [m.addButton(o, QMessageBox.AcceptRole) for o in opciones]
    if cancelar:
        m.addButton("Cancelar", QMessageBox.RejectRole)
    m.exec()
    return botones.index(m.clickedButton()) if m.clickedButton() in botones else None


class Panel(QFrame):
    """El resumen que sale al pulsar el icono de la bandeja. Se cierra al pulsar fuera."""

    def __init__(self, motor: Motor, ordenar, abrir_ventana, instalar):
        super().__init__(None, Qt.Popup | Qt.FramelessWindowHint)
        self.motor, self.cerrado = motor, 0.0
        self.pedir_orden, self.valores, self.ocupado, self.sin_ver = ordenar, {}, 0.0, False
        self.pata = QTimer(self)            # la huella se balancea mientras ordena
        self.pata.setInterval(40)
        self.pata.timeout.connect(self._mover_pata)
        self.setObjectName("panel")
        self.setStyleSheet(ESTILO_PANEL)
        self.setFixedWidth(300)
        icono = QLabel()
        icono.setPixmap(QApplication.windowIcon().pixmap(22, 22))
        nombre = QLabel(NOMBRE)
        nombre.setObjectName("nombre")
        cabecera = QFrame()
        cabecera.setObjectName("cabecera")
        cabecera.setFixedHeight(50)
        h = QHBoxLayout(cabecera)
        h.setContentsMargins(14, 0, 12, 0)
        h.addWidget(icono)
        h.addWidget(nombre)
        h.addStretch()
        for cual, texto, accion in (("ventana", "Abrir la ventana de Mapache", abrir_ventana),
                                    ("cerrar", "Cerrar", lambda: None)):
            b = boton("", lambda f=accion: (self.close(), f()))
            b.setObjectName("cabeza")
            b.setIcon(dibujo(cual, "#f5f5f4"))
            b.setIconSize(QSize(16, 16))
            b.setFixedSize(30, 30)
            b.setToolTip(texto)
            b.setAccessibleName(texto)
            h.addWidget(b)

        self.b_ordenar = boton("  Ordenar ahora", self.ordenar, True)
        self.b_ordenar.setIcon(dibujo("huella", "#1a1305"))
        self.b_carpeta = boton("", self._abrir_carpeta)
        self.b_carpeta.setIcon(dibujo("carpeta", "#f5f5f4"))
        for b in (self.b_ordenar, self.b_carpeta):
            b.setIconSize(QSize(18, 18))
            b.setFixedHeight(40)
        self.periodo = QLabel()
        self.periodo.setObjectName("seccion")
        self.barras = QWidget()
        self.rejilla = QGridLayout(self.barras)
        self.rejilla.setContentsMargins(0, 0, 0, 0)
        self.rejilla.setHorizontalSpacing(10)
        self.rejilla.setVerticalSpacing(6)
        self.rejilla.setColumnStretch(1, 1)
        self.nueva = QFrame()
        self.nueva.setObjectName("nueva")
        self.t_nueva = QLabel()
        self.t_nueva.setObjectName("version")
        self.b_nueva = bajar = boton("Descargar", instalar)
        bajar.setObjectName("bajar")
        bajar.setFixedHeight(28)
        caja = QVBoxLayout(self.nueva)
        caja.setContentsMargins(10, 10, 10, 10)
        caja.setSpacing(8)
        caja.addWidget(self.t_nueva)
        caja.addWidget(bajar)
        self.nueva.hide()

        v = QVBoxLayout(self)
        v.setContentsMargins(1, 1, 1, 1)
        v.setSpacing(0)
        v.addWidget(cabecera)
        for grupo in ((self.b_ordenar, self.b_carpeta), (self.periodo, self.barras, self.nueva)):
            raya = QFrame()
            raya.setObjectName("raya")
            raya.setFixedHeight(1)
            v.addWidget(raya)
            g = QVBoxLayout()
            g.setContentsMargins(12, 12, 12, 12)
            g.setSpacing(8)
            for w in grupo:
                g.addWidget(w)
            v.addLayout(g)

    def avisar_version(self, etiqueta: str, sola: bool) -> None:
        """sola=True si Mapache puede instalarla sin ayuda."""
        self.t_nueva.setText(f"{NOMBRE} {etiqueta.lstrip('v')} está disponible")
        self.estado_boton("Instalar y reiniciar" if sola else "Descargar")
        self.sin_ver = True
        self.nueva.show()

    def estado_boton(self, texto: str, activo: bool = True) -> None:
        self.b_nueva.setText(texto)
        self.b_nueva.setEnabled(activo)

    # ---------- ordenar ahora ----------
    def ordenar(self) -> None:
        self.b_ordenar.setEnabled(False)
        self.b_ordenar.setText("  Ordenando…")
        self.ocupado = time.monotonic()
        if _animar:
            self.pata.start()
        self.pedir_orden()

    def _mover_pata(self) -> None:
        t = time.monotonic() - self.ocupado
        self.b_ordenar.setIcon(dibujo("huella", "#1a1305", 22 * math.sin(t * 11)))

    def terminado(self, n: int) -> None:
        if not self.ocupado:
            return                          # se pidió desde el menú de la bandeja
        falta = 700 - int(1000 * (time.monotonic() - self.ocupado)) if _animar else 0
        QTimer.singleShot(max(0, falta), self, lambda: self._mostrar_fin(n))

    def _mostrar_fin(self, n: int) -> None:
        self.pata.stop()
        self.b_ordenar.setIcon(dibujo("hecho", "#1a1305"))
        self.b_ordenar.setText("  Todo estaba en su sitio" if not n else
                               "  1 archivo ordenado" if n == 1 else f"  {n} archivos ordenados")
        if self.isVisible():
            self.actualizar()
            self.colocar()
        QTimer.singleShot(1800, self, self._reposo)

    def _reposo(self) -> None:
        self.ocupado = 0.0
        self.b_ordenar.setIcon(dibujo("huella", "#1a1305"))
        self.b_ordenar.setText("  Ordenar ahora")
        self.b_ordenar.setEnabled(True)

    def _abrir_carpeta(self) -> None:
        self.close()
        abrir(self.carpeta)

    def actualizar(self) -> None:
        descargas = os.path.abspath(QStandardPaths.writableLocation(QStandardPaths.DownloadLocation))
        carpetas = list(self.motor.carpetas())
        self.carpeta = descargas if descargas in carpetas or not carpetas else carpetas[0]
        nombre = "Descargas" if self.carpeta == descargas else os.path.basename(self.carpeta)
        self.b_carpeta.setText(f"  Abrir {nombre}")
        while self.rejilla.count():
            w = self.rejilla.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        datos = self.motor.resumen()
        total = sum(n for _, n in datos)
        self.periodo.setText("ESTA SEMANA" if total else "Esta semana no se ha ordenado nada")
        self.periodo.setToolTip(f"Últimos 7 días, archivos: {total}")
        for f, (regla, n) in enumerate(datos):
            texto = QLabel()
            texto.setObjectName("dato")
            texto.setParent(self.barras)
            texto.ensurePolished()
            texto.setText(texto.fontMetrics().elidedText(regla, Qt.ElideRight, 92))
            texto.setToolTip(regla)
            barra = QProgressBar()
            barra.setTextVisible(False)
            barra.setRange(0, 1000)
            valor = max(1, round(1000 * n / total))
            animar(barra, self.valores.get(regla, 0), valor, 550, barra.setValue, espera=60 + 45 * f)
            barra.setToolTip(f"{n} {'archivo' if n == 1 else 'archivos'}")
            parte = QLabel(f"{100 * n / total:.0f}%" if n * 100 >= total else "<1%")
            parte.setObjectName("dato")
            parte.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            for c, w in enumerate((texto, barra, parte)):
                self.rejilla.addWidget(w, f, c)
        self.valores = {regla: max(1, round(1000 * n / total)) for regla, n in datos}
        self.barras.setVisible(bool(datos))

    def alternar(self, icono) -> None:
        """Lo muestra junto al icono (QRect), sin salirse de la pantalla."""
        if time.monotonic() - self.cerrado < 0.3:
            return              # el mismo clic en el icono acaba de cerrarlo
        self.punto = icono.center() if icono.isValid() else QCursor.pos()
        self.valores = {}                   # al abrirlo, las barras crecen desde cero
        self.actualizar()
        self.colocar(entrar=True)

    def colocar(self, entrar=False) -> None:
        self.ensurePolished()
        self.adjustSize()
        punto = self.punto
        pantalla = QApplication.screenAt(punto) or QApplication.primaryScreen()
        zona = pantalla.availableGeometry().adjusted(8, 8, -8, -8)
        abajo = punto.y() > zona.center().y()
        x = min(max(punto.x() - self.width() // 2, zona.left()), zona.right() - self.width())
        y = punto.y() - self.height() if abajo else punto.y()
        sitio = QPoint(x, min(max(y, zona.top()), zona.bottom() - self.height()))
        if not entrar:
            self.move(sitio)
            return

        def paso(t: float) -> None:
            self.setWindowOpacity(t)
            self.move(sitio + QPoint(0, round((1 - t) * (14 if abajo else -14))))
        animar(self, 0.0, 1.0, 170, paso)
        self.show()
        self.raise_()
        self.activateWindow()
        if self.sin_ver:                    # la primera vez, el aviso de versión aparece poco a poco
            self.sin_ver = False
            efecto = QGraphicsOpacityEffect(self.nueva)
            self.nueva.setGraphicsEffect(efecto)
            animar(efecto, 0.0, 1.0, 400, efecto.setOpacity,
                   lambda: self.nueva.setGraphicsEffect(None), espera=350)

    def hideEvent(self, e) -> None:
        self.cerrado = time.monotonic()
        super().hideEvent(e)


class Aplicacion(QObject):
    def __init__(self, app: QApplication, motor: Motor):
        super().__init__()
        self.app, self.motor, self.ultima = app, motor, ""
        motor.a_papelera = a_papelera
        self.trabajador = Trabajador(motor)
        self.ventana = Ventana(motor, self.trabajador)
        self.panel = Panel(motor, lambda: self.trabajador.pedir("todo"), self.ventana.mostrar,
                           self.instalar_version)
        self.descarga = None        # (url, sha256) de la versión nueva
        self.red = QNetworkAccessManager(self)
        self.reloj = QTimer(self)
        self.reloj.timeout.connect(self.buscar_version)
        self.reloj.start(24 * 3600 * 1000)
        QTimer.singleShot(5000, self.buscar_version)
        self.bandeja = QSystemTrayIcon(app.windowIcon(), self)
        self.menu = QMenu()
        for texto, accion in (("Abrir Mapache", self.ventana.mostrar), ("Ordenar ahora", lambda: self.trabajador.pedir("todo")),
                              (None, None), ("Salir", self.salir)):
            if texto is None:
                self.menu.addSeparator()
            else:
                a = QAction(texto, self)
                a.triggered.connect(lambda *_, f=accion: f())
                self.menu.addAction(a)
        self.bandeja.setContextMenu(self.menu)
        self.bandeja.activated.connect(
            lambda r: self.panel.alternar(self.bandeja.geometry()) if r == QSystemTrayIcon.Trigger else None)
        self.bandeja.messageClicked.connect(lambda: self.ultima and abrir(self.ultima))
        self.bandeja.show()
        self.trabajador.pendientes.connect(self._pista)
        self.trabajador.hecho.connect(self._avisar)
        self.trabajador.fallos.connect(self._fallos)
        self.trabajador.terminado.connect(self.panel.terminado)
        # Sin bandeja, cerrar la ventana debe cerrar el programa.
        app.setQuitOnLastWindowClosed(not QSystemTrayIcon.isSystemTrayAvailable())
        app.aboutToQuit.connect(self._parar)
        self.trabajador.start()
        self.trabajador.pedir("ciclo")

    def buscar_version(self) -> None:
        """Pregunta a GitHub por la última versión. No envía nada de los archivos."""
        if self.motor.ajuste("actualizaciones") != "1":
            return
        pet = QNetworkRequest(QUrl(f"https://api.github.com/repos/{REPO}/releases/latest"))
        pet.setHeader(QNetworkRequest.UserAgentHeader, f"{NOMBRE}/{VERSION}")
        pet.setTransferTimeout(15000)
        resp = self.red.get(pet)
        resp.finished.connect(lambda: self._version(resp))

    def _version(self, resp: QNetworkReply) -> None:
        resp.deleteLater()
        if resp.error() != QNetworkReply.NoError:
            return                      # sin internet o sin versiones publicadas
        try:
            version = json.loads(resp.readAll().data())
            etiqueta = str(version["tag_name"])
        except (ValueError, KeyError, TypeError):
            return
        if es_mas_nueva(etiqueta, VERSION) and self.panel.b_nueva.isEnabled():
            if CONGELADO and os.name == "nt" and actualizar.se_puede_escribir(Path(sys.executable).parent):
                self.descarga = actualizar.datos_descarga(version, REPO)
            self.panel.avisar_version(etiqueta, self.descarga is not None)

    def instalar_version(self) -> None:
        if self.descarga is None:
            self.panel.close()
            QDesktopServices.openUrl(QUrl(f"https://github.com/{REPO}/releases/latest"))
            return
        url, huella = self.descarga
        carpeta = carpeta_datos() / "actualizacion"
        carpeta.mkdir(parents=True, exist_ok=True)
        destino = carpeta / actualizar.ZIP
        archivo = QFile(str(destino))
        if not archivo.open(QFile.WriteOnly | QFile.Truncate):
            self._fallo_version(archivo.errorString())
            return
        self.panel.estado_boton("Descargando…", False)
        pet = QNetworkRequest(QUrl(url))
        pet.setHeader(QNetworkRequest.UserAgentHeader, f"{NOMBRE}/{VERSION}")
        pet.setTransferTimeout(60000)       # sin recibir nada
        resp = self.red.get(pet)
        resp.readyRead.connect(lambda: archivo.write(resp.readAll()))
        resp.downloadProgress.connect(lambda n, total: total > 0 and self.panel.estado_boton(
            f"Descargando… {100 * n // total}%", False))

        def fin() -> None:
            archivo.write(resp.readAll())
            archivo.close()
            resp.deleteLater()
            if resp.error() != QNetworkReply.NoError:
                self._fallo_version(resp.errorString())
                return
            self.panel.estado_boton("Instalando…", False)
            self.panel.repaint()
            try:
                nueva = actualizar.preparar(destino, huella, carpeta / "nueva")
                actualizar.lanzar(nueva / "Mapache.exe", "--instalar",
                                  str(Path(sys.executable).parent), str(os.getpid()))
            except (OSError, ValueError) as e:
                self._fallo_version(str(e))
                return
            self.salir()
        resp.finished.connect(fin)

    def _fallo_version(self, motivo: str) -> None:
        self.panel.estado_boton("Instalar y reiniciar")
        QMessageBox.warning(self.ventana, NOMBRE, f"No se ha podido actualizar. Sigues con la {VERSION}.\n\n{motivo}")

    def _pista(self, pend: list) -> None:
        self.bandeja.setToolTip(f"{NOMBRE}: {len(pend)} por ordenar" if pend else NOMBRE)

    def _saltar(self) -> None:
        """El mapache da un saltito en la bandeja al ordenar algo."""
        icono = self.app.windowIcon()
        base = icono.pixmap(32, 32)

        def paso(t: float) -> None:
            im = QPixmap(32, 32)
            im.fill(Qt.transparent)
            p = QPainter(im)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            alto = 7 * abs(math.sin(2 * math.pi * t)) * (1 - 0.5 * t)
            p.drawPixmap(4, round(8 - alto), 24, 24, base)
            p.end()
            self.bandeja.setIcon(QIcon(im))
        if _animar:
            animar(self.bandeja, 0.0, 1.0, 800, paso, lambda: self.bandeja.setIcon(icono),
                   curva=QEasingCurve.Linear)

    def _avisar(self, hechos: list) -> None:
        self._saltar()
        ultima = os.path.dirname(hechos[-1][1])
        self.ultima = "" if ultima == "Papelera" else ultima
        if self.motor.ajuste("avisos") != "1" or self.ventana.isActiveWindow():
            return
        texto = (f"{os.path.basename(hechos[0][1])} → {os.path.basename(ultima)}"
                 if len(hechos) == 1 else f"{len(hechos)} archivos ordenados")
        self.bandeja.showMessage(NOMBRE, texto + ("\nPulsa para abrir la carpeta" if self.ultima else ""),
                                 self.app.windowIcon(), 5000)

    def _fallos(self, fallos: list) -> None:
        extra = f"\n…y {len(fallos) - 10} más" if len(fallos) > 10 else ""
        QMessageBox.warning(self.ventana, NOMBRE, "\n".join(fallos[:10]) + extra)

    def _parar(self) -> None:
        self.trabajador.pedir("fin")
        self.trabajador.wait()          # deja terminar el movimiento en curso

    def salir(self) -> None:
        self.bandeja.hide()
        self.app.quit()


def main() -> int:
    if CONGELADO and sys.argv[1:2] == ["--instalar"] and len(sys.argv) == 4:
        return actualizar.instalar(sys.argv[2], sys.argv[3])
    if os.name == "nt":                 # icono propio en la barra de tareas
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("hvalles.mapache")
    app = QApplication(sys.argv)
    app.setApplicationName(NOMBRE)
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(AQUI / "mapache.ico")))

    # Una sola copia: si ya hay una abierta, se le pide que enseñe la ventana.
    canal = f"mapache-{os.environ.get('USERNAME') or os.environ.get('USER') or 'u'}"
    vigilar = sys.argv[sys.argv.index("--vigilar") + 1:][:1] if "--vigilar" in sys.argv else []
    s = QLocalSocket()
    s.connectToServer(canal)
    if s.waitForConnected(300):
        s.write("".join(vigilar).encode() + b"\n")
        s.waitForBytesWritten(1000)
        s.waitForDisconnected(2000)
        return 0
    QLocalServer.removeServer(canal)
    servidor = QLocalServer()
    servidor.listen(canal)

    descargas = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
    traer_de_urraca(carpeta_datos())
    motor = Motor(carpeta_datos() / "mapache.db", descargas)
    poner_tema(app, motor.ajuste("tema"))
    poner_animaciones(motor.ajuste("animaciones") == "1")
    a = Aplicacion(app, motor)
    if CONGELADO:           # con margen para que termine de cerrarse el instalador
        QTimer.singleShot(4000, lambda: actualizar.limpiar(
            Path(sys.executable).parent, carpeta_datos() / "actualizacion"))
    app.styleHints().colorSchemeChanged.connect(
        lambda *_: motor.ajuste("tema") == "auto" and a.ventana.repintar())

    def recibir() -> None:
        c = servidor.nextPendingConnection()
        c.waitForReadyRead(500)
        ruta = bytes(c.readAll().data()).decode(errors="replace").strip()
        c.disconnectFromServer()
        a.ventana.mostrar()
        if ruta:
            a.ventana.vigilar(ruta)

    servidor.newConnection.connect(recibir)
    if "--bandeja" not in sys.argv or not QSystemTrayIcon.isSystemTrayAvailable():
        a.ventana.mostrar()
        if vigilar:
            a.ventana.vigilar(vigilar[0])
        QTimer.singleShot(1500, a.ventana.preguntar_modo)
    codigo = app.exec()
    motor.cerrar()
    return codigo


if __name__ == "__main__":
    sys.exit(main())
