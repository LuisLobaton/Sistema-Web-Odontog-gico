# Resultado de la demostración en AWS

El 7 de diciembre de 2026 se validó el entorno DEV en `us-east-1`, con una sola EC2 y datos ficticios. Se usó la URL HTTPS de API Gateway y la API se ejecutó detrás de un balanceador interno, con PostgreSQL en una subred privada.

| Comprobación | Resultado observado |
| --- | --- |
| Salud de la API desde el equipo autorizado | `GET /health` respondió `{"status":"ok"}` por HTTPS y comprobó la conexión con PostgreSQL. |
| Acceso de administración | Se creó un administrador de prueba y el inicio de sesión por HTTPS fue exitoso. |
| Reserva y consulta | Se creó un turno y la cita ficticia n.º 1 se reservó y consultó mediante la API. |
| Publicación del evento | La confirmación de la cita n.º 1 quedó en estado `done` tras su publicación en SQS. |
| Entrega del correo | Lambda procesó el evento y el correo de confirmación de la cita n.º 1 llegó al buzón de destino mediante SES. Gmail lo clasificó como spam y mostró un aviso de autenticación. |

La prueba acredita el flujo de la cita en DEV. La capacidad bajo carga, la recuperación de una copia de AWS Backup y la entrega a la bandeja de entrada quedan fuera de la evidencia de esta prueba.

Para repetir la validación o retirar los recursos, consulta la [guía de la demo](demo-aws-sin-dominio.md). Conserva las capturas originales de forma privada y oculta las direcciones de correo, los identificadores y las URL antes de compartir evidencias.
