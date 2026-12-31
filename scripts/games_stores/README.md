# Games Stores

En un volumen FAT32 de Zenox con LinuxRT instalado, abre **Inicio → Apps → Games Stores** o escribe `gamestore` en la terminal. También puedes entrar desde **Store**. Selecciona una miniatura, pulsa **Get** y espera a que aparezca **Jugar**. Cerrar la tienda durante la descarga la cancela. Haz clic dentro del juego para darle el foco. Espacio inicia una partida o vuelve a jugar y Esc sale.

| Juego | Objetivo | Teclas |
| --- | --- | --- |
| Neon Run | Esquivar autos | Izquierda y derecha |
| Luna 9 | Derribar platillos | Izquierda, derecha y espacio para disparar |
| Cumbre | Saltar obstáculos | Espacio |

## Compatibilidad experimental

Estos tres juegos originales se compilan a PE32+ x86-64. Durante el empaquetado, `pe64.py` conserva las instrucciones de Windows y las distancias relativas de sus secciones. Enlaza las importaciones admitidas a funciones con la convención Win64 de `win32.c` dentro de un ELF para LinuxRT. El usuario recibe el paquete ya adaptado. La tienda verifica las huellas SHA-256 del lanzador y del bloque comprimido fijadas en el kernel antes de instalarlos.

El adaptador solo admite esta receta de compilación y binarios de confianza, sin CRT, TLS ni reubicaciones absolutas. Cubre una ventana STATIC, dibujo BGRX de 320 × 180 escalado a 640 × 360 con XCB, cuatro teclas y temporización. No incluye un cargador de EXE arbitrarios, DirectX, audio, mandos ni instaladores de Windows. El adaptador no proporciona aislamiento de código malicioso.

## Reconstrucción

En macOS con Python 3, clang, NASM y Rust con rust-lld en el toolchain, apunta ZENOX_ROOT al árbol completo de Zenox con LINUXRT y las carpetas apps/linux_xcb_check y apps/linux_crt_smoke. Ejecuta desde esta carpeta.

```sh
export ZENOX_ROOT="/ruta/al/proyecto/Zenox"
python3 -B build.py
python3 -B check.py
```

La salida en `$ZENOX_ROOT/build/games` incluye los EXE, los ELF, las miniaturas y los directorios de paquetes. La comprobación compara las huellas y miniaturas con las del árbol de Zenox y verifica que el código de Windows se conserve. Las versiones del compilador y zlib pueden cambiar los bytes. Para una nueva entrega revisa los paquetes, actualiza `kernel/src/store_catalog/<id>.sha256` desde cada SHA256SUMS y `kernel/src/gui/game_art/<id>.img` desde cada miniatura, vuelve a verificar y recompila el kernel. Publica únicamente los directorios de paquetes y el código fuente en zenox-store.
