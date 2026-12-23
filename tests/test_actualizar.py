import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import actualizar


def copia(carpeta, texto):
    (carpeta / "_internal").mkdir(parents=True)
    (carpeta / "Mapache.exe").write_text(texto)
    (carpeta / "_internal" / "a.dll").write_text(texto)
    return carpeta


def test_sustituir_y_limpiar(tmp_path):
    nueva, inst = copia(tmp_path / "n", "2"), copia(tmp_path / "i", "1")
    (inst / "_internal/sobra.dll").write_text("1")
    (inst / "mio.txt").write_text("x")
    actualizar.sustituir(nueva, inst)
    assert (inst / "Mapache.exe").read_text() == "2" and not (inst / "_internal/sobra.dll").exists()
    actualizar.limpiar(inst, tmp_path / "n")
    assert sorted(x.name for x in inst.iterdir()) == ["Mapache.exe", "_internal", "mio.txt"]


def test_si_falla_se_queda_la_vieja(tmp_path, monkeypatch):
    nueva, inst = copia(tmp_path / "n", "2"), copia(tmp_path / "i", "1")

    def roto(origen, destino):
        Path(destino).mkdir()
        raise OSError("disco lleno")
    monkeypatch.setattr(shutil, "copytree", roto)
    with pytest.raises(OSError):
        actualizar.sustituir(nueva, inst, 0)
    assert (inst / "Mapache.exe").read_text() == "1" and (inst / "_internal/a.dll").read_text() == "1"
    assert not list(inst.glob("*.viejo"))


def test_preparar_comprueba_la_huella(tmp_path):
    z = tmp_path / "m.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("Mapache/Mapache.exe", "x")
        f.writestr("Mapache/_internal/a", "x")
    sha = hashlib.sha256(z.read_bytes()).hexdigest()
    assert (actualizar.preparar(z, sha, tmp_path / "s") / "Mapache.exe").exists()
    with pytest.raises(ValueError):
        actualizar.preparar(z, "0" * 64, tmp_path / "s2")
    assert not (tmp_path / "s2").exists()


def test_solo_descargas_del_repositorio():
    def v(url, huella="sha256:AB"):
        return {"assets": [{"name": actualizar.ZIP, "browser_download_url": url, "digest": huella}]}
    buena = "https://github.com/yo/app/releases/download/v3/Mapache-Windows.zip"
    assert actualizar.datos_descarga(v(buena), "yo/App") == (buena, "ab")
    assert actualizar.datos_descarga(v("https://malo.com/x.zip"), "yo/app") is None
    assert actualizar.datos_descarga(v(buena, None), "yo/app") is None
    assert actualizar.datos_descarga({}, "yo/app") is None
