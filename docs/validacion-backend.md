# Validación del backend y preparación de AWS

La entrega puede demostrarse desde VS Code con la API, el trabajador de notificaciones y una base de datos local. PostgreSQL es el motor de la nueva infraestructura de ejecución. SQLite sigue disponible para una demostración rápida y conserva su archivo local. Cada motor tiene sus propios datos.

## Comprobar citas y notificaciones

Para ejecutar las pruebas con SQLite, abre la terminal de VS Code en la raíz:

```bash
python3 -m unittest discover -s tests -v
```

La prueba de concurrencia debe producir una reserva exitosa y un conflicto para el mismo turno. Las demás pruebas verifican el acceso por rol, cancelaciones, reprogramaciones, confirmaciones y reintentos. El envío por SQS y SES se comprueba mediante clientes de prueba.

Para levantar los tres procesos con PostgreSQL 16, copia `.env.example` a `.env` y escribe una contraseña exclusiva para la base de demostración. Luego ejecuta:

```bash
docker compose up -d --build --wait
curl --fail http://127.0.0.1:8000/health
docker compose exec api python -m backend create-admin admin@example.test
```

El puerto se publica solo en loopback. La [guía de la agenda](agenda-notificaciones.md#probar-el-flujo) contiene las rutas y los cuerpos para la demostración. El trabajador escribe en el buzón local que consulta `GET /notifications`. Para detener los servicios sin borrar la base, usa `docker compose down`.

Para ejecutar las pruebas sobre otra instancia PostgreSQL **de pruebas**, instala `requirements-postgres.txt` y configura `ODONTO_TEST_POSTGRES` en tu terminal. Usa una cuenta de prueba con permisos de crear esquemas. La comprobación de restauración necesita además una cuenta facultada para crear bases temporales y los clientes `pg_dump` y `pg_restore` de PostgreSQL 16.

```bash
python3 -m unittest discover -s tests -v
python3 -m scripts.verificar_respaldo_postgres
```

Cada prueba PostgreSQL limpia su propio esquema temporal. La prueba de restauración crea dos bases con nombres aleatorios, guarda el volcado temporalmente, restaura una cita y su cola y comprueba que el trabajador procesa la confirmación recuperada. Las dos bases temporales se eliminan al terminar.

## Medir el tiempo de respuesta local

```bash
python3 -m scripts.medir_agenda --concurrencia 150
python3 -m scripts.medir_agenda --concurrencia 300
```

Cada ejecución genera una ráfaga de consultas autenticadas a `GET /slots` con SQLite y datos temporales. Imprime el percentil 95 y los errores, y utiliza como objetivo local 2 segundos y un máximo de 5 % de errores. El ensayo mide consultas de agenda. La verificación de carga completa debe incluir autenticación, reservas y notificaciones en la infraestructura de DEV.

## Evidencia en GitHub Actions

| Tarea | Qué comprueba |
| --- | --- |
| Pruebas y cobertura | Flujo de la API con SQLite y cobertura en XML |
| PostgreSQL y restauración | Misma suite con PostgreSQL 16 y Waitress y recuperación de una cita y sus eventos |
| Arranque con Compose | Imagen de la API, trabajador, base y respuesta de `/health` |
| Checkov y políticas | Reporte JUnit para los archivos Terraform y resultados esperados de los ejemplos Rego |
| Terraform | Formato, validación y pruebas simuladas de los módulos de notificaciones y ejecución |
| SonarQube | Análisis y Quality Gate en `main` cuando están configurados sus secretos |

Los hallazgos de Checkov se registran como evidencia. Un fallo del escáner o de la prueba de políticas detiene su tarea. Conserva el XML anterior como referencia y usa `checkov-terraform` para el reporte actualizado cuando el pipeline se ejecute. Agrega a GitHub únicamente código y datos ficticios. Conserva `.env`, estados, planes, reportes locales y respaldos fuera del historial.

## Orden de la validación de pago

Para DEV con la URL HTTPS de AWS, sigue la [demostración sin dominio](demo-aws-sin-dominio.md).

Los módulos [de notificaciones](../infra/notifications) y [de ejecución](../infra/runtime) se administran por separado. El módulo de ejecución puede usar las subredes existentes que devuelve `terraform output -json api_network` en la raíz o crear una VPC dedicada usando dos zonas disponibles. El RDS PostgreSQL nuevo tiene un identificador distinto al MySQL de la entrega anterior.

1. **Verifica las dependencias en DEV.** Comprueba la región, la identidad de SES, el destinatario de prueba, el dominio, el certificado ACM y el rango IPv4 permitido para la demostración. Asegura una vía administrativa aprobada desde la red privada hacia RDS antes de crear el rol de aplicación. Usa credenciales AWS temporales.
2. **Prepara la AMI de EC2.** Para `t3.micro`, prepara una AMI x86_64 con Docker, AWS CLI v2, Python 3 para el script de arranque y la imagen Docker precargada. El host debe incluir el certificado público de RDS en `/etc/odonto/rds-ca.pem`, legible por el contenedor. El repositorio incluye [la definición de la imagen](../Dockerfile) y [el script de arranque](../infra/runtime/bootstrap.sh.tftpl).

   ```bash
   docker build --platform linux/amd64 -t odontologia-backend:release .
   ```

3. **Revisa primero el plan de notificaciones.** Ejecuta los pasos de [SQS, Lambda y SES](agenda-notificaciones.md#validación-posterior-en-aws) en el entorno autorizado. Usa `queue_arn` y `queue_url` como entradas del módulo de ejecución. No guardes las salidas de cuenta en el repositorio.
4. **Revisa el plan de ejecución con EC2 detenido.** Usa estado privado y variables locales para `aws_region`, `api_ami_id`, `api_certificate_arn`, `allowed_ipv4_cidr` y `queue`. Indica `availability_zones` para una VPC nueva o proporciona `network` para reutilizar una. Mantén inicialmente `enable_compute=false`; este plan aun así incluye RDS, el balanceador y endpoints de pago.

   ```bash
   terraform -chdir=infra/runtime init
   terraform -chdir=infra/runtime plan -out=runtime.tfplan
   ```

   Antes de aplicar, revisa el costo de RDS, ALB, endpoints privados, EC2, CloudWatch, Secrets Manager y AWS Backup. Si reutilizas una VPC que ya tiene endpoints privados, verifica posibles conflictos de DNS privado antes de aplicar.
5. **Configura el rol de aplicación.** Desde un cliente autorizado en la red privada, conéctate a la base `odontologia` con la identidad administrativa de RDS y TLS verificado. El rol de la API solo necesita su propio esquema. Usa el comando interactivo de `psql` para asignar su contraseña:

   ```sql
   CREATE ROLE odontologia_app LOGIN;
   CREATE SCHEMA odontologia_app;
   GRANT USAGE, CREATE ON SCHEMA odontologia_app TO odontologia_app;
   ALTER ROLE odontologia_app IN DATABASE odontologia SET search_path TO odontologia_app;
   ```

   En la misma sesión ejecuta `\password odontologia_app`. En el secreto de aplicación, usa un JSON con la propiedad `database_url`. Debe apuntar a `postgresql://odontologia_app:<contraseña-codificada>@<endpoint-rds>:5432/odontologia?sslmode=verify-full&sslrootcert=/etc/odonto/rds-ca.pem`. Introduce el valor únicamente en Secrets Manager. El rol de EC2 lee ese secreto concreto y publica únicamente en la cola asignada.
6. **Arranca y comprueba el flujo.** Configura `enable_compute=true`, genera otro plan y revisa los cambios antes de aplicar. Publica un registro DNS para el dominio del certificado usando el destino `api_load_balancer_dns`. Revisa `GET /health` por HTTPS y los targets del ALB. Crea el usuario administrador por un acceso aprobado al host autorizado, por ejemplo `sudo docker exec -it odonto-api python -m backend create-admin admin@example.test`. Con datos ficticios, crea una cita, confirma el envío por SES y comprueba el buzón de fallo con un mensaje de prueba inválido. Verifica los logs del proceso, las alarmas y los respaldos.
7. **Valida los requisitos de operación.** El plan configura respaldos cada cuatro horas, retención de siete días y Multi-AZ para producción. Verifica en AWS el calendario efectivo, una recuperación real, carga de 150 a 300 usuarios y el comportamiento durante fallos antes de afirmar que se cumplen RPO, RTO o SLA.

El comando local de Python usa el servidor de desarrollo. La imagen Docker y EC2 ejecutan la aplicación WSGI detrás de Waitress. HTTPS termina en el ALB y el tramo hacia EC2 circula por las subredes privadas. La validación de producción requiere revisar el servidor de aplicación, el cifrado en ese tramo, los hallazgos de Checkov, la gestión de identidades y las notificaciones de alarmas a un destino autorizado.
