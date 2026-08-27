# Packet Tracer MCP — guía para Claude Code

Entorno para automatizar **Cisco Packet Tracer** desde Claude Code mediante un
servidor MCP local. Cuando el usuario pida crear routers, switches, PCs o
configurar red, **NO entregues código ni comandos IOS en texto**: usa las
herramientas `mcp__packet-tracer__*` para dibujarlo y configurarlo en el lienzo.

## Arquitectura (3 piezas, las 3 deben estar vivas)

```
Claude Code ──stdio──> mcp_server.py ──HTTP POST /add_command──> main.py (FastAPI :54321)
                                                                      │
                                          Packet Tracer  ──GET /next_command (cada 2s)
                                          (loop JS)      ──POST /command_result
```

| Archivo | Rol |
|---|---|
| [mcp_server.py](mcp_server.py) | Servidor MCP (FastMCP, stdio). 38 tools que traducen a JS de PT. Arranca el bridge en un hilo daemon al iniciar. |
| [main.py](main.py) | App FastAPI del bridge en `127.0.0.1:54321`. Dos colas: comandos y resultados. |
| [packet_tracer/Builder.pts](packet_tracer/Builder.pts) | Módulo de script de PT: define `addDevice`, `addLink`… y hospeda el puente. |
| [packet_tracer/bridge.js](packet_tracer/bridge.js) | Loop de polling, dentro de la ventana Builder Code Editor. |
| [packet_tracer/bridge_runner.js](packet_tracer/bridge_runner.js) | Ejecuta el JS en el script engine y devuelve el valor a la página. |
| [.mcp.json](.mcp.json) | Registro del servidor MCP para Claude Code. |

El bridge es **asíncrono y con colas**: `enviar_a_fastapi()` solo encola (respuesta
inmediata, no confirma que PT lo ejecutó). `enviar_y_esperar_resultado()` hace
polling de `/get_result` hasta 5-8 s y descarta resultados de otros comandos.

`crear_dispositivo()` y `conectar_dispositivos()` **confirman contra PT**: si
responden `[ERROR]`, no sigas construyendo encima. Las herramientas de
configuración IOS no pueden confirmar (PT no devuelve la consola).

## Arranque

El bridge se levanta solo con el servidor MCP, así que lo único que puede faltar
es del lado de Packet Tracer. **Llama `verificar_entorno()` al empezar cualquier
sesión de trabajo con PT**: reporta las tres piezas y dice qué hacer si una falla.

- "Error de conexión con FastAPI" → el bridge no arrancó; `uv run python main.py`
  en una terminal y revisa si el puerto 54321 está ocupado.
- "Packet Tracer no devolvió resultado" → el módulo Builder no está corriendo o
  su ventana **Builder Code Editor** está cerrada: ahí vive el loop. Ver README.
- Respuesta `[object Promise]` → el módulo tiene una versión vieja de
  `bridge.js`/`bridge_runner.js`; hay que reimportarlos.

## Reglas obligatorias

### REGLA 1 — Tarjeta serial antes de un cable serial

Los routers de PT **no traen puertos seriales de fábrica**. Antes de conectar un
cable `serial`, instala la tarjeta en **ambos** routers:

```
1. crear_dispositivo('R1', '2911')
2. crear_dispositivo('R2', '2911')
3. agregar_modulo_router('R1')   ← OBLIGATORIO (elige la tarjeta sola)
4. agregar_modulo_router('R2')   ← OBLIGATORIO
5. conectar_dispositivos('R1', 'Serial0/0/0', 'R2', 'Serial0/0/0', 'serial')
6. configurar_dispositivo('R1', 'interface Serial0/0/0\nip address ...\nclock rate 64000\nno shutdown')
```

`agregar_modulo_router()` con `modulo='auto'` elige `HWIC-2T` en los ISR
(1941, 2901, 2911, ISR4321) y `WIC-2T` en los clásicos (1841, 2811, 2620XM), y
**confirma que los puertos Serial aparecieron**. Si responde `[ERROR]`, no
sigas: el cable serial fallará.

Comprueba los puertos reales con `obtener_puertos_dispositivo()`: lee el
hardware instalado, así que ahí se ve si la tarjeta entró.

> El lado DCE necesita `clock rate`. Si no sabes cuál es, aplícalo en ambos.
> Ojo: el 2620XM usa `Serial0/0` y `Serial0/1` (no `Serial0/0/0`).

### REGLA 2 — Orden de operaciones

```
1. crear_dispositivo()      cada nodo
2. agregar_modulo_router()  si hay seriales
3. conectar_dispositivos()  cada enlace físico
4. configurar_dispositivo() IPs, VLANs, rutas, OSPF…
5. configurar_pc()          endpoints (NUNCA configurar_dispositivo en PCs)
```

### REGLA 3 — Sin cables no hay conectividad

`crear_dispositivo()` solo coloca el ícono. Sin `conectar_dispositivos()` los
dispositivos no se comunican ni se configuran bien.

`conectar_dispositivos()` sí confirma el resultado real: responde `[OK]` solo si
PT creó el cable. **Si responde `[ERROR]`, para y arréglalo antes de seguir** —
no sirve de nada configurar IPs sobre un enlace que no existe.

### REGLA 3.5 — Cada subred necesita su gateway

El error más fácil de cometer: repartir las PCs en subredes distintas
(192.168.10.x, 192.168.20.x…) colgando todas de un switch de capa 2 con una
sola interfaz de router. Así no hay ping posible, ni siquiera dentro de la
subred que sí tiene gateway.

Para varias subredes, elige una y dilo explícitamente al usuario:

- **Una interfaz física por subred** — cada LAN a su propio puerto del router
  (un 2911 tiene 3: Gi0/0, Gi0/1, Gi0/2).
- **Router-on-a-stick** — VLANs en el switch, puerto trunk hacia el router y
  subinterfaces `Gi0/0.10` con `encapsulation dot1Q 10`.
- **Switch de capa 3** (3560/3650) con SVIs e `ip routing`.

Y el gateway de cada PC debe ser una IP que exista de verdad en una interfaz de
router de su misma subred.

### REGLA 3.6 — Diagnostica antes de dar por terminado

Al acabar de construir o modificar una topología, llama `diagnosticar_red()`
ANTES de decir que está lista. Detecta cables ausentes, interfaces apagadas y
subredes sin gateway. Si reporta fallos, arréglalos y vuelve a diagnosticar.

### REGLA 3.7 — Nombres de modelo exactos

Los modelos de `crear_dispositivo()` son los del catálogo real de PT
(`5505` no `ASA5505`, `Linksys-WRT300N` no `WRT300N`, `ISR4321` no `4321`,
`Cable-Modem-PT` no `Cable Modem`). Si el nombre no existe, PT no crea nada y
no avisa. Ante la duda, usa `listar_dispositivos()` después de crear.

### REGLA 3.8 — Una ACL sin aplicar no filtra

`configurar_acl()` acepta `interfaz` y `direccion`. Si los omites, las reglas
quedan escritas pero sin efecto. Para trunks usa `configurar_trunk()`: en un
3560/3650 hace falta `switchport trunk encapsulation dot1q` antes de
`switchport mode trunk`, o el puerto se queda en modo access.

### REGLA 3.9 — Servicios de servidor y wifi

Un Server-PT NO se configura con comandos IOS. Sus servicios tienen sus propias
herramientas, que escriben directamente en la pestaña Services del servidor:

- `configurar_dhcp_servidor()` — un pool por VLAN. Para que atienda a otras
  subredes, añade `ip helper-address <ip_servidor>` en cada SVI.
- `configurar_dns_servidor()` — activa el DNS y añade registros A.

Para wifi hacen falta DOS pasos en el cliente, en este orden:

1. `instalar_tarjeta_wifi()` — las PCs y laptops de PT vienen con módulo
   Ethernet y sin radio. Sin esto no se asocian a ningún SSID. Hazlo ANTES de
   cablear nada, porque el dispositivo pierde su FastEthernet0.
2. `configurar_wifi()` — el mismo SSID, seguridad y clave que su AP.

`configurar_wifi()` sirve para el AP y para el cliente: detecta cuál es.

### REGLA 4 — Verifica antes de asumir

Las consultas por API (`listar_dispositivos`, `obtener_estado_dispositivo`) sí
devuelven datos reales de PT: úsalas para comprobar lo que construiste.

Lo que NO vuelve es el output de los comandos IOS: `hacer_ping()` y
`obtener_tabla_routing()` solo confirman que el comando se envió, y su salida
únicamente se ve en la consola del dispositivo dentro de PT. No afirmes que una
red "tiene conectividad" sin que el usuario lo confirme.

Al listar dispositivos puede aparecer un `Power Distribution Device0` que PT
agrega solo al crear ciertos equipos. No es un error ni lo creaste tú.

## Herramientas MCP

| Grupo | Tools |
|---|---|
| Topología | `crear_dispositivo` `agregar_modulo_router` `conectar_dispositivos` `mover_dispositivo` `agregar_etiqueta` `eliminar_dispositivo` `eliminar_conexion` `limpiar_topologia` `guardar_topologia` |
| Config | `configurar_dispositivo` `configurar_pc` `configurar_vlan` `asignar_puerto_vlan` `configurar_trunk` `configurar_dhcp` `configurar_ruta_estatica` `configurar_ruta_default` `configurar_ospf` `configurar_nat` `configurar_acl` `configurar_spanning_tree` `configurar_etherchannel` `configurar_voip` |
| Consulta | `verificar_entorno` `diagnosticar_red` `listar_dispositivos` `obtener_puertos_dispositivo` `obtener_estado_dispositivo` `obtener_tabla_routing` `hacer_ping` |
| Servicios | `configurar_dhcp_servidor` `configurar_dns_servidor` `configurar_wifi` `instalar_tarjeta_wifi` |
| Alto nivel | `analizar_imagen_topologia` `construir_topologia_desde_descripcion` `crear_router_maestro` `conectar_router_a_pc` |

`limpiar_topologia()` borra TODO el canvas y no se puede deshacer: confirma con
el usuario antes de llamarlo.

## Convenciones del repo

- Gestor de paquetes: **uv** (requiere Python >=3.11; `.python-version` fija 3.14). Ejecuta todo con `uv run`.
- Código y docstrings en español; los docstrings de los tools son el contrato
  que ve el modelo, mantenlos precisos al editarlos.
- Diagramas de entrada en [diagramas/](diagramas/); solo el ejemplo se versiona.
- `build_red1.py` habla directo al bridge (sin MCP): sirve de ejemplo y para
  depurar sin Claude. Necesita el bridge suelto (`uv run python main.py`).
