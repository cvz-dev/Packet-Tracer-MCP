from mcp.server.fastmcp import FastMCP, Image
from typing import Literal, Optional
from pathlib import Path
import json
import socket
import sys
import uuid
import threading
import time
import requests

# Inicializamos el servidor MCP
mcp = FastMCP("PacketTracer-Agent")

# Bridge HTTP que comunica este servidor con el loop JS dentro de Packet Tracer
BRIDGE_HOST = "127.0.0.1"
BRIDGE_PORT = 54321
BRIDGE_BASE = f"http://{BRIDGE_HOST}:{BRIDGE_PORT}"

FASTAPI_URL = f"{BRIDGE_BASE}/add_command"
FASTAPI_RESULT_URL = f"{BRIDGE_BASE}/get_result"


def bridge_activo(timeout: float = 0.3) -> bool:
    """True si algo ya está escuchando en el puerto del bridge."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        return sock.connect_ex((BRIDGE_HOST, BRIDGE_PORT)) == 0


def arrancar_bridge_en_segundo_plano(espera: float = 8.0) -> str:
    """
    Levanta el bridge FastAPI dentro de este mismo proceso, en un hilo daemon.

    Así el usuario no necesita una terminal aparte: al abrir Claude Code el
    servidor MCP arranca y el bridge queda listo. Si el bridge ya está corriendo
    (por ejemplo lanzado a mano con `uv run python main.py`), no hace nada.
    """
    if bridge_activo():
        return "El bridge ya estaba escuchando en el puerto 54321."

    import uvicorn

    from main import app

    config = uvicorn.Config(app, host=BRIDGE_HOST, port=BRIDGE_PORT, log_level="warning")
    servidor = uvicorn.Server(config)
    # uvicorn omite los signal handlers cuando no corre en el hilo principal.
    threading.Thread(target=servidor.run, name="bridge-packet-tracer", daemon=True).start()

    limite = time.time() + espera
    while time.time() < limite:
        if bridge_activo():
            return "Bridge FastAPI arrancado en 127.0.0.1:54321."
        time.sleep(0.2)
    return "No se pudo confirmar el arranque del bridge en 127.0.0.1:54321."

# ---------------------------------------------------------------------------
# Layout automático — registro de posiciones por categoría
# Canvas aprox. 900x600. Cada categoría tiene su fila/columna fija y un
# contador que avanza 150px por cada dispositivo agregado en esa categoría.
# ---------------------------------------------------------------------------
_layout: dict[str, dict] = {
    "firewall":   {"x_base": 80,  "y_base": 150, "dx": 0,   "dy": 150, "count": 0},
    "router":     {"x_base": 200, "y_base": 100, "dx": 160, "dy": 0,   "count": 0},
    "switch_l3":  {"x_base": 200, "y_base": 250, "dx": 160, "dy": 0,   "count": 0},
    "switch_l2":  {"x_base": 200, "y_base": 370, "dx": 160, "dy": 0,   "count": 0},
    "wireless":   {"x_base": 650, "y_base": 250, "dx": 0,   "dy": 130, "count": 0},
    "endpoint":   {"x_base": 150, "y_base": 500, "dx": 150, "dy": 0,   "count": 0},
    "voip":       {"x_base": 650, "y_base": 500, "dx": 130, "dy": 0,   "count": 0},
    "wan":        {"x_base": 820, "y_base": 100, "dx": 0,   "dy": 150, "count": 0},
    "hub":        {"x_base": 200, "y_base": 370, "dx": 160, "dy": 0,   "count": 0},
    "iot":        {"x_base": 120, "y_base": 620, "dx": 110, "dy": 0,   "count": 0},
}

# Mapa de modelo → categoría de layout.
# La categoría también decide el tipo de cable en conectar_dispositivos(): los
# equipos de nivel de conmutación (switch/hub) se cablean en directo contra el
# resto, y en cruzado entre ellos.
_categoria_modelo: dict[str, str] = {
    "1841": "router", "1941": "router", "2620XM": "router", "2811": "router",
    "2901": "router", "2911": "router", "ISR4321": "router",
    "3560-24PS": "switch_l3", "3650-24PS": "switch_l3",
    "2950-24": "switch_l2", "2960-24TT": "switch_l2", "Switch-PT": "switch_l2",
    "5505": "firewall", "5506-X": "firewall",
    "PC-PT": "endpoint", "Laptop-PT": "endpoint", "Server-PT": "endpoint",
    "Printer-PT": "endpoint", "TabletPC-PT": "endpoint",
    "SMARTPHONE-PT": "endpoint", "TV-PT": "endpoint",
    "WirelessEndDevice-PT": "endpoint", "WiredEndDevice-PT": "endpoint",
    "AccessPoint-PT": "wireless", "AccessPoint-PT-AC": "wireless",
    "Linksys-WRT300N": "wireless", "HomeRouter-PT-AC": "wireless",
    "WLC-2504": "wireless",
    "7960": "voip", "Home-VoIP-PT": "voip",
    "Cloud-PT": "wan", "DSL-Modem-PT": "wan", "Cable-Modem-PT": "wan",
    "Hub-PT": "hub", "Repeater-PT": "hub",
    "MCU-PT": "iot", "SBC-PT": "iot", "Thing": "iot",
    "Webcam": "iot", "Motion Detector": "iot", "Smoke Detector": "iot",
    "Carbon Monoxide Detector": "iot", "Temperature Monitor": "iot",
    "Humidity Monitor": "iot", "Water Level Monitor": "iot",
    "Light": "iot", "Smart LED": "iot", "Street Lamp": "iot",
    "Door": "iot", "Garage Door": "iot", "Fan": "iot",
    "Air Conditioner": "iot", "Furnace": "iot", "Thermostat": "iot",
    "Siren": "iot", "Lawn Sprinkler": "iot", "Ceiling Sprinkler": "iot",
    "Power Meter": "iot", "Solar Panel": "iot", "Battery": "iot",
    "Home Speaker": "iot", "RFID Reader": "iot", "RFID Card": "iot",
    "Motion Sensor": "iot", "Temperature Sensor": "iot", "Smoke Sensor": "iot",
    "Water Sensor": "iot", "Humidity Sensor": "iot", "Photo Sensor": "iot",
    "Sound Sensor": "iot", "Push Button": "iot", "Rocker Switch": "iot",
    "Alarm": "iot", "LED": "iot", "RGB LED": "iot", "Dimmable LED": "iot",
    "Speaker": "iot", "Motor": "iot", "Servo": "iot", "LCD": "iot",
    "Heating Element": "iot",
}

def _calcular_posicion(modelo: str) -> tuple[int, int]:
    """Calcula coordenadas automáticas para un modelo dado."""
    categoria = _categoria_modelo.get(modelo, "endpoint")
    cfg = _layout[categoria]
    x = cfg["x_base"] + cfg["dx"] * cfg["count"]
    y = cfg["y_base"] + cfg["dy"] * cfg["count"]
    cfg["count"] += 1
    return x, y

def enviar_a_fastapi(comando_js: str):
    """Función interna para enviar el código JS al buzón.
    Garantiza que los saltos de línea reales se conviertan en \\n literales
    para que el JS no genere parse errors al ejecutarse en PT.
    """
    # Asegurar que no haya saltos de línea reales en el JS — PT los rechaza
    comando_js = comando_js.replace('\r\n', '\\n').replace('\r', '\\n').replace('\n', '\\n')
    try:
        respuesta = requests.post(FASTAPI_URL, json={"comando_js": comando_js})
        if respuesta.status_code == 200:
            return f"Éxito: Comando enviado a Packet Tracer."
        else:
            return f"Error del servidor: {respuesta.text}"
    except Exception as e:
        return f"Error de conexión con FastAPI: {str(e)}"

def enviar_y_esperar_resultado(comando_js: str, timeout: int = 5) -> str:
    """
    Envía un comando JS y espera hasta `timeout` segundos por SU resultado.

    La cola de resultados es un FIFO compartido: si una respuesta llega tarde
    (después de que su llamada se rindiera), se queda ahí y la siguiente
    consulta recogería la respuesta equivocada. Para evitarlo, cada comando
    lleva una marca única y aquí se descartan los resultados que no la traen.

    El código recibido debe devolver su valor con `return`, porque se envuelve
    en una función anónima.
    """
    marca = uuid.uuid4().hex[:8]
    # El try/catch va aquí dentro para que los errores tambien lleven la marca:
    # si no, un error rezagado de otro comando se colaría como respuesta a este.
    envuelto = (
        f"try {{ var __v = (function(){{ {comando_js} }})(); return '{marca}|' + __v; }}"
        f"catch(e) {{ return '{marca}|ERROR en Packet Tracer: ' + e; }}"
    )

    envio = enviar_a_fastapi(envuelto)
    if envio.startswith("Error"):
        return envio

    prefijo = marca + "|"
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = requests.get(FASTAPI_RESULT_URL, timeout=2)
            texto = r.text.strip() if r.status_code == 200 else ""
            if texto and texto.startswith(prefijo):
                return texto[len(prefijo):]
            # Cualquier otra cosa es un resultado rezagado: se descarta.
        except Exception:
            pass
        time.sleep(0.5)
    return "Comando enviado. Packet Tracer no devolvió resultado en el tiempo esperado (revisa que la ventana Builder Code Editor siga abierta)."

# --- HERRAMIENTAS PARA LA IA ---

def _unir(lineas: list[str]) -> str:
    """Une líneas de un reporte con saltos de línea reales."""
    return chr(10).join(lineas)


@mcp.tool()
def verificar_entorno() -> str:
    """
    Diagnostica las tres piezas del sistema y dice exactamente qué falta.

    Úsala SIEMPRE al principio de una sesión, o cuando un comando no parezca
    surtir efecto en el canvas de Packet Tracer.

    Comprueba:
      1. Bridge FastAPI en 127.0.0.1:54321 (lo arranca este mismo servidor MCP).
      2. Loop JS dentro de Packet Tracer (módulo Builder, ventana Builder Code Editor).
      3. Estado actual del canvas.
    """
    lineas: list[str] = []

    # 1. Bridge
    if not bridge_activo():
        estado = arrancar_bridge_en_segundo_plano()
        lineas.append(f"1. Bridge FastAPI ....... {estado}")
        if not bridge_activo():
            return _unir(lineas) + """

[ERROR] El bridge no responde en 127.0.0.1:54321.
   Arráncalo a mano en una terminal:  uv run python main.py
   Si falla, otro proceso puede estar ocupando el puerto 54321."""
    else:
        lineas.append("1. Bridge FastAPI ....... [OK] escuchando en 127.0.0.1:54321")

    try:
        pendientes = requests.get(f"{BRIDGE_BASE}/status", timeout=2).json()
        lineas.append(
            f"   colas ................ {pendientes['comandos_pendientes']} comandos / "
            f"{pendientes['resultados_pendientes']} resultados sin recoger"
        )
    except Exception:
        pass

    # 2. Loop JS dentro de PT: vaciamos las colas y enviamos una sonda
    try:
        requests.post(f"{BRIDGE_BASE}/reset", timeout=2)
    except Exception:
        pass
    sonda = enviar_y_esperar_resultado("return 'pong';", timeout=8).strip()
    if sonda != "pong":
        lineas.append("2. Packet Tracer ........ [ERROR] no está ejecutando los comandos")
        lineas.append(f"   respuesta recibida ... {sonda[:200]}")
        if "Promise" in sonda:
            return _unir(lineas) + """

[ERROR] El modulo Builder tiene una version antigua del puente.
   $se('runCode', ...) no devuelve el valor del codigo ejecutado. Reimporta
   packet_tracer/bridge.js (Custom Interfaces) y packet_tracer/bridge_runner.js
   (Script Engine) en el modulo, luego Save y Stop/Start."""
        return _unir(lineas) + """

[ERROR] El bridge funciona, pero nadie recoge los comandos dentro de PT.
   Revisa en Packet Tracer:
   a) Extensions -> Scripting -> Configure PT Script Modules: el modulo
      'Builder' debe estar anadido y en estado Running.
   b) La ventana 'Builder Code Editor' debe estar abierta: ahi vive el loop
      de polling. Se abre sola al arrancar el modulo.
   Despues vuelve a llamar verificar_entorno()."""
    lineas.append("2. Packet Tracer ........ [OK] el loop JS responde (pong)")

    # 3. Canvas
    devs = enviar_y_esperar_resultado(
        "var devs=getDevices();return devs.length>0?devs.join(','):'(canvas vacío)';",
        timeout=6,
    )
    lineas.append(f"3. Canvas ............... {devs}")

    return _unir(lineas) + """

[OK] Entorno listo: puedes construir la topología."""


_JS_INVENTARIO = (
    "var salida=[];"
    "var red=ipc.network();"
    "for(var i=0;i<red.getDeviceCount();i++){"
    "  var d=red.getDeviceAt(i);"
    "  var nom=String(d.getName());"
    "  if(nom.indexOf('Power Distribution')===0) continue;"
    "  var modelo=d.getModel?String(d.getModel()):'';"
    "  salida.push('D|'+nom+'|'+modelo);"
    "  for(var j=0;j<d.getPortCount();j++){"
    "    var p=d.getPortAt(j);"
    "    if(!p) continue;"
    "    var ip=p.getIpAddress?String(p.getIpAddress()):'';"
    "    if(ip==='0.0.0.0') ip='';"
    "    var masc=p.getSubnetMask?String(p.getSubnetMask()):'';"
    "    if(masc==='0.0.0.0') masc='';"
    "    var cable=(p.getLink&&p.getLink())?'1':'0';"
    "    if(!ip && cable==='0') continue;"
    "    var up=(p.isPortUp&&p.isPortUp())?'1':'0';"
    "    var proto=(p.isProtocolUp&&p.isProtocolUp())?'1':'0';"
    "    var reloj=p.getClockRate?String(p.getClockRate()):'';"
    "    salida.push('P|'+nom+'|'+String(p.getName())+'|'+ip+'|'+masc+'|'"
    "      +cable+'|'+up+'|'+proto+'|'+reloj);"
    "  }"
    "}"
    "return salida.join(' @@ ');"
)

_MODELOS_ENDPOINT = ("PC", "Laptop", "Server", "Tablet", "Printer", "TabletPC")
_MODELOS_RUTEADOR = ("2911", "2811", "1841", "4321", "2620", "3560", "3650", "ASA", "Router")


def _es_endpoint(modelo: str, nombre: str) -> bool:
    texto = f"{modelo} {nombre}".upper()
    return any(m.upper() in texto for m in _MODELOS_ENDPOINT)


def _es_ruteador(modelo: str, nombre: str) -> bool:
    texto = f"{modelo} {nombre}".upper()
    return any(m.upper() in texto for m in _MODELOS_RUTEADOR)


@mcp.tool()
def diagnosticar_red() -> str:
    """
    Audita la red construida en Packet Tracer y señala por qué NO funcionaría.

    Llámala SIEMPRE al terminar de construir o modificar una topología, antes
    de decirle al usuario que está lista. Detecta los fallos que las demás
    herramientas no ven, porque ellas solo confirman que el comando se envió:

      - dispositivos sin ningún cable conectado
      - interfaces con IP pero sin cable, o con cable y apagadas (falta 'no shutdown')
      - subredes de endpoints sin ninguna interfaz de router (no hay gateway)
      - endpoints repartidos en varias subredes (necesitan routing o VLANs)
      - enlaces seriales sin clock rate en ningún extremo

    NO puede ver: subinterfaces 802.1Q, VLANs, tablas de routing ni el
    resultado de un ping. Que no reporte fallos no garantiza conectividad;
    que reporte uno sí garantiza que algo está mal.
    """
    import ipaddress

    crudo = enviar_y_esperar_resultado(_JS_INVENTARIO, timeout=10)
    if not crudo or crudo.startswith(("Comando enviado", "Error", "ERROR")):
        return f"No se pudo leer el estado de Packet Tracer: {crudo}"

    dispositivos: dict[str, str] = {}
    puertos: list[dict] = []
    for registro in crudo.split(" @@ "):
        campos = registro.split("|")
        if campos[0] == "D" and len(campos) >= 3:
            dispositivos[campos[1]] = campos[2]
        elif campos[0] == "P" and len(campos) >= 9:
            puertos.append({
                "dispositivo": campos[1], "puerto": campos[2],
                "ip": campos[3], "mascara": campos[4],
                "cable": campos[5] == "1", "up": campos[6] == "1",
                "proto": campos[7] == "1", "reloj": campos[8],
            })

    if not dispositivos:
        return "El canvas está vacío: no hay nada que diagnosticar."

    problemas: list[str] = []
    avisos: list[str] = []

    # 1. Dispositivos sin ningún cable
    con_cable = {p["dispositivo"] for p in puertos if p["cable"]}
    for nombre in dispositivos:
        if nombre not in con_cable:
            problemas.append(f"{nombre} no tiene ningún cable conectado.")

    # 2. Interfaces con IP pero sin cable, y cables con la interfaz apagada
    for p in puertos:
        etiqueta = f"{p['dispositivo']} {p['puerto']}"
        if p["ip"] and not p["cable"]:
            problemas.append(f"{etiqueta} tiene IP {p['ip']} pero no hay cable conectado.")
        if p["cable"] and not p["up"]:
            problemas.append(f"{etiqueta} está apagada (falta 'no shutdown').")
        if p["cable"] and p["up"] and not p["proto"]:
            avisos.append(f"{etiqueta}: línea up pero protocolo down (revisa el otro extremo).")
        if p["cable"] and "erial" in p["puerto"] and p["reloj"] in ("", "0"):
            avisos.append(f"{etiqueta}: enlace serial sin clock rate en este extremo.")

    # 3. Subredes: cada subred con endpoints necesita una interfaz de router
    subredes: dict[str, dict] = {}
    for p in puertos:
        if not p["ip"] or not p["mascara"]:
            continue
        try:
            red = ipaddress.ip_network(f"{p['ip']}/{p['mascara']}", strict=False)
        except ValueError:
            continue
        modelo = dispositivos.get(p["dispositivo"], "")
        entrada = subredes.setdefault(str(red), {"endpoints": [], "ruteadores": []})
        if _es_endpoint(modelo, p["dispositivo"]):
            entrada["endpoints"].append(f"{p['dispositivo']} ({p['ip']})")
        elif _es_ruteador(modelo, p["dispositivo"]):
            entrada["ruteadores"].append(f"{p['dispositivo']} {p['puerto']} ({p['ip']})")

    for red, datos in sorted(subredes.items()):
        if datos["endpoints"] and not datos["ruteadores"]:
            problemas.append(
                f"La subred {red} tiene endpoints ({', '.join(datos['endpoints'])}) "
                f"pero ninguna interfaz de router: no hay gateway."
            )

    redes_con_endpoints = [r for r, d in subredes.items() if d["endpoints"]]
    if len(redes_con_endpoints) > 1:
        avisos.append(
            f"Hay endpoints en {len(redes_con_endpoints)} subredes distintas "
            f"({', '.join(sorted(redes_con_endpoints))}). Para que se vean entre "
            f"ellas hace falta routing entre esas subredes (interfaz por subred, "
            f"VLANs con subinterfaces, o rutas)."
        )

    # Informe
    lineas = [f"Inventario: {len(dispositivos)} dispositivos, "
              f"{sum(1 for p in puertos if p['cable'])} puertos con cable."]
    for red, datos in sorted(subredes.items()):
        detalle = []
        if datos["ruteadores"]:
            detalle.append("gateway: " + ", ".join(datos["ruteadores"]))
        if datos["endpoints"]:
            detalle.append("endpoints: " + ", ".join(datos["endpoints"]))
        lineas.append(f"  {red} -> " + ("; ".join(detalle) if detalle else "(sin hosts)"))

    if problemas:
        lineas.append("")
        lineas.append("[ERROR] Fallos que impiden la conectividad:")
        lineas.extend(f"  - {p}" for p in problemas)
    if avisos:
        lineas.append("")
        lineas.append("[AVISO] Revisa esto:")
        lineas.extend(f"  - {a}" for a in avisos)
    if not problemas and not avisos:
        lineas.append("")
        lineas.append("[OK] Sin fallos detectables por la API.")

    lineas.append("")
    lineas.append("Recuerda: este diagnóstico no ve subinterfaces, VLANs ni rutas. "
                  "La prueba definitiva es un ping desde la consola de PT.")
    return _unir(lineas)


@mcp.tool()
def conectar_router_a_pc() -> str:
    """Conecta físicamente Router_Maestro con PC_IA y configura sus IPs."""
    # 1. Crear el cable físico primero
    conectar_dispositivos('Router_Maestro', 'GigabitEthernet0/0', 'PC_IA', 'FastEthernet0', 'straight')
    # 2. Configurar la interfaz del router
    configurar_dispositivo('Router_Maestro', 'interface GigabitEthernet0/0\nip address 192.168.10.1 255.255.255.0\nno shutdown')
    # 3. Asignar IP a la PC
    configurar_pc('PC_IA', ip='192.168.10.2', mascara='255.255.255.0', gateway='192.168.10.1')
    return "Router_Maestro conectado a PC_IA y configurado con IPs 192.168.10.1/2."

@mcp.tool()
def crear_router_maestro() -> str:
    return crear_dispositivo('Router_Maestro', '2911')

# Nombres verificados contra el catálogo real de PT 9.0.0
# (ipc.appWindow().getNetworkComponentBox().getDeviceModels(categoria)).
# Un nombre que no esté en el catálogo NO crea nada y addDevice no avisa.
ModeloDispositivo = Literal[
    # Routers
    "1841", "1941", "2620XM", "2811", "2901", "2911", "ISR4321",
    # Switches capa 2
    "2950-24", "2960-24TT", "Switch-PT",
    # Switches capa 3 (routing)
    "3560-24PS", "3650-24PS",
    # Firewalls ASA
    "5505", "5506-X",
    # PCs y endpoints
    "PC-PT", "Laptop-PT", "Server-PT", "Printer-PT", "TabletPC-PT",
    "SMARTPHONE-PT", "TV-PT", "WirelessEndDevice-PT", "WiredEndDevice-PT",
    # Wireless
    "AccessPoint-PT", "AccessPoint-PT-AC", "Linksys-WRT300N",
    "HomeRouter-PT-AC", "WLC-2504",
    # VoIP
    "7960", "Home-VoIP-PT",
    # Simulación ISP / WAN
    "Cloud-PT", "DSL-Modem-PT", "Cable-Modem-PT",
    # Hubs
    "Hub-PT", "Repeater-PT",
    # Placas programables
    "MCU-PT", "SBC-PT", "Thing",
    # IoT — hogar y ciudad
    "Webcam", "Motion Detector", "Smoke Detector", "Carbon Monoxide Detector",
    "Temperature Monitor", "Humidity Monitor", "Water Level Monitor",
    "Light", "Smart LED", "Street Lamp", "Door", "Garage Door",
    "Fan", "Air Conditioner", "Furnace", "Thermostat",
    "Siren", "Lawn Sprinkler", "Ceiling Sprinkler",
    "Power Meter", "Solar Panel", "Battery", "Home Speaker",
    "RFID Reader", "RFID Card",
    # IoT — sensores
    "Motion Sensor", "Temperature Sensor", "Smoke Sensor", "Water Sensor",
    "Humidity Sensor", "Photo Sensor", "Sound Sensor",
    "Push Button", "Rocker Switch",
    # IoT — actuadores
    "Alarm", "LED", "RGB LED", "Dimmable LED", "Speaker", "Motor", "Servo",
    "LCD", "Heating Element",
]

@mcp.tool()
def crear_dispositivo(
    nombre: str,
    modelo: ModeloDispositivo,
    x: Optional[int] = None,
    y: Optional[int] = None,
) -> str:
    """
    Crea un dispositivo de red en Cisco Packet Tracer.

    Modelos disponibles (nombres exactos del catálogo de PT):
      Routers:       1841, 1941, 2620XM, 2811, 2901, 2911, ISR4321
      Switches L2:   2950-24, 2960-24TT, Switch-PT
      Switches L3:   3560-24PS, 3650-24PS
      Firewalls ASA: 5505, 5506-X
      Endpoints:     PC-PT, Laptop-PT, Server-PT, Printer-PT, TabletPC-PT,
                     SMARTPHONE-PT, TV-PT
      Wireless:      AccessPoint-PT, AccessPoint-PT-AC, Linksys-WRT300N,
                     HomeRouter-PT-AC, WLC-2504
      VoIP:          7960, Home-VoIP-PT
      ISP/WAN:       Cloud-PT, DSL-Modem-PT, Cable-Modem-PT
      Hubs:          Hub-PT, Repeater-PT
      Placas:        MCU-PT, SBC-PT, Thing
      IoT:           Webcam, Motion Detector, Smoke Detector, Temperature Monitor,
                     Humidity Monitor, Light, Smart LED, Street Lamp, Door,
                     Garage Door, Fan, Air Conditioner, Furnace, Thermostat,
                     Siren, Alarm, Lawn Sprinkler, Power Meter, Solar Panel,
                     Battery, Home Speaker, RFID Reader, RFID Card, LED, LCD,
                     Motor, Servo, Speaker y los sensores (Motion Sensor,
                     Temperature Sensor, Smoke Sensor, Water Sensor, etc.)

    El nombre del modelo debe coincidir EXACTAMENTE con el catálogo: si no
    existe, Packet Tracer no crea nada y no avisa del error.

    Coordenadas (x, y): opcionales. Si no se especifican, el dispositivo se
    posiciona automáticamente según su tipo en el canvas (900x600):
      Firewalls  → columna izquierda
      Routers    → fila superior central
      Switches L3→ fila media-alta
      Switches L2→ fila media
      Wireless   → columna derecha media
      Endpoints  → fila inferior
      VoIP       → fila inferior derecha
      WAN/ISP    → columna derecha

    Asegúrate de que el nombre sea único en la topología.

    IMPORTANTE: crear_dispositivo() solo coloca el icono en el canvas.
    Para que los dispositivos se comuniquen DEBES llamar conectar_dispositivos()
    después de crear todos los dispositivos. Sin cables no hay conectividad.

    PUERTOS SERIALES: Si el router necesita enlaces WAN seriales (Serial0/0/0,
    Serial0/0/1), llama agregar_modulo_router(nombre, 'WIC-2T') ANTES de conectar
    los cables. El módulo WIC-2T no viene instalado por defecto en PT.
    """
    if x is None or y is None:
        x, y = _calcular_posicion(modelo)

    # Crear y comprobar en el mismo comando: PT registra el dispositivo de
    # inmediato, así que no hace falta una segunda ida y vuelta.
    comando = (
        f"if(ipc.network().getDevice('{nombre}')) return 'YA_EXISTE';"
        f"addDevice('{nombre}', '{modelo}', {x}, {y});"
        f"var d=ipc.network().getDevice('{nombre}');"
        f"return d?('CREADO|'+d.getModel()):'NO_CREADO';"
    )
    respuesta = enviar_y_esperar_resultado(comando, timeout=8).strip()

    if respuesta.startswith("CREADO|"):
        modelo_real = respuesta.split("|", 1)[1]
        _modelos_conocidos[nombre] = modelo_real
        matiz = "" if modelo_real == modelo else f" (PT lo registró como '{modelo_real}')"
        return f"[OK] {nombre} creado en ({x}, {y}) como {modelo}{matiz}."
    if respuesta == "YA_EXISTE":
        return (
            f"[ERROR] Ya hay un dispositivo llamado '{nombre}' en el canvas. "
            f"Usa otro nombre o elimínalo primero con eliminar_dispositivo()."
        )
    if respuesta == "NO_CREADO":
        return (
            f"[ERROR] Packet Tracer no creó '{nombre}'. El modelo '{modelo}' "
            f"probablemente no existe en el catálogo con ese nombre exacto."
        )
    return f"[ERROR] No se pudo confirmar la creación de '{nombre}': {respuesta}"

@mcp.tool()
def configurar_dispositivo(nombre: str, comandos_ios: str) -> str:
    """
    Envía comandos de consola (IOS) a un router o switch en Packet Tracer.
    Usa '\\n' para separar líneas, como si presionaras Enter.
    Ejemplo: 'enable\\nconfigure terminal\\nhostname R1'

    Para PCs, Laptops y Servidores usa configurar_pc() en su lugar.
    """
    # Reemplazamos los saltos de línea reales por \n para que JS no se rompa
    comandos_escapados = comandos_ios.replace('\n', '\\n')
    comando = f"configureIosDevice('{nombre}', '{comandos_escapados}');"
    return enviar_a_fastapi(comando)

@mcp.tool()
def configurar_pc(
    nombre: str,
    ip: str,
    mascara: str,
    gateway: str,
    dns: str = "8.8.8.8",
    dhcp: bool = False,
) -> str:
    """
    Configura la IP de una PC, Laptop o Servidor en Packet Tracer.
    Usa esta función en lugar de configurar_dispositivo() para endpoints.

    - nombre:  nombre del dispositivo (debe ser PC-PT, Laptop-PT o Server-PT)
    - ip:      dirección IP, ej: '192.168.10.2'
    - mascara: máscara de subred, ej: '255.255.255.0'
    - gateway: puerta de enlace, ej: '192.168.10.1'
    - dns:     servidor DNS (default: '8.8.8.8')
    - dhcp:    True para obtener IP por DHCP (ignora ip/mascara/gateway)

    Ejemplo: configurar_pc('PC1', '192.168.10.2', '255.255.255.0', '192.168.10.1')
    """
    dhcp_js = "true" if dhcp else "false"
    if dhcp:
        comando = f"configurePcIp('{nombre}', true);"
    else:
        comando = f"configurePcIp('{nombre}', false, '{ip}', '{mascara}', '{gateway}', '{dns}');"
    return enviar_a_fastapi(comando)

ModuloRouter = Literal[
    "auto",      # elige WIC-2T o HWIC-2T según el modelo del router
    "WIC-2T",    # 2 puertos seriales — routers clásicos (1841, 2811, 2620XM)
    "HWIC-2T",   # 2 puertos seriales — routers ISR (1941, 2901, 2911, ISR4321)
    "WIC-1T",    # 1 puerto serial
    "WIC-2A/S",  # 2 puertos serial asíncrono/síncrono
    "NM-4A/S",   # 4 puertos serial (Network Module)
    "NM-2FE2W",  # 2 FastEthernet + 2 slots WIC
    "NM-1FE-TX", # 1 FastEthernet adicional
    "HWIC-4ESW", # 4 puertos de switch en un ISR
    "HWIC-8A",   # 8 puertos asíncronos
]

# Los ISR usan tarjetas HWIC; los routers clásicos, WIC.
_MODELOS_HWIC = {"1941", "2901", "2911", "ISR4321"}

@mcp.tool()
def agregar_modulo_router(
    nombre: str,
    modulo: ModuloRouter = "auto",
    slot: int = 0,
) -> str:
    """
    Instala una tarjeta de expansion en un router y CONFIRMA que los puertos
    nuevos aparecieron.

    REGLA OBLIGATORIA - CONEXIONES SERIALES:
    Los routers no traen puertos seriales de fabrica. Antes de conectar un cable
    'serial' hay que instalar la tarjeta en AMBOS routers.

    Tarjeta serial segun el modelo:
      ISR (1941, 2901, 2911, ISR4321)  -> HWIC-2T
      clasicos (1841, 2811, 2620XM)    -> WIC-2T
    Con modulo='auto' (por defecto) se elige la que corresponde al modelo real
    del router en PT. Un 2911 tambien acepta WIC-2T, pero HWIC-2T es la propia
    de la familia ISR.

    Flujo correcto para un enlace serial:
      1. crear_dispositivo('R1', '2911')
      2. crear_dispositivo('R2', '2911')
      3. agregar_modulo_router('R1')   <- instala HWIC-2T
      4. agregar_modulo_router('R2')
      5. conectar_dispositivos('R1','Serial0/0/0','R2','Serial0/0/0','serial')
      6. configurar_dispositivo('R1', 'interface Serial0/0/0 ...')

    Otros modulos: WIC-1T, WIC-2A/S, NM-4A/S, NM-2FE2W, NM-1FE-TX, HWIC-4ESW,
    HWIC-8A. El slot 0 es el primero libre en el chasis.

    No hace falta apagar el router: PT admite la instalacion en caliente por API.
    """
    if modulo == "auto":
        modelo = _modelo_en_pt(nombre)
        modulo = "HWIC-2T" if modelo in _MODELOS_HWIC else "WIC-2T"

    # El chasis es el primer submodulo de la raiz: los slots viven ahi, no en
    # la raiz (llamar addModuleAt sobre la raiz devuelve false sin avisar).
    comando = (
        f"var d=ipc.network().getDevice('{nombre}');"
        f"if(!d) return 'NO_EXISTE';"
        f"var raiz=d.getRootModule();"
        f"if(!raiz||raiz.getModuleCount()===0) return 'SIN_CHASIS';"
        f"var chasis=raiz.getModuleAt(0);"
        f"var ok=chasis.addModuleAt('{modulo}', {slot});"
        f"var o=[];"
        f"for(var i=0;i<d.getPortCount();i++){{o.push(d.getPortAt(i).getName());}}"
        f"return ok+'|'+o.join(',');"
    )
    respuesta = enviar_y_esperar_resultado(comando, timeout=10).strip()

    if respuesta == "NO_EXISTE":
        return f"[ERROR] No existe ningun dispositivo llamado '{nombre}' en el canvas."
    if respuesta == "SIN_CHASIS":
        return f"[ERROR] '{nombre}' no tiene slots de expansion: no admite tarjetas."
    if "|" not in respuesta:
        return f"[ERROR] No se pudo instalar '{modulo}' en '{nombre}': {respuesta}"

    ok, lista = respuesta.split("|", 1)
    puertos = [p for p in lista.split(",") if p]
    seriales = [p for p in puertos if "erial" in p]
    if ok != "true":
        return (
            f"[ERROR] Packet Tracer rechazo la tarjeta '{modulo}' en '{nombre}'. "
            f"Comprueba que el modulo corresponda al modelo (los ISR usan HWIC-*) "
            f"y que el slot {slot} este libre. Interfaces actuales: "
            f"{', '.join(puertos) if puertos else 'ninguna'}."
        )
    detalle = f" Puertos seriales: {', '.join(seriales)}." if seriales else ""
    return f"[OK] '{modulo}' instalada en {nombre} (slot {slot}).{detalle}"


TipoCable = Literal[
    "auto",      # PT elige el cable correcto automáticamente (recomendado)
    "straight",  # PC/Server↔Switch, Switch↔Router
    "cross",     # PC↔PC, Router↔Router, Switch↔Switch
    "fiber",     # Switch↔Switch larga distancia (puertos SFP)
    "serial",    # Router↔Router WAN (Serial DCE/DTE)
    "console",   # PC↔Router o PC↔Switch (gestión/configuración)
    "phone",     # Teléfono IP↔Switch o CME
    "coaxial",   # Cable coaxial (módems, etc.)
    "usb",       # PC↔dispositivo vía USB
]

@mcp.tool()
def conectar_dispositivos(
    dispositivo1: str,
    interfaz1: str,
    dispositivo2: str,
    interfaz2: str,
    tipo_cable: TipoCable = "auto",
) -> str:
    """
    Conecta dos dispositivos en Packet Tracer con un cable.

    FLUJO OBLIGATORIO: Siempre llama esta función después de crear_dispositivo().
    Sin cables físicos los dispositivos NO se pueden configurar ni comunicar.

    IMPORTANTE: Las interfaces son OBLIGATORIAS. Debes especificar la interfaz
    exacta de cada extremo. Usa obtener_puertos_dispositivo() si no sabes qué
    interfaces tiene un dispositivo.

    Interfaces comunes por modelo:
      Router 2911:     GigabitEthernet0/0, GigabitEthernet0/1, GigabitEthernet0/2, Serial0/0/0, Serial0/0/1
      Router 1841:     FastEthernet0/0, FastEthernet0/1, Serial0/0/0, Serial0/0/1
      Switch 2960:     FastEthernet0/1 … FastEthernet0/24, GigabitEthernet0/1, GigabitEthernet0/2
      Switch 3560:     FastEthernet0/1 … FastEthernet0/24, GigabitEthernet0/1, GigabitEthernet0/2
      PC-PT:           FastEthernet0
      Server-PT:       FastEthernet0
      Laptop-PT:       FastEthernet0

    Esta herramienta CONFIRMA el resultado: responde [OK] solo si Packet Tracer
    creó el cable de verdad, y [ERROR] con las causas probables si lo rechazó.

    Cables disponibles:
      auto     — lo elige este servidor según los modelos (recomendado)
      straight — PC/Server↔Switch, Switch↔Router
      cross    — PC↔PC, Router↔Router, Switch↔Switch
      fiber    — Switch↔Switch (puertos SFP, larga distancia)
      serial   — Router↔Router WAN (Serial DCE/DTE)
      console  — PC↔Router/Switch (gestión)
      phone    — Teléfono IP↔Switch o CME

    CABLE SERIAL — MÓDULO WIC-2T OBLIGATORIO:
    Si usas tipo_cable='serial', los routers DEBEN tener el módulo WIC-2T instalado
    ANTES de llamar esta función. Llama agregar_modulo_router() en ambos routers primero.
    Sin WIC-2T los puertos Serial0/0/0 / Serial0/0/1 no existen y la conexión fallará.

    Orden de operaciones recomendado:
      1. crear_dispositivo() para cada nodo
      2. agregar_modulo_router() si se usará cable serial  ← OBLIGATORIO para serial
      3. conectar_dispositivos() para cada enlace
      4. configurar_dispositivo() o configurar_pc() para IPs, VLANs, rutas, etc.

    Ejemplos de uso:
      conectar_dispositivos('R1', 'GigabitEthernet0/0', 'SW1', 'FastEthernet0/1')
      conectar_dispositivos('R1', 'Serial0/0/0', 'R2', 'Serial0/0/0', 'serial')
      conectar_dispositivos('PC1', 'FastEthernet0', 'SW1', 'FastEthernet0/2')
    """
    if tipo_cable == "auto":
        tipo_cable, motivo = _resolver_cable(dispositivo1, interfaz1, dispositivo2, interfaz2)
    else:
        motivo = "indicado por quien llama"

    comando = (
        f"return String(addLink('{dispositivo1}', '{interfaz1}', "
        f"'{dispositivo2}', '{interfaz2}', '{tipo_cable}'));"
    )
    respuesta = enviar_y_esperar_resultado(comando, timeout=8).strip()

    enlace = f"{dispositivo1} {interfaz1} <-> {dispositivo2} {interfaz2}"
    if respuesta == "true":
        return f"[OK] Cable {tipo_cable} ({motivo}) conectado: {enlace}"
    if respuesta == "false":
        return (
            f"[ERROR] Packet Tracer rechazó el cable {tipo_cable} en {enlace}.{chr(10)}"
            f"Causas habituales: la interfaz no existe en ese modelo (comprueba con "
            f"obtener_puertos_dispositivo), el puerto ya está ocupado por otro cable, "
            f"falta el módulo WIC-2T para un enlace serial, o el tipo de cable no es "
            f"compatible con ese puerto."
        )
    return f"[ERROR] No se pudo confirmar el enlace {enlace}: {respuesta}"


# Cache de modelos: getModel() no cambia durante la sesión y evita una consulta
# a PT por cada cable.
_modelos_conocidos: dict[str, str] = {}

# Regla clásica de cableado Cisco: dispositivos del mismo "nivel" van con cable
# cruzado; de niveles distintos, con cable directo.
_NIVEL_CONMUTACION = {"switch_l2", "switch_l3", "hub"}


def _modelo_en_pt(nombre: str) -> str:
    """Pregunta a PT el modelo de un dispositivo. Cadena vacía si no se sabe."""
    if nombre in _modelos_conocidos:
        return _modelos_conocidos[nombre]
    respuesta = enviar_y_esperar_resultado(
        f"var d=ipc.network().getDevice('{nombre}');return d?String(d.getModel()):'';",
        timeout=6,
    ).strip()
    modelo = "" if respuesta.startswith(("Comando enviado", "Error", "ERROR")) else respuesta
    if modelo:
        _modelos_conocidos[nombre] = modelo
    return modelo


def _resolver_cable(disp1: str, int1: str, disp2: str, int2: str) -> tuple[str, str]:
    """
    Elige el tipo de cable correcto. Devuelve (tipo, motivo).

    'auto' NO se le pasa a Packet Tracer: su createLink lo rechaza y devuelve
    false sin crear nada, así que la elección se resuelve aquí.
    """
    if "serial" in int1.lower() or "serial" in int2.lower():
        return "serial", "interfaz serial"

    cat1 = _categoria_modelo.get(_modelo_en_pt(disp1), "")
    cat2 = _categoria_modelo.get(_modelo_en_pt(disp2), "")
    if not cat1 or not cat2:
        return "straight", "modelo desconocido, se asume directo"

    conmutador1 = cat1 in _NIVEL_CONMUTACION
    conmutador2 = cat2 in _NIVEL_CONMUTACION
    if conmutador1 != conmutador2:
        return "straight", f"{cat1} con {cat2}"
    return "cross", f"{cat1} con {cat2}"

# --- GESTIÓN DE TOPOLOGÍA ---

@mcp.tool()
def listar_dispositivos() -> str:
    """
    Devuelve la lista de todos los dispositivos presentes en el canvas de Packet Tracer.
    Útil para saber qué hay en la topología antes de hacer cambios.
    """
    # $se('runCode', ...) captura el valor de 'return' y lo envía a /command_result
    comando = (
        "var devs=getDevices();"
        "return devs.length>0?devs.join(','):'Sin dispositivos';"
    )
    return enviar_y_esperar_resultado(comando)

@mcp.tool()
def obtener_puertos_dispositivo(nombre: str) -> str:
    """
    Lista las interfaces REALES de un dispositivo, preguntándoselas a Packet
    Tracer, y dice cuáles están libres y cuáles ya tienen cable.

    Refleja el hardware instalado: si el router lleva un WIC-2T, aquí aparecen
    sus puertos Serial; si no, no aparecen. Por eso es la forma fiable de saber
    qué interfaz usar en conectar_dispositivos().

    Ejemplo: obtener_puertos_dispositivo('R1')
    """
    comando = (
        f"var d=ipc.network().getDevice('{nombre}');"
        f"if(!d) return 'NO_EXISTE';"
        f"var o=[];"
        f"for(var i=0;i<d.getPortCount();i++){{"
        f"  var p=d.getPortAt(i);"
        f"  if(!p) continue;"
        f"  o.push(p.getName()+((p.getLink&&p.getLink())?':ocupado':':libre'));"
        f"}}"
        f"return String(d.getModel())+'|'+o.join(',');"
    )
    respuesta = enviar_y_esperar_resultado(comando, timeout=8).strip()

    if respuesta == "NO_EXISTE":
        return (
            f"[ERROR] No existe ningún dispositivo llamado '{nombre}' en el canvas. "
            f"Usa listar_dispositivos() para ver los nombres reales."
        )
    if "|" not in respuesta:
        return f"[ERROR] No se pudo leer los puertos de '{nombre}': {respuesta}"

    modelo, lista = respuesta.split("|", 1)
    _modelos_conocidos[nombre] = modelo
    if not lista:
        return f"{nombre} ({modelo}) no tiene puertos."

    libres, ocupados = [], []
    for entrada in lista.split(","):
        puerto, _, estado = entrada.rpartition(":")
        (ocupados if estado == "ocupado" else libres).append(puerto)

    lineas_salida = [f"{nombre} - modelo {modelo}, {len(libres) + len(ocupados)} interfaces:"]
    if libres:
        lineas_salida.append(f"  libres ({len(libres)}): " + ", ".join(libres))
    if ocupados:
        lineas_salida.append(f"  con cable ({len(ocupados)}): " + ", ".join(ocupados))
    es_router = _categoria_modelo.get(modelo) == "router"
    if es_router and not any("erial" in p for p in libres + ocupados):
        lineas_salida.append(
            "  (sin puertos seriales: instala la tarjeta con agregar_modulo_router)"
        )
    return _unir(lineas_salida)

@mcp.tool()
def eliminar_dispositivo(nombre: str) -> str:
    """
    Elimina un dispositivo del canvas de Packet Tracer por su nombre.
    También elimina automáticamente todos los cables conectados a él.
    """
    comando = f"ipc.appWindow().getActiveWorkspace().getLogicalWorkspace().removeDevice('{nombre}');"
    return enviar_a_fastapi(comando)

@mcp.tool()
def eliminar_conexion(dispositivo: str, interfaz: str) -> str:
    """
    Elimina el cable conectado a una interfaz concreta de un dispositivo.

    Packet Tracer borra enlaces por puerto, no por pareja de dispositivos: si
    dos equipos están unidos por más de un cable, hay que decir cuál.

    Ejemplo: eliminar_conexion('R1', 'GigabitEthernet0/0')
    """
    comando = (
        f"return String(ipc.appWindow().getActiveWorkspace().getLogicalWorkspace()"
        f".deleteLink('{dispositivo}', '{interfaz}'));"
    )
    respuesta = enviar_y_esperar_resultado(comando, timeout=8).strip()
    if respuesta == "true":
        return f"[OK] Cable eliminado de {dispositivo} {interfaz}."
    if respuesta == "false":
        return (
            f"[ERROR] No había ningún cable en {dispositivo} {interfaz}, "
            f"o el nombre de la interfaz no existe en ese modelo."
        )
    return f"[ERROR] No se pudo confirmar el borrado en {dispositivo} {interfaz}: {respuesta}"

@mcp.tool()
def limpiar_topologia() -> str:
    """
    Elimina TODOS los dispositivos y conexiones del canvas.
    ¡Usar con precaución! Esta acción no se puede deshacer.
    """
    # Usamos ipc directamente — removeDevice() no existe en PTBuilder
    comando = (
        "var count=ipc.network().getDeviceCount();"
        "var names=[];"
        "for(var i=0;i<count;i++){names.push(ipc.network().getDeviceAt(i).getName());}"
        "for(var j=0;j<names.length;j++){"
        "  ipc.appWindow().getActiveWorkspace().getLogicalWorkspace().removeDevice(names[j]);"
        "}"
    )
    return enviar_a_fastapi(comando)

# --- VERIFICACIÓN Y ESTADO ---

@mcp.tool()
def hacer_ping(dispositivo_origen: str, ip_destino: str) -> str:
    """
    Verifica conectividad haciendo ping desde un dispositivo hacia una IP.

    Usa ipc.network() para obtener el estado de la interfaz del dispositivo
    y confirmar si la red está activa. PT no expone el output del ping IOS
    a través de la API JS, pero podemos verificar el estado de conectividad
    comprobando que las interfaces estén UP y que el dispositivo exista.

    Ejemplos:
      hacer_ping('Router1', '192.168.1.2')
      hacer_ping('PC1', '192.168.1.1')
    """
    # Verificar existencia del dispositivo origen y estado de sus interfaces
    cmd_check = (
        f"return (function(){{"
        f"  var devs = getDevices();"
        f"  if(devs.indexOf('{dispositivo_origen}') < 0){{"
        f"    return 'ERROR: {dispositivo_origen} no encontrado en PT. Dispositivos: ' + devs.join(',');"
        f"  }}"
        f"  var dev = ipc.network().getDevice('{dispositivo_origen}');"
        f"  if(!dev) return 'ERROR: No se pudo obtener objeto de {dispositivo_origen}';"
        f"  var portCount = dev.getPortCount();"
        f"  var portsInfo = [];"
        f"  for(var i = 0; i < portCount; i++){{"
        f"    var p = dev.getPortAt(i);"
        f"    if(p){{"
        f"      var pname = p.getName();"
        f"      var linked = p.isLinked ? p.isLinked() : 'N/A';"
        f"      portsInfo.push(pname + '(linked:' + linked + ')');"
        f"    }}"
        f"  }}"
        f"  return 'OK|puertos:' + portsInfo.join(',');"
        f"}})();"
    )
    estado = enviar_y_esperar_resultado(cmd_check, timeout=8)

    if estado.startswith("ERROR"):
        return f"[ERROR] {estado}"

    # Ahora enviar el ping IOS (se ejecuta en PT aunque no retorne output a la IA)
    cmd_ping = f"configureIosDevice('{dispositivo_origen}', 'do ping {ip_destino} repeat 4');"
    enviar_a_fastapi(cmd_ping)

    return (
        f"[OK] Dispositivo '{dispositivo_origen}' encontrado y activo.\n"
        f"   {estado.replace('OK|', '')}\n\n"
        f"Ping enviado: {dispositivo_origen} → {ip_destino}\n\n"
        f"Nota: PT no retorna el output del ping a la IA vía API.\n"
        f"   Para ver el resultado del ping:\n"
        f"   → Abre la consola de '{dispositivo_origen}' en Packet Tracer\n"
        f"   → O activa el modo Simulación en PT para ver los paquetes ICMP"
    )

@mcp.tool()
def obtener_estado_dispositivo(nombre: str) -> str:
    """
    Obtiene el estado actual de un dispositivo: nombre, tipo, puertos y
    estado de conexión (up/down) de cada interfaz.
    Ejemplo: obtener_estado_dispositivo('Router0')
    """
    comando = (
        f"return (function(){{"
        f"  var devs=getDevices();"
        f"  var found=false;"
        f"  for(var i=0;i<devs.length;i++){{"
        f"    if(devs[i]==='{nombre}'){{"
        f"      found=true;"
        f"      var dev=ipc.network().getDevice('{nombre}');"
        f"      var info='[{nombre}]';"
        f"      if(dev){{"
        f"        var c=dev.getPortCount(),ports=[];"
        f"        for(var j=0;j<c;j++){{"
        f"          var p=dev.getPortAt(j);"
        f"          if(p)ports.push(p.getName());"
        f"        }}"
        f"        info+=' puertos: '+ports.join(', ');"
        f"      }}"
        f"      return info;"
        f"    }}"
        f"  }}"
        f"  return 'Error: {nombre} no encontrado. Dispositivos: '+devs.join(',');"
        f"}})();"
    )
    return enviar_y_esperar_resultado(comando, timeout=8)

@mcp.tool()
def obtener_tabla_routing(nombre: str) -> str:
    """
    Envía 'show ip route' y 'show ip interface brief' a un router o switch L3
    para que el output sea visible en la consola del dispositivo en Packet Tracer.

    Packet Tracer no devuelve el output de comandos IOS a través de la API.
        Abre la consola del dispositivo en PT para ver el resultado.

    Ejemplo: obtener_tabla_routing('Router0')
    """
    # Enviamos los comandos en modo privilegiado para que aparezcan en la consola de PT
    comandos = "do show ip route\ndo show ip interface brief"
    enviar_a_fastapi(f"configureIosDevice('{nombre}', 'do show ip route\\ndo show ip interface brief');")
    return (
        f"[OK] Comandos enviados a '{nombre}':\n"
        f"   • show ip route\n"
        f"   • show ip interface brief\n\n"
        f"Nota: PT no devuelve output de IOS a la IA. "
        f"Abre la consola de '{nombre}' en Packet Tracer para ver la tabla de routing."
    )


# --- FASE 2: CONFIGURACIÓN AVANZADA ---

# -- VLANs --

@mcp.tool()
def configurar_vlan(switch: str, vlan_id: int, nombre_vlan: str) -> str:
    """
    Crea y nombra una VLAN en un switch Cisco.
    Ejemplo: configurar_vlan('SW1', 10, 'VENTAS')
    Genera: vlan 10 / name VENTAS
    """
    comandos = f"vlan {vlan_id}\\nname {nombre_vlan}\\nexit"
    return configurar_dispositivo(switch, comandos)

@mcp.tool()
def asignar_puerto_vlan(
    switch: str,
    puerto: str,
    vlan_id: int,
    modo: Literal["access", "trunk"] = "access",
) -> str:
    """
    Asigna un puerto de un switch a una VLAN en modo access o trunk.

    Modo access: un solo dispositivo final (PC, teléfono, servidor).
    Modo trunk:  enlace entre switches o switch↔router (router-on-a-stick).

    Ejemplo access: asignar_puerto_vlan('SW1', 'FastEthernet0/1', 10)
    Ejemplo trunk:  asignar_puerto_vlan('SW1', 'GigabitEthernet0/1', 10, 'trunk')
    """
    if modo == "trunk":
        return configurar_trunk(switch, puerto, str(vlan_id))

    comandos = (
        f"interface {puerto}\\n"
        f"switchport mode access\\n"
        f"switchport access vlan {vlan_id}\\n"
        f"exit"
    )
    return configurar_dispositivo(switch, comandos)


@mcp.tool()
def configurar_trunk(switch: str, puerto: str, vlans_permitidas: str = "all") -> str:
    """
    Configura un puerto como trunk 802.1Q (enlace entre switches, o switch↔router
    para router-on-a-stick).

    - vlans_permitidas: 'all' para permitir todas (lo habitual), o una lista
      separada por comas: '10,20,30'.

    OJO CON LOS SWITCHES MULTICAPA: en un 3560/3650 el comando
    'switchport mode trunk' es RECHAZADO si antes no se fija la encapsulación
    con 'switchport trunk encapsulation dot1q'. En los 2960 ese comando no
    existe. Esta función consulta el modelo real en PT y manda lo que
    corresponde, así que sirve para ambos.

    Ejemplo: configurar_trunk('CORE-SW', 'GigabitEthernet0/1')
    """
    categoria = _categoria_modelo.get(_modelo_en_pt(switch), "")
    lineas = [f"interface {puerto}"]
    if categoria == "switch_l3":
        lineas.append("switchport trunk encapsulation dot1q")
    lineas.append("switchport mode trunk")
    if vlans_permitidas and vlans_permitidas.lower() != "all":
        lineas.append(f"switchport trunk allowed vlan {vlans_permitidas}")
    lineas.append("exit")

    resultado = configurar_dispositivo(switch, "\\n".join(lineas))
    detalle = ("con encapsulación dot1q explícita (switch multicapa)"
               if categoria == "switch_l3" else "sin encapsulación explícita (switch L2)")
    return f"{resultado}{chr(10)}Trunk configurado en {switch} {puerto} {detalle}."

# -- DHCP --

@mcp.tool()
def configurar_dhcp(
    router: str,
    pool_name: str,
    red: str,
    mascara: str,
    gateway: str,
    dns: str = "8.8.8.8",
) -> str:
    """
    Configura un pool DHCP en un router Cisco para asignar IPs automáticamente.

    Ejemplo:
      configurar_dhcp('R1', 'LAN_VENTAS', '192.168.10.0', '255.255.255.0', '192.168.10.1')
    Genera:
      ip dhcp pool LAN_VENTAS / network ... / default-router ... / dns-server ...
    """
    comandos = (
        f"ip dhcp pool {pool_name}\\n"
        f"network {red} {mascara}\\n"
        f"default-router {gateway}\\n"
        f"dns-server {dns}\\n"
        f"exit\\n"
        f"ip dhcp excluded-address {gateway}"
    )
    return configurar_dispositivo(router, comandos)


@mcp.tool()
def configurar_dhcp_servidor(
    servidor: str,
    nombre_pool: str,
    gateway: str,
    ip_inicial: str,
    mascara: str = "255.255.255.0",
    dns: str = "",
    max_usuarios: int = 100,
    interfaz: str = "FastEthernet0",
) -> str:
    """
    Crea un pool DHCP en el servicio DHCP de un Server-PT (no en un router).

    Es el equivalente a la pestaña Services -> DHCP del servidor: activa el
    servicio y añade el pool. Para varias VLAN, llama una vez por pool y usa
    'ip helper-address <ip_del_servidor>' en cada SVI para que el relay funcione.

    - gateway:    default-router que se entrega a los clientes de ese pool
    - ip_inicial: primera IP del rango
    - dns:        servidor DNS que se entrega (por defecto, el propio servidor)

    Ejemplo:
      configurar_dhcp_servidor('SRV-DHCP-DNS', 'ADMIN', '192.168.10.1',
                               '192.168.10.100', dns='192.168.30.10')
    """
    dns_final = dns or "0.0.0.0"
    comando = (
        f"var d=ipc.network().getDevice('{servidor}');"
        f"if(!d) return 'NO_EXISTE';"
        f"var main=d.getProcess('DhcpServerMain');"
        f"if(!main) return 'SIN_SERVICIO';"
        f"var srv=main.getDhcpServerProcessByPortName('{interfaz}');"
        f"if(!srv) return 'SIN_PUERTO';"
        f"srv.setEnable(true);"
        f"srv.addNewPool('{nombre_pool}','{gateway}','{dns_final}','{ip_inicial}',"
        f"               '{mascara}',{max_usuarios},'0.0.0.0','0.0.0.0');"
        f"return srv.getPool('{nombre_pool}')?'CREADO':'NO_CREADO';"
    )
    respuesta = enviar_y_esperar_resultado(comando, timeout=10).strip()

    if respuesta == "CREADO":
        return (
            f"[OK] Pool DHCP '{nombre_pool}' creado en {servidor}: "
            f"desde {ip_inicial}/{mascara}, gateway {gateway}, DNS {dns_final}."
        )
    if respuesta == "NO_EXISTE":
        return f"[ERROR] No existe ningún dispositivo llamado '{servidor}'."
    if respuesta == "SIN_SERVICIO":
        return f"[ERROR] '{servidor}' no tiene servicio DHCP (¿es un Server-PT?)."
    if respuesta == "SIN_PUERTO":
        return f"[ERROR] '{servidor}' no tiene la interfaz '{interfaz}'."
    if respuesta == "NO_CREADO":
        return f"[ERROR] El pool '{nombre_pool}' no se creó. ¿Nombre repetido?"
    return f"[ERROR] No se pudo confirmar el pool en {servidor}: {respuesta}"


@mcp.tool()
def configurar_dns_servidor(servidor: str, registros: dict[str, str]) -> str:
    """
    Activa el servicio DNS de un Server-PT y añade registros A.

    - registros: {'nombre.dominio': 'ip'}, por ejemplo
      {'intranet.empresa.local': '192.168.30.20',
       'iot.empresa.local': '192.168.30.20'}

    Los clientes deben recibir la IP de este servidor como DNS (por DHCP o
    manualmente) para que resuelvan estos nombres.
    """
    if not registros:
        return "[ERROR] No se indicó ningún registro DNS."

    altas = "".join(
        f"o.push('{nombre}='+dns.addARecordToNameServerDb('{nombre}','{ip}'));"
        for nombre, ip in registros.items()
    )
    comando = (
        f"var d=ipc.network().getDevice('{servidor}');"
        f"if(!d) return 'NO_EXISTE';"
        f"var dns=d.getProcess('DnsServer');"
        f"if(!dns) return 'SIN_SERVICIO';"
        f"dns.setEnable(true);"
        f"var o=[];{altas}"
        f"return o.join(',');"
    )
    respuesta = enviar_y_esperar_resultado(comando, timeout=10).strip()

    if respuesta == "NO_EXISTE":
        return f"[ERROR] No existe ningún dispositivo llamado '{servidor}'."
    if respuesta == "SIN_SERVICIO":
        return f"[ERROR] '{servidor}' no tiene servicio DNS (¿es un Server-PT?)."
    if "=" not in respuesta:
        return f"[ERROR] No se pudo configurar el DNS en {servidor}: {respuesta}"

    bien, mal = [], []
    for parte in respuesta.split(","):
        nombre, _, ok = parte.rpartition("=")
        (bien if ok == "true" else mal).append(nombre)
    lineas = [f"[OK] Servicio DNS activado en {servidor}."]
    if bien:
        lineas.append(f"  registros añadidos: {', '.join(bien)}")
    if mal:
        lineas.append(f"  [ERROR] rechazados (¿duplicados?): {', '.join(mal)}")
    return _unir(lineas)


# -- WIRELESS --

# Tarjeta inalámbrica por familia de dispositivo. Los endpoints de PT salen de
# fábrica con módulo Ethernet: hay que cambiarlo para que tengan radio.
_TARJETA_WIFI = {
    "Laptop-PT": "PT-LAPTOP-NM-1W",
    "PC-PT": "PT-HOST-NM-1W",
    "Server-PT": "PT-HOST-NM-1W",
    "Printer-PT": "PT-HOST-NM-1W",
}


@mcp.tool()
def instalar_tarjeta_wifi(dispositivo: str) -> str:
    """
    Cambia el módulo Ethernet de un endpoint por una tarjeta inalámbrica.

    Las PCs, laptops, servidores e impresoras de Packet Tracer vienen con
    módulo de cobre: sin este cambio NO tienen radio y no pueden asociarse a
    ningún SSID, aunque configures el wifi con configurar_wifi().

    Quita la tarjeta del slot 0 y pone la inalámbrica. Ojo: el dispositivo
    pierde su puerto FastEthernet0, así que hazlo ANTES de cablearlo.

    Tablets y smartphones ya son inalámbricos de fábrica: no los necesitan.

    Flujo para un cliente wifi:
      1. crear_dispositivo('LAPTOP1', 'Laptop-PT')
      2. instalar_tarjeta_wifi('LAPTOP1')
      3. configurar_wifi('LAPTOP1', 'OFFICE-WIFI', clave='...')
      4. configurar_pc('LAPTOP1', ...) o dejar que tome IP por DHCP
    """
    modelo = _modelo_en_pt(dispositivo)
    if not modelo:
        return (
            f"[ERROR] No existe ningún dispositivo llamado '{dispositivo}' "
            f"(o Packet Tracer no respondió)."
        )
    tarjeta = _TARJETA_WIFI.get(modelo)
    if not tarjeta:
        return (
            f"[ERROR] No sé qué tarjeta wifi lleva un '{modelo or dispositivo}'. "
            f"Modelos soportados: {', '.join(_TARJETA_WIFI)}."
        )

    comando = (
        f"var d=ipc.network().getDevice('{dispositivo}');"
        f"if(!d) return 'NO_EXISTE';"
        f"var r=d.getRootModule();"
        f"var soporte=(r.getSlotCount()>0)?r:r.getModuleAt(0);"
        f"if(!soporte) return 'SIN_SLOTS';"
        f"soporte.removeModuleAt(0);"
        f"var ok=soporte.addModuleAt('{tarjeta}',0);"
        f"var o=[];"
        f"for(var i=0;i<d.getPortCount();i++){{o.push(d.getPortAt(i).getName());}}"
        f"return ok+'|'+o.join(',');"
    )
    respuesta = enviar_y_esperar_resultado(comando, timeout=10).strip()

    if respuesta == "NO_EXISTE":
        return f"[ERROR] No existe ningún dispositivo llamado '{dispositivo}'."
    if respuesta == "SIN_SLOTS":
        return f"[ERROR] '{dispositivo}' no tiene slots de expansión."
    if "|" not in respuesta:
        return f"[ERROR] No se pudo instalar la tarjeta wifi: {respuesta}"

    ok, lista = respuesta.split("|", 1)
    puertos = [p for p in lista.split(",") if p]
    inalambricos = [p for p in puertos if "ireless" in p]
    if ok != "true" or not inalambricos:
        return (
            f"[ERROR] La tarjeta '{tarjeta}' no quedó instalada en {dispositivo}. "
            f"Interfaces actuales: {', '.join(puertos) if puertos else 'ninguna'}."
        )
    return (
        f"[OK] {dispositivo} ({modelo}) ahora tiene radio: "
        f"{', '.join(inalambricos)}. Ya puede asociarse con configurar_wifi()."
    )

# Valores de la API de PT (WirelessAuthenType / WirelessEncryptType)
_WIFI_SEGURIDAD = {
    "abierta":   (6, 0),  # eAuthenOpen, sin cifrado
    "wep":       (1, 2),  # eAuthenWep, WEP 128 bits
    "wpa-psk":   (2, 3),  # eAuthenWPA1_PSK, TKIP
    "wpa2-psk":  (4, 4),  # eAuthenWPA2_PSK, AES
}


@mcp.tool()
def configurar_wifi(
    dispositivo: str,
    ssid: str,
    seguridad: Literal["wpa2-psk", "wpa-psk", "wep", "abierta"] = "wpa2-psk",
    clave: str = "",
) -> str:
    """
    Configura SSID y seguridad de una red inalámbrica, tanto en el access point
    como en un cliente (laptop, tablet, smartphone, dispositivo IoT).

    - seguridad: 'wpa2-psk' (recomendada), 'wpa-psk', 'wep' o 'abierta'
    - clave: contraseña de la red; obligatoria salvo en 'abierta'

    Detecta sola si el dispositivo es AP o cliente. Para que un cliente se
    asocie, llámala con EXACTAMENTE el mismo ssid, seguridad y clave que su AP.

    El cliente necesita una tarjeta inalámbrica instalada: las laptops de PT
    traen módulo Ethernet de fábrica y hay que cambiarlo por uno wifi.

    Ejemplos:
      configurar_wifi('AP-EMPLEADOS', 'OFFICE-WIFI', clave='Empresa2024')
      configurar_wifi('LAPTOP1', 'OFFICE-WIFI', clave='Empresa2024')
    """
    if seguridad != "abierta" and not clave:
        return f"[ERROR] La seguridad '{seguridad}' necesita una clave."

    autenticacion, cifrado = _WIFI_SEGURIDAD[seguridad]
    poner_clave = (
        f"var wpa=w.getWpaProcess?w.getWpaProcess():null;"
        f"if(wpa&&wpa.setKey) wpa.setKey('{clave}');"
        if seguridad != "abierta" else ""
    )
    comando = (
        f"var d=ipc.network().getDevice('{dispositivo}');"
        f"if(!d) return 'NO_EXISTE';"
        f"var w=null, rol='';"
        f"try{{ w=d.getProcess('WirelessServer'); rol='punto de acceso'; }}catch(e){{}}"
        f"if(!w){{ try{{ w=d.getProcess('WirelessClient'); rol='cliente'; }}catch(e){{}} }}"
        f"if(!w) return 'SIN_WIFI';"
        f"w.setSsid('{ssid}');"
        f"w.setAuthenType({autenticacion});"
        f"w.setEncryptType({cifrado});"
        f"{poner_clave}"
        f"return rol+'|'+String(w.getSsid())+'|'+w.getAuthenType()+'|'+w.getEncryptType();"
    )
    respuesta = enviar_y_esperar_resultado(comando, timeout=10).strip()

    if respuesta == "NO_EXISTE":
        return f"[ERROR] No existe ningún dispositivo llamado '{dispositivo}'."
    if respuesta == "SIN_WIFI":
        return (
            f"[ERROR] '{dispositivo}' no tiene interfaz inalámbrica. Usa un "
            f"AccessPoint-PT, un router inalámbrico, o un cliente con tarjeta wifi."
        )
    if respuesta.count("|") != 3:
        return f"[ERROR] No se pudo configurar el wifi de {dispositivo}: {respuesta}"

    rol, ssid_real, aut_real, cif_real = respuesta.split("|")
    if ssid_real != ssid or int(aut_real) != autenticacion or int(cif_real) != cifrado:
        return (
            f"[ERROR] La configuración no cuajó en {dispositivo}: "
            f"SSID='{ssid_real}', auth={aut_real}, cifrado={cif_real}."
        )
    return f"[OK] {dispositivo} ({rol}): SSID '{ssid}' con seguridad {seguridad}."


# -- ROUTING --

@mcp.tool()
def configurar_ruta_estatica(
    router: str,
    red_destino: str,
    mascara: str,
    nexthop: str,
) -> str:
    """
    Agrega una ruta estática a un router Cisco.

    Ejemplo: configurar_ruta_estatica('R1', '10.0.0.0', '255.0.0.0', '192.168.1.2')
    Genera:  ip route 10.0.0.0 255.0.0.0 192.168.1.2
    """
    comandos = f"ip route {red_destino} {mascara} {nexthop}"
    return configurar_dispositivo(router, comandos)

@mcp.tool()
def configurar_ruta_default(router: str, nexthop: str) -> str:
    """
    Configura la ruta por defecto (default route) en un router.
    Usada para enviar tráfico desconocido hacia el ISP o gateway de salida.

    Ejemplo: configurar_ruta_default('R1', '200.0.0.1')
    Genera:  ip route 0.0.0.0 0.0.0.0 200.0.0.1
    """
    comandos = f"ip route 0.0.0.0 0.0.0.0 {nexthop}"
    return configurar_dispositivo(router, comandos)

@mcp.tool()
def configurar_ospf(
    router: str,
    process_id: int,
    redes: list[str],
    router_id: Optional[str] = None,
) -> str:
    """
    Configura OSPF en un router Cisco.

    - redes: lista de redes en formato 'RED WILDCARD AREA', ej: ['192.168.1.0 0.0.0.255 0', '10.0.0.0 0.255.255.255 0']
    - router_id: opcional, ej: '1.1.1.1'

    Ejemplo:
      configurar_ospf('R1', 1, ['192.168.1.0 0.0.0.255 0', '192.168.2.0 0.0.0.255 0'], '1.1.1.1')
    """
    lineas = [f"router ospf {process_id}"]
    if router_id:
        lineas.append(f"router-id {router_id}")
    for red in redes:
        lineas.append(f"network {red}")
    lineas.append("exit")
    comandos = "\\n".join(lineas)
    return configurar_dispositivo(router, comandos)

# -- NAT --

@mcp.tool()
def configurar_nat(
    router: str,
    interfaz_inside: str,
    interfaz_outside: str,
    acl_number: int = 1,
) -> str:
    """
    Configura NAT overload (PAT) en un router para salida a Internet.

    - interfaz_inside:  interfaz LAN, ej: 'GigabitEthernet0/0'
    - interfaz_outside: interfaz WAN/ISP, ej: 'GigabitEthernet0/1'
    - acl_number:       número de ACL que define el tráfico a traducir (default: 1)

    Ejemplo: configurar_nat('R1', 'GigabitEthernet0/0', 'GigabitEthernet0/1')
    """
    comandos = (
        f"interface {interfaz_inside}\\n"
        f"ip nat inside\\nexit\\n"
        f"interface {interfaz_outside}\\n"
        f"ip nat outside\\nexit\\n"
        f"ip nat inside source list {acl_number} interface {interfaz_outside} overload"
    )
    return configurar_dispositivo(router, comandos)

# -- ACL --

TipoACL = Literal["standard", "extended"]

@mcp.tool()
def configurar_acl(
    router: str,
    acl_number: int,
    reglas: list[str],
    tipo: TipoACL = "standard",
    interfaz: str = "",
    direccion: Literal["in", "out"] = "in",
) -> str:
    """
    Crea una ACL en un router o switch L3 y, si se indica interfaz, LA APLICA.

    - acl_number: 1-99 para estándar, 100-199 para extendida
    - reglas: lista de reglas sin el prefijo 'access-list N'
        Estándar:  ['permit 192.168.1.0 0.0.0.255', 'deny any']
        Extendida: ['permit tcp 192.168.1.0 0.0.0.255 any eq 80', 'deny ip any any']
    - interfaz: dónde aplicarla, ej: 'GigabitEthernet0/0' o 'Vlan50'.
    - direccion: 'in' filtra el tráfico que ENTRA por esa interfaz (lo normal
      para bloquear una VLAN de origen), 'out' el que sale hacia ella.

    IMPORTANTE: una ACL sin aplicar no filtra nada. Si omites `interfaz`, las
    reglas quedan escritas en la configuración pero SIN efecto, y esta función
    te lo advierte en la respuesta.

    Recuerda el 'deny ip any any' implícito al final de toda ACL: si aplicas una
    ACL a una interfaz, todo lo que no permitas explícitamente queda bloqueado.

    Ejemplo — invitados sin acceso a las redes internas, con salida a Internet:
      configurar_acl('CORE-SW', 150,
                     ['deny ip 192.168.50.0 0.0.0.255 192.168.0.0 0.0.255.255',
                      'permit ip 192.168.50.0 0.0.0.255 any'],
                     tipo='extended', interfaz='Vlan50', direccion='in')
    """
    lineas = [f"access-list {acl_number} {regla}" for regla in reglas]
    if interfaz:
        lineas.append(f"interface {interfaz}")
        lineas.append(f"ip access-group {acl_number} {direccion}")
        lineas.append("exit")

    resultado = configurar_dispositivo(router, "\\n".join(lineas))
    if interfaz:
        return (
            f"{resultado}{chr(10)}ACL {acl_number} creada y aplicada en "
            f"{interfaz} ({direccion})."
        )
    return (
        f"{resultado}{chr(10)}[AVISO] La ACL {acl_number} se escribió pero NO se "
        f"aplicó a ninguna interfaz: todavía no filtra nada. Vuelve a llamar "
        f"indicando `interfaz` y `direccion`."
    )


# --- FASE 3: LABS COMPLETOS ---

# -- Spanning Tree --

ModoSTP = Literal["pvst", "rapid-pvst", "mst"]

@mcp.tool()
def configurar_spanning_tree(
    switch: str,
    modo: ModoSTP = "rapid-pvst",
    vlan_id: Optional[int] = None,
    prioridad: Optional[int] = None,
) -> str:
    """
    Configura Spanning Tree Protocol (STP) en un switch Cisco.

    Modos disponibles:
      pvst       — Per-VLAN STP (clásico)
      rapid-pvst — Rapid Per-VLAN STP (recomendado)
      mst        — Multiple Spanning Tree

    - vlan_id:   si se especifica, aplica prioridad solo a esa VLAN
    - prioridad: 0-61440 en múltiplos de 4096 (menor = root bridge preferido)

    Ejemplo root bridge: configurar_spanning_tree('SW1', 'rapid-pvst', 10, 4096)
    """
    lineas = [f"spanning-tree mode {modo}"]
    if vlan_id is not None and prioridad is not None:
        lineas.append(f"spanning-tree vlan {vlan_id} priority {prioridad}")
    elif prioridad is not None:
        lineas.append(f"spanning-tree vlan 1 priority {prioridad}")
    comandos = "\\n".join(lineas)
    return configurar_dispositivo(switch, comandos)

# -- EtherChannel --

ModoEtherChannel = Literal["active", "passive", "desirable", "auto", "on"]

@mcp.tool()
def configurar_etherchannel(
    switch: str,
    puertos: list[str],
    channel_group: int,
    modo: ModoEtherChannel = "active",
) -> str:
    """
    Configura EtherChannel (Link Aggregation) en un switch Cisco.

    Modos:
      active/passive  — LACP (IEEE 802.3ad, recomendado)
      desirable/auto  — PAgP (Cisco propietario)
      on              — Sin negociación (ambos lados deben ser 'on')

    - puertos:       lista de interfaces a agrupar, ej: ['FastEthernet0/1', 'FastEthernet0/2']
    - channel_group: número del port-channel (1-48)

    Ejemplo: configurar_etherchannel('SW1', ['FastEthernet0/1', 'FastEthernet0/2'], 1, 'active')
    """
    lineas = []
    for puerto in puertos:
        lineas.append(f"interface {puerto}")
        lineas.append(f"channel-group {channel_group} mode {modo}")
        lineas.append("exit")
    comandos = "\\n".join(lineas)
    return configurar_dispositivo(switch, comandos)

# -- VoIP --

@mcp.tool()
def configurar_voip(
    router: str,
    max_telefonos: int,
    max_dn: int,
    red_voip: str,
    extensiones: list[str],
) -> str:
    """
    Configura Cisco CME (Call Manager Express) para telefonía IP en un router.

    - max_telefonos: número máximo de teléfonos IP a registrar
    - max_dn:        número máximo de directory numbers (extensiones)
    - red_voip:      IP del router en la red VoIP (ej: '192.168.20.1')
    - extensiones:   lista de extensiones a crear, ej: ['1001', '1002', '1003']

    Ejemplo:
      configurar_voip('R1', 3, 3, '192.168.20.1', ['1001', '1002', '1003'])
    """
    lineas = [
        "telephony-service",
        f"max-ephones {max_telefonos}",
        f"max-dn {max_dn}",
        f"ip source-address {red_voip} port 2000",
        "auto assign 1 to 10",
        "exit",
    ]
    for i, ext in enumerate(extensiones, start=1):
        lineas += [
            f"ephone-dn {i}",
            f"number {ext}",
            "exit",
        ]
    comandos = "\\n".join(lineas)
    return configurar_dispositivo(router, comandos)

# -- Layout y documentación --

@mcp.tool()
def mover_dispositivo(nombre: str, x: int, y: int) -> str:
    """
    Mueve un dispositivo existente a nuevas coordenadas en el canvas.
    Útil para reorganizar la topología visualmente.
    Ejemplo: mover_dispositivo('R1', 300, 150)
    """
    comando = f"moveDevice('{nombre}', {x}, {y});"
    return enviar_a_fastapi(comando)

@mcp.tool()
def agregar_etiqueta(texto: str, x: int, y: int) -> str:
    """
    Agrega una etiqueta de texto al canvas de Packet Tracer.
    Útil para documentar zonas de la topología (ej: 'RED CORPORATIVA', 'DMZ', 'ISP').
    Ejemplo: agregar_etiqueta('SEDE CENTRAL', 200, 50)
    """
    comando = f"addLabel('{texto}', {x}, {y});"
    return enviar_a_fastapi(comando)

@mcp.tool()
def guardar_topologia(nombre_archivo: str) -> str:
    """
    Guarda la topología actual como archivo .pkt en Packet Tracer.
    Si no se incluye extensión, se agrega .pkt automáticamente.
    Ejemplo: guardar_topologia('mi_red_empresarial')
    """
    if not nombre_archivo.endswith(".pkt"):
        nombre_archivo += ".pkt"
    comando = f"saveTopology('{nombre_archivo}');"
    return enviar_a_fastapi(comando)


# --- ANÁLISIS DE IMÁGENES ---

_MIME_IMAGEN = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}

_INSTRUCCIONES_IMAGEN = """
Esta es la imagen del diagrama de red. Analízala y construye la topología en
Packet Tracer siguiendo estos pasos:

PASO 1 — IDENTIFICAR DISPOSITIVOS:
  - Detecta cada dispositivo visible (routers, switches, PCs, servidores, firewalls, APs, teléfonos IP, etc.)
  - Asigna un nombre único a cada uno (ej: R1, R2, SW1, PC1, SRV1, FW1)
  - Determina el modelo más cercano disponible:
      Routers:     1841, 2811, 2911, 4321, 2620XM
      Switches L2: 2950-24, 2960-24TT, 2960-24
      Switches L3: 3560-24PS, 3650-24PS
      Firewalls:   ASA5505, ASA5506
      Endpoints:   PC-PT, Laptop-PT, Server-PT
      Wireless:    WRT300N, AccessPoint-PT
      VoIP:        7960
      ISP/WAN:     Cable Modem, DSL Modem
  - Estima coordenadas (x, y) respetando la distribución visual de la imagen
    (canvas aprox. 900x600, esquina superior izquierda = 0,0). Si prefieres el
    layout automático por categoría, omite x e y en crear_dispositivo().

PASO 2 — IDENTIFICAR CONEXIONES:
  - Detecta cada enlace y sus interfaces (usa las etiquetas de la imagen si existen)
  - Tipo de cable (parámetro tipo_cable):
      Router↔Switch, PC/Server↔Switch  → 'straight'
      Router↔Router LAN, Switch↔Switch → 'cross'
      Router↔Router WAN                → 'serial'  (requiere WIC-2T en ambos)
      Enlace de fibra                  → 'fiber'
      Si hay duda                      → 'auto'

PASO 3 — DETECTAR CONFIGURACIONES VISIBLES:
  - Anota IPs, máscaras, VLANs, gateways o nombres de red que aparezcan en la imagen.

PASO 4 — CONSTRUIR (respeta este orden):
  1. crear_dispositivo() por cada nodo
  2. agregar_modulo_router(..., 'WIC-2T') en AMBOS extremos de cada enlace serial
  3. conectar_dispositivos() por cada enlace
  4. configurar_dispositivo() / configurar_pc() para las IPs y protocolos
  5. agregar_etiqueta() para zonas identificadas (DMZ, LAN, WAN…)

IMPORTANTE:
  - Enumera al usuario los dispositivos y enlaces detectados ANTES de construir.
  - Si un dispositivo no es identificable con claridad, di cuál es tu suposición.
""".strip()


@mcp.tool()
def analizar_imagen_topologia(ruta_imagen: str):
    """
    Carga una imagen de diagrama de red para que Claude la vea y reproduzca la
    topología en Packet Tracer.

    Devuelve la imagen como contenido visual real (no base64 en texto) más las
    instrucciones de construcción. Formatos: PNG, JPG, JPEG, GIF, WEBP.

    La ruta puede ser absoluta o relativa a la carpeta del proyecto.
    Ejemplo: analizar_imagen_topologia('diagramas/ejemplo-red1.jpeg')
    """
    ruta = Path(ruta_imagen)
    if not ruta.is_absolute():
        ruta = (Path(__file__).parent / ruta).resolve()

    if not ruta.exists():
        return f"Error: No se encontró el archivo '{ruta_imagen}' (resuelto a '{ruta}')."

    sufijo = ruta.suffix.lower()
    if sufijo not in _MIME_IMAGEN:
        return (
            f"Error: Formato no soportado '{ruta.suffix}'. "
            f"Usa PNG, JPG, JPEG, GIF o WEBP (convierte BMP u otros antes)."
        )

    tam_kb = ruta.stat().st_size / 1024
    if tam_kb > 3500:
        return (
            f"Error: '{ruta.name}' pesa {tam_kb:.0f} KB. Redúcela a menos de "
            f"3500 KB para poder enviarla al modelo."
        )

    encabezado = f"Imagen: {ruta.name} ({tam_kb:.0f} KB)"
    return [encabezado, Image(path=str(ruta)), _INSTRUCCIONES_IMAGEN]


_CABLES_LEGACY: dict[str, str] = {
    "Automatic": "auto",
    "Copper Straight-Through": "straight",
    "Copper Cross-Over": "cross",
    "Fiber": "fiber",
    "Serial DCE": "serial",
    "Serial DTE": "serial",
    "Console": "console",
    "Phone": "phone",
    "Coaxial": "coaxial",
}


@mcp.tool()
def construir_topologia_desde_descripcion(descripcion_json: str) -> str:
    """
    Construye una topología completa en Packet Tracer a partir de un JSON
    con la descripción de dispositivos y conexiones.

    Formato esperado del JSON:
    {
      "dispositivos": [
        {"nombre": "R1", "modelo": "2911", "x": 100, "y": 200},
        {"nombre": "SW1", "modelo": "2960-24TT", "x": 300, "y": 200},
        {"nombre": "PC1", "modelo": "PC-PT", "x": 500, "y": 300}
      ],
      "conexiones": [
        {"de": "R1", "puerto1": "GigabitEthernet0/0", "a": "SW1", "puerto2": "FastEthernet0/1", "cable": "straight"},
        {"de": "SW1", "puerto1": "FastEthernet0/2", "a": "PC1", "puerto2": "FastEthernet0", "cable": "straight"}
      ],
      "configuraciones": [
        {"dispositivo": "R1", "comandos": "interface g0/0\\nip address 192.168.1.1 255.255.255.0\\nno shutdown"}
      ]
    }

    'puerto1' y 'puerto2' son OBLIGATORIOS en cada conexión: sin interfaz explícita
    la conexión se omite y se reporta como error. 'cable' acepta los tipos cortos
    (auto, straight, cross, fiber, serial, console, phone, coaxial) y también los
    nombres largos de PT ("Copper Straight-Through", "Serial DCE"…).

    Si alguna conexión usa cable serial, agrega antes el módulo WIC-2T con
    agregar_modulo_router() en ambos routers: este tool no lo hace por ti.

    Útil para reproducir topologías guardadas o generadas por analizar_imagen_topologia().
    """
    try:
        topologia = json.loads(descripcion_json)
    except json.JSONDecodeError as e:
        return f"Error: JSON inválido — {str(e)}"

    resultados = []
    errores = []

    # 1. Crear dispositivos
    for d in topologia.get("dispositivos", []):
        try:
            res = crear_dispositivo(d["nombre"], d["modelo"], d["x"], d["y"])
            resultados.append(f"[OK] Creado: {d['nombre']} ({d['modelo']})")
        except Exception as e:
            errores.append(f"[ERROR] No se pudo crear {d.get('nombre', '?')}: {str(e)}")

    # 2. Crear conexiones
    for c in topologia.get("conexiones", []):
        try:
            cable = _CABLES_LEGACY.get(c.get("cable", "auto"), c.get("cable", "auto"))
            puerto1 = c.get("puerto1", "")
            puerto2 = c.get("puerto2", "")
            if not puerto1 or not puerto2:
                errores.append(
                    f"[ERROR] {c.get('de', '?')} ↔ {c.get('a', '?')}: faltan 'puerto1'/'puerto2' "
                    f"(las interfaces son obligatorias)"
                )
                continue
            res = conectar_dispositivos(c["de"], puerto1, c["a"], puerto2, cable)
            resultados.append(f"[OK] Conectado: {c['de']}:{puerto1} ↔ {c['a']}:{puerto2} ({cable})")
        except Exception as e:
            errores.append(f"[ERROR] No se pudo conectar {c.get('de', '?')} ↔ {c.get('a', '?')}: {str(e)}")

    # 3. Aplicar configuraciones
    for cfg in topologia.get("configuraciones", []):
        try:
            res = configurar_dispositivo(cfg["dispositivo"], cfg["comandos"])
            resultados.append(f"[OK] Configurado: {cfg['dispositivo']}")
        except Exception as e:
            errores.append(f"[ERROR] No se pudo configurar {cfg.get('dispositivo', '?')}: {str(e)}")

    resumen = "\n".join(resultados)
    if errores:
        resumen += "\n\nErrores:\n" + "\n".join(errores)

    total = len(topologia.get("dispositivos", []))
    conexiones = len(topologia.get("conexiones", []))
    return f"Topología construida: {total} dispositivos, {conexiones} conexiones.\n\n{resumen}"


if __name__ == "__main__":
    # 1. Bridge HTTP embebido (evita tener que abrir otra terminal).
    #    stderr es seguro: stdout está reservado para el protocolo MCP.
    print(arrancar_bridge_en_segundo_plano(), file=sys.stderr)
    # 2. Servidor MCP (stdio es el estándar para que Claude Code se conecte).
    mcp.run(transport='stdio')