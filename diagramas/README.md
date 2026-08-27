# diagramas/

Imagenes de diagramas de red que sirven de **entrada** para construir
topologias en Packet Tracer. Deja aqui la foto o captura del diagrama y pide:

```
/pt-desde-imagen diagramas/ejemplo-red1.jpeg
```

Claude analiza la imagen, enumera los dispositivos y enlaces que detecto,
espera tu confirmacion y despues lo construye en el canvas.

Formatos aceptados: PNG, JPG, JPEG, GIF, WEBP. Maximo 3,5 MB por imagen.

## Que se versiona y que no

Solo `ejemplo-red1.jpeg` esta en git, como muestra para quien clone el repo
(es la misma red que construye `build_red1.py`). El resto de imagenes que
dejes aqui las ignora `.gitignore`: son material de trabajo, pesan, y git
guarda cada version de un binario para siempre.

Si algun dia quieres versionar otro diagrama a proposito, anadelo como
excepcion en `.gitignore`.

## Ojo con los modelos

El proyecto solo sabe crear los modelos listados en `crear_dispositivo()`
(routers, switches L2/L3, ASA, PCs, servidores, APs, telefonos IP). Si el
diagrama tiene un WLC, equipos IoT u otro hardware fuera de esa lista, se
sustituye por lo mas parecido y Claude debe avisarte antes de construir.
