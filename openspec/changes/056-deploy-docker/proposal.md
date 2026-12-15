# 056 — El botón «Actualizar» en modo contenedor

El panel ya tiene un botón que actualiza el sitio sin SSH: escribe
`/var/lib/webcmp/deploy-request` y un `.path` de systemd del host corre
`deploy.sh`. En el entorno Docker del laboratorio ese archivo no lo mira nadie,
así que el botón consulta la versión pero no actualiza.

Se agrega un ejecutor para el modo contenedor: mismo contrato de archivos, mismo
botón, otro ejecutor. El camino de systemd no se toca.

Rama `feat/056-deploy-docker`, PR a `dev`.

## Motivación

Hay dos formas de desplegar el proyecto: systemd, que es la que se entrega hoy,
y Docker, que hasta ahora es solo un laboratorio. Si Docker va a ser una segunda
vía real, el botón «Actualizar» tiene que funcionar en las dos. Sin eso, el
modo contenedor obliga a entrar por SSH justo en el servidor que ya no se
alcanza después de entregado.

El mecanismo del botón es agnóstico a propósito: el proceso web no reinicia
nada ni pide privilegios, deja una petición y se desentiende. Eso ya está
probado en systemd. Lo que falta es un ejecutor que cumpla el mismo contrato sin
systemd al frente.

## Solución

- `deploy/docker/` con el ejecutor del modo contenedor y la unidad `.path` que
  dispara la petición.
- El ejecutor toma el lock, valida el commit pedido, actualiza el checkout,
  reconstruye la imagen, aplica migraciones/grupos/estáticos, levanta el stack
  y comprueba que responde. Si falla, vuelve al commit anterior.
- Escribe los mismos archivos que lee el panel: estado, progreso, log, SHA
  desplegado.
- `install.sh --mode systemd|docker` deja instalado el ejecutor que
  corresponde.

## Restricción

- El modo systemd queda como está: ningún archivo de `deploy/` ni de
  `deploy/systemd/` cambia de comportamiento. El ejecutor Docker es un camino
  paralelo y solo existe en modo contenedor.
- El contenedor `web` no monta `/var/run/docker.sock` ni tiene privilegios.

## Criterios de aceptación

- Con una versión nueva en `main`, pulsar «Actualizar» en el panel del lab deja
  el sitio sirviendo el commit nuevo, sin SSH y sin tocar la terminal.
- El panel muestra estado, progreso y log del intento, igual que en systemd.
- Si el build o el healthcheck fallan, el stack vuelve al commit anterior y el
  panel muestra el fallo.
- Ningún archivo del camino systemd (`deploy/deploy.sh`, `deploy/autodeploy.sh`,
  `deploy/systemd/*`) cambia.

## Fuera de alcance

- Cambiar el despliegue de systemd que se entrega hoy.
- Publicar la imagen en un registro (CI): la imagen se reconstruye en el host
  desde el checkout.
