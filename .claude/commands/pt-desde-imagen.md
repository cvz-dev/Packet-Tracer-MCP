---
description: Construye en Packet Tracer la topología de una imagen de diagrama
argument-hint: [ruta de la imagen]
---

Construye en Packet Tracer la topología que aparece en la imagen: $ARGUMENTS

(Si no se indicó ruta, lista `diagramas/` y pregunta cuál usar.)

1. Llama `analizar_imagen_topologia(<ruta>)` y observa la imagen que devuelve.
2. Antes de tocar el canvas, **enumera al usuario** lo que detectaste:
   dispositivos (nombre + modelo PT), enlaces (extremos + interfaz + tipo de
   cable) y cualquier IP/VLAN/etiqueta visible. Espera su confirmación.
3. Construye siguiendo el orden de CLAUDE.md: crear → módulos WIC-2T si hay
   seriales → conectar → configurar → configurar_pc.
4. Cierra con `listar_dispositivos()` y un resumen de lo que quedó armado y de
   lo que el usuario debe verificar a mano en PT (pings, tablas de routing).
