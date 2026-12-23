import errno
import os
import shutil
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import motor
from motor import Motor, Regla


@pytest.fixture
def d(tmp_path):
    (tmp_path / "Descargas").mkdir()
    return tmp_path / "Descargas"


@pytest.fixture
def m(tmp_path, d):
    m = Motor(tmp_path / "bd" / "u.db", d)
    m.poner_ajuste("espera", "10")
    yield m
    m.cerrar()


def auto(m, d):
    m.poner_carpeta(str(d), "auto")
    m.ciclo(0)
    return m.ciclo(100)


def test_revisar_no_mueve_nada(m, d):
    (d / "a.pdf").write_text("x")
    m.ciclo(0)
    pend, hechos = m.ciclo(100)
    assert not hechos and pend[0].lista and (d / "a.pdf").exists()


def test_auto_mueve_por_extension(m, d):
    for n in ("a.PDF", "b.jpg", "c.ova", "raro.xyz"):
        (d / n).write_text("x")
    auto(m, d)
    assert (d / "Documentos/a.PDF").exists() and (d / "Imágenes/b.jpg").exists()
    assert (d / "Discos virtuales/c.ova").exists() and (d / "Otros/raro.xyz").exists()


def test_espera_a_que_deje_de_crecer(m, d):
    m.poner_carpeta(str(d), "auto")
    f = d / "a.zip"
    f.write_text("x")
    m.ciclo(0)
    f.write_text("xxxx")
    assert not m.ciclo(11)[1]
    assert not m.ciclo(15)[1]
    assert m.ciclo(22)[1]


def test_no_toca_descargas_a_medias_ni_ignorados(m, d):
    (d / "a.zip.crdownload").write_text("x")
    (d / "b.zip").touch()
    (d / "c.zip").write_text("x")
    (d / "c.zip.part").write_text("x")
    (d / "Juego.lnk").write_text("x")
    (d / "desktop.ini").write_text("x")
    (d / "subcarpeta").mkdir()
    pend, hechos = auto(m, d)
    assert not pend and not hechos


def test_no_pisa_archivos_existentes(m, d):
    (d / "Documentos").mkdir()
    (d / "Documentos/a.pdf").write_text("viejo")
    (d / "a.pdf").write_text("nuevo")
    auto(m, d)
    assert (d / "Documentos/a.pdf").read_text() == "viejo"
    assert (d / "Documentos/a (1).pdf").read_text() == "nuevo"


def test_deshacer_y_no_volver_a_moverlo(m, d):
    (d / "a.pdf").write_text("x")
    auto(m, d)
    m.deshacer(m.historial()[0]["id"])
    assert (d / "a.pdf").exists()
    m.ciclo(200)
    assert m.ciclo(300) == ([], [])
    (d / "a.pdf").write_text("otra version")       # si cambia, vuelve a contar
    m.ciclo(400)
    assert m.ciclo(500)[1]
    with pytest.raises(ValueError):
        m.deshacer(1)


def test_deshacer_no_pisa(m, d):
    (d / "a.pdf").write_text("uno")
    auto(m, d)
    (d / "a.pdf").write_text("dos")
    m.deshacer(1)
    assert (d / "a.pdf").read_text() == "dos" and (d / "a (1).pdf").read_text() == "uno"


def test_ejecutable_disfrazado_se_queda(m, d):
    (d / "factura.pdf.exe").write_text("x")
    pend, hechos = auto(m, d)
    assert not hechos and pend[0].aviso


def test_orden_patron_fecha_e_ignorar(m, d):
    m.guardar_regla(Regla("Facturas", "pdf", "factura", "Facturas/{año}/{mes}"))
    m.guardar_regla(Regla("Quieto", "", "^no-mover", accion="ignorar"))
    for id_ in [r.id for r in m.reglas()[-3:-1]]:
        for _ in range(12):
            m.subir_regla(id_, -1)
    for n in ("Factura luz.pdf", "no-mover.pdf"):
        (d / n).write_text("x")
        os.utime(d / n, (1767225600 + 86400 * 40,) * 2)
    auto(m, d)
    assert (d / "Facturas/2026/02/Factura luz.pdf").exists() and (d / "no-mover.pdf").exists()


def test_reglas_invalidas():
    assert Regla("", "pdf", destino="x").validar()
    assert Regla("a", "pdf", destino="../x").validar()
    assert Regla("a", "", "(", "x").validar()
    assert Regla("a", "pdf").validar()
    assert Regla("a", "", destino="x").validar()
    assert not Regla("a", ".pdf, *.doc", destino="x").validar()
    assert Regla("a", ".pdf, *.doc", destino="x").lista_ext() == {"pdf", "doc"}


def test_archivo_en_uso_se_reintenta(m, d, monkeypatch):
    (d / "a.pdf").write_text("x")
    real = motor._renombrar_sin_pisar
    monkeypatch.setattr(motor, "_renombrar_sin_pisar",
                        lambda *a: (_ for _ in ()).throw(PermissionError(errno.EACCES, "en uso")))
    pend, _ = auto(m, d)
    assert "en uso" in pend[0].aviso and (d / "a.pdf").exists()
    monkeypatch.setattr(motor, "_renombrar_sin_pisar", real)
    assert not m.ciclo(110)[1]
    assert m.ciclo(140)[1]


@pytest.mark.skipif(not os.path.isdir("/dev/shm"), reason="necesita dos discos")
def test_otro_disco(d):
    import tempfile
    with tempfile.TemporaryDirectory(dir="/dev/shm") as otro:
        (d / "a.iso").write_bytes(b"z" * 5000)
        assert os.stat(d).st_dev != os.stat(otro).st_dev
        final = motor.mover_sin_pisar(str(d / "a.iso"), otro, "a.iso")
        assert Path(final).stat().st_size == 5000 and not (d / "a.iso").exists()
        assert os.listdir(otro) == ["a.iso"]


def test_dos_carpetas_sin_bucle(m, d, tmp_path):
    b = tmp_path / "B"
    b.mkdir()
    m.poner_carpeta(str(b), "auto")
    m.guardar_regla(Regla("cruce", "xyz", destino=str(b)))
    (d / "a.xyz").write_text("x")
    auto(m, d)
    for t in (200, 300, 400):
        assert not m.ciclo(t)[1]
    assert (b / "a.xyz").exists()


def test_aprobado_que_ya_no_coincide(m, d):
    m.poner_ajuste("espera", "0")
    (d / "a.pdf").write_text("x")
    pend, _ = m.ciclo()
    pend[0].destino = "/otro"
    hechos, fallos = m.ordenar_varios(pend)
    assert not hechos and fallos and (d / "a.pdf").exists()


def test_carpeta_desaparecida(m):
    m.poner_carpeta("/no/existe", "auto")
    m.ciclo(0)


# ---------- versión 2 ----------
def viejo(ruta, dias, texto="x"):
    ruta.write_text(texto)
    t = time.time() - dias * 86400
    os.utime(ruta, (t, t))


@pytest.fixture
def tirados(m):
    lista = []
    m.a_papelera = lambda r: (lista.append(os.path.basename(r)), os.unlink(r))
    return lista


def primero(m, regla):
    m.guardar_regla(regla)
    for _ in m.reglas():
        m.subir_regla(regla.id, -1)


def test_regla_nueva_va_antes_de_otros(m):
    m.guardar_regla(Regla("Torrents", "torrent", destino="T"))
    assert [r.nombre for r in m.reglas()][-2:] == ["Torrents", "Otros"]


def test_papelera_por_antiguedad(m, d, tirados):
    primero(m, Regla("Limpiar", "exe", accion="papelera", dias=30))
    viejo(d / "viejo.exe", 40)
    viejo(d / "nuevo.exe", 5)
    auto(m, d)
    assert tirados == ["viejo.exe"] and (d / "Instaladores/nuevo.exe").exists()
    with pytest.raises(ValueError):
        m.deshacer(next(h["id"] for h in m.historial() if h["accion"] == "papelera"))


def test_caducan_los_que_coloco_mapache_y_solo_esos(m, d, tirados):
    for n in ("a.exe", "b.exe", "c.exe"):
        viejo(d / n, 40)
    auto(m, d)
    (d / "Instaladores/c.exe").write_text("modificado")
    viejo(d / "Instaladores/puesto-a-mano.exe", 90)
    m.deshacer(next(h["id"] for h in m.historial() if h["origen"].endswith("b.exe")))
    primero(m, Regla("Limpiar", "exe", accion="papelera", dias=30))
    m.ciclo(200)
    m.ciclo(300)
    assert tirados == ["a.exe"]


def test_caducados_en_revisar_piden_permiso(m, d, tirados):
    viejo(d / "a.exe", 40)
    auto(m, d)
    m.poner_carpeta(str(d), "revisar")
    primero(m, Regla("Limpiar", "exe", accion="papelera", dias=30))
    pend, _ = m.ciclo()
    assert not tirados and pend[0].accion == "papelera"
    assert m.ordenar_varios(pend)[0] and tirados == ["a.exe"]


def test_papelera_que_lo_tira_todo_no_vale():
    assert Regla("x", "*", accion="papelera").validar()
    assert not Regla("x", "*", accion="papelera", dias=30).validar()
    assert not Regla("x", "tmp", accion="papelera").validar()


def test_renombrar_una_vez_y_deshacer(m, d):
    primero(m, Regla("Fecha", "pdf", accion="renombrar", plantilla="{año}-{mes} {nombre}"))
    viejo(d / "a.pdf", 0)
    f = time.strftime("%Y-%m")
    auto(m, d)
    m.ciclo(200), m.ciclo(300)
    assert (d / f"{f} a.pdf").exists() and len(m.historial()) == 1
    m.deshacer(1)
    assert (d / "a.pdf").exists()


def test_tamano(m, d):
    primero(m, Regla("Grandes", "*", destino="Grandes", min_mb=0.01))
    (d / "g.pdf").write_bytes(b"x" * 20000)
    (d / "p.pdf").write_bytes(b"x")
    auto(m, d)
    assert (d / "Grandes/g.pdf").exists() and (d / "Documentos/p.pdf").exists()


def test_sin_extension_mira_el_contenido(m, d):
    (d / "informe").write_bytes(b"%PDF-1.7 ...")
    (d / "nada").write_bytes(b"hola")
    auto(m, d)
    assert (d / "Documentos/informe").exists() and (d / "Otros/nada").exists()


def test_horario(m, d):
    m.poner_ajuste("horas", "21:30")
    m._ultima_hora = datetime(2026, 1, 1, 21, 0)
    (d / "a.pdf").write_text("x")
    m.ciclo(0, datetime(2026, 1, 1, 21, 10))
    assert not m.ciclo(100, datetime(2026, 1, 1, 21, 29))[1]
    assert m.ciclo(102, datetime(2026, 1, 1, 21, 30))[1]
    (d / "b.pdf").write_text("x")
    m.ciclo(104, datetime(2026, 1, 1, 21, 31))
    assert not m.ciclo(200, datetime(2026, 1, 1, 21, 32))[1]
    assert motor.leer_horas("21.30, 9:00") == ["09:00", "21:30"]
    with pytest.raises(ValueError):
        motor.leer_horas("25:00")


def test_solo_nuevos(m, d):
    (d / "ya-estaba.pdf").write_text("x")
    m.solo_nuevos(str(d), True)
    (d / "nuevo.pdf").write_text("x")
    auto(m, d)
    assert (d / "ya-estaba.pdf").exists() and (d / "Documentos/nuevo.pdf").exists()
    m.solo_nuevos(str(d), False)
    m.ciclo(200)
    assert m.ciclo(300)[1]


def test_exportar_e_importar(m, tmp_path):
    m.guardar_regla(Regla("Mía", "abc", accion="papelera", dias=7))
    antes = [(r.nombre, r.accion, r.dias) for r in m.reglas()]
    f = tmp_path / "r.json"
    m.exportar_reglas(str(f))
    assert m.importar_reglas(str(f), True) == len(antes)
    assert [(r.nombre, r.accion, r.dias) for r in m.reglas()] == antes
    for malo in ("no json", "[]", '{"reglas":[{"nombre":"x","accion":"formatear","extensiones":"a"}]}'):
        f.write_text(malo)
        with pytest.raises(ValueError):
            m.importar_reglas(str(f), True)
    assert len(m.reglas()) == len(antes)


@pytest.mark.parametrize("tipo", ["zip", "gztar"])
def test_importar_comprimido(m, d, tmp_path, tipo):
    o = tmp_path / "o" / "Takeout" / "Fotos"
    o.mkdir(parents=True)
    viejo(o / "f.jpg", 10)
    (o / "n.pdf").write_text("x")
    (o.parent / "f.jpg").write_text("otra")
    a = shutil.make_archive(str(tmp_path / "t"), tipo, tmp_path / "o")
    assert m.importar_archivo(a, str(d)) == (3, [])
    assert sorted(x.name for x in (d / "Imágenes").iterdir()) == ["f (1).jpg", "f.jpg"]
    assert not [x for x in d.iterdir() if x.name.startswith(".mapache")]


def test_zip_malicioso_no_se_sale(m, d, tmp_path):
    z = tmp_path / "m.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("../../fuera.pdf", "x")
        f.writestr("..\\..\\fuera2.pdf", "x")
    m.importar_archivo(str(z), str(d))
    assert not list(tmp_path.glob("fuera*")) and (d / "Documentos/fuera.pdf").exists()
    (tmp_path / "no.zip").write_text("nada")
    with pytest.raises(ValueError):
        m.importar_archivo(str(tmp_path / "no.zip"), str(d))


def test_base_de_datos_de_la_version_1(tmp_path):
    import sqlite3
    bd = sqlite3.connect(tmp_path / "v.db")
    bd.executescript("""CREATE TABLE reglas(id INTEGER PRIMARY KEY, orden INTEGER, nombre TEXT,
        extensiones TEXT, patron TEXT, destino TEXT, accion TEXT, activa INTEGER);
        INSERT INTO reglas VALUES(1,1,'Docs','pdf','','Docs','mover',1);
        CREATE TABLE historial(id INTEGER PRIMARY KEY, fecha TEXT, origen TEXT, destino TEXT, regla TEXT,
        tam INTEGER, mtime INTEGER, deshecho INTEGER DEFAULT 0, clave TEXT);
        INSERT INTO historial VALUES(1,'2026-12-23T22:00:00','/a','/b','Docs',1,1,0,'/b');""")
    bd.close()
    for _ in range(2):
        m = Motor(tmp_path / "v.db")
        assert [r.nombre for r in m.reglas()] == ["Docs", "Otros"]
        assert m.historial()[0]["accion"] == "mover"
        m.cerrar()


def test_carpetas_peligrosas(d, monkeypatch, tmp_path):
    for v in ("APPDATA", "LOCALAPPDATA"):       # en Windows, tmp_path está dentro de LOCALAPPDATA
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("SystemRoot", str(tmp_path / "Windows"))
    assert motor.carpeta_peligrosa(os.path.abspath(os.sep))
    assert motor.carpeta_peligrosa(str(tmp_path / "Windows/System32"))
    assert not motor.carpeta_peligrosa(str(d))


def test_resumen_semanal(m, d):
    for n in ("a.pdf", "b.pdf", "c.jpg", "d.mp3"):
        (d / n).write_text("x")
    auto(m, d)
    m.deshacer(next(h["id"] for h in m.historial() if h["regla"] == "Música"))
    assert m.resumen() == [("Documentos", 2), ("Imágenes", 1)]
    assert m.resumen(maximo=1) == [("Las demás", 3)]
    m._escribir("UPDATE historial SET fecha='2020-01-01T00:00:00'")
    assert m.resumen() == []


def test_version_nueva():
    assert motor.es_mas_nueva("v2.10", "2.9") and motor.es_mas_nueva("v2.0.1", "2.0")
    assert not motor.es_mas_nueva("v2.0.0", "2.0") and not motor.es_mas_nueva("v1.9", "2.0")
    assert not motor.es_mas_nueva("beta", "2.0")
