# Contratos API de PowerFit Copiapo

Base URL local: `http://<host>/api`. Los endpoints protegidos requieren
`Authorization: Bearer <access_token>`. Los ejemplos muestran los campos
serializados por el backend; los IDs y fechas son ilustrativos.

Roles: `DUENA`, `COACH`, `SOCIO`. Los errores de validacion suelen ser HTTP 400
con `{"detail":"..."}` o con el nombre del campo como clave. Respuestas comunes:
401 sin autenticacion, 403 sin permiso, 404 recurso inexistente, 409 conflicto
de estado. No se deben interpretar como exitosas respuestas con `detail` o con
`codigo` distinto de los valores de exito descritos.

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
o bebidas; admite `EFECTIVO`, `TARJETA` o `TRANSFERENCIA`. Efectivo y tarjeta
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
| `GET /api/pagos/{pago_id}/detalles/` | Duena o socio titular | Consulta conceptos, precio historico y entrega. |
| `POST /api/pagos/duena/{pago_id}/resolver/` | Duena | Aprueba o rechaza pagos de bebidas, mixtos o asistentes externos. |
| `POST /api/pagos/detalles/{detalle_id}/entregar/` | Duena o coach de la clase | Registra la entrega una sola vez. |
| `GET /api/pagos/historial/` | Socio | Historial propio con detalles serializados. |
| `GET /api/pagos/duena/` | Duena | Listado de pagos y detalles. |
| `GET /api/pagos/duena/{pago_id}/documento/` | Duena | Consulta el comprobante original del pago. |
| `GET /api/pagos/socio/{pago_id}/boleta/` | Socio titular | Consulta la boleta de su pago. |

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

`metodo_pago` admite `EFECTIVO`, `TARJETA` o `TRANSFERENCIA`. Para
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

Entrega: `POST /api/pagos/detalles/{id}/entregar/` con `{}`. No requiere
multipart. Responde el `PagoDetalleSerializer` con
`estado_entrega: "ENTREGADA"` y `cantidad_entregada` actualizado. Segundo
intento, pago no aprobado, producto no bebida o reembolso pendiente devuelve
HTTP 400. Coaches solo entregan productos asociados a sus propias clases.

## Asistentes externos

| Metodo y URL | Roles | Uso |
| --- | --- | --- |
| `POST /api/pagos/asistentes-externos/` | Duena o coach asignado | Registra persona, pago de clase y bebidas opcionales. |
| `GET /api/pagos/asistentes-externos/listado/?clase_id=12` | Duena o coach | Consulta registros; coach solo ve sus clases. `clase_id` es opcional. |
| `POST /api/pagos/asistentes-externos/{id}/asistencia/` | Duena o coach asignado | `{"asistencia":"ASISTIO"}` o `NO_ASISTIO`, con pago aprobado y dentro del horario. |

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
    "fecha_registro_asistencia": null,
    "fecha_registro": "2026-12-27T12:00:00-03:00"
  },
  "monto": 4500,
  "estado": "PENDIENTE"
}
```

Un registro activo con pago pendiente ocupa cupo; si no queda cupo, se responde
HTTP 400.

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
  "asistentes_externos_pagos_aprobados": 2,
  "asistentes_externos_asistieron": 1,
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
