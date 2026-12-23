"""Cambia la versión instalada por una nueva. Solo se usa con el .exe de Windows.

1. La app descarga el .zip de GitHub, comprueba su huella SHA-256 y lo extrae aparte.
2. Abre la copia nueva con «--instalar <carpeta> <pid>» y se cierra.
3. La copia nueva espera a que la vieja termine, ocupa su sitio y abre la app ya instalada.

Si algo falla a mitad, se restaura la versión anterior.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ZIP = "Mapache-Windows.zip"
PIEZAS = ("Mapache.exe", "_internal")       # lo único que se toca de la carpeta instalada


def datos_descarga(version: dict, repo: str) -> tuple[str, str] | None:
    """(url, sha256) del .zip de una versión de GitHub, o None si no es de fiar."""
    base = f"https://github.com/{repo}/releases/download/".lower()
    for a in version.get("assets") or []:
        url, huella = str(a.get("browser_download_url")), str(a.get("digest"))
        if a.get("name") == ZIP and url.lower().startswith(base) and huella.startswith("sha256:"):
            return url, huella.removeprefix("sha256:").lower()
    return None


def preparar(comprimido: Path, sha256: str, carpeta: Path) -> Path:
    """Comprueba y extrae el .zip. Devuelve la carpeta con la versión nueva."""
    with open(comprimido, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != sha256:
            raise ValueError("La descarga está dañada o no es la original.")
    shutil.rmtree(carpeta, ignore_errors=True)
    try:
        with zipfile.ZipFile(comprimido) as z:
            z.extractall(carpeta)
    except zipfile.BadZipFile as e:
        raise ValueError("La descarga está dañada.") from e
    nueva = carpeta / "Mapache"
    if not all((nueva / p).exists() for p in PIEZAS):
        raise ValueError("La descarga no contiene Mapache.")
    return nueva


def se_puede_escribir(carpeta: Path) -> bool:
    prueba = carpeta / ".mapache-prueba"
    try:
        prueba.write_text("")
        prueba.unlink()
        return True
    except OSError:
        return False


def _insistir(accion, segundos: float = 30) -> None:
    """Windows tarda un poco en soltar los archivos de un programa recién cerrado."""
    limite = time.monotonic() + segundos
    while True:
        try:
            return accion()
        except PermissionError:
            if time.monotonic() > limite:
                raise
            time.sleep(0.5)


def _quitar(ruta: Path) -> None:
    if ruta.is_dir():
        shutil.rmtree(ruta)
    elif ruta.exists():
        ruta.unlink()


def sustituir(nueva: Path, instalada: Path, espera: float = 30) -> None:
    """Pone las piezas nuevas. O se cambian todas, o se queda como estaba."""
    apartadas = []
    try:
        for p in PIEZAS:
            actual, vieja = instalada / p, instalada / f"{p}.viejo"
            _insistir(lambda v=vieja: _quitar(v), espera)
            if actual.exists():
                _insistir(lambda a=actual, v=vieja: a.rename(v), espera)
            apartadas.append((actual, vieja))
        for p in PIEZAS:
            if (nueva / p).is_dir():
                shutil.copytree(nueva / p, instalada / p)
            else:
                shutil.copy2(nueva / p, instalada / p)
    except OSError:
        for actual, vieja in apartadas:
            if vieja.exists():
                _insistir(lambda a=actual: _quitar(a), espera)
                vieja.rename(actual)
        raise


def limpiar(instalada: Path, descargas: Path) -> None:
    """Borra los restos de una actualización anterior. Si aún están en uso, otra vez será."""
    for ruta in [instalada / f"{p}.viejo" for p in PIEZAS] + [descargas]:
        try:
            _quitar(ruta)
        except OSError:
            pass


def lanzar(exe: Path, *argumentos: str) -> None:
    # Sin esto, el .exe nuevo creería que es un proceso hijo del viejo.
    entorno = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    subprocess.Popen([str(exe), *argumentos], env=entorno, cwd=Path.home(), close_fds=True)


def esperar_fin(pid: int, segundos: int = 120) -> None:
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    if h := k.OpenProcess(0x00100000, False, pid):      # SYNCHRONIZE; None = ya terminó
        r = k.WaitForSingleObject(h, segundos * 1000)
        k.CloseHandle(h)
        if r != 0:
            raise OSError("la versión anterior sigue abierta")


def instalar(carpeta: str, pid: str) -> int:
    """Lo que hace la copia nueva al abrirse con --instalar."""
    instalada = Path(carpeta)
    try:
        esperar_fin(int(pid))
        sustituir(Path(sys.executable).parent, instalada)
    except (OSError, ValueError) as e:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            None, f"No se ha podido actualizar y sigues con la versión anterior.\n\n{e}", "Mapache", 0x30)
    if (instalada / PIEZAS[0]).exists():
        lanzar(instalada / PIEZAS[0], "--bandeja")
    return 0
