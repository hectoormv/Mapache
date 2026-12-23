"""Motor de Mapache: decide a dónde va cada archivo, lo mueve y permite deshacerlo.

No depende de la interfaz, así que se puede probar por separado (ver tests/).
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import sqlite3
import tarfile
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

MODOS = ("revisar", "auto", "pausa")
ACCIONES = ("mover", "renombrar", "papelera", "ignorar")
PAPELERA = "Papelera"
PROHIBIDOS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

# Primeros bytes de los formatos habituales, para archivos que llegan sin extensión.
FIRMAS = [(b"%PDF", "pdf"), (b"\x89PNG", "png"), (b"\xff\xd8\xff", "jpg"), (b"GIF8", "gif"),
          (b"PK\x03\x04", "zip"), (b"7z\xbc\xaf", "7z"), (b"Rar!", "rar"), (b"\x1f\x8b", "gz"),
          (b"MZ", "exe"), (b"ID3", "mp3"), (b"fLaC", "flac")]

# Se escriben mientras se descarga; el navegador los renombra al terminar.
EXT_TEMPORALES = {"crdownload", "part", "partial", "download", "tmp", "opdownload", "mapache-tmp"}
NOMBRES_SISTEMA = {"desktop.ini", "thumbs.db", ".ds_store", "ntuser.dat", "autorun.inf"}
EXT_EJECUTABLES = {"exe", "msi", "bat", "cmd", "scr", "com", "ps1", "vbs", "js", "jar", "lnk"}
EXT_INOCENTES = {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "jpg", "jpeg",
                 "png", "gif", "mp3", "mp4", "zip", "rar"}

REGLAS_INICIALES = [
    ("Imágenes", "jpg jpeg png gif webp bmp svg ico heic avif", "Imágenes"),
    ("Documentos", "pdf doc docx xls xlsx ppt pptx txt rtf odt ods odp csv md epub", "Documentos"),
    ("Comprimidos", "zip rar 7z tar gz bz2 xz", "Comprimidos"),
    ("Instaladores", "exe msi msix appx", "Instaladores"),
    ("Discos y máquinas virtuales", "iso img ova ovf vdi vmdk vhd vhdx qcow2", "Discos virtuales"),
    ("Código", "java py js ts html css sql json xml yml yaml sh ps1 bat ipynb", "Código"),
    ("Música", "mp3 wav flac aac ogg wma m4a", "Música"),
    ("Vídeos", "mp4 avi mkv mov wmv flv webm", "Vídeos"),
    ("Otros", "*", "Otros"),
]
AJUSTES_INICIALES = {"espera": "10", "avisos": "1", "ignorar": "*.lnk\n*.url", "horas": "", "tema": "auto",
                     "actualizaciones": "1", "animaciones": "1"}


@dataclass
class Regla:
    nombre: str
    extensiones: str = ""      # separadas por espacios; "*" = cualquiera
    patron: str = ""           # expresión regular sobre el nombre (opcional)
    destino: str = ""          # relativo a la carpeta vigilada, o ruta absoluta
    accion: str = "mover"      # una de ACCIONES
    activa: bool = True
    id: int | None = None
    orden: int = 0
    min_mb: float = 0          # 0 = sin límite
    max_mb: float = 0
    dias: int = 0              # solo archivos sin modificar desde hace estos días
    plantilla: str = ""        # nombre nuevo, sin extensión (acción renombrar)

    def lista_ext(self) -> set[str]:
        return {e.lstrip("*.").lower() or "*" for e in re.split(r"[\s,;]+", self.extensiones) if e}

    def recoge_todo(self) -> bool:
        return self.lista_ext() == {"*"} and not (self.patron or self.dias or self.min_mb or self.max_mb)

    def coincide(self, nombre: str, ext: str, tam: int, mtime: float) -> bool:
        exts = self.lista_ext()
        if exts and "*" not in exts and ext not in exts:
            return False
        if self.min_mb and tam < self.min_mb * 2**20 or self.max_mb and tam > self.max_mb * 2**20:
            return False
        if self.dias and time.time() - mtime < self.dias * 86400:
            return False
        return not self.patron or re.search(self.patron, nombre, re.IGNORECASE) is not None

    def validar(self) -> str | None:
        """Devuelve el problema en texto, o None si la regla es correcta."""
        if not self.nombre.strip():
            return "Ponle un nombre a la regla."
        if not self.lista_ext() and not self.patron:
            return "Indica al menos una extensión o un patrón. Usa * para cualquier archivo."
        if self.patron:
            try:
                re.compile(self.patron)
            except re.error as e:
                return f"El patrón no es una expresión regular válida: {e}"
        if self.accion not in ACCIONES:
            return "Esa acción no existe."
        if min(self.min_mb, self.max_mb, self.dias) < 0:
            return "El tamaño y los días no pueden ser negativos."
        if self.max_mb and self.min_mb > self.max_mb:
            return "El tamaño mínimo es mayor que el máximo."
        if self.accion == "papelera" and not (
                self.patron or self.dias or self.min_mb or self.max_mb
                or "*" not in self.lista_ext()):
            return "Esta regla tiraría todo a la Papelera. Añade una condición."
        if self.accion == "renombrar":
            if not self.plantilla.strip():
                return "Indica el nombre nuevo, por ejemplo {año}-{mes}-{dia} {nombre}."
            if PROHIBIDOS.search(self.plantilla):
                return 'El nombre no puede contener ninguno de estos caracteres: < > : " / \\ | ? *'
        if self.accion == "mover":
            if not self.destino.strip():
                return "Indica la carpeta de destino."
            if ".." in re.split(r"[\\/]+", self.destino):
                return "El destino no puede contener «..». Usa la ruta completa."
            if re.search(r'[<>"|?*]', self.destino):
                return 'El destino no puede contener ninguno de estos caracteres: < > " | ? *'
        return None


@dataclass
class Pendiente:
    ruta: str
    regla: str
    destino: str       # carpeta
    lista: bool        # False mientras se espera a que el archivo deje de cambiar
    aviso: str = ""
    accion: str = "mover"
    nombre: str = ""   # nombre final, si cambia


def extension(nombre: str) -> str:
    return os.path.splitext(nombre)[1].lstrip(".").lower()


def extension_real(ruta: str) -> str:
    """La extensión del nombre o, si no tiene, la que delata el contenido."""
    if ext := extension(os.path.basename(ruta)):
        return ext
    try:
        with open(ruta, "rb") as f:
            cabecera = f.read(12)
    except OSError:
        return ""
    if cabecera[4:8] == b"ftyp":
        return "mp4"
    return next((ext for firma, ext in FIRMAS if cabecera.startswith(firma)), "")


def con_fecha(texto: str, mtime: float) -> str:
    f = datetime.fromtimestamp(mtime)
    for marca, valor in (("{año}", f"{f:%Y}"), ("{mes}", f"{f:%m}"),
                         ("{dia}", f"{f:%d}"), ("{día}", f"{f:%d}")):
        texto = texto.replace(marca, valor)
    return texto


def leer_horas(texto: str) -> list[str]:
    """«9:00, 21.30» -> ["09:00", "21:30"]. Lanza ValueError si alguna no es una hora."""
    horas = set()
    for t in re.split(r"[\s,;]+", texto.strip()):
        if t:
            horas.add(datetime.strptime(t.replace(".", ":"), "%H:%M").strftime("%H:%M"))
    return sorted(horas)


def es_mas_nueva(etiqueta: str, actual: str) -> bool:
    """¿La versión publicada («v2.10») es posterior a la instalada («2.9»)?"""
    def partes(v: str) -> list[int]:
        n = [int(x) for x in re.fullmatch(r"v?(\d+(?:\.\d+)*)", v.strip())[1].split(".")]
        while n and n[-1] == 0:
            n.pop()
        return n
    try:
        return partes(etiqueta) > partes(actual)
    except TypeError:               # etiqueta que no es una versión
        return False


def carpeta_peligrosa(ruta: str) -> bool:
    """Discos enteros y carpetas del sistema: ordenar ahí rompería programas."""
    c = clave(ruta)
    if os.path.dirname(c) == c:
        return True
    sistema = [os.environ.get(v) for v in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)",
                                           "ProgramData", "APPDATA", "LOCALAPPDATA")]
    return any(v and (c + os.sep).startswith(clave(v) + os.sep) for v in sistema)


def nombre_sospechoso(nombre: str) -> bool:
    """factura.pdf.exe: un ejecutable que se hace pasar por documento."""
    base, ext = os.path.splitext(nombre)
    return ext.lstrip(".").lower() in EXT_EJECUTABLES and extension(base.rstrip()) in EXT_INOCENTES


def clave(ruta: str | Path) -> str:
    return os.path.normcase(os.path.abspath(ruta))


def _renombrar_sin_pisar(origen: str, destino: str) -> None:
    if os.name == "nt":
        os.rename(origen, destino)      # en Windows falla si el destino existe
    else:
        os.close(os.open(destino, os.O_CREAT | os.O_EXCL))
        try:
            os.replace(origen, destino)
        except OSError:
            os.unlink(destino)
            raise


def mover_sin_pisar(origen: str, carpeta: str, nombre: str) -> str:
    """Mueve el archivo; si el nombre está ocupado usa «nombre (1).ext». Devuelve la ruta final."""
    os.makedirs(carpeta, exist_ok=True)
    actual = origen
    otro_disco = os.stat(origen).st_dev != os.stat(carpeta).st_dev
    if otro_disco:
        actual = os.path.join(carpeta, f"{nombre}.{os.getpid()}.mapache-tmp")
        try:
            shutil.copy2(origen, actual)
            if os.path.getsize(actual) != os.path.getsize(origen):
                raise OSError("La copia no coincide con el original")
        except OSError:
            if os.path.exists(actual):
                os.unlink(actual)
            raise
    base, ext = os.path.splitext(nombre)
    n = 0
    while True:
        final = os.path.join(carpeta, nombre if n == 0 else f"{base} ({n}){ext}")
        try:
            _renombrar_sin_pisar(actual, final)
            break
        except FileExistsError:
            n += 1
        except OSError:
            if otro_disco:
                os.unlink(actual)
            raise
    if otro_disco:
        try:
            os.unlink(origen)
        except OSError:                 # original en uso: se descarta la copia
            os.unlink(final)
            raise
    return final


class Motor:
    def __init__(self, bd: str | Path, carpeta_inicial: str | Path | None = None):
        Path(bd).parent.mkdir(parents=True, exist_ok=True)
        self._cerrojo = threading.RLock()
        self._bd = sqlite3.connect(str(bd), check_same_thread=False)
        self._bd.row_factory = sqlite3.Row
        self._vistos: dict[str, tuple] = {}     # ruta -> (tamaño, fecha, desde cuándo)
        self._errores: dict[str, tuple] = {}    # ruta -> (reintentar a partir de, mensaje)
        self._limpieza: tuple = (None, -1e9, [])    # (reglas, cuándo se miró, filas del historial)
        self._ultima_hora = datetime.now()
        self.a_papelera = None      # función(ruta) que manda a la Papelera; la pone la interfaz
        self._crear(carpeta_inicial)

    # ---------- base de datos ----------
    def _crear(self, carpeta_inicial) -> None:
        with self._cerrojo, self._bd:
            nueva = not self._bd.execute(
                "SELECT 1 FROM sqlite_master WHERE name='reglas'").fetchone()
            for sql in (
                """CREATE TABLE IF NOT EXISTS reglas(id INTEGER PRIMARY KEY, orden INTEGER,
                   nombre TEXT, extensiones TEXT, patron TEXT, destino TEXT, accion TEXT, activa INTEGER)""",
                "CREATE TABLE IF NOT EXISTS carpetas(ruta TEXT PRIMARY KEY, modo TEXT)",
                "CREATE TABLE IF NOT EXISTS ajustes(clave TEXT PRIMARY KEY, valor TEXT)",
                """CREATE TABLE IF NOT EXISTS historial(id INTEGER PRIMARY KEY, fecha TEXT,
                   origen TEXT, destino TEXT, regla TEXT, tam INTEGER, mtime INTEGER,
                   deshecho INTEGER DEFAULT 0, clave TEXT)""",
                "CREATE INDEX IF NOT EXISTS i_clave ON historial(clave)",
                # Archivos que ya estaban y el usuario no quiere que se toquen («solo los nuevos»).
                "CREATE TABLE IF NOT EXISTS previos(clave TEXT, tam INTEGER, mtime INTEGER, carpeta TEXT)",
            ):
                self._bd.execute(sql)
            for tabla, columna in (("reglas", "min_mb REAL DEFAULT 0"), ("reglas", "max_mb REAL DEFAULT 0"),
                                   ("reglas", "dias INTEGER DEFAULT 0"), ("reglas", "plantilla TEXT DEFAULT ''"),
                                   ("historial", "accion TEXT DEFAULT 'mover'")):
                existentes = {f["name"] for f in self._bd.execute(f"PRAGMA table_info({tabla})")}
                if columna.split()[0] not in existentes:
                    self._bd.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna}")
            for k, v in AJUSTES_INICIALES.items():
                self._bd.execute("INSERT OR IGNORE INTO ajustes VALUES(?,?)", (k, v))
        if nueva:
            for nombre, exts, destino in REGLAS_INICIALES:
                self.guardar_regla(Regla(nombre, exts, destino=destino))
            if carpeta_inicial:
                self.poner_carpeta(str(carpeta_inicial), "revisar")
        elif not self.ajuste("version") and not any("*" in r.lista_ext() for r in self.reglas()):
            self.guardar_regla(Regla("Otros", "*", destino="Otros"))    # viene de la versión 1
        self.poner_ajuste("version", "2")

    def _leer(self, sql: str, args=()) -> list[sqlite3.Row]:
        with self._cerrojo:
            return self._bd.execute(sql, args).fetchall()

    def _escribir(self, sql: str, args=()) -> int:
        with self._cerrojo, self._bd:
            return self._bd.execute(sql, args).lastrowid

    def ajuste(self, k: str) -> str:
        filas = self._leer("SELECT valor FROM ajustes WHERE clave=?", (k,))
        return filas[0][0] if filas else ""

    def poner_ajuste(self, k: str, v: str) -> None:
        self._escribir("INSERT OR REPLACE INTO ajustes VALUES(?,?)", (k, v))

    def reglas(self) -> list[Regla]:
        return [Regla(f["nombre"], f["extensiones"], f["patron"], f["destino"], f["accion"],
                      bool(f["activa"]), f["id"], f["orden"], f["min_mb"], f["max_mb"], f["dias"],
                      f["plantilla"])
                for f in self._leer("SELECT * FROM reglas ORDER BY orden, id")]

    def guardar_regla(self, r: Regla) -> None:
        if problema := r.validar():
            raise ValueError(problema)
        campos = {"nombre": r.nombre.strip(), "extensiones": r.extensiones, "patron": r.patron,
                  "destino": r.destino.strip(), "accion": r.accion, "activa": int(r.activa),
                  "min_mb": r.min_mb, "max_mb": r.max_mb, "dias": r.dias,
                  "plantilla": r.plantilla.strip()}
        if r.id is None:
            # Una regla nueva va antes de las que lo recogen todo, o nunca se aplicaría.
            reglas = self.reglas()
            r.id = self._escribir(
                f"""INSERT INTO reglas({",".join(campos)},orden) VALUES({",".join("?" * len(campos))},
                (SELECT COALESCE(MAX(orden),0)+1 FROM reglas))""", tuple(campos.values()))
            if not r.recoge_todo():
                while reglas and reglas.pop().recoge_todo():
                    self.subir_regla(r.id, -1)
        else:
            self._escribir(f"UPDATE reglas SET {','.join(k + '=?' for k in campos)} WHERE id=?",
                           (*campos.values(), r.id))

    def exportar_reglas(self, ruta: str) -> None:
        datos = [{k: v for k, v in vars(r).items() if k not in ("id", "orden")} for r in self.reglas()]
        Path(ruta).write_text(json.dumps({"mapache": 2, "reglas": datos}, ensure_ascii=False, indent=2),
                              encoding="utf-8")

    def importar_reglas(self, ruta: str, reemplazar: bool) -> int:
        """Comprueba todas las reglas antes de tocar nada. Lanza ValueError si el archivo no vale."""
        try:
            datos = json.loads(Path(ruta).read_text(encoding="utf-8-sig"))["reglas"]
            campos = {k: type(v) for k, v in vars(Regla("")).items() if k not in ("id", "orden")}
            nuevas = [Regla(**{k: campos[k](v) for k, v in d.items() if k in campos}) for d in datos]
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            raise ValueError("Ese archivo no contiene reglas de Mapache.") from e
        for r in nuevas:
            if problema := r.validar():
                raise ValueError(f"La regla «{r.nombre}» no es válida: {problema}")
        if reemplazar:
            self._escribir("DELETE FROM reglas")
        for r in nuevas:
            self.guardar_regla(r)
        return len(nuevas)

    def borrar_regla(self, id_: int) -> None:
        self._escribir("DELETE FROM reglas WHERE id=?", (id_,))

    def subir_regla(self, id_: int, pasos: int) -> None:
        """pasos=-1 sube la regla un puesto; 1 la baja."""
        ids = [r.id for r in self.reglas()]
        i = ids.index(id_)
        j = i + pasos
        if 0 <= j < len(ids):
            ids[i], ids[j] = ids[j], ids[i]
            with self._cerrojo, self._bd:
                self._bd.executemany("UPDATE reglas SET orden=? WHERE id=?",
                                     [(n, x) for n, x in enumerate(ids)])

    def carpetas(self) -> dict[str, str]:
        return {f["ruta"]: f["modo"] for f in self._leer("SELECT * FROM carpetas ORDER BY ruta")}

    def poner_carpeta(self, ruta: str, modo: str) -> None:
        if modo not in MODOS:
            raise ValueError(modo)
        self._escribir("INSERT OR REPLACE INTO carpetas VALUES(?,?)", (os.path.abspath(ruta), modo))

    def solo_nuevos(self, ruta: str, si: bool) -> None:
        """Con si=True, lo que hay ahora en la carpeta se deja en paz mientras no cambie."""
        ruta = os.path.abspath(ruta)
        filas = []
        if si:
            for e in os.scandir(ruta):
                if e.is_file():
                    est = os.stat(e.path)
                    filas.append((clave(e.path), est.st_size, est.st_mtime_ns, ruta))
        with self._cerrojo, self._bd:
            self._bd.execute("DELETE FROM previos WHERE carpeta=?", (ruta,))
            self._bd.executemany("INSERT INTO previos VALUES(?,?,?,?)", filas)

    def quitar_carpeta(self, ruta: str) -> None:
        self._escribir("DELETE FROM previos WHERE carpeta=?", (ruta,))
        self._escribir("DELETE FROM carpetas WHERE ruta=?", (ruta,))

    def historial(self, limite: int = 500) -> list[sqlite3.Row]:
        return self._leer("SELECT * FROM historial ORDER BY id DESC LIMIT ?", (limite,))

    def resumen(self, dias: int = 7, maximo: int = 6) -> list[tuple[str, int]]:
        """Cuántos archivos ha ordenado cada regla en los últimos días, de más a menos."""
        desde = (datetime.now() - timedelta(days=dias)).isoformat(timespec="seconds")
        filas = [(f["regla"], f["n"]) for f in self._leer(
            """SELECT regla, COUNT(*) n FROM historial WHERE deshecho=0 AND fecha>=?
               GROUP BY regla ORDER BY n DESC, regla""", (desde,))]
        if len(filas) > maximo:
            filas[maximo - 1:] = [("Las demás", sum(n for _, n in filas[maximo - 1:]))]
        return filas

    # ---------- decidir ----------
    def _descartado(self, entrada: os.DirEntry, ignorar: list[str]) -> bool:
        nombre = entrada.name.lower()
        if entrada.is_symlink() or not entrada.is_file():
            return True
        if nombre in NOMBRES_SISTEMA or nombre.startswith((".", "~$")):
            return True
        if extension(nombre) in EXT_TEMPORALES:
            return True
        est = entrada.stat()
        if getattr(est, "st_file_attributes", 0) & 0x6:     # oculto o de sistema
            return True
        # Firefox crea el archivo final vacío junto al .part mientras descarga.
        if est.st_size == 0 or os.path.exists(entrada.path + ".part"):
            return True
        return any(fnmatch.fnmatchcase(nombre, p) for p in ignorar)

    @staticmethod
    def _plan(regla: Regla, carpeta: str, nombre: str, ext: str, mtime: float) -> tuple[str, str]:
        """(carpeta de destino, nombre final) según la acción de la regla."""
        if regla.accion == "papelera":
            return PAPELERA, nombre
        if regla.accion == "renombrar":
            base, punto_ext = os.path.splitext(nombre)
            nuevo = con_fecha(regla.plantilla, mtime).replace("{nombre}", base).strip()
            return carpeta, nuevo + punto_ext
        d = con_fecha(regla.destino, mtime)
        for marca in ("{extension}", "{extensión}"):
            d = d.replace(marca, ext or "sin extensión")
        return os.path.abspath(os.path.join(carpeta, os.path.expanduser(d))), nombre

    def _ya_tratados(self) -> set[tuple]:
        """Archivos que no hay que volver a tocar: los que ya colocó Mapache y los que
        el usuario devolvió a su sitio con Deshacer. Si el archivo cambia, vuelve a contar."""
        return {(f["clave"], f["tam"], f["mtime"])
                for f in self._leer("""SELECT clave, tam, mtime FROM historial
                                       UNION SELECT clave, tam, mtime FROM previos""")}

    def _caducados(self, reglas: list[Regla], carpetas: dict, ahora: float) -> list[tuple[str, Pendiente]]:
        """Archivos que colocó Mapache, siguen intactos y ya cumplen una regla de Papelera con días.

        Sin esto, «instaladores de más de 30 días» no serviría: a los 30 días ya están en su carpeta.
        """
        reglas = [r for r in reglas if r.accion == "ignorar" or r.accion == "papelera" and r.dias]
        dias = [r.dias for r in reglas if r.accion == "papelera"]
        if not dias:
            return []
        firma = repr(reglas)
        if firma != self._limpieza[0] or not 0 <= ahora - self._limpieza[1] < 60:
            limite = int((time.time() - min(dias) * 86400) * 1e9)
            self._limpieza = (firma, ahora, self._leer(
                """SELECT * FROM historial WHERE accion='mover' AND deshecho=0 AND mtime<=?""", (limite,)))
        salida, vistos = [], set()
        for f in self._limpieza[2]:
            modo = carpetas.get(os.path.dirname(f["origen"]), "pausa")
            if modo == "pausa" or f["clave"] in vistos:
                continue
            try:
                est = os.stat(f["destino"])
            except OSError:
                continue
            if (est.st_size, est.st_mtime_ns) != (f["tam"], f["mtime"]):
                continue
            regla = next((r for r in reglas if r.coincide(os.path.basename(f["destino"]),
                          extension_real(f["destino"]), est.st_size, est.st_mtime)), None)
            if regla and regla.accion == "papelera":
                vistos.add(f["clave"])
                aviso = self._errores.get(f["destino"], (0, ""))[1]
                salida.append((modo, Pendiente(f["destino"], regla.nombre, PAPELERA, True, aviso, "papelera")))
        return salida

    def analizar(self, ahora: float | None = None) -> list[tuple[str, Pendiente]]:
        """Recorre las carpetas vigiladas. Devuelve [(modo, Pendiente)] sin mover nada."""
        ahora = time.monotonic() if ahora is None else ahora
        espera = float(self.ajuste("espera") or 0)
        ignorar = [p.strip().lower() for p in self.ajuste("ignorar").splitlines() if p.strip()]
        reglas = [r for r in self.reglas() if r.activa]
        tratados = self._ya_tratados()
        salida, vistos = [], {}
        carpetas = self.carpetas()
        for carpeta, modo in carpetas.items():
            if modo == "pausa":
                continue
            try:
                entradas = sorted(os.scandir(carpeta), key=lambda e: e.name.lower())
            except OSError:             # carpeta borrada o disco desconectado
                continue
            for e in entradas:
                try:
                    if self._descartado(e, ignorar):
                        continue
                    est = os.stat(e.path)
                except OSError:
                    continue
                if (clave(e.path), est.st_size, est.st_mtime_ns) in tratados:
                    continue
                antes = self._vistos.get(e.path)
                igual = antes and antes[:2] == (est.st_size, est.st_mtime_ns)
                desde = antes[2] if igual else ahora
                vistos[e.path] = (est.st_size, est.st_mtime_ns, desde)
                ext = extension_real(e.path)
                regla = next((r for r in reglas
                              if r.coincide(e.name, ext, est.st_size, est.st_mtime)), None)
                if regla is None or regla.accion == "ignorar":
                    continue
                destino, nombre = self._plan(regla, carpeta, e.name, ext, est.st_mtime)
                if destino != PAPELERA and clave(destino) == clave(carpeta) and nombre == e.name:
                    continue
                aviso = ""
                if nombre_sospechoso(e.name):
                    aviso = "Ejecutable disfrazado"
                elif e.path in self._errores:
                    aviso = self._errores[e.path][1]
                salida.append((modo, Pendiente(e.path, regla.nombre, destino,
                                               ahora - desde >= espera, aviso,
                                               regla.accion, nombre)))
        self._vistos = vistos
        salida += self._caducados(reglas, carpetas, ahora)
        rutas = {p.ruta for _, p in salida}
        self._errores = {k: v for k, v in self._errores.items() if k in rutas}
        return salida

    # ---------- actuar ----------
    def ordenar(self, p: Pendiente, origen: str | None = None) -> str:
        """Ejecuta un plan y lo apunta en el historial. Devuelve dónde ha quedado el archivo."""
        nombre = p.nombre or os.path.basename(p.ruta)
        if p.accion == "papelera":
            est = os.stat(p.ruta)
            if self.a_papelera is None:
                raise OSError("no hay Papelera disponible")
            self.a_papelera(p.ruta)
            final = os.path.join(PAPELERA, nombre)
        else:
            final = mover_sin_pisar(p.ruta, p.destino, nombre)
            est = os.stat(final)
        self._escribir("""INSERT INTO historial(fecha,origen,destino,regla,tam,mtime,clave,accion)
            VALUES(?,?,?,?,?,?,?,?)""", (
                datetime.now().isoformat(timespec="seconds"), origen or p.ruta, final, p.regla,
                est.st_size, est.st_mtime_ns, "" if p.accion == "papelera" else clave(final), p.accion))
        return final

    def _toca_por_horario(self, reloj: datetime) -> bool:
        """True una vez al pasar por cada hora programada."""
        antes, self._ultima_hora = self._ultima_hora, reloj
        if reloj - antes > timedelta(hours=1):      # el PC estaba suspendido: no se recupera
            antes = reloj - timedelta(hours=1)
        for h in leer_horas(self.ajuste("horas")):
            hora = datetime.strptime(h, "%H:%M").time()
            if any(antes < datetime.combine(d, hora) <= reloj for d in {antes.date(), reloj.date()}):
                return True
        return False

    def ciclo(self, ahora: float | None = None, reloj: datetime | None = None, todo=False) -> tuple[list[Pendiente], list[tuple[str, str]]]:
        """Una vuelta completa: ordena lo automático (o todo, si toca). Devuelve (pendientes, [(regla, ruta final)])."""
        ahora = time.monotonic() if ahora is None else ahora
        todo = self._toca_por_horario(reloj or datetime.now()) or todo
        pendientes, hechos = [], []
        for modo, p in self.analizar(ahora):
            reintento = self._errores.get(p.ruta, (0, ""))[0]
            if (modo == "auto" or todo) and p.lista and ahora >= reintento and not nombre_sospechoso(p.ruta):
                try:
                    hechos.append((p.regla, self.ordenar(p)))
                    continue
                except OSError as e:
                    p.aviso = self._apuntar_error(p.ruta, e, ahora)
            pendientes.append(p)
        return pendientes, hechos

    def _apuntar_error(self, ruta: str, e: OSError, ahora: float) -> str:
        texto = ("Está en uso o sin permiso; se reintentará" if isinstance(e, PermissionError)
                 else f"No se pudo mover: {e.strerror or e}")
        self._errores[ruta] = (ahora + 30, texto)
        return texto

    def ordenar_varios(self, elegidos: list[Pendiente]) -> tuple[list[tuple[str, str]], list[str]]:
        """Ordena lo que el usuario ha aprobado, solo si el plan sigue siendo el que vio."""
        actuales = {p.ruta: p for _, p in self.analizar()}
        hechos, fallos = [], []
        for e in elegidos:
            nombre, p = os.path.basename(e.ruta), actuales.get(e.ruta)
            if p is None or not p.lista or (p.destino, p.nombre) != (e.destino, e.nombre):
                fallos.append(f"{nombre}: ha cambiado, revísalo de nuevo")
                continue
            try:
                hechos.append((p.regla, self.ordenar(p)))
            except OSError as err:
                fallos.append(f"{nombre}: {self._apuntar_error(p.ruta, err, time.monotonic())}")
        return hechos, fallos

    def deshacer(self, id_: int) -> str:
        """Devuelve el archivo a su carpeta original. Lanza ValueError si ya no es posible."""
        filas = self._leer("SELECT * FROM historial WHERE id=?", (id_,))
        if not filas or filas[0]["deshecho"]:
            raise ValueError("Ese movimiento ya estaba deshecho.")
        f = filas[0]
        if f["accion"] == "papelera":
            raise ValueError("Está en la Papelera de Windows: ábrela y elige Restaurar.")
        nombre = os.path.basename(f["destino"])
        if not os.path.isfile(f["destino"]):
            raise ValueError(f"{nombre} ya no está donde se dejó.")
        try:
            final = mover_sin_pisar(f["destino"], os.path.dirname(f["origen"]),
                                    os.path.basename(f["origen"]))
        except OSError as e:
            raise ValueError(f"No se pudo devolver {nombre}: {e.strerror or e}") from e
        est = os.stat(final)
        self._escribir("UPDATE historial SET deshecho=1, clave=?, tam=?, mtime=? WHERE id=?",
                       (clave(final), est.st_size, est.st_mtime_ns, id_))
        return final

    # ---------- importar comprimidos (Google Takeout) ----------
    def importar_archivo(self, ruta: str, carpeta: str) -> tuple[int, list[str]]:
        """Extrae un .zip/.tar.gz y reparte sus archivos con las reglas de mover.

        Devuelve (cuántos, fallos). El comprimido original no se toca.
        """
        reglas = [r for r in self.reglas() if r.activa and r.accion == "mover"]
        hechos, fallos = 0, []
        try:
            zip_ = zipfile.is_zipfile(ruta)
            arc = zipfile.ZipFile(ruta) if zip_ else tarfile.open(ruta)
        except (OSError, tarfile.TarError, zipfile.BadZipFile) as e:
            raise ValueError("No es un .zip o .tar.gz que se pueda abrir.") from e
        with arc, tempfile.TemporaryDirectory(dir=carpeta, prefix=".mapache-") as tmp:
            if zip_:
                miembros = [(m, m.filename, m.file_size) for m in arc.infolist() if not m.is_dir()]
            else:
                miembros = [(m, m.name, m.size) for m in arc.getmembers() if m.isfile()]
            if sum(t for *_, t in miembros) > shutil.disk_usage(carpeta).free * 0.95:
                raise ValueError("No hay espacio suficiente en el disco para extraerlo.")
            for m, dentro, _ in miembros:
                # Solo se usa el nombre final: ninguna ruta del comprimido puede salirse de aquí.
                nombre = PROHIBIDOS.sub("_", re.split(r"[\\/]", dentro)[-1]).rstrip(". ")
                if not nombre or nombre.lower() in NOMBRES_SISTEMA:
                    continue
                temporal = os.path.join(tmp, "x")
                try:
                    if zip_:
                        fecha = datetime(*m.date_time).timestamp()
                        fuente = arc.open(m)
                    else:
                        fecha, fuente = m.mtime, arc.extractfile(m)
                    with fuente, open(temporal, "wb") as salida:
                        shutil.copyfileobj(fuente, salida, 1 << 20)
                    os.utime(temporal, (fecha, fecha))
                    est, ext = os.stat(temporal), extension(nombre) or extension_real(temporal)
                    regla = next((r for r in reglas if r.coincide(nombre, ext, est.st_size, est.st_mtime)),
                                 Regla("Importado", "*", destino="Importado"))
                    destino, _ = self._plan(regla, carpeta, nombre, ext, est.st_mtime)
                    self.ordenar(Pendiente(temporal, regla.nombre, destino, True, nombre=nombre),
                                 origen=os.path.join(carpeta, nombre))
                    hechos += 1
                except (OSError, RuntimeError, ValueError, NotImplementedError,
                        zipfile.BadZipFile, tarfile.TarError) as e:
                    fallos.append(f"{nombre}: {e}")
        return hechos, fallos

    def cerrar(self) -> None:
        with self._cerrojo:
            self._bd.close()
