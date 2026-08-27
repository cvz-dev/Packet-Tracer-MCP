/*
 * bridge.js — loop de polling del lado de la pagina (Custom Interfaces).
 *
 * Va DENTRO del modulo Builder, en la pestana Custom Interfaces, y se carga
 * desde index.html con:   <script src="bridge.js"></script>
 *
 * Al vivir en la propia pagina del webview, el loop arranca solo cada vez que
 * se abre la ventana "Builder Code Editor": no hay que pegar nada a mano y no
 * hay problemas de escapes ni de saltos de linea.
 *
 * CIRCUITO COMPLETO
 *   1. cada 2 s: GET /next_command al bridge HTTP
 *   2. si hay comando: $se('runCodeBridge', codigo) lo ejecuta en el script
 *      engine de PT (ver packet_tracer/bridge_runner.js)
 *   3. el script engine devuelve el valor llamando a ptBridgeResultado()
 *   4. ptBridgeResultado() lo publica con POST /command_result
 *
 * El paso 3 es indispensable: $se() solo confirma que despacho la llamada
 * (resuelve a true), nunca entrega el valor del codigo ejecutado.
 */

var ptBridgeResultado; // definida abajo; la llama el script engine de PT

(function () {
    var BRIDGE = "http://127.0.0.1:54321";
    var INTERVALO_MS = 2000;

    ptBridgeResultado = function (texto) {
        var r = new XMLHttpRequest();
        r.open("POST", BRIDGE + "/command_result", true);
        r.setRequestHeader("Content-Type", "application/json");
        r.send(JSON.stringify({ resultado: String(texto) }));
    };

    function ciclo() {
        var x = new XMLHttpRequest();
        x.open("GET", BRIDGE + "/next_command", true);
        x.onload = function () {
            if (x.status !== 200 || !x.responseText) {
                return;
            }
            try {
                $se("runCodeBridge", x.responseText);
            } catch (e) {
                ptBridgeResultado("ERROR al despachar a Packet Tracer: " + e);
            }
        };
        x.onerror = function () {
            // El bridge no esta arriba todavia; se reintenta en el proximo ciclo.
        };
        x.send();
    }

    setInterval(ciclo, INTERVALO_MS);
    document.title = "Builder Code Editor - bridge activo";
})();
