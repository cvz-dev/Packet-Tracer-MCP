---
description: Verifica que las 3 piezas (bridge, Packet Tracer, MCP) estén vivas
allowed-tools: mcp__packet-tracer__verificar_entorno, Bash, Read
---

Llama `verificar_entorno()` y traduce el resultado al usuario en pocas líneas:
qué pieza está arriba, cuál falta y el siguiente paso concreto.

Si el diagnóstico dice que Packet Tracer no está ejecutando los comandos,
recuérdale la secuencia exacta (está en README.md):

1. Packet Tracer abierto.
2. `Extensions → Scripting → Configure PT Script Modules`: el módulo **Builder**
   (`packet_tracer/Builder.pts`) añadido y **Running**.
3. La ventana **Builder Code Editor** abierta — se abre sola al arrancar el
   módulo, y es donde vive el loop de polling. Si se cierra, no hay puente.

Después de que el usuario diga que ya lo hizo, vuelve a llamar
`verificar_entorno()` para confirmar. No sigas con ninguna construcción de
topología hasta que las tres piezas respondan.
