/*
 * bridge_runner.js — ejecutor del lado del script engine.
 *
 * Va DENTRO del modulo Builder, en la pestana Script Engine.
 *
 * POR QUE EXISTE
 *   El runCode() original hace  codeFunction(); return true;  es decir, tira
 *   el valor de retorno del codigo y siempre responde true. Ademas, ante un
 *   error abre un showMessageBox modal que congela Packet Tracer hasta que
 *   alguien lo cierra a mano.
 *
 *   runCodeBridge() hace lo mismo pero conserva el valor de retorno y lo
 *   entrega a la pagina del webview, que es quien lo publica en el bridge
 *   HTTP. Los errores viajan como texto en vez de abrir un dialogo.
 *
 * COMO ENCAJA
 *   pagina (bridge.js)  --$se('runCodeBridge', codigo)-->  script engine
 *   pagina (bridge.js)  <--ptBridgeResultado(valor)------  script engine
 *
 * Solo se publica algo cuando el codigo devuelve un valor. Los comandos de
 * escritura (addDevice, addLink...) no devuelven nada y no dejan basura en la
 * cola de resultados.
 */

function ptBridgeDevolver(texto) {
    if (typeof window === "undefined" || !window || !window.webview) {
        return;
    }
    window.webview.evaluateJavaScriptAsync(
        "ptBridgeResultado(" + JSON.stringify(String(texto)) + ");"
    );
}

function runCodeBridge(scriptText) {
    var salida;
    try {
        var codeFunction = new Function(scriptText);
        salida = codeFunction();
    } catch (error) {
        ptBridgeDevolver("ERROR en Packet Tracer: " + error);
        return false;
    }
    if (salida !== undefined && salida !== null) {
        ptBridgeDevolver(String(salida));
    }
    return true;
}
