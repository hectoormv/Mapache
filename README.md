<div align="center">

<img src="capturas/icono.png" width="120" alt="Icono de Mapache">

# Mapache

**Ordena tu carpeta de Descargas solo, desde la bandeja de Windows.**

[![Windows](https://github.com/hectoormv/Mapache/actions/workflows/windows.yml/badge.svg)](https://github.com/hectoormv/Mapache/actions/workflows/windows.yml)
[![Versión](https://img.shields.io/github/v/release/hectoormv/Mapache?label=versi%C3%B3n&color=fbbf24)](https://github.com/hectoormv/Mapache/releases/latest)
[![Licencia MIT](https://img.shields.io/badge/licencia-MIT-fbbf24)](LICENSE)

[**Descargar para Windows**](https://github.com/hectoormv/Mapache/releases/latest/download/Mapache-Windows.zip)

<img src="capturas/panel.png" width="300" alt="Panel rápido con el resumen de la semana">

</div>

## Qué hace

- **Ordena solo:** mira lo que llega a Descargas, o a las carpetas que elijas, y lo coloca según tus reglas.
- **O te pregunta antes:** en modo revisar te enseña a dónde iría cada archivo y tú das el visto bueno.
- **Se puede deshacer:** cada movimiento queda en el historial.
- **Va con cuidado:** no sobrescribe nada, espera a que terminen las descargas y nunca mueve solo un
  `factura.pdf.exe`.
- **Limpia:** puede mandar a la Papelera, por ejemplo, los instaladores de hace más de 30 días.
- **Se actualiza con un clic** desde el panel.

![Ventana con los archivos pendientes](capturas/pendientes.png)

## Instalación

1. Descarga [`Mapache-Windows.zip`](https://github.com/hectoormv/Mapache/releases/latest/download/Mapache-Windows.zip).
2. Descomprímelo donde quieras tenerlo. La carpeta tiene que quedarse entera.
3. Abre `Mapache.exe`.

El programa no está firmado, así que Windows puede avisar la primera vez. Si usas otro organizador de
archivos en la misma carpeta, ciérralo antes.

Clic en el icono de la bandeja para el panel; clic derecho para salir.

## Modos

| Modo | Qué hace |
|---|---|
| Automático | Ordena en cuanto el archivo está listo |
| Revisar antes de mover | Te enseña el plan y espera a que lo apruebes |
| En pausa | No mira esa carpeta |

«Ordenar ahora» y las horas programadas ordenan también las carpetas en modo revisar.

## Reglas

![Lista de reglas](capturas/reglas.png)

Se aplica la primera regla que coincide, de arriba abajo. Lo que no encaja en ninguna va a `Otros`.

- **Condiciones:** extensión, nombre (regex), tamaño y días sin modificar. Se tienen que cumplir todas.
- **Acciones:** mover, cambiar el nombre, mandar a la Papelera o dejar donde está.
- **Fechas:** `Facturas/{año}/{mes}` usa la fecha de modificación del archivo.

<details>
<summary>Ejemplo: limpiar instaladores viejos</summary>

Crea una regla con extensiones `exe msi`, 30 días y la acción «Mandar a la Papelera», y súbela por encima
de «Instaladores». Cuenta también los que Mapache ya ordenó y no has tocado desde entonces. Lo que va a la
Papelera se recupera desde la Papelera de Windows, no desde el Historial.

</details>

## Más funciones

- Ordenar lo pendiente a unas horas fijas, mientras Mapache esté abierto.
- Importar un `.zip` o `.tar.gz`, como los de Google Takeout, y repartir su contenido.
- «Vigilar con Mapache» al hacer clic derecho en una carpeta. Se activa en Ajustes; en Windows 11 sale en
  «Mostrar más opciones».
- Exportar e importar reglas, tema claro u oscuro y animaciones que se pueden quitar.

## Privacidad

Tus archivos no salen de tu PC. Lo único que Mapache consulta en internet es si hay una versión nueva en
GitHub, una vez al día, y se puede quitar en Ajustes. Los datos están en `%APPDATA%\Mapache`.

## Para desarrollar

Necesitas [Python](https://www.python.org/downloads/) 3.11 o posterior.

- `iniciar.bat` abre la app desde el código y `crear_exe.bat` crea el `.exe`.
- Pruebas: `pip install pytest` y `python -m pytest`.

| Archivo | Qué contiene |
|---|---|
| `motor.py` | Reglas, movimientos, historial y deshacer. No depende de la interfaz |
| `mapache.py` | Ventana, panel, bandeja y arranque |
| `actualizar.py` | Instala las versiones nuevas |

**Publicar una versión:** cambia `VERSION` en `mapache.py`, súbelo y crea una *release* con la etiqueta
correspondiente (`v2.1`). GitHub pasa las pruebas en Windows, crea el `.exe` y lo añade a la descarga.

## Créditos y licencia

Idea inspirada en [Mouzi](https://github.com/hsr88/mouzi); el código está escrito desde cero.
Licencia [MIT](LICENSE).
