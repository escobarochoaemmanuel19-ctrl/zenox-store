# Zenox Store

Paquetes de Firefox ESR, GIMP y LibreOffice para Zenox OS x86-64 con LinuxRT y un volumen de sistema FAT32. En Zenox, abre **Inicio → Apps → Store**, pulsa **Get** y después **Abrir**.

| Carpeta | Aplicación | Lanzador de Zenox |
| --- | --- | --- |
| firefox | Firefox ESR 153.8, es-MX | FIREFOX.APP |
| gimp | GIMP 2.10 | GIMP.APP |
| libreoffice | LibreOffice 7.3 | LOFFICE.APP |

Cada carpeta contiene el lanzador original, los bloques comprimidos del programa y sus dependencias, y `SHA256SUMS`. Los nombres de destino son relativos a `/COMPAT/LINUX`. La Store comprueba cada descarga contra las huellas que se distribuyen con el kernel. Instala el lanzador en la raíz del volumen al completar la descarga. Conserva los archivos de perfil existentes.

Las recetas en `scripts/` corresponden al árbol de fuentes de Zenox OS. Para reconstruir estos paquetes desde ese árbol prepara las apps con `make stage-firefox stage-gimp stage-libreoffice`. Luego ejecuta `python3 scripts/package_zenox_store.py build/esp salida --pins kernel/src/store_catalog` con un directorio de salida nuevo. También puedes sustituir `build/esp` por el volumen de arranque de Zenox. Las listas de distribución y los perfiles de fábrica se toman del entorno de compilación.
