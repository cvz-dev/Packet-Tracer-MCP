from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Cola de comandos pendientes (IA → Packet Tracer)
cola_de_comandos = []

# Cola de resultados pendientes (Packet Tracer → IA)
cola_de_resultados = []

# Modelos de datos
class Orden(BaseModel):
    comando_js: str

class Resultado(BaseModel):
    resultado: str
    comando: Optional[str] = None

# 1. RUTA PARA QUE LA IA ESCRIBA COMANDOS
@app.post("/add_command")
def agregar_comando(orden: Orden):
    cola_de_comandos.append(orden.comando_js)
    return {"status": "Comando encolado", "comando": orden.comando_js}

# 2. RUTA PARA QUE PACKET TRACER LEA EL SIGUIENTE COMANDO
@app.get("/next_command", response_class=PlainTextResponse)
def obtener_comando():
    if len(cola_de_comandos) > 0:
        cmd = cola_de_comandos.pop(0)
        print(f"Enviando a Packet Tracer: {cmd}")
        return cmd
    return ""

# 3. RUTA PARA QUE PACKET TRACER DEVUELVA RESULTADOS (ping, lista, estado, etc.)
@app.post("/command_result")
def recibir_resultado(resultado: Resultado):
    cola_de_resultados.append(resultado.resultado)
    print(f"Resultado recibido de Packet Tracer: {resultado.resultado}")
    return {"status": "Resultado recibido"}

# 4. RUTA PARA QUE LA IA LEA EL RESULTADO MÁS RECIENTE
@app.get("/get_result", response_class=PlainTextResponse)
def obtener_resultado():
    if len(cola_de_resultados) > 0:
        return cola_de_resultados.pop(0)
    return ""

# 5. RUTA PARA VACIAR LAS COLAS — evita que comandos viejos se ejecuten
#    cuando Packet Tracer se conecta tarde
@app.post("/reset")
def limpiar_colas():
    pendientes = {
        "comandos_descartados": len(cola_de_comandos),
        "resultados_descartados": len(cola_de_resultados),
    }
    cola_de_comandos.clear()
    cola_de_resultados.clear()
    return pendientes

# 6. RUTA DE ESTADO — útil para diagnóstico
@app.get("/status")
def estado():
    return {
        "comandos_pendientes": len(cola_de_comandos),
        "resultados_pendientes": len(cola_de_resultados),
    }

if __name__ == "__main__":
    # Bridge entre el servidor MCP y el loop JS de Packet Tracer.
    # Arrancar con:  uv run python main.py
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=54321)
