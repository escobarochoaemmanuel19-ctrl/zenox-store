# Zenox Store

Paquetes de Android Studio, Android SDK, Firefox ESR, GIMP y LibreOffice para Zenox OS x86-64 con LinuxRT y un volumen de sistema FAT32. En Zenox, abre **Inicio → Apps → Store**, pulsa **Get** y después **Abrir**.

## Games Stores

Con LinuxRT instalado, abre **Inicio → Apps → Games Stores** en una versión de Zenox que incluya el catálogo de juegos. Elige [Neon Run](neon/), [Luna 9](luna/) o [Cumbre](cumbre/), pulsa **Get** y después **Jugar**. Los tres son juegos originales de Windows x64 adaptados al empaquetarlos. Consulta los [controles, código y límites de compatibilidad](scripts/games_stores/).

## Android Studio con JDK 25 para Linux x86-64

En Zenox abre **Inicio → Apps → Store**, instala **LinuxRT** y pulsa **Get** en la fila **Android Studio**. Revisa los [términos de Google](https://developer.android.com/studio#downloads). Si estás de acuerdo, elige **Acepto**. La descarga del IDE pesa 1.58 GB y la instalación ocupa unos 3.75 GB. Se recomienda tener 5 GB libres. Si falta la fila, actualiza el kernel de Zenox a una versión que incluya el catálogo de Studio.

El IDE incluye [JetBrains Runtime](https://developer.android.com/build/jdks), un JDK con el compilador de Java. La Store instala Android Studio Rabbit 3 Patch 1 y su JDK 25.0.4.1 en una sola operación. El lanzador y la prueba de Gradle usan `/opt/android-studio/jbr`. Si faltan el compilador, la JVM o los módulos del JDK, vuelve a instalar Android Studio desde la Store.

Para compilar contra la API 37 instala también **Android SDK**. Puedes instalar las dos aplicaciones en cualquier orden. El SDK contiene ADB y Gradle. El emulador de Android queda fuera de estos paquetes.

El [índice](studio/STUDIO.IDX) identifica los archivos y las huellas SHA-256 de cada parte del archivo oficial de Google. La Store verifica las partes antes de descomprimirlas y escribe el lanzador al terminar. Para reconstruir el índice, descarga el [archivo oficial de Linux](https://dl.google.com/android/studio/ide-zips/2026.2.3.7/android-studio-rabbit3-patch1-linux.tar.gz) y ejecuta el siguiente comando.

```sh
python3 scripts/package_android_studio.py android-studio-rabbit3-patch1-linux.tar.gz salida
```

La receta valida el SHA-256 de la distribución completa. Publica los archivos de salida en `studio/` y copia el nuevo `SHA256SUMS` a `kernel/src/store_catalog/studio.sha256` antes de compilar Zenox.

## Android SDK para Linux x86-64

En un kernel de Zenox con **Android SDK** en el catálogo, instala **LinuxRT** y selecciona **Get** en la fila de Android SDK. Revisa la [licencia del SDK de Google](https://developer.android.com/studio#downloads) antes de elegir **Acepto** o **Cancelar**. Si la fila no aparece, hace falta actualizar el kernel. Copiar el archivo APP por sí solo no instala las herramientas.

La descarga suma unos 448 MB. Reserva al menos 1 GB libre en el volumen de Zenox para los archivos y el espacio de trabajo. La Store comprueba las huellas de [los bloques](android/SHA256SUMS) y de [los cuatro ZIP oficiales](android/SDK.LST). Las herramientas de Google se descargan desde `dl.google.com` durante la instalación. Este repositorio contiene el lanzador, la lista de descargas, Gradle 9.9.4 con sus avisos de licencia y una prueba local.

**Abrir** muestra la versión de ADB en una terminal. Se puede usar sin el IDE. El SDK incluye Platform Tools 37.0.3, Build Tools 36.0.0, la plataforma API 37 y Command-line Tools en `/opt/cli`. Para ejecutar la última orden instala **Android Studio**. La Store configura su JDK con `ANDROID_HOME=/opt/sdk`.

Ejecuta una orden por sesión de LinuxRT.

```text
linux runloop start /compat/linux/opt/sdk/platform-tools/adb version
linux runloop start /compat/linux/opt/sdk/platform-tools/adb devices
linux runloop start /compat/linux/opt/sdk/build-tools/36.0.0/aapt2 version
linux runloop start /compat/linux/opt/android-studio/jbr/bin/java @/opt/gradle.args
```

La tarea sin conexión `verifySdk` compila una clase que extiende `android.app.Activity` con el archivo `android.jar` de la plataforma. La prueba termina con `BUILD SUCCESSFUL`. La generación de APK y la conexión a un teléfono requieren pruebas adicionales.

Para reconstruir el paquete, descarga [Gradle 9.9.4 bin](https://downloads.gradle.org/distributions/gradle-9.9.4-bin.zip) y ejecuta `python3 scripts/package_android_sdk.py gradle-9.9.4-bin.zip salida`. El script verifica la distribución. Usa el archivo resultante `salida/SHA256SUMS` como `kernel/src/store_catalog/android.sha256` en el árbol de Zenox y publica los mismos archivos en `android/`.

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
| studio | Android Studio Rabbit 3 Patch 1 con JDK 25 | STUDIO.APP |
| android | Android SDK API 37, ADB y Gradle 9.9.4 | ANDROID.APP |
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
