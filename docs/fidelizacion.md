# Fidelización: canje de puntos de secretarias

Prescript es **solo el cliente** de la secretaria (rol `SECRETARY`). Los puntos, el catálogo, las solicitudes y las
entregas viven en Interactive Core (IC); el saldo real sigue en CRM2 y IC solo lo lee. Prescript no guarda nada de
fidelización: su backend reenvía cada pedido a la API de servicio de IC con una llave propia.

Diseño completo (roles, estados, flujos, pantallas de IC): carpeta `Secretarias/fidelizacion-prescript-ic/`, fuera
de este repo (documentos 02 §2.3, 06 §6.1 y 07 §7.2 y §7.5).

## Piezas

| Pieza | Dónde |
|---|---|
| Cliente HTTP hacia IC | `api/services/loyalty/` |
| Vistas y rutas | `api/views/loyalty_views.py`, `api/routes/loyalty.py` |
| Pruebas | `api/test_loyalty.py` y las rutas en `api/test_routes.py` |
| Pantallas | `prescript_frontend/src/modules/loyalty/` (ver [Pantallas](#pantallas)) |

## Configuración

| Variable | Uso |
|---|---|
| `INTERACTIVE_CORE_LOYALTY_API_URL` | Base de la API de servicio de IC, p. ej. `http://localhost:8000/api/v1/loyalty/portal` |
| `INTERACTIVE_CORE_LOYALTY_SERVICE_KEY` | Llave de servicio. Viaja en `X-Prescript-Service-Key`; nunca llega al navegador ni a los logs |
| `INTERACTIVE_CORE_LOYALTY_TIMEOUT` | Segundos de espera por pedido (10 por defecto) |

Sin URL configurada, todas las rutas responden 503 "El canje de puntos no está disponible". No se reutiliza
`INTERACTIVE_CORE_API_TOKEN`: esa llave sirve para otra API y otro permiso.

## Quién puede usarlo

- Usuario con rol `SECRETARY` y `secretary_portal_profile` activo, de origen `interactive_core` y con
  `secretaria_interactivecore_id`. Si no cumple, 403 sin llamar a IC. Las secretarias externas no participan.
- `<sid>` (el id de la secretaria en IC) sale **siempre** del perfil. El navegador nunca lo manda; si lo manda, se ignora.
- El país es el del perfil de la secretaria (`country.code`). Se agrega como `country` en las rutas de catálogo.

## Rutas

Prefijo `/api/v1/loyalty/` en Prescript. Cada una llama a la ruta de IC indicada, bajo
`INTERACTIVE_CORE_LOYALTY_API_URL`.

| Método | Prescript | IC | Notas |
|---|---|---|---|
| GET | `summary` | `secretaries/<sid>/summary` | |
| POST | `sync` | `secretaries/<sid>/sync` | 429 si no pasó la espera |
| GET | `movements` | `secretaries/<sid>/movements` | Filtros `from`, `to`, `type`, `page` |
| GET | `doctors` | `secretaries/<sid>/doctors` | |
| GET | `regions` | `regions?country=` | |
| PUT | `region` | `secretaries/<sid>/region` | `{region_id}`. Solo la primera vez: si ya tiene región, 409 "Tu región solo la puede cambiar tu coordinadora." |
| GET | `home` | `home?country=` | |
| GET | `categories` | `categories?country=` | |
| GET | `rewards` | `secretaries/<sid>/rewards?country=` | Filtros `category`, `q`, `min_points`, `max_points`, `affordable`, `page`. Va por secretaria porque `affordable` ("solo lo que me alcanza") compara contra su proyectado |
| GET | `rewards/<id>` | `reward/<id>` | |
| POST | `cart/validate` | `secretaries/<sid>/cart/validate` | |
| GET | `requests` | `secretaries/<sid>/requests` | Filtros `status`, `page` |
| POST | `requests` | `secretaries/<sid>/requests` | Reenvía el encabezado `Idempotency-Key` (obligatorio: 400 si falta) |
| GET | `requests/<id>` | `secretaries/<sid>/request/<id>` | |
| POST | `requests/<id>/cancel` | `secretaries/<sid>/request/<id>/cancel` | |
| POST | `requests/<id>/confirmation` | `secretaries/<sid>/request/<id>/confirmation` | |
| GET y POST | `confirm/<token>` | `confirmations/<token>` | **Pública**, sin sesión y con throttle propio (`loyalty_confirm`, 30/h) |

Solo se reenvían los parámetros de la tabla; el resto se descarta.

## Errores

| IC responde | Prescript devuelve |
|---|---|
| 2xx | El mismo código y cuerpo |
| 400, 404, 409, 410, 422, 429 | El mismo código y cuerpo (`detail` o errores por campo) |
| 401 o 403 (llave mala o vencida) | 503 "El canje de puntos no está disponible" y un log de error, sin el cuerpo |
| 5xx, timeout o sin conexión | 503 "Interactive Core no responde. Intente más tarde." |

## Contrato de respuestas

Lo cumple IC; Prescript lo reenvía igual. Los montos son decimales como texto con dos decimales (`"1000.00"`), como
los serializa DRF. Las fechas van en ISO 8601 con zona. Las listas paginadas tienen la forma de DRF: `count`, `next`,
`previous` y `results`.

**`summary`**

```json
{
  "program_enabled": true,
  "source_mode": "direct",
  "points": {"real": "1000.00", "old_reserved": "0.00", "committed": "800.00", "projected": "200.00"},
  "last_synced_at": "2026-11-24T08:30:00-06:00",
  "can_sync": true,
  "sync_available_at": null,
  "can_redeem": true,
  "blocked_reason": null,
  "region": {"id": 3, "name": "Centro"},
  "suggested_region": {"id": 3, "name": "Centro"},
  "open_requests": 1,
  "max_open_requests": 3,
  "committed_requests": [{"id": 55, "number": "FID-HN-000055", "status": "assigned", "points_total": "800.00"}],
  "pending_confirmations": [{"request_id": 55, "number": "FID-HN-000055", "delivered_at": "2026-11-20T10:00:00-06:00"}]
}
```

- `committed_requests`: las solicitudes cuyos puntos siguen comprometidos (su suma es `points.committed`).
- `pending_confirmations`: las entregadas que ya deben preguntarse en pantalla (IC aplica el plazo
  `confirmation_portal_prompt_after_days`).

- `source_mode`: `direct` o `excel`. En `excel` no se muestra el botón de actualizar; `last_synced_at` es la fecha del archivo.
- `blocked_reason`: `null`, `program_disabled`, `no_crm2_secretary` (ninguna ficha CRM2 asignada), `no_region`,
  `account_blocked` o `max_open_requests`.

**Premio** (en `home`, `rewards` y `rewards/<id>`)

```json
{
  "id": 10, "name": "Loción", "points": "800.00", "promo_points": null,
  "image_url": "https://…/locion.jpg", "category": {"id": 2, "name": "Cuidado personal"},
  "is_new": true, "available": 12, "max_per_request": 2
}
```

`rewards/<id>` agrega `description`, `images` (`[{"url", "is_main"}]`) y `attributes` (`[{"id", "name", "values": ["S", "M"]}]`).
El precio vigente es `promo_points` si no es nulo; si no, `points`.

**`home`**: `{"banners": [{"id", "title", "image_url", "link_type", "link_id"}], "carousels": [{"id", "title", "kind", "rewards": [premio]}], "categories": [{"id", "name"}]}`.
`link_type`: `reward`, `category`, `promotion` o `none`.

**`cart/validate`** recibe `{"items": [{"reward_id", "quantity", "attributes": {"Talla": "M"}}]}` y devuelve:

```json
{
  "items": [{"reward_id": 10, "name": "Loción", "points_unit": "800.00", "quantity": 1, "points_total": "800.00", "error": null}],
  "points_total": "800.00",
  "projected_after": "200.00",
  "can_confirm": true,
  "errors": []
}
```

**`requests` (POST)** recibe `{"items": [...como en cart/validate], "delivery_doctor_id": 7, "notes": ""}` y devuelve
201 con el detalle. 422 si no alcanza el proyectado, no hay existencias o no tiene región.

**Solicitud** (detalle; la lista trae `id`, `number`, `kind`, `status`, `created_at`, `points_total`, `items_count`)

```json
{
  "id": 55, "number": "FID-HN-000055", "kind": "redemption", "status": "assigned",
  "created_at": "2026-11-18T09:00:00-06:00", "points_total": "800.00", "notes": "",
  "delivery_doctor": {"id": 7, "name": "Dra. Ana López"}, "visitor_name": "Carlos Ruiz",
  "items": [{"reward_name": "Loción", "attributes": {}, "points_unit": "800.00", "quantity_requested": 1, "quantity_included": 1, "points_total": "800.00"}],
  "events": [{"status": "requested", "at": "2026-11-18T09:00:00-06:00", "comment": null}],
  "can_cancel": false, "can_confirm": false, "confirmation": null
}
```

- `kind`: `redemption` (canje) o `gift` (regalo de Fidelización, sin puntos).
- `status`: `pending_approval`, `requested`, `prepared`, `assigned`, `delivered`, `closed`, `incident`, `cancelled`.
  Las etiquetas visibles las pone el frontend (`src/modules/loyalty/loyaltyUtils.js`).
- `confirmation`: `{"received": "yes|no|partial", "rating": 1-5, "comment", "answered_at"}` o `null`.

**`requests/<id>/confirmation`** recibe `{"received": "yes|no|partial", "rating": 1-5 o null, "comment": ""}`.

**`movements`**: lista paginada de `{"id", "occurred_at", "concept", "business_line", "order", "amount"}`. `amount`
positivo entra y negativo sale. Filtros: `from` y `to` (`AAAA-MM-DD`) y `type` (`in` entradas, `out` salidas).

**`confirm/<token>`**: GET devuelve `{"number", "delivered_at", "items": ["Loción"], "answered": false}` sin datos
personales; POST recibe lo mismo que `requests/<id>/confirmation`. Token usado o vencido: 410.

## Pantallas

Módulo `prescript_frontend/src/modules/loyalty/`. Solo el rol `SECRETARY` ve el menú **Canje de puntos**
(`routeAccess.canje` en `src/config/accessConfig.js`).

| Ruta | Archivo (`pages/`) | Qué hace |
|---|---|---|
| `/app/canje` | `LoyaltyHome` | Banners, carruseles configurados en IC y accesos a categorías |
| `/app/canje/catalogo` | `RewardCatalog` | Búsqueda, categoría (`?categoria=`), "Solo lo que me alcanza" y paginación |
| `/app/canje/premio/:rewardId` | `RewardDetail` | Imágenes, atributos (talla, color), cantidad y agregar al carrito |
| `/app/canje/carrito` | `LoyaltyCart` | Valida con IC en cada cambio, elige consultorio y confirma con `Idempotency-Key` |
| `/app/canje/solicitudes` | `MyRequests` | Lista con filtro por estado |
| `/app/canje/solicitudes/:requestId` | `RequestDetail` | Ítems, historial, cancelar (si `can_cancel`) y confirmar la recepción (si `can_confirm`) |
| `/app/canje/estado-de-cuenta` | `AccountStatement` | Movimientos de CRM2 por fechas y tipo, y las solicitudes con puntos comprometidos |
| `/confirmar-entrega/:token` (pública) | `PublicConfirmation` | La confirmación del enlace del correo, sin iniciar sesión |

Piezas compartidas:

| Archivo | Para qué |
|---|---|
| `components/LoyaltySection.jsx` | Marco de la sección: lee `summary` una vez, muestra los puntos, el aviso de bloqueo, la región y las pestañas, y pasa `{summary, reloadSummary, cart, locale}` por `<Outlet context>` |
| `components/PendingConfirmationModal.jsx` | Lo monta `DashboardLayout` para las secretarias: pregunta por la primera entrega de `pending_confirmations`. "Recordarme después" la oculta hasta cerrar el navegador |
| `components/RegionModal.jsx` | La secretaria elige su región **una sola vez**: se abre sola si no tiene y "Más tarde" la deja en paz durante la sesión. Con región ya puesta se muestra sin botón: la cambia solo la coordinadora |
| `components/ReceiptForm.jsx` | La pregunta de recepción y la encuesta. La usan el detalle, el aviso y la página pública |
| `components/LoyaltyParts.jsx` | `StatusBadge`, `PointsPrice`, `QuantityStepper` y `LoyaltyDialog` (marco de modal con portal) |
| `hooks/useLoyaltyCart.js` | Carrito en `localStorage` por usuario (`prescript_loyalty_cart_<id>`); sin almacenamiento dura la pestaña |
| `loyaltyUtils.js` | Etiquetas de estado, mensajes de bloqueo, formato de puntos y fechas, y reglas del carrito (con pruebas en `loyaltyUtils.test.js`) |
| `services/loyaltyService.js` | Una función por ruta de este documento |
| `loyalty.css` | Estilos del módulo: solo variables del tema y los cortes de 980 y 720 px |

## Cómo probarlo en local

| Paso | Comando |
|---|---|
| Pruebas del backend (sin BD) | `python manage.py test api.test_loyalty api.test_routes` |
| Pruebas del frontend | `npm test` y `npm run lint` en `prescript_frontend` |
| De punta a punta | Necesita la API de servicio de IC (`/api/v1/loyalty/portal/`). Mientras no exista, todas las pantallas muestran "El canje de puntos no está disponible" |
