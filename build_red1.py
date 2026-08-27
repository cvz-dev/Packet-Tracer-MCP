"""
build_red1.py
Construye la topología Red1 en Packet Tracer vía el servidor MCP FastAPI
en http://127.0.0.1:54321/add_command
"""

import requests
import time

URL = "http://127.0.0.1:54321/add_command"
PAUSA = 0.4  # segundos entre cada POST


def send(cmd: str) -> None:
    """Envía un comando JS al servidor MCP y reporta el status code."""
    resp = requests.post(URL, json={"comando_js": cmd})
    print(f"[{resp.status_code}] {cmd}")
    time.sleep(PAUSA)


# ─────────────────────────────────────────────────────────────────────────────
# PASO 1 — Crear dispositivos
# ─────────────────────────────────────────────────────────────────────────────
print("\n=== PASO 1: Crear dispositivos ===")
send("addDevice('Router1', '2620XM', 500, 130);")
send("addDevice('Router3', '2620XM', 350, 320);")
send("addDevice('Router4', '2620XM', 550, 320);")
send("addDevice('Router2', '2620XM', 720, 320);")
send("addDevice('Router0', '2620XM', 200, 320);")
send("addDevice('Switch0', '2960-24', 350, 470);")
send("addDevice('Switch1', '2960-24', 550, 470);")
send("addDevice('PC3',     'PC-PT',   500,  30);")
send("addDevice('PC1',     'PC-PT',   490, 620);")
send("addDevice('PC2',     'PC-PT',   620, 620);")
send("addDevice('Laptop0', 'Laptop-PT', 290, 620);")
send("addDevice('Laptop1', 'Laptop-PT', 420, 620);")

# ─────────────────────────────────────────────────────────────────────────────
# PASO 2 — Agregar módulo WIC-2T a todos los routers (slot 0)
# ─────────────────────────────────────────────────────────────────────────────
print("\n=== PASO 2: Agregar módulo WIC-2T ===")
send("addModule('Router1', 0, 'WIC-2T');")
send("addModule('Router3', 0, 'WIC-2T');")
send("addModule('Router4', 0, 'WIC-2T');")
send("addModule('Router2', 0, 'WIC-2T');")
send("addModule('Router0', 0, 'WIC-2T');")

# ─────────────────────────────────────────────────────────────────────────────
# PASO 3 — Conectar routers con cable serial
# ─────────────────────────────────────────────────────────────────────────────
print("\n=== PASO 3: Conectar routers (serial y cross) ===")
send("addLink('Router1', 'Serial0/0', 'Router3', 'Serial0/0', 'serial');")
send("addLink('Router1', 'Serial0/1', 'Router4', 'Serial0/0', 'serial');")
send("addLink('Router3', 'Serial0/1', 'Router4', 'Serial0/1', 'serial');")
send("addLink('Router3', 'FastEthernet0/1', 'Router0', 'FastEthernet0/0', 'cross');")
send("addLink('Router4', 'FastEthernet0/1', 'Router2', 'FastEthernet0/0', 'cross');")

# ─────────────────────────────────────────────────────────────────────────────
# PASO 4 — Conectar PC3 a Router1
# ─────────────────────────────────────────────────────────────────────────────
print("\n=== PASO 4: Conectar PC3 a Router1 ===")
send("addLink('PC3', 'FastEthernet0', 'Router1', 'FastEthernet0/0', 'straight');")

# ─────────────────────────────────────────────────────────────────────────────
# PASO 5 — Conectar switches a routers y endpoints
# ─────────────────────────────────────────────────────────────────────────────
print("\n=== PASO 5: Conectar switches a routers y endpoints ===")
send("addLink('Router3', 'FastEthernet0/0', 'Switch0', 'FastEthernet0/1', 'straight');")
send("addLink('Router4', 'FastEthernet0/0', 'Switch1', 'FastEthernet0/1', 'straight');")
send("addLink('Switch0', 'FastEthernet0/2', 'Laptop0', 'FastEthernet0', 'straight');")
send("addLink('Switch0', 'FastEthernet0/3', 'Laptop1', 'FastEthernet0', 'straight');")
send("addLink('Switch1', 'FastEthernet0/2', 'PC1',    'FastEthernet0', 'straight');")
send("addLink('Switch1', 'FastEthernet0/3', 'PC2',    'FastEthernet0', 'straight');")

print("\nTopologia enviada completamente a Packet Tracer.")
