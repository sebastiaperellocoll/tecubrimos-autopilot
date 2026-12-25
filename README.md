# Te Cubrimos Autopilot

Sistema de **creación y publicación automática en Instagram** para **Te Cubrimos**, la marca de seguros de salud, vida y decesos de **Servibroker Perelló Correduría de Seguros, S.L.**

Lo que hace, sin que nadie tenga que tocarlo:

1. **Diseña las piezas** (imágenes, carruseles y reels) a partir de los textos de `content/posts.yaml`, con la identidad de Te Cubrimos y el pie legal de la correduría en cada imagen.
2. **Publica en Instagram** en las franjas programadas (6 por semana por defecto, alternando estáticas y vídeos: imagen o carrusel lunes, miércoles y viernes; reel con vídeo real y música martes, jueves y sábado, que también sale en historias con el enlace al tarificador de su producto), con texto, hashtags, llamada a la acción y aviso legal.
3. **Lleva el tráfico a tu portal**: la web de enlace (link en bio) manda cada visita al cotizador de salud, vida o decesos con parámetros UTM, para que sepas qué pólizas vienen de Instagram.
4. **Publica noticias y guías en la web** (tecubrimos.com/noticias) para posicionar en Google: cada artículo sale solo el día que le toca, con su sitemap, RSS, datos estructurados e imagen para compartir.
5. **Se mantiene solo**: renueva el token de Instagram, no repite nunca una publicación, se salta festivos y, si quieres, cada mes pide a Claude piezas nuevas para que las apruebes con un clic.

Viene con **60 publicaciones listas** (10 semanas de contenido) y todo funciona con herramientas gratuitas (GitHub Actions y GitHub Pages).

```
content/posts.yaml ──► [Web y piezas]  genera imágenes/reels + web ──► GitHub Pages (URL pública)
                                                                              │
config/schedule.yaml ─► [Publicar]  cada 30 min: ¿franja abierta? ──► API de Instagram descarga
                                                   publica la siguiente pieza  las piezas y publica
                                                                              │
Instagram (bio) ──► tecubrimos.com ──► portal de cotización (con UTM) ──► póliza emitida
```

---

## Qué hay en cada carpeta

| Carpeta / archivo | Para qué sirve |
|---|---|
| `config/brand.yaml` | Marca, datos legales, **URLs del portal**, colores. Es el archivo que más vas a tocar al principio. |
| `config/schedule.yaml` | Días y horas de publicación, festivos y botón de pausa total. |
| `content/posts.yaml` | La cola de publicaciones. Se publican en orden: cada franja coge la primera pendiente de su formato (estática o reel). |
| `content/hashtags.yaml` | Conjuntos de hashtags por producto. |
| `content/datos.yaml` | Datos verificados con su fuente (los únicos números que usa el redactor con IA). |
| `templates/` | Diseño de las piezas (HTML/CSS). 8 plantillas: portada, dato, lista, mito, frase, compara, texto, cta. |
| `site/` | Web de enlace (link en bio) que lleva al portal, y las plantillas de la sección de noticias. |
| `content/productos/` | Páginas de producto de la web (salud, vida, decesos y baja laboral) con su formulario «Pide tu precio». |
| `content/articulos/` | Noticias y guías de la web, una por archivo Markdown, con fecha de publicación y fuentes. |
| `brand/` | Logotipo (el arco que cubre el «te»), foto de perfil para Instagram (`avatar-instagram.png`) y tipografías (licencia libre OFL). |
| `src/tecubrimos/` | El programa. |
| `state/published.json` | Registro de lo publicado (lo actualiza el sistema). |
| `.github/workflows/` | Las automatizaciones. |

---

## Puesta en marcha (unos 45 minutos, una sola vez)

### 0. Hoy mismo: dominios, marca y usuario
1. **Dominio:** `tecubrimos.com` está registrado en IONOS (9-12-2026). Recomendado: registra también `tecubrimos.es` para proteger la marca y redirígelo a `https://tecubrimos.com` desde IONOS (el .es exige nombre o razón social y NIF reales del titular).
2. **Marca:** busca «Te Cubrimos» en el Localizador de marcas de la OEPM y en TMview y, si no hay nada parecido en seguros, solicítala en la OEPM para la **clase 36** (seguros). Este sistema solo ha comprobado los dominios, no las marcas registradas.
3. **Instagram:** la cuenta es **@tecubrimosseguros**. Si algún día cambias el usuario, cámbialo también en `config/brand.yaml → marca.instagram_usuario`.

### 1. Cuenta de Instagram
1. La cuenta es **@tecubrimosseguros**: pásala a **cuenta profesional → Empresa** (Configuración → Tipo de cuenta y herramientas). Debe ser **pública**.
2. Foto de perfil: `brand/avatar-instagram.png`.
3. Biografía (está en `config/brand.yaml → marca.bio_instagram`).
4. Enlace de la bio: el que muestra `python -m tecubrimos check` (tecubrimos.com con `utm_campaign=bio`).

### 2. Repositorio en GitHub
1. Crea un repositorio nuevo (por ejemplo `tecubrimos-autopilot`) y sube esta carpeta tal cual (en la web de GitHub: *Add file → Upload files*).
   - **Público** = Actions y Pages gratis e ilimitados. El repositorio no contiene ningún secreto (los tokens van aparte, cifrados).
   - **Privado** = GitHub Pages necesita un plan de pago (GitHub Pro o Team).
2. La web se publica en la rama **`gh-pages`**, que crea el flujo **Web y piezas**. Si GitHub no activa Pages solo al ver esa rama, ve a *Settings → Pages → Build and deployment → Source:* **Deploy from a branch** → `gh-pages` / `(root)` → *Save*.
3. Dominio propio:
   - En GitHub no hay que escribir nada: la web lleva un archivo `CNAME` con el dominio de `marca.web` (`tecubrimos.com`), y Pages lo configura solo. Recomendado: verifica el dominio en *tu foto → Settings → Pages → Add a domain* para evitar que otro lo use.
   - En IONOS (*Dominios y SSL → tecubrimos.com → DNS*), ya hecho el 9-12-2026: sin registros **A**/**AAAA** de IONOS en `@`, cuatro registros **A** para `@` → `185.199.108.153`, `185.199.109.153`, `185.199.110.153` y `185.199.111.153`, y un **CNAME** `www` → `sebastiaperellocoll.github.io`.
   - Cuando GitHub lo permita (el certificado tarda entre unos minutos y 24 h), marca **Enforce HTTPS** en *Settings → Pages*.
4. *(Opcional)* Variable `PUBLIC_BASE_URL`: no hace falta crearla, porque el sistema usa `marca.web` de `config/brand.yaml` (`https://tecubrimos.com`). Créala solo si las piezas tienen que servirse desde otra dirección; por ejemplo, `https://TU-USUARIO.github.io/tecubrimos-autopilot` mientras el dominio no esté listo.
5. Ve a *Actions*, abre **Web y piezas (GitHub Pages)** y pulsa *Run workflow*. En 3-5 minutos tendrás la web y las 60 piezas publicadas en esa URL.

### 3. Conectar Instagram (app de Meta)
1. Entra en [developers.facebook.com](https://developers.facebook.com) con la cuenta de Facebook que gestiona el negocio → *Mis apps → Crear app* → caso de uso **«Administrar mensajes y contenido en Instagram»** (*Manage messaging & content on Instagram*).
2. En el caso de uso, abre **API setup with Instagram login** → *Generate access tokens* → **Add account** → inicia sesión con @tecubrimosseguros y acepta.
3. Pulsa **Generate token** junto a la cuenta y copia el token (dura 60 días; el sistema lo renueva solo, ver paso 5).
4. En GitHub, *Settings → Secrets and variables → Actions → Secrets*, crea **`IG_ACCESS_TOKEN`** con ese token. Es el **único secreto** que hace falta: el ID de la cuenta se saca del propio token.
5. *Actions →* **Comprobar cuenta de Instagram** *→ Run workflow* para confirmar que todo está en verde.

> Si tu app muestra **«API de Instagram (inicio de sesión unificado)»** (Unified Login), el token que genera empieza por `EAA`, es de usuario del sistema y **no caduca**: pégalo igual en `IG_ACCESS_TOKEN`. El sistema lo detecta, usa `graph.facebook.com` y busca solo la cuenta @tecubrimosseguros. Antes de generarlo, la cuenta tiene que tener el rol de **evaluador de Instagram** (*Roles*) y aceptar la invitación en instagram.com → Configuración → Permisos de sitios web → Apps y sitios web → Invitaciones de evaluador.
> Mientras la app solo publique en tu propia cuenta (que tiene rol en la app), no necesitas pasar la revisión de Meta.
> Si prefieres *Facebook Login* (token de usuario del sistema que no caduca), pon `instagram.api_host: graph.facebook.com` en `config/brand.yaml`.

### 4. Primera publicación
1. *Actions →* **Publicar en Instagram** *→ Run workflow* con **Solo simular** marcado: verás el texto que se publicaría.
2. Repite sin simular y con la pieza `hola-somos-tecubrimos` para estrenar la cuenta.
3. Desde ese momento publica solo, según `config/schedule.yaml`.

### 5. Renovación del token (automática, no tienes que hacer nada)
El flujo **Renovar token de Instagram** renueva el token los días 1, 11 y 21 de cada mes y guarda el nuevo **cifrado** en `state/ig-token.enc`. La clave sale del secreto `IG_ACCESS_TOKEN`, que solo está en GitHub, así que el archivo no sirve de nada a nadie más aunque el repositorio sea público. Si algún día generas un token nuevo y lo pegas en el secreto, el sistema pasa a usar ese.

### 6. Redactor con IA (opcional)
1. Crea el secreto **`ANTHROPIC_API_KEY`** y la variable **`TECUBRIMOS_IA_ACTIVO`** = `true`.
2. Activa *Settings → Actions → General →* **Allow GitHub Actions to create and approve pull requests**.
3. Cada día 20, Claude propondrá 12 piezas nuevas en un *Pull Request*. Revísalas y pulsa **Merge**: se diseñan y entran en la cola solas.

---

## ⚠ Antes de lanzar: revisa estas líneas de `config/brand.yaml`

| Campo | Por qué |
|---|---|
| `portal.salud / vida / decesos / cita / general` | **Pon la URL exacta de tu portal de cotización y emisión.** Ahora apuntan a las páginas de producto de servibroker.es como respaldo. |
| `marca.web` | Dominio donde vive la web de enlace (`https://tecubrimos.com`). |
| `marca.instagram_usuario` | `tecubrimosseguros`. |
| `empresa.whatsapp_e164` | Si tienes WhatsApp Business, el botón aparece solo. |
| `empresa.clave_registro` | Ya está (IBS050MA, consulta pública RADAR-IB). Si cambia, el sistema no publica sin ella. |

Para **medir ventas**: en la analítica de tu portal filtra por `utm_source=instagram` (visitas desde la bio) y `utm_campaign=tecubrimos_salud / tecubrimos_vida / tecubrimos_decesos`.

---

## Uso diario

Todo se puede hacer desde la web de GitHub (lápiz ✏️ sobre el archivo → *Commit changes*). Al guardar, las piezas se regeneran solas.

**Añadir una publicación:** copia una existente en `content/posts.yaml`, cámbiale el `id` y los textos. Formato rápido:

```yaml
- id: mi-nueva-pieza                 # único, en minúsculas y con guiones
  titulo: "Nota interna"
  producto: salud                    # salud | vida | decesos | baja | marca
  formato: carrusel                  # imagen | carrusel | reel
  hashtags: autonomos                # opcional: tema de hashtags (ver content/hashtags.yaml)
  compartir: "Envíaselo a…"          # opcional: línea 📩 para que la reenvíen por mensaje
  cta: "Bases y más información"     # opcional: cambia el «Calcula tu precio» del texto
  musica: "piano"                    # opcional, solo reels: otra búsqueda de música, o false
  historia: {enlace: hipoteca}       # opcional, solo reels: otro enlace corto en la historia, o false
  borrador: true                     # opcional: se prepara, pero no se programa hasta quitarlo
  desde: "04-01"                     # opcional: ventana de fechas (MM-DD se repite cada año)
  hasta: "06-30"
  fuentes: ["Fuente del dato"]       # si das cifras
  diapositivas:
    - plantilla: portada
      titulo: "Un título con *palabra destacada*"
    - plantilla: lista
      titulo: "Tres ideas"
      puntos: ["Uno", "Dos", "Tres"]
    - plantilla: cta
      titulo: "¿Hablamos?"
      boton: "Calcula tu seguro de salud"
  texto:
    gancho: "Primera línea del texto (lo que se ve sin pulsar «más»)"
    cuerpo: |
      El resto del texto. El enlace, el teléfono, los hashtags y el pie legal se añaden solos.
```

| Plantilla | Campos |
|---|---|
| `portada` | etiqueta, titulo, subtitulo |
| `dato` | etiqueta, cifra, unidad, texto, fuente |
| `lista` | etiqueta, titulo, puntos (máx. 6), numerada (true/false), nota, fuente |
| `mito` | etiqueta, mito, realidad |
| `frase` | frase, firma |
| `compara` | etiqueta, titulo, izquierda {titulo, puntos}, derecha {titulo, puntos}, nota |
| `texto` | etiqueta, titulo, cuerpo, fuente |
| `cta` | etiqueta, titulo, texto, boton, pista |
| `felicitacion` | etiqueta, titulo, texto, firma (por defecto «El equipo de Te Cubrimos»), motivo (estrellas, corazones, confeti, flores) |

Todas admiten `fondo: claro | arena | suave | oscuro | color`. En los textos, `*así*` destaca en cursiva y color, y `**así**` en negrita. Si un texto es demasiado largo, la letra se reduce sola; si aun así no cabe, el flujo avisa.

**Reels con vídeo real de fondo:** en cualquier diapositiva de un reel, añade `clip: <nombre>` con un vídeo de `content/clips.yaml` (familias, firmas, calculadora, consulta médica, reloj de arena…). El vídeo se recorta a 9:16, se le da el color de marca (negros tinta, blancos crema) y encima van el logo, la etiqueta del producto y el texto en crema y ocre sobre un degradado de tinta. Las diapositivas sin `clip` (datos, cierre) siguen siendo gráficas, así que la pieza sigue siendo reconocible. Los vídeos son de [Pexels](https://www.pexels.com/license/) (uso comercial gratuito); al añadir uno nuevo, apunta su id, autor y enlace, y respeta sus reglas: nada de personas reconocibles en situación negativa o enfermas, nada que parezca que recomiendan la marca y nada de logotipos de otras marcas. Si un vídeo no se puede descargar, esa diapositiva sale con el fondo de marca y la publicación no se para. Todos los reels llevan al menos un vídeo, y cada diapositiva dura lo que se tarda en leerla (unos 3 a 8 segundos). En cada ejecución de *Web y piezas* queda un **muestrario** de todos los clips (tecubrimos.com/media/_clips/muestrario.jpg, y en *Actions → la ejecución → Artifacts → muestrario-clips*) para elegir de un vistazo. Si un día queréis grabar vídeos propios de la oficina o el equipo, se añaden igual al catálogo.

**Para llegar a más gente:** Instagram reparte cada pieza sobre todo según el tiempo de visionado, los «me gusta» y las veces que se reenvía por mensaje. Por eso la mitad de las publicaciones son reels (martes y jueves 20:30, sábado 11:00), los reels llevan música autorizada de Instagram (`config/brand.yaml → instagram.musica_reels`; si algo falla, salen sin música) y las piezas más útiles terminan con una línea `compartir`. Los hashtags (máximo 5) sirven para que Instagram entienda el tema y para su buscador: usa el tema más concreto de `content/hashtags.yaml`. Para ver qué música se pondría: *Actions → Comprobar cuenta de Instagram*.

**Historias con enlace al tarificador:** cada reel se sube también a historias justo después de publicarse. La historia es el mismo reel con el **enlace corto** de su producto escrito arriba en todas las pantallas y en el botón del cierre, que dura un poco más para que dé tiempo a apuntarlo: `tecubrimos.com/salud`, `/vida` y `/decesos` llevan al tarificador de servibroker.es de cada producto (con UTM `utm_medium=historia` para ver lo que traen), `/baja` al formulario del seguro de baja laboral, `/precio` al formulario «Pide tu precio» (reels de marca) y `/hipoteca` a la calculadora (los reels que la anuncian). Debajo del botón pone «Escríbelo en el navegador o respóndenos «SALUD»»: quien responde a la historia te escribe por mensaje directo, y ahí el enlace sí se puede tocar. La API de Instagram no deja a ninguna aplicación poner la **pegatina de enlace** en las historias (Meta lo dice en su documentación), por eso el enlace va escrito. Si quieres la pegatina en alguna, súbela tú desde el móvil (el vídeo está en `tecubrimos.com/media/<id>/historia.mp4`). Si la subida de la historia falla, el reel no se toca y se reintenta en las siguientes ejecuciones durante 6 horas. Se configura en `config/brand.yaml → historias` y `enlaces_cortos`.

**Comenta PRECIO → enlace por mensaje:** en Instagram los enlaces de las publicaciones y los reels no se pueden tocar (solo pagando Meta One Advanced, unos 50 $ al mes por 4 publicaciones y 4 reels, y poniéndolos a mano desde la app; la API de publicación no tiene esa opción). En los mensajes directos, sí. Por eso el flujo **Contestar comentarios** revisa cada 15 minutos los comentarios de las publicaciones de los últimos 7 días y, a quien escribe *precio*, *info*, *enlace*… (`config/brand.yaml → comentarios`), le manda por mensaje el enlace directo al tarificador del producto de esa publicación (con `utm_medium=mensaje`) y le contesta en público «¡Te lo hemos mandado por mensaje!». Instagram deja un mensaje por comentario y en los 7 días siguientes. Lo atendido queda en `state/comentarios.json`. La línea «💬 Comenta PRECIO…» solo sale en los textos cuando está comprobado que funciona: el token necesita los permisos `instagram_manage_comments` e `instagram_manage_messages` (**Comprobar cuenta de Instagram** dice si los tiene), y en la app de Instagram tiene que estar activado *Mensajes y respuestas a historias → Herramientas conectadas → Permitir el acceso a los mensajes*.

**Felicitaciones de las fiestas:** el día de cada fiesta señalada sale una felicitación para clientes, seguidores y quienes aún no os conocen: Año Nuevo (1 de enero, 12:30), Noche de Reyes (5 de enero), San Valentín (14 de febrero), Día del Padre (19 de marzo), Semana Santa (Jueves Santo), Día de la Madre (primer domingo de mayo), Día de los Abuelos (26 de julio) y Navidad (25 de diciembre, 11:00); las demás, a las 12:00. Es un reel corto con vídeo real, música de fiesta y un cierre con adorno (estrellas, corazones, confeti o flores), y se sube también a historias tal cual, **sin enlace ni llamada a la acción**: no vende nada. Ese día no sale ninguna otra pieza (la cola sigue al día siguiente, sin perder ninguna). Se repite cada año sola: las fechas que cambian (Pascua, Día de la Madre) se calculan, `{año}` se cambia por el año y los vídeos quedan hechos con meses de antelación. Todo está en `content/felicitaciones.yaml`: cambiar textos, vídeos u hora; añadir una fiesta (copia una y cambia `clave`, `nombre` y `fecha`); `activa: false` para dejar de felicitar una; `por_año: {2027: {hora: "13:00"}}` o `{2027: false}` para cambiar o saltar un año concreto. Los días de `pausas` tampoco sale la felicitación (útil en caso de luto). El mismo mecanismo vale para cualquier pieza de `posts.yaml` con día y hora fijos: `fecha: "2027-03-01"` y `hora: "10:00"`.

**Pausar todo** (luto, crisis, vacaciones): `config/schedule.yaml → pausa_total: true`.
**Ritmo:** se alternan estática y vídeo: imagen o carrusel lunes, miércoles y viernes a las 13:30; reel con vídeo real martes y jueves a las 20:30 y sábados a las 11:00. Si un festivo de `pausas` cae en medio, ese día no sale nada y pueden coincidir dos del mismo tipo seguidas.
**Cambiar horarios o festivos:** `config/schedule.yaml`.
**Cada mes:** el día 18, una tarea programada de Claude mira con `preview` si la cola cubre el mes siguiente; si no, escribe piezas nuevas de cada tipo (los reels, con vídeo de Pexels), las valida con `check` y las pruebas, las sube y revisa cómo han quedado en la web.
**Publicar algo ya:** *Actions → Publicar en Instagram → Run workflow* con el id de la pieza.
**Ver qué ha salido:** `state/published.json` (con el enlace de cada publicación).

---

## Páginas de producto y formulario «Pide tu precio»

La web tiene una página por producto, pensada para salir en Google y para captar peticiones de precio:
**tecubrimos.com/seguro-de-salud/**, **/seguro-de-vida/**, **/seguro-de-decesos/** y **/seguro-de-baja-laboral/**, más **/presupuesto/** (el formulario solo, sin indexar). Su texto está en `content/productos/*.md` (cabecera con título, descripción, puntos, preguntas frecuentes y fuentes; el formato está en `src/tecubrimos/productos.py`).

Cada página tiene arriba el botón **«Calcula tu precio online»**, que lleva al tarificador de servibroker.es de ese producto (`portal` en `config/brand.yaml`, con UTM para saber que viene de Te Cubrimos), el botón de WhatsApp y la lista de aseguradoras (`empresa.aseguradoras`). Debajo va el formulario «¿Prefieres que te llamemos?» (nombre, teléfono, edad, código postal, personas o capital, cuándo llamar, consentimiento de protección de datos), para quien no quiere rellenar el tarificador.

**A dónde llegan las solicitudes** (`config/brand.yaml`):

| Configuración | Qué pasa al enviar |
|---|---|
| `formulario.endpoint` con la dirección de un servicio de formularios (por ejemplo, Formspree) o de tu CRM | La solicitud se envía sola y el cliente ve «¡Gracias!». Pon también `formulario.proveedor` para el aviso de protección de datos. |
| Sin `endpoint`, con `empresa.whatsapp_e164` (como está ahora: 971 88 11 59) | Se abre WhatsApp con los datos escritos, dirigido a ese número; también puede elegir enviarlo por email. |
| Sin `endpoint` ni WhatsApp | Se abre el correo del cliente con los datos escritos, dirigido a `formulario.email`. |

**Seguro de baja laboral (ILT):** **tecubrimos.com/seguro-de-baja-laboral/**, sobre todo para autónomos (producto `baja` en `config/brand.yaml`, color azul). servibroker.es no tiene tarificador de este seguro, así que todos sus botones llevan a su formulario, que pide además la profesión y cuánto querría cobrar por día de baja (también en «Pide tu precio», que tiene la opción «Baja laboral»). Sale en la portada con un aviso bajo las tarjetas (`portada:` en su archivo), en el menú en pantallas anchas, en el pie y en las ofertas de enero. En Instagram tiene su color y su pastilla «Baja laboral», y su enlace corto es tecubrimos.com/baja.

**Páginas para casos concretos:** además de la principal de cada producto, hay páginas para búsquedas concretas (`/seguro-de-salud-autonomos/`, `/seguro-de-salud-empresas/`, `/seguro-de-vida-hipoteca/`). Son archivos de `content/productos/` con `principal: false` y `caso: "Para autónomos"`; la página principal las enlaza sola en «Según tu caso». La página de la correduría y sus oficinas está en `content/paginas/`.

**Calculadora de la bonificación de la hipoteca:** **tecubrimos.com/calculadora-bonificacion-hipoteca/**. El cliente pone el capital pendiente, las mensualidades que le quedan (o lo que paga al mes), el tipo de interés que paga y, para cada seguro que tiene con el banco, lo que le cuesta, cuánto le bonifica (por ejemplo 0,20 %; «20» se entiende como 0,20 %) y nuestro precio. Al cambiar un seguro, el tipo sube su bonificación; la página prueba todas las combinaciones y le dice cuál le sale mejor (cambiarlo todo, solo algunos seguros o seguir con el banco), cuánto ahorra o le costaría al mes, al año y hasta acabar la hipoteca, y, seguro a seguro, el precio máximo con el que le compensaría cambiar. Un seguro sin nuestro precio se queda en el banco con su bonificación. La cuenta se hace en el navegador; el cliente puede mandárnosla por WhatsApp, pedir que le llamemos (el formulario lleva el cálculo) o compartir un enlace con los números ya puestos, que también sirve para mandarle al cliente su cálculo con nuestro precio. El texto y las preguntas frecuentes están en `content/herramientas/calculadora-bonificacion-hipoteca.md`; la página, en `site/calculadora-hipoteca.html.j2` y `site/assets/calculadora-hipoteca.js`. Se enlaza desde la portada, el pie, la página del seguro de vida para la hipoteca y el artículo sobre el seguro del banco.

**Ofertas de la portada:** `content/ofertas.yaml`. Son las mismas que anuncian los reels (promociones de temporada, revisión gratis, calculadora) y salen justo debajo de la cabecera, que es adonde llega la gente desde la bio de Instagram. Cada una puede llevar `desde`/`hasta` y desaparece sola al acabar. Solo ofertas reales: las de una aseguradora, con sus bases a mano.

**Plan SEO:** `content/seo/plan.md` dice qué búsqueda trabaja cada página, los temas pendientes por prioridad y la temporada de cada mes. La tarea mensual de artículos lo sigue.

**Google Search Console:** tecubrimos.com está verificada por DNS desde el 10/12/2026 (el registro de Google está en el DNS del dominio en IONOS: no lo borres) y el sitemap ya está enviado. `seo.google_site_verification` solo hace falta si quieres añadir la etiqueta HTML como método de reserva. En Bing Webmaster Tools, la web se puede importar desde Search Console.

---

## Noticias y guías de la web (SEO)

La web tiene una sección **tecubrimos.com/noticias** con noticias y guías sobre seguros de salud, vida y decesos. Cada artículo es un archivo en `content/articulos/` cuyo nombre empieza por la fecha en que debe publicarse:

```
content/articulos/2027-01-15-tramites-fallecimiento-familiar.md   →   tecubrimos.com/noticias/tramites-fallecimiento-familiar/
```

```markdown
---
titulo: "Qué hacer cuando fallece un familiar: los trámites paso a paso"   # máx. 90 caracteres
fecha: 2027-01-15            # antes de esta fecha no aparece en la web
categoria: decesos           # salud | vida | decesos | general
tipo: guia                   # guia | noticia
descripcion: "Entre 70 y 170 caracteres: es el texto que enseña Google."
fuentes:                     # obligatorio: al menos una, con enlace https
  - nombre: "Ministerio de Justicia: certificado de últimas voluntades"
    url: "https://www.mjusticia.gob.es/..."
---
Texto en Markdown: ## subtítulos, listas, tablas, **negritas** y [enlaces](/noticias/otro-articulo/).
```

- **Programar:** pon una fecha futura. La web se regenera **cada mañana** (flujo «Web y piezas») y el artículo aparece solo ese día, con su imagen para compartir, en el sitemap y en el RSS.
- **Comprobaciones automáticas:** si falta una fuente, la descripción no tiene la longitud correcta, el texto tiene menos de 250 palabras o un enlace interno apunta a un artículo que no existe o que se publica más tarde, «Validar contenidos» falla y la web no se toca.
- **Cada artículo lleva** un recuadro con botón al portal del producto (con UTM `utm_source=tecubrimos`, `utm_medium=web`, `utm_content=noticia-…`; la portada usa `utm_content=landing`), el teléfono, sus fuentes y el aviso legal.
- **Google:** el mapa del sitio está en `tecubrimos.com/sitemap.xml` y ya está enviado en Google Search Console; Google lo vuelve a leer por su cuenta, así que los artículos nuevos no necesitan ningún paso.

---

## Cumplimiento normativo

Lo que el sistema ya hace:
- Cada imagen lleva **«Servibroker Perelló, Correduría de Seguros · Reg. IBS050MA»** y cada texto termina con la identificación completa de la correduría, su inscripción en el registro de distribuidores de las Illes Balears y la advertencia de información no vinculante.
- **No publica** si falta la clave de registro.
- Con un nombre como «Te Cubrimos», ese pie es lo que deja claro que sois una **correduría** (comparáis aseguradoras), no la aseguradora. El redactor con IA tiene prohibido decir o insinuar que Te Cubrimos paga siniestros o asume el riesgo.
- Las cifras llevan su **fuente** en la imagen y en el texto; el redactor con IA solo puede usar los datos de `content/datos.yaml`, y sus piezas pasan por revisión humana antes de entrar en la cola.
- La web de enlace no usa cookies ni recoge datos: el formulario y la contratación están en tu portal.

Lo que tenéis que vigilar vosotros:
- **Ámbito de la inscripción.** Servibroker Perelló figura en el registro autonómico (RADAR-IB) con **ámbito Illes Balears**. Para vender a clientes de fuera de Baleares de forma habitual hay que trasladar la inscripción al registro estatal de la DGSFP. Hasta entonces, segmenta los anuncios a Baleares y mantén el mensaje local (ya está así en todos los textos).
- Revisa `content/datos.yaml` cada 6 meses (las cifras de listas de espera y fiscalidad cambian).
- Si algún día publicáis fotos o vídeos generados con IA, activa `instagram.marcar_contenido_ia`.
- Este sistema no sustituye el asesoramiento de vuestro responsable de cumplimiento o del Col·legi de Mediadors.

---

## Comandos (en tu ordenador, opcional)

```bash
pip install -r requirements.txt && python -m playwright install chromium
export PYTHONPATH=src
python -m tecubrimos check                         # valida todo
python -m tecubrimos clips --todos                 # descarga los vídeos de fondo de los reels
python -m tecubrimos build                         # genera dist/ (web + piezas + reels)
python -m tecubrimos preview --start 2026-12-14    # cuadrícula del perfil + calendario.csv en build/
python -m tecubrimos caption hipoteca-seguro-banco # ver el texto de una pieza
python -m tecubrimos publish-due --dry-run         # simular la franja actual
python -m pytest -q                                # pruebas
```

## Solución de problemas

| Mensaje | Qué hacer |
|---|---|
| *El token de acceso ha caducado* | Genera otro (paso 3) y pégalo en el secreto `IG_ACCESS_TOKEN`. Solo pasa si el flujo de renovación estuvo parado más de 60 días. |
| *Instagram no podrá descargar estos archivos* | La web no está desplegada o `PUBLIC_BASE_URL` está mal. Ejecuta **Web y piezas** y revisa la variable. |
| *Falta empresa.clave_registro* | Rellénala en `config/brand.yaml`. |
| *no hay ninguna franja abierta* | Normal: el flujo se ejecuta cada 30 min y solo publica en las franjas. |
| *espero para publicar a su hora* | Normal: GitHub no lanza el flujo con puntualidad (a veces cada 2 horas), así que, si llega hasta 140 minutos antes de una franja, espera a su hora exacta. Si llega tarde, publica mientras la franja siga abierta (3 horas). |
| Una pieza falla 3 veces | Se aparta automáticamente y sigue la siguiente; mira el error en `state/published.json → failures`. |
| *Al token le faltan permisos para contestar comentarios* | Genera un token nuevo en la app de Meta con `instagram_manage_comments` e `instagram_manage_messages` y pégalo en el secreto `IG_ACCESS_TOKEN`. Hasta entonces, los textos no invitan a comentar PRECIO. |
| *la historia de «…» no se pudo subir* | El reel ya está publicado; la historia se reintenta sola (3 veces en 6 horas). Instagram solo deja publicar historias por la API a las cuentas de tipo **Empresa** (no Creador). El error queda en `failures` con el id terminado en `#historia`. |
