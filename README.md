# Zenox Store

Paquetes de Firefox ESR, GIMP y LibreOffice para Zenox OS x86-64 con LinuxRT y un volumen de sistema FAT32. En Zenox, abre **Inicio → Apps → Store**, pulsa **Get** y después **Abrir**.

## Firefox ESR 153.8.0 y los directos de YouTube

El paquete de 326 bloques añade audio AAC y video H.264. Los primeros 312 bloques conservan sus nombres y contenido para los kernels anteriores. Cada kernel utiliza su propio catálogo. Si instalaste Firefox con el catálogo anterior, puedes actualizarlo sin reinstalar Zenox.

1. [Descarga FFLIVE.RPX](https://raw.githubusercontent.com/escobarochoaemmanuel19-ctrl/zenox-store/main/firefox/FFLIVE.RPX) y cierra Firefox. Puedes consultar su [SHA-256](firefox/FFLIVE.sha256).
2. En el disco en el que tienes instalado Zenox, copia el archivo a `COMPAT/LINUX/opt/firefox`, junto a `firefox-bin`. Si personalizaste `zenox.env`, guarda antes una copia.
3. Haz clic derecho en `FFLIVE.RPX` dentro de esa carpeta y elige **Extraer aquí**. Comprueba que aparezcan 7 archivos extraídos y 0 errores.
4. Vuelve a abrir Firefox. Si lo reinstalas desde una Store con el catálogo antiguo, repite la extracción.

El parche conserva el perfil. Incluye dos bibliotecas de FFmpeg 7.1.6 para Linux x86-64, la configuración de arranque de Firefox, el código fuente, las instrucciones de compilación y la licencia LGPL.

## Firefox aislado

El bloque `0327.z` activa el aislamiento de Firefox: sandbox de contenido de nivel 6, procesos separados por sitio (Fission) y procesos propios para red, audio y video. Es un bloque añadido; los 326 anteriores no cambian. Solo lo descargan los kernels de Zenox cuyo catálogo lo incluye, porque necesita su soporte de seccomp y espacios de nombres. Los kernels anteriores siguen instalando el Firefox de siempre.

Si ya tienes Firefox, arranca el kernel nuevo, abre la Store y pulsa **Actualizar**: descarga solo ese bloque y conserva el perfil. `zenox.env` y `defaults/pref/zenox.js` se sustituyen. No extraigas después `FFLIVE.RPX`: su `zenox.env` vuelve a desactivar el aislamiento.

Usa más memoria que el perfil anterior porque reparte Firefox en más procesos: en QEMU abrió con 10 GB de RAM y se quedó sin memoria con 5 GB.

Se genera con `python3 scripts/package_firefox_isolated.py ruta/a/zenox-store/firefox --pins kernel/src/store_catalog`.

## Paquetes

| Carpeta | Aplicación | Lanzador de Zenox |
| --- | --- | --- |
| firefox | Firefox ESR 153.8, es-MX | FIREFOX.APP |
| gimp | GIMP 2.10 | GIMP.APP |
| libreoffice | LibreOffice 7.3 | LOFFICE.APP |
| linuxrt | LinuxRT: bibliotecas de las apps Linux, FFMPEG, recursos X11 | LINUXRT.PKG |
| servort | ServoRT: motor web de Redux Browser (requiere LinuxRT) | SERVORT.PKG |

Cada carpeta contiene el lanzador original, los bloques comprimidos del programa y sus dependencias, y `SHA256SUMS`. Los nombres de destino son relativos a `/COMPAT/LINUX`. La Store comprueba cada descarga contra las huellas que se distribuyen con el kernel. Instala el lanzador en la raíz del volumen al completar la descarga. Conserva los archivos de perfil existentes.

Las recetas en `scripts/` corresponden al árbol de fuentes de Zenox OS. Para reconstruir estos paquetes desde ese árbol prepara las apps con `make stage-firefox stage-gimp stage-libreoffice`. Luego ejecuta `python3 scripts/package_zenox_store.py build/esp salida --pins kernel/src/store_catalog` con un directorio de salida nuevo. También puedes sustituir `build/esp` por el volumen de arranque de Zenox. Las listas de distribución y los perfiles de fábrica se toman del entorno de compilación.

## LinuxRT y ServoRT

El instalador de Zenox ya no lleva estas bibliotecas dentro de `BOOTX64.EFI`. Al instalar se eligen con **L** y **S**. Zenox las descarga de aquí en el primer arranque, cuando ya hay red, con la misma verificación que las apps. También se pueden instalar desde la Store. Sus rutas son relativas a `/LINUXRT` y `/SERVORT`. El marcador (`LINUXRT.PKG`, `SERVORT.PKG`) se escribe en la raíz del volumen al terminar. Las apps y ServoRT necesitan LinuxRT.

Para reconstruirlos ejecuta `make uefi` en el árbol de Zenox OS. Después ejecuta `python3 scripts/package_zenox_runtime.py salida --pins kernel/src/store_catalog` con un directorio de salida nuevo.


## Reproducir la actualización de Firefox

El catálogo base del commit `03c6312` contiene los 312 bloques de Firefox con apulse. Para generar la ampliación de 14 bloques, usa las recetas actuales en el árbol de Zenox. Ejecuta `make stage-firefox` y añade `--firefox-base /ruta/al/catalogo-anterior/firefox` al comando de empaquetado. El paquete para instalaciones existentes se genera en `build/esp/PACKAGES/FFLIVE.RPX`.
