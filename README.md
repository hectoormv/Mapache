# Mapache

Ordena tus carpetas desde la bandeja del sistema de Windows. Mira qué archivos llegan a Descargas (o a
las carpetas que elijas) y los coloca según tus reglas. Tus archivos no salen de tu PC. Lo
único que consulta en internet es si hay una versión nueva en GitHub, y se puede desactivar en Ajustes.

![Archivos pendientes de ordenar](capturas/pendientes.png)

<img src="capturas/panel.png" width="300" alt="Panel rápido de la bandeja">

## Instalarla

Descarga `Mapache-Windows.zip` de la
[última versión](https://github.com/hectoormv/mapache/releases/latest), descomprímelo donde quieras
tenerla y abre `Mapache.exe`. El programa no está firmado, así que Windows puede avisar la primera vez.

**Desde el código:** con [Python](https://www.python.org/downloads/) 3.10 o posterior, doble clic en
`iniciar.bat`. Para crear tu propio `.exe`, `crear_exe.bat`.

Cerrar la ventana la deja en la bandeja. Para apagarla: clic derecho en el icono > Salir.

## Cómo decide

1. Cada 2 segundos mira las carpetas vigiladas (no entra en las subcarpetas).
2. Se salta descargas a medias, archivos vacíos, ocultos, de sistema y los de «No tocar nunca».
3. Espera a que el archivo lleve unos segundos sin cambiar.
4. Aplica la primera regla que coincide. Lo que no encaja en ninguna va a `Otros`.
5. Lo mueve sin sobrescribir nada (`nombre (1).ext`) y lo apunta para poder deshacerlo.

Los `factura.pdf.exe` nunca se mueven solos: se quedan en Pendientes con un aviso.

| Modo | Qué hace |
|---|---|
| Automático | Ordena en cuanto el archivo está listo |
| Revisar antes de mover | Te enseña el plan y tú das el visto bueno |
| En pausa | No mira esa carpeta |

## Reglas

- **Condiciones:** extensión, nombre (regex), tamaño y días sin modificar. Se tienen que cumplir todas.
- **Acciones:** mover, cambiar el nombre, mandar a la Papelera o dejar donde está.
- Los destinos y nombres pueden llevar fecha (`Facturas/{año}/{mes}`): es la de modificación del archivo.
- Una regla de Papelera con días cuenta también los archivos que Mapache ya ordenó y no has tocado.
  Ejemplo: extensiones `exe msi`, 30 días. Tiene que estar por encima de «Instaladores».
- Lo que va a la Papelera se recupera desde la Papelera de Windows, no desde el Historial.
- En Reglas > Más se exportan e importan en un `.json`.

## Otras funciones

- **Panel rápido:** clic en el icono de la bandeja. Ordenar ahora, abrir la carpeta y resumen de 7 días.
- **Actualizaciones:** si hay una versión nueva, el panel lo avisa y la instala con un clic. Con
  `iniciar.bat` solo te lleva a la descarga.
- **Ordenar a unas horas** (Ajustes): ordena también las carpetas en modo revisar. Mapache debe estar abierto.
- **Importar comprimido** (Carpetas): reparte el contenido de un `.zip` o `.tar.gz`, como los de Google Takeout.
- **Clic derecho en una carpeta** > Vigilar con Mapache: se activa en Ajustes. En Windows 11 sale en
  «Mostrar más opciones».

## Publicar una versión

Cambia `VERSION` en `mapache.py`, súbelo y crea la etiqueta (`git tag v2.1`, `git push origin v2.1`).
GitHub pasa las pruebas, crea el `.exe` y publica la versión.

## El código

- `motor.py`: reglas, movimientos, historial y deshacer. No sabe nada de la interfaz.
- `mapache.py`: ventana, bandeja, avisos y arranque con Windows.
- `actualizar.py`: instala las versiones nuevas del `.exe`.
- `tests/`: pruebas. Se pasan con `pip install pytest` y `python -m pytest`.

Los datos se guardan en `%APPDATA%\Mapache\mapache.db`.

Idea inspirada en [Mouzi](https://github.com/hsr88/mouzi); el código está escrito desde cero.

## Licencia

[MIT](LICENSE)
