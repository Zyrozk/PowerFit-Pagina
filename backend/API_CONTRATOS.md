# Contratos API de PowerFit Copiapo

Base URL local: `http://<host>/api`. Los endpoints protegidos requieren
`Authorization: Bearer <access_token>`. Los ejemplos muestran los campos
serializados por el backend; los IDs y fechas son ilustrativos.

Roles: `DUENA`, `COACH`, `SOCIO`. Los errores de validacion suelen ser HTTP 400
con `{"detail":"..."}` o con el nombre del campo como clave. Respuestas comunes:
401 sin autenticacion, 403 sin permiso, 404 recurso inexistente, 409 conflicto
de estado. No se deben interpretar como exitosas respuestas con `detail` o con
`codigo` distinto de los valores de exito descritos.

## M?todos de pago

Las nuevas interfaces deben ofrecer `EFECTIVO_TARJETA` (Efectivo/Tarjeta)
y `TRANSFERENCIA`. Los clientes anteriores pueden seguir enviando
`EFECTIVO` o `TARJETA`; Django conserva el valor recibido.
No se modifica el m?todo de los pagos hist?ricos ni los m?todos de devoluci?n.

## Membresias, reservas y creditos

| Metodo y URL | Roles | Uso |
| --- | --- | --- |
| `GET /api/membresias/creditos/` | Socio | Lista creditos del socio autenticado. |
| `GET /api/membresias/reservas/` | Socio, coach, duena | Socio ve las propias; coach las de sus clases; duena todas. |
| `POST /api/membresias/reservas/crear/` | Socio | Reserva con membresia, clase particular o credito; puede incluir bebidas. |
| `POST /api/membresias/reservas/{id}/cancelar/` | Socio titular | Cancela hasta el limite de 10 minutos despues del inicio. |
| `POST /api/membresias/reservas/{id}/resolver/` | Duena | Aprueba o rechaza el pago de una clase particular. |
| `POST /api/membresias/reservas/{id}/asistencia/` | Duena o coach asignado | Registra asistencia manual dentro de la ventana habilitada. |
| `GET /api/membresias/precios/clase-particular/?categoria=DIRIGIDA` | Autenticado | Consulta precio vigente; categoria `DIRIGIDA` o `MUSCULACION`. |
| `PATCH /api/membresias/precios/clase-particular/?categoria=DIRIGIDA` | Duena | Cambia el precio vigente. |

`GET /creditos/` responde una lista, por ejemplo:

```json
[
  {
    "id": 41,
    "categoria": "DIRIGIDA",
    "estado": "VIGENTE",
    "disponible": true,
    "fecha_creacion": "2026-12-27T12:00:00-03:00"
  }
]
```

La disponibilidad es falsa si el credito esta bloqueado, reembolsado o asignado
a una reserva activa. No tiene vencimiento. Un credito reservado no se consume
hasta que se registra asistencia.

Solicitud `POST /reservas/crear/` con membresia:

```json
{
  "clase_id": 12,
  "modalidad": "MEMBRESIA",
  "membresia_id": 8,
  "metodo_pago": "EFECTIVO",
  "total_esperado": 1000,
  "bebidas": [
    {
      "bebida_id": 3,
      "cantidad": 1,
      "precio_unitario_esperado": 1000
    }
  ]
}
```

Campos: `clase_id`, `modalidad` y la referencia que corresponda son obligatorios.
`modalidad` admite `MEMBRESIA` (`membresia_id`), `CREDITO` (`credito_id`) o
`PARTICULAR`. `metodo_pago` es necesario cuando hay un pago de clase particular
o bebidas; admite `EFECTIVO_TARJETA`, `TRANSFERENCIA`, `EFECTIVO` o `TARJETA`. Efectivo y tarjeta
siguen aceptando JSON. Para transferencia se envia multipart con
`comprobante` (imagen JPG/JPEG/PNG/WEBP de hasta 10 MB).

`bebidas` es una lista opcional de
`{bebida_id, cantidad, precio_unitario_esperado}`; en multipart se envia como
`bebidas_json` con la lista JSON serializada. Toda compra con bebidas requiere
`total_esperado` y el precio unitario esperado de cada bebida. Para una clase
`PARTICULAR` con bebidas, tambien se requiere `precio_esperado` de la clase y
`total_esperado` debe incluir clase y bebidas. En modalidades `MEMBRESIA` y
`CREDITO`, solo se cobran las bebidas: no se envia precio de clase y
`total_esperado` incluye unicamente las bebidas. Las solicitudes antiguas sin
bebidas conservan su contrato; `precio_esperado` sigue siendo obligatorio para
particulares de categoria `MUSCULACION`.

Transferencia multipart, clase particular y bebidas (total: clase + bebidas):

```bash
curl -X POST "http://<host>/api/membresias/reservas/crear/" \
  -H "Authorization: Bearer <access_token>" \
  -F "clase_id=12" \
  -F "modalidad=PARTICULAR" \
  -F "metodo_pago=TRANSFERENCIA" \
  -F "precio_esperado=3500" \
  -F "total_esperado=4500" \
  -F 'bebidas_json=[{"bebida_id":3,"cantidad":1,"precio_unitario_esperado":1000}]' \
  -F "comprobante=@comprobante.png"
```

Transferencia multipart, credito particular y bebidas (solo se cobran bebidas):

```bash
curl -X POST "http://<host>/api/membresias/reservas/crear/" \
  -H "Authorization: Bearer <access_token>" \
  -F "clase_id=12" \
  -F "modalidad=CREDITO" \
  -F "credito_id=41" \
  -F "metodo_pago=TRANSFERENCIA" \
  -F "total_esperado=1000" \
  -F 'bebidas_json=[{"bebida_id":3,"cantidad":1,"precio_unitario_esperado":1000}]' \
  -F "comprobante=@comprobante.png"
```

Transferencia multipart, membresia y bebidas (solo se cobran bebidas):

```bash
curl -X POST "http://<host>/api/membresias/reservas/crear/" \
  -H "Authorization: Bearer <access_token>" \
  -F "clase_id=12" \
  -F "modalidad=MEMBRESIA" \
  -F "membresia_id=8" \
  -F "metodo_pago=TRANSFERENCIA" \
  -F "total_esperado=1000" \
  -F 'bebidas_json=[{"bebida_id":3,"cantidad":1,"precio_unitario_esperado":1000}]' \
  -F "comprobante=@comprobante.png"
```

Respuesta exitosa HTTP 201 (resumen de `ReservaSerializer`; se agrega
`pago_bebidas` cuando la bebida es un pago separado):

```json
{
  "id": 72,
  "socio": 19,
  "nombre_socio": "Socio Ejemplo",
  "clase": 12,
  "membresia": 8,
  "pago": null,
  "estado": "CONFIRMADA",
  "asistencia": "PENDIENTE",
  "fecha_creacion": "2026-12-27T12:00:00-03:00",
  "fecha_registro_asistencia": null,
  "registrado_por": null,
  "credito_particular": null,
  "fecha_cancelacion_socio": null,
  "nombre_clase": "Step",
  "categoria": "DIRIGIDA",
  "fecha_clase": "2026-12-28",
  "hora_inicio": "10:00",
  "hora_fin": "11:00",
  "coach_id": 7,
  "coach_nombre": "Coach Ejemplo",
  "clases_restantes": 9,
  "clase_devuelta": false,
  "pago_bebidas": {"id": 90, "monto": 1000, "estado": "PENDIENTE"}
}
```

Una reserva `PARTICULAR` responde igual, con `membresia: null`, `pago` con el
ID del pago y estado `PENDIENTE`. Si incluye bebidas, clase y bebidas son
detalles del mismo pago; con membresia o credito, la bebida usa un pago
independiente. La cancelacion devuelve HTTP 200:

```json
{
  "codigo": "RESERVA_CANCELADA",
  "mensaje": "Reserva cancelada correctamente.",
  "reserva": {"id": 72, "estado": "CANCELADA", "clase_devuelta": true}
}
```

Los campos de `reserva` son la representacion completa `ReservaSerializer`.
La cancelacion no cancela ni entrega bebidas pagadas. Las compras de bebidas
pendientes siguen requiriendo resolucion de pago.

`GET /api/membresias/precios/clase-particular/?categoria=MUSCULACION` responde:

```json
{
  "id": 2,
  "clave": "CLASE_PARTICULAR_MUSCULACION",
  "precio_clp": 7000,
  "fecha_actualizacion": "2026-12-27T12:00:00-03:00",
  "categoria": "MUSCULACION"
}
```

## Bebidas, pagos y entregas

| Metodo y URL | Roles | Uso |
| --- | --- | --- |
| `GET /api/pagos/bebidas/` | Socio, coach, duena | Catalogo; la duena tambien ve bebidas inactivas e inventario. |
| `POST /api/pagos/bebidas/administrar/` | Duena | Crea bebida. |
| `PATCH /api/pagos/bebidas/administrar/{id}/` | Duena | Actualiza nombre, precio, stock o estado activo. |
| `POST /api/pagos/bebidas/comprar/` | Socio | Compra independiente. |
| `POST /api/pagos/{pago_id}/cancelar-compra/` | Socio titular | Cancela solo una compra de bebidas pendiente. |
| `GET /api/pagos/{pago_id}/detalles/` | Duena o socio titular | Consulta conceptos, precio historico y entrega; la duena recibe disponibilidad e historial para reembolsos. |
| `POST /api/pagos/duena/{pago_id}/resolver/` | Duena | Aprueba o rechaza pagos de bebidas, mixtos o asistentes externos. |
| `POST /api/pagos/detalles/{detalle_id}/entregar/` | Duena o coach de la clase | Registra la entrega una sola vez. |
| `GET /api/pagos/entregas/pendientes/` | Duena o coach | Lista bebidas aprobadas pendientes; el coach solo ve sus clases. |
| `GET /api/pagos/historial/` | Socio | Historial propio con detalles serializados. |
| `GET /api/pagos/duena/` | Duena | Listado de pagos y detalles. |
| `GET /api/pagos/duena/{pago_id}/documento/` | Duena | Devuelve el comprobante de transferencia o, si el pago no es transferencia, la boleta. |
| `GET /api/pagos/duena/{pago_id}/boleta/` | Duena | Descarga la boleta asociada al pago, si existe. |
| `GET /api/pagos/socio/{pago_id}/boleta/` | Socio titular | Consulta la boleta de su pago. |

Las respuestas CORS exponen `Content-Disposition` para que React pueda usar el
nombre enviado al descargar boletas o comprobantes. Esto no amplia los origenes
permitidos: se mantienen `CORS_ALLOWED_ORIGINS` (en cloud, la lista definida
por el entorno del servidor); no se habilita acceso desde cualquier origen.

Bebida serializada: `id`, `nombre`, `precio_clp`, `stock`, `activa`,
`fecha_actualizacion`.

Crear bebida requiere `nombre`, `precio_clp` mayor a cero y `stock` entero no
negativo; `activa` es opcional y por defecto true. PATCH acepta esos mismos
campos de manera opcional. Historial y listado de duena aceptan
`fecha_inicio`/`fecha_fin` (`YYYY-MM-DD`) como filtros inclusivos de fecha.

Compra independiente:

```json
{
  "metodo_pago": "EFECTIVO",
  "bebidas": [
    {
      "bebida_id": 3,
      "cantidad": 2,
      "precio_unitario_esperado": 1000
    }
  ],
  "total_esperado": 2000
}
```

`metodo_pago` admite `EFECTIVO_TARJETA`, `TRANSFERENCIA`, `EFECTIVO` o `TARJETA`. Para
transferencia, `comprobante` es obligatorio. `bebidas` requiere al menos una
linea y cada linea requiere `precio_unitario_esperado`; `total_esperado` es
obligatorio y debe ser la suma de los precios vigentes por sus cantidades. En
JSON es una lista; en `multipart/form-data` puede enviarse como `bebidas_json`
con la lista JSON serializada. Respuesta HTTP 201:

```json
{
  "id": 90,
  "monto": 2000,
  "estado": "PENDIENTE",
  "detalles": [
    {
      "id": 120,
      "tipo": "BEBIDA",
      "bebida": 3,
      "bebida_nombre": "Agua",
      "clase": null,
      "reserva": null,
      "asistente_externo": null,
      "cantidad": 2,
      "cantidad_entregada": 0,
      "precio_unitario": 1000,
      "subtotal": 2000,
      "estado_entrega": "PENDIENTE_PAGO"
    }
  ]
}
```

El precio unitario/subtotal quedan congelados en el detalle. El stock se reserva
al crear el pago; se restaura al cancelar o rechazar y se repone solo por las
unidades de bebidas reembolsadas. Aprobar no descuenta stock otra vez.

Resolver pago:

```json
{"decision": "RECHAZAR", "motivo_rechazo": "Pago no recibido."}
```

`decision` es obligatoria (`APROBAR` o `RECHAZAR`). El rechazo exige
`motivo_rechazo`. Para aprobar efectivo/tarjeta se adjunta `boleta`; para
transferencia debe existir el comprobante de la transferencia original. La
boleta admite imagen JPG/JPEG/PNG/WEBP o PDF hasta 10 MB.

El listado de la duena conserva una fila por intento y sus detalles historicos.
Cada pago incluye `nombre_socio` (socio o asistente), `asistente_externo`
(`null` o `{id, nombre, apellido, telefono, clase}`), `estado`,
`metodo_pago`, `monto`, `tiene_comprobante`, `tiene_boleta` y `detalles`,
incluyendo precio unitario/subtotal historicos. Los documentos se consultan
por pago en `GET /api/pagos/duena/{pago_id}/documento/`; cada intento conserva
sus propios archivos.

La boleta histórica se descarga por separado con
`GET /api/pagos/duena/{pago_id}/boleta/`, autorizado exclusivamente para
usuarios `DUENA`. La respuesta HTTP 200 es el archivo binario original, con
`Content-Type` inferido de su nombre y
`Content-Disposition: inline; filename="<nombre>"`. Se conservan los formatos
admitidos al aprobar: JPG/JPEG, PNG, WEBP o PDF, hasta 10 MB. La ruta lee
únicamente el campo `boleta`, incluso para pagos por transferencia; no devuelve
el comprobante de transferencia. Si el pago no existe, no tiene boleta o el
archivo privado no está disponible, responde HTTP 404 con un mensaje
comprensible. La ruta existente
`GET /api/pagos/socio/{pago_id}/boleta/` se mantiene para que cada socio
consulte sus propios pagos aprobados. La ruta de la dueña
`GET /api/pagos/duena/{pago_id}/documento/` conserva su comportamiento: para
transferencias devuelve el comprobante; para los demás métodos devuelve la
boleta si está adjunta.

Entrega: `POST /api/pagos/detalles/{id}/entregar/` con `{}`. No requiere
multipart. Responde el `PagoDetalleSerializer` con
`estado_entrega: "ENTREGADA"` y `cantidad_entregada` actualizado. Segundo
intento, pago no aprobado, producto no bebida o reembolso pendiente devuelve
HTTP 400. Coaches solo entregan productos asociados a sus propias clases.

Consulta de entregas: `GET /api/pagos/entregas/pendientes/`. Responde una lista
con:

```json
{
  "detalle_id": 120,
  "bebida_id": 3,
  "producto": "Agua",
  "cantidad_pendiente": 2,
  "cliente": {"tipo": "SOCIO", "id": 8, "nombre": "Socio Ejemplo"},
  "clase_id": null,
  "clase_nombre": null,
  "estado_pago": "APROBADO",
  "estado_entrega": "PENDIENTE_ENTREGA"
}
```

`cliente` identifica un socio o asistente externo (incluye su teléfono).
`clase_id` y `clase_nombre` son null en compras independientes. La duena ve
todas las bebidas pendientes, incluidas las compras independientes; el coach
solo ve detalles asociados a sus clases. Puede entregar con `detalle_id` usando
el endpoint existente. La consulta no expone comprobantes ni historial
financiero general al coach.

La respuesta de `GET /api/pagos/{pago_id}/detalles/` es un arreglo JSON
de conceptos, no un objeto envolvente. Si no hay conceptos devuelve `[]`.
Android debe deserializar una lista.

En `GET /api/pagos/{pago_id}/detalles/`, la duena recibe por concepto
`cantidad_comprada`, `cantidad_entregada`, `cantidad_reembolsada` (confirmada),
`cantidad_reembolso_pendiente`, `cantidad_reembolsable`,
`precio_unitario_historico`, `monto_maximo_reembolsable`, `elegible_reembolso`,
`reembolsos_pendientes`, `reembolsos_confirmados` y
`credito_clase_particular` (null si no aplica). El crédito incluye `id`,
`categoria`, `categoria_nombre`, `estado`, `disponible_para_reembolso`,
`monto_maximo_reembolsable` y sus reembolsos pendientes/confirmados. Estos
campos informan la disponibilidad; `POST /api/pagos/reembolsos/` conserva las
validaciones definitivas en Django.

## Asistentes externos

| Metodo y URL | Roles | Uso |
| --- | --- | --- |
| `POST /api/pagos/asistentes-externos/` | Duena o coach asignado | Registra persona, pago de clase y bebidas opcionales. |
| `GET /api/pagos/asistentes-externos/listado/?clase_id=12` | Duena o coach | Consulta registros; coach solo ve sus clases. `clase_id` es opcional. |
| `POST /api/pagos/asistentes-externos/{id}/asistencia/` | Duena o coach asignado | `{"asistencia":"ASISTIO"}` o `NO_ASISTIO`, con pago pendiente o aprobado y dentro del horario. |
| `POST /api/pagos/asistentes-externos/{id}/regularizar/` | Solo duena | Crea un intento nuevo para una asistencia cuyo pago original fue rechazado. |
| `POST /api/pagos/duena/{pago_id}/resolver/` | Solo duena | Aprueba o rechaza el pago; el coach no puede resolverlo. |

La asistencia es independiente de la aprobación administrativa: se permite
registrarla para una clase activa desde una hora antes de su inicio y hasta 20
minutos después, una sola vez y por la duena o el coach asignado. `ASISTIO`
registra la presencia real; no aprueba el pago ni habilita la entrega de
bebidas. Un pago rechazado no permite registrar una asistencia nueva.

Solicitud:

```json
{
  "nombre": "Ana",
  "apellido": "Perez",
  "telefono": "+56912345678",
  "clase_id": 12,
  "metodo_pago": "EFECTIVO",
  "precio_esperado": 3500,
  "total_esperado": 4500,
  "bebidas": [
    {
      "bebida_id": 3,
      "cantidad": 1,
      "precio_unitario_esperado": 1000
    }
  ]
}
```

Nombre, apellido, telefono, clase y metodo son obligatorios; bebidas es
opcional. Cuando hay bebidas, se requieren `precio_esperado` de la clase,
`precio_unitario_esperado` en cada bebida y `total_esperado` (clase + bebidas).
Sin bebidas, los campos de precio son opcionales para conservar clientes
existentes. Para transferencia se admite `multipart/form-data` con
`comprobante` (imagen JPG/PNG/WEBP hasta 10 MB). No se crea cuenta de usuario.
Respuesta HTTP 201:

```json
{
  "asistente": {
    "id": 11,
    "nombre": "Ana",
    "apellido": "Perez",
    "telefono": "+56912345678",
    "clase": 12,
    "clase_nombre": "Step",
    "fecha": "2026-12-28",
    "hora_inicio": "10:00",
    "hora_fin": "11:00",
    "pago": 91,
    "estado_pago": "PENDIENTE",
    "monto": 4500,
    "metodo_pago": "EFECTIVO",
    "responsable": 7,
    "responsable_nombre": "Coach Ejemplo",
    "asistencia": "PENDIENTE",
    "estado_registro": "ACTIVO",
    "pendiente_regularizacion_administrativa": false,
    "fecha_registro_asistencia": null,
    "fecha_registro": "2026-12-27T12:00:00-03:00"
  },
  "monto": 4500,
  "estado": "PENDIENTE"
}
```

Todo registro externo activo ocupa cupo, con independencia del estado
administrativo del pago. Si no queda cupo, se responde HTTP 400.

`pendiente_regularizacion_administrativa` es `true` si se conserva una
asistencia `ASISTIO`, el pago original fue rechazado y no existe un intento
asociado aprobado. Crear otro intento no quita el aviso; solo se quita cuando
la duena aprueba un pago válido.

Regularización:

```json
{"metodo_pago": "EFECTIVO"}
```

`metodo_pago` admite `EFECTIVO_TARJETA`, `TRANSFERENCIA`, `EFECTIVO` o `TARJETA`. Transferencia
requiere `comprobante` multipart con las validaciones vigentes (imagen
JPG/PNG/WEBP hasta 10 MB); efectivo/tarjeta no admiten ese campo. La respuesta
HTTP 201 es el objeto del nuevo pago en estado `PENDIENTE`, con los datos del
asistente externo y un detalle de clase. El monto y precio unitario se copian
del detalle histórico original; no se recalculan con el precio vigente. La
duena resuelve el nuevo pago con `POST /api/pagos/duena/{pago_id}/resolver/`,
usando las mismas reglas de boleta/comprobante. El endpoint registra el intento
para revisión; no realiza cobros ni transferencias.

Cada intento crea un pago separado enlazado al mismo asistente mediante su
detalle de clase. Se conserva el pago original, sus documentos y motivo; no se
crea otra asistencia ni se ocupa otro cupo. Se rechaza un intento si ya existe
un pago aprobado o un intento pendiente. Si el intento se rechaza, se conserva
la asistencia y se permite otro intento posterior; todos permanecen en
`GET /api/pagos/duena/`. La regularización solo agrega la clase: no copia
bebidas cuyo stock ya se liberó. La aprobación no entrega bebidas
automáticamente; siguen requiriendo pago aprobado y entrega explícita.

El rechazo del pago original después de una asistencia conserva el registro
activo y el cupo histórico. Los pagos rechazados no son ingresos; aprobar una
regularización contabiliza solo el nuevo pago aprobado y no duplica asistencia.

## Reembolsos

| Metodo y URL | Roles | Uso |
| --- | --- | --- |
| `GET /api/pagos/reembolsos/` | Duena | Lista reembolsos y su auditoria. |
| `POST /api/pagos/reembolsos/` | Duena | Crea solicitud pendiente. |
| `POST /api/pagos/reembolsos/{id}/resolver/` | Duena | Confirma o rechaza solicitud pendiente. |
| `GET /api/pagos/reembolsos/{id}/documento/` | Duena | Descarga el comprobante asociado. |

Creacion (elige exactamente un `detalle_id` o `credito_id`):

```json
{
  "pago_id": 90,
  "detalle_id": 120,
  "cantidad": 1,
  "motivo": "Devolucion parcial.",
  "metodo": "EFECTIVO"
}
```

`pago_id`, una referencia (`detalle_id` o `credito_id`), `motivo` y `metodo`
son obligatorios. `cantidad` opcional, default 1; debe ser entero positivo.
`metodo` admite `EFECTIVO`, `TRANSFERENCIA` o `TARJETA`. Un archivo
`comprobante` opcional puede adjuntarse en multipart; admite PDF valido o
imagen JPG/JPEG/PNG/WEBP hasta 10 MB. Solo se reembolsan bebidas no entregadas,
clases externas no asistidas o creditos vigentes sin reserva activa. La dueña
no puede exceder cantidad ni monto originalmente pagados.

Respuesta HTTP 201 (mismo objeto para GET/listado):

```json
{
  "id": 17,
  "pago": 90,
  "detalle": 120,
  "credito": null,
  "cantidad": 1,
  "monto": 1000,
  "motivo": "Devolucion parcial.",
  "metodo": "EFECTIVO",
  "tiene_comprobante": false,
  "duena": 2,
  "resuelto_por": null,
  "estado": "PENDIENTE",
  "fecha_creacion": "2026-12-27T12:00:00-03:00",
  "fecha_resolucion": null
}
```

`GET /api/pagos/historial/` incluye para cada pago del socio:

```json
{
  "id": 90,
  "monto": 2000,
  "monto_reembolsado_confirmado": 1000,
  "estado_reembolso": "PARCIAL",
  "reembolsos": [
    {
      "id": 17,
      "producto": "Agua",
      "cantidad": 1,
      "monto": 1000,
      "alcance": "PARCIAL",
      "estado": "CONFIRMADO",
      "fecha_solicitud": "2026-12-27T12:00:00-03:00",
      "fecha_confirmacion": "2026-12-27T12:30:00-03:00",
      "metodo": "EFECTIVO",
      "motivo": "Devolucion parcial."
    }
  ]
}
```

Cada reembolso expone exactamente `id`, `producto` (nombre o descripcion
legible), `cantidad`, `monto`, `alcance` (`PARCIAL` o `TOTAL` respecto del
concepto reembolsado), `estado`, `fecha_solicitud`, `fecha_confirmacion` (null
mientras no se confirme), `metodo` y `motivo`. El pago original permanece en el
historial con su monto original y detalles. `monto_reembolsado_confirmado` suma
solo reembolsos confirmados y `estado_reembolso` es `SIN_REEMBOLSO`, `PENDIENTE`,
`PARCIAL` o `TOTAL`; `TOTAL` significa que el total confirmado alcanza el monto
original del pago. El socio solo recibe pagos y reembolsos asociados a su
propio usuario. No se exponen comprobantes, la dueña ni documentos internos.

Resolver:

```json
{"decision": "CONFIRMAR"}
```

`decision` obligatoria: `CONFIRMAR` o `RECHAZAR`. Para confirmar un reembolso
por transferencia, se requiere `comprobante` en esta solicitud o ya adjunto a
la solicitud original. Se acepta multipart para ese archivo. Respuesta HTTP 200
incluye estado final, `resuelto_por` y `fecha_resolucion`. El rechazo desbloquea
credito/unidades; confirmar no realiza transferencias bancarias automaticas.

## Estadisticas

`GET /api/estadisticas/duena/?periodo=mes` — solo duena. Periodos:
`semana`, `mes`, `3_meses`, `6_meses`, `anio`. Respuesta HTTP 200:

```json
{
  "periodo": "mes",
  "fecha_inicio": "2026-12-01",
  "fecha_fin": "2026-12-27",
  "socios_inscritos": 24,
  "asistentes_externos": 3,
  "asistentes_externos_pagos_pendientes": 1,
  "asistentes_externos_pagos_aprobados": 2,
  "asistentes_externos_pagos_rechazados": 1,
  "asistentes_externos_pendientes_regularizacion": 1,
  "asistentes_externos_asistieron": 2,
  "asistencias": 18,
  "inasistencias": 2,
  "cancelaciones": 4,
  "socios_activos": 20,
  "clases_realizadas": 30,
  "clases_por_categoria": {
    "DIRIGIDA": {"programadas": 24, "realizadas": 20},
    "MUSCULACION": {"programadas": 12, "realizadas": 10}
  },
  "membresias_nuevas": 5,
  "membresias_por_categoria": {
    "DIRIGIDA": {"socios_unicos_activos": 18, "nuevas": 4},
    "MUSCULACION": {"socios_unicos_activos": 4, "nuevas": 1}
  },
  "ventas_bebidas": {"unidades": 12, "ingresos_brutos_clp": 12000},
  "productos_pendientes_entrega_unidades": 3,
  "creditos_clase_particular": {
    "VIGENTE": 4,
    "disponibles": 3,
    "CONSUMIDO": 8,
    "BLOQUEADO": 1,
    "REEMBOLSADO": 2
  },
  "ingresos_brutos_clp": 450000,
  "reembolsos_confirmados_clp": 15000,
  "ingresos_netos_clp": 435000,
  "grafico_asistencias": [{"etiqueta": "Sem 1", "valor": 3}],
  "clases_mayor_asistencia": [{"nombre": "Step", "asistencias": 8}]
}
```

`asistentes_externos` cuenta registros activos; los contadores de pagos
pendientes/aprobados/rechazados se calculan por fecha de clase e incluyen cada
intento asociado, incluso los de registros cancelados. Un asistente puede
aparecer en más de un estado financiero si tuvo varios intentos.
`asistentes_externos_asistieron`, `asistencias`,
`inasistencias`, el gráfico y el ranking reflejan asistencia, sin filtrar por
estado de pago. `asistentes_externos_pendientes_regularizacion` cuenta casos
con asistencia real, pago original rechazado y sin intento aprobado. Los
ingresos se calculan por cada pago aprobado; los rechazados quedan excluidos y
los ingresos netos descuentan solo reembolsos confirmados.

Socios activos/inscritos se cuentan por ID unico, no por membresia/reserva. Las
cancelaciones no se suman a inasistencias; creditos no son ingresos. Ingresos
brutos son pagos aprobados; ingresos netos restan reembolsos confirmados.

## Clases, QR y reconocimiento facial

Las clases usan `GET /api/clases/` (opcional `?fecha=YYYY-MM-DD`) y operaciones
de `ClaseViewSet`; solo duena puede crear/modificar. La respuesta incluye cupos
configurados y ocupacion agregada de reservas y asistentes externos. El
catalogo `GET /api/clases/tipos/` y `GET /api/clases/horarios/` es visible para
coach/duena; solo duena puede cambiarlo. Para tipo musculacion sin cupo
predeterminado, la creacion de clase debe enviar `cupos` explicitamente.

### Enrolamiento facial de socios

El enrolamiento usa `/api/usuarios/enrolamiento-facial/` y es distinto de los
endpoints de asistencia facial descritos mas abajo. Solo usuarios autenticados
con rol `DUENA` pueden consultar condiciones, generar desafios o completar el
enrolamiento. El socio debe tener consentimiento facial otorgado, confirmado y
vigente; Django verifica esas condiciones y conserva cifrado el vector
biometrico. Las imagenes y fotogramas recibidos se procesan para validar y no se
guardan como archivos historicos.

| Metodo y URL | Solicitud | Respuesta |
| --- | --- | --- |
| `GET /api/usuarios/enrolamiento-facial/` | Sin query, o `?socio_id={id}` | HTTP 200; consulta general o condiciones del socio. |
| `POST /api/usuarios/enrolamiento-facial/` | Multipart `accion=generar_desafio`, `socio_id` | HTTP 200 con desafio vigente. |
| `POST /api/usuarios/enrolamiento-facial/` | Multipart `socio_id`, `token_desafio`, `imagen` y 5-30 archivos `fotogramas` repetidos | HTTP 201 al completar el enrolamiento. |

La consulta por socio devuelve `socio_id`, `socio`, `tiene_registro`,
`consentimiento_valido`, `cumple_condiciones_previas`,
`enrolamiento_disponible`, `activo`, `motivos` y `detalle`. Sin `socio_id`,
devuelve `mensaje`, `enrolamiento_disponible` y `detalle`.

Al generar el desafio, el servidor devuelve HTTP 200:

```json
{
  "token_desafio": "<token firmado>",
  "direccion": "IZQUIERDA_IMAGEN",
  "lado": "derecha",
  "vigencia_segundos": 180,
  "secuencia": [
    {"ojos": "ABIERTOS", "cabeza": "FRENTE"},
    {"ojos": "CERRADOS", "cabeza": "FRENTE"},
    {"ojos": "ABIERTOS", "cabeza": "FRENTE"},
    {"ojos": "ABIERTOS", "cabeza": "IZQUIERDA_IMAGEN"},
    {"ojos": "ABIERTOS", "cabeza": "FRENTE"}
  ],
  "instrucciones": [
    "Mira directamente a la cámara con los ojos abiertos.",
    "Cierra completamente ambos ojos.",
    "Abre ambos ojos y mira de frente.",
    "Gira suavemente la cabeza hacia tu derecha.",
    "Vuelve a mirar directamente a la cámara."
  ]
}
```

`direccion` puede ser `IZQUIERDA_IMAGEN` o `DERECHA_IMAGEN`; `lado` e
`instrucciones` corresponden al desafio generado. El cliente sigue el orden de
`secuencia`, captura automaticamente un fotograma por accion y toma la foto
final al completar el retorno frontal. La solicitud final es multipart con
`socio_id` (ID numerico), `token_desafio` (el token recibido), `imagen` (foto
final) y el campo `fotogramas` repetido una vez por archivo y en orden. No se
envia un campo para activar/desactivar la prueba: la obligatoriedad se decide
solo con configuracion del servidor.

Limites validados por Django:

* Foto final `imagen`: JPG/JPEG o PNG, maximo 5 MB y 12.000.000 pixeles.
* Cada `fotograma`: JPG/JPEG o PNG, maximo 1 MB y 12.000.000 pixeles.
* Secuencia: minimo 5 y maximo 30 fotogramas, con un total maximo de 15 MB.
* El desafio vence a los 180 segundos. Esta firmado y ligado al socio, la
  duena que lo genero y la fecha de confirmacion del consentimiento. Un desafio
  vencido, alterado, de otro responsable/socio o ya consumido se rechaza.

Respuesta exitosa del enrolamiento (HTTP 201):

```json
{
  "mensaje": "Enrolamiento facial realizado correctamente.",
  "socio_id": 19,
  "socio": "Nombre Apellido",
  "activo": true,
  "reconocimiento_facial_habilitado": true,
  "fecha_enrolamiento": "2026-12-27T12:00:00-03:00",
  "enrolamiento_disponible": false
}
```

Sin consentimiento vigente, con campos o archivos invalidos, secuencia
incorrecta, desafio vencido/reutilizado o enrolamiento no disponible, se
responde HTTP 400 con `{"error":"..."}`. Un rol no autorizado recibe HTTP 403
y un socio inexistente/inactivo HTTP 404.

La obligatoriedad es de servidor: `config.settings` y
`config.settings_test` la habilitan. En `config.settings_cloud` permanece
deshabilitada por defecto y solo se activa definiendo en el entorno servidor
`ENROLAMIENTO_PRUEBA_VIDA_OBLIGATORIA=true`; no se cambia la configuracion
productiva en esta entrega.

QR:

* `GET/POST /api/membresias/clases/{clase_id}/qr/`: duena o coach asignado;
  POST crea/rota token. Respuesta:
  `{"clase_id":12,"habilitada":true,"vigente":true,"token":"...","inicio_validez":"...","fin_validez":"..."}`.
* `POST /api/membresias/clases/{clase_id}/qr/deshabilitar/`: deshabilita QR.
* `POST /api/membresias/qr/escanear/`: socio; body `{"token":"..."}`. Registra
  una reserva confirmada propia. Asistencia permitida desde 60 minutos antes
  hasta 20 minutos despues del inicio.

Reconocimiento facial:

* `GET/POST /api/membresias/clases/{clase_id}/asistencia-facial/`: duena o
  coach asignado; GET consulta la sesion, POST la habilita.
* `POST /api/membresias/clases/{clase_id}/asistencia-facial/deshabilitar/`:
  deshabilita la sesion.
* `GET /api/membresias/asistencia-facial/disponibilidad/?clase_id=12`: duena
  o coach asignado; lista socios elegibles y totales. Requiere clase activa de
  hoy, sesion vigente, reserva confirmada, consentimiento y registro facial.
* `POST /api/membresias/asistencia-facial/desafio/`: multipart/JSON con
  `{"reserva_id":72}`; duena o coach asignado. Devuelve token de desafio,
  direccion, secuencia, vencimiento y duracion (maximo 120 s). Limite:
  5 solicitudes por minuto.
* `POST /api/membresias/asistencia-facial/validar-vida/`: multipart con
  `token_desafio` y campos de archivo repetidos `fotogramas`; mismo responsable
  que genero el desafio. Exito HTTP 200:

```json
{
  "superada": true,
  "identidad_verificada": true,
  "asistencia_registrada": true,
  "codigo": "ASISTENCIA_REGISTRADA",
  "reserva_id": 72,
  "clase_id": 12,
  "socio_id": 19,
  "registrado_por": 2,
  "rol_responsable": "COACH",
  "asistencia": "ASISTIO",
  "fecha_registro_asistencia": "2026-12-27T10:15:00-03:00"
}
```

React/Android deben comenzar capturas solo despues de recibir un desafio
vigente, seguir `secuencia` (frente, ojos cerrados, ojos abiertos, direccion
indicada, frente) y enviar los fotogramas ordenados. Se admiten de 5 a 30
fotogramas; maximo 1 MB cada uno y 15 MB por secuencia. Se rechaza el token
expirado, repetido, generado por otro responsable, fuera de ventana, o una
reserva/asistencia que dejo de ser valida. El endpoint legacy
`POST /api/membresias/asistencia-facial/verificar/` acepta `reserva_id` e
`imagen` en multipart; para la prueba de vida automatica utilizar
`desafio/` seguido de `validar-vida/`.

Ejemplo de respuesta de desafio HTTP 201:

```json
{
  "creado": true,
  "codigo": "DESAFIO_CREADO",
  "mensaje": "El socio debe realizar los movimientos faciales solicitados.",
  "token_desafio": "<token hexadecimal de 64 caracteres>",
  "reserva_id": 72,
  "clase_id": 12,
  "socio_id": 19,
  "generado_por": 7,
  "direccion": "IZQUIERDA_IMAGEN",
  "duracion_segundos": 120,
  "fecha_expiracion": "2026-12-27T12:02:00-03:00",
  "secuencia": [
    "MIRAR_FRENTE",
    "CERRAR_OJOS",
    "ABRIR_OJOS",
    "IZQUIERDA_IMAGEN",
    "MIRAR_FRENTE"
  ]
}
```

La ejecucion de pruebas confirma el contrato y las validaciones del servidor,
no el comportamiento de camaras fisicas. La camara trasera, el enrolamiento y
la captura automatica deben validarse en hardware real antes de declararse
resueltos.

## Ejemplos de errores de negocio

Si cambia el precio de la clase o bebida, o `total_esperado` no coincide con
el calculo actual, la compra/reserva devuelve HTTP 400 antes de crear pagos,
descontar stock, consumir creditos o reservar la clase:

```json
{
  "codigo": "PRECIOS_ACTUALIZADOS",
  "mensaje": "Uno o más precios cambiaron. Revisa los importes actualizados antes de confirmar.",
  "precios_actualizados": {
    "precio_particular": 3500,
    "bebidas": [
      {
        "bebida_id": 3,
        "nombre": "Agua",
        "cantidad": 1,
        "precio_unitario": 1000,
        "subtotal": 1000
      }
    ],
    "total_esperado": 4500
  }
}
```

Faltantes o formatos invalidos devuelven HTTP 400 con mensaje por campo. Por
ejemplo, `{"total_esperado":"Es obligatorio confirmar el total de la compra."}`
o `{"bebidas":"Cada bebida requiere precio_unitario_esperado para confirmar el precio."}`.
`precio_esperado` confirma el precio de clase particular;
`precio_unitario_esperado` confirma cada precio de bebida y `total_esperado`
confirma el monto total autorizado por el cliente.

HTTP 400 por stock, cupo o limite de reembolso:

```json
{"stock": "Stock insuficiente para Agua."}
```

```json
{"detail": "No quedan cupos disponibles."}
```

```json
{"detail": "La cantidad supera las unidades disponibles para reembolso."}
```

HTTP 403 para un rol no autorizado:

```json
{"detail": "Solo la duena o un coach pueden registrar asistentes externos."}
```

Una prueba de vida rechazada conserva una respuesta con codigo propio:

```json
{
  "superada": false,
  "asistencia_registrada": false,
  "codigo": "FOTOGRAMAS_INVALIDOS",
  "mensaje": "No hay suficientes fotogramas para validar la prueba de vida."
}
```


## Exportación Excel del historial de pagos (dueña)

`GET /api/pagos/exportar-excel/` conserva los filtros opcionales
`fecha_inicio` y `fecha_fin` (AAAA-MM-DD) y devuelve un archivo XLSX.
Las tres hojas se filtran por la fecha del pago original, en hora local:

- `Historial de pagos`: una fila por pago, monto histórico, estado, concepto,
  ingresos brutos aprobados, reembolsos confirmados y pendientes, ingresos netos
  y estado de reembolso. Los pagos pendientes, rechazados o cancelados no son ingresos.
- `Detalle de pagos`: conceptos, precios y cantidades históricos, estado de entrega.
  En pagos históricos sin conceptos registrados no se inventan precios ni cantidades.
- `Reembolsos`: una fila por solicitud vinculada a cada pago filtrado, incluso si
  la solicitud o resolución ocurrió fuera del rango de fechas. Incluye identificadores,
  concepto, cantidad, monto, motivo, método, estado, fechas, responsables y presencia
  de comprobante. No incluye archivos privados ni enlaces directos al almacenamiento.

Solo los reembolsos CONFIRMADO descuentan el ingreso del pago original;
los pendientes y rechazados no lo descuentan. No se crean pagos ni reembolsos
al exportar. Los montos son numéricos en CLP y la fecha se guarda como fecha Excel.
El listado `GET /api/pagos/duena/` también expone los campos de solo lectura
`monto_reembolsado_confirmado` y `estado_reembolso`, con las mismas reglas
que el historial de pagos del socio.

## Catálogo de bebidas: descripción e imagen

Los campos nuevos son opcionales: `descripcion` (máximo 500 caracteres, por defecto
vacío) e `imagen_url` (nulo si no hay fotografía). El listado conserva los demás
campos y los permisos actuales. Se mantienen los POST/PATCH JSON anteriores.

Dueña: POST /api/pagos/bebidas/administrar/ y PATCH /api/pagos/bebidas/administrar/{id}/
aceptan también multipart con `nombre`, `precio_clp`, `stock`, `activa`,
`descripcion` e `imagen` opcional JPG/PNG/WEBP (10 MB, al menos 100x100, hasta
25 megapíxeles). El servidor redimensiona y guarda JPEG sin metadatos originales.
En edición, omitir imagen conserva la anterior; `eliminar_imagen=true` la quita.
No se permite reemplazar y eliminar en una misma solicitud.

GET /api/pagos/bebidas/{id}/imagen/ requiere autenticación, devuelve JPEG, y
respeta visibilidad de catálogo (DUENA todas, SOCIO/COACH solo activas).
Los precios históricos y pagos no se alteran.

La reserva se rechaza si la clase ya terminó, además del límite existente
de 20 minutos después de su inicio; no cambia la regla de asistencia.

## V16: planes de duración configurable y cupos mensuales

- El catálogo de planes conserva `clases` como cupos de cada mes,
  `precio_clp` como precio de toda la vigencia (según los campos existentes
  del catálogo), y agrega `duracion_meses` (entero, 1 a 120) y
  `clases_totales` calculado (clases × duración, máximo 32767).
- Para comprar, se preservan los campos históricos; las condiciones
  esperadas se envían en `duracion_esperada` y
  `clases_por_mes_esperadas` (obligatorias para planes de varios meses).
  El servidor rechaza condiciones desactualizadas antes de crear el pago.
- La membresía conserva las condiciones contratadas incluso si se edita
  el catálogo. En la aprobación comienza el primer mes calendario.
  La respuesta incluye `duracion_meses`, `clases_por_mes`,
  `clases_totales`, `clases_restantes` (saldo del período actual),
  `fin_periodo_actual` (fecha exclusiva) y `proxima_renovacion`
  (nula si no existe otro período). No se acumulan cupos sin usar.
- Una fecha de reserva debe pertenecer al período en curso. Cancelaciones,
  inasistencias y correcciones de asistencia no trasladan cupos de un período
  anterior al actual. La renovación es automática al consultar/mutar el saldo;
  no requiere una tarea nueva. La tarea de inasistencias existente sigue siendo necesaria.
- Ejemplo: plan de tres meses, 10 cupos mensuales, $95.000 total. Aprobado el
  31 de enero, comienza el período siguiente el último día de febrero, el
  siguiente el 31 de marzo y vence el 30 de abril (fecha exclusiva).
- La migración 0012 conserva planes y membresías anteriores como de un mes;
  no deduce duración a partir del nombre ni cambia compras históricas.

## V16: horarios y asistentes externos

El catálogo permite intervalos parcialmente superpuestos, con prohibición de
duplicados exactos; no se permite crear/editar clases que se superpongan el
mismo día. Dos intervalos contiguos son compatibles. La regla de registro
externo hasta 20 minutos después del inicio y la prohibición tras finalizar
la clase se mantienen. Las validaciones devuelven el motivo legible para
el cliente; no se autoriza el registro fuera de esa ventana.
