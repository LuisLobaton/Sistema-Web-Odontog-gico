# Entrega 4 · API de citas e integración de notificaciones

Esta entrega permite demostrar la agenda del Centro Dental San José mediante solicitudes HTTP, sin interfaz de usuario. Requiere Python 3.12 para la API y el trabajador local. Terraform y SonarQube se usan para las validaciones de la entrega.

## Ejecutar en VS Code

Abre la raíz del repositorio, selecciona Python 3.12 y ejecuta en terminal:

```bash
python -m backend create-admin admin@example.test
python -m backend serve
```

En otra terminal, ejecuta `python -m backend worker`. Con la extensión Python Debugger también puedes iniciar ambos procesos con las configuraciones incluidas en VS Code. En Windows puedes usar `py -3.12` en lugar de `python`.

La API escucha en `http://127.0.0.1:8000`. Usa `GET /health` para verificarla. La base SQLite y su cola se guardan en `.local/`. Usa datos ficticios también en Codespaces y mantén el puerto privado si necesitas acceder a él mediante reenvío. Puedes elegir otra base con `ODONTO_DB`.

## Probar el flujo

| Método y ruta | Acceso | Datos |
| --- | --- | --- |
| `GET /health` | Público local | Estado de la API |
| `POST /patients` | Público local | `email`, `password` de 12 a 128 caracteres |
| `POST /sessions` | Público local | `email`, `password`. Devuelve un token válido por 8 horas |
| `POST /dentists` | Administrador | `name` |
| `POST /slots` | Administrador | `dentist_id`, `starts_at`, `ends_at` como fechas ISO 8601 con zona horaria |
| `GET /dentists`, `GET /slots` | Usuario autenticado | Catálogo y turnos disponibles |
| `POST /appointments` | Paciente | `slot_id`. Devuelve 409 si el turno ya está ocupado o se cruza con otra cita del paciente |
| `GET /appointments` | Usuario autenticado | Citas propias para el paciente y agenda completa para el administrador |
| `POST /appointments/{id}/reschedule` | Paciente titular o administrador | Nuevo `slot_id` |
| `POST /appointments/{id}/cancel` | Paciente titular o administrador | Cuerpo vacío |
| `GET /notifications` | Usuario autenticado | Buzón de notificaciones procesadas localmente para su cuenta |
| `GET /queue` | Administrador | Eventos, estados e intentos |

Para solicitudes protegidas, envía `Authorization: Bearer <token>`. Para solicitudes con cuerpo, usa `Content-Type: application/json`.

El registro de una cita y sus eventos se confirma en una sola transacción. El trabajador consume la cola. Si no logra procesar un mensaje, lo reintenta a los 15 y 30 segundos después de cada fallo y lo marca como fallido al tercer intento. La cita se conserva. Al cancelar o reprogramar, el trabajador descarta los mensajes anteriores que seguían pendientes. Si hay al menos un día entre la reserva y la cita, se prepara un recordatorio para 24 horas antes.

```bash
python -m unittest discover -s tests -v
```

El conjunto de pruebas inicia la API sobre un puerto local temporal, reserva dos veces en paralelo y comprueba el funcionamiento del trabajador. Los clientes de SQS y SES usados por las pruebas son simulados.

## Terraform y GitHub Actions

El workflow [ci.yml](../.github/workflows/ci.yml) ejecuta pruebas y cobertura de Python, además de comprobar el formato y la configuración de Terraform. La prueba de IaC usa un proveedor simulado para verificar las colas, el cifrado, la relación entre tiempos de espera y la alarma de mensajes fallidos.

Comandos desde la raíz, en Bash o Git Bash:

```bash
terraform fmt -check -recursive
terraform init -backend=false -input=false -lockfile=readonly
terraform validate
mkdir -p .local
python -m zipfile -c .local/lambda_notifier.zip integrations/lambda_notifier.py
terraform -chdir=infra/notifications init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra/notifications validate
terraform -chdir=infra/notifications test -no-color
```

Estas verificaciones no arrancan servicios en AWS. La raíz conserva la infraestructura de la entrega anterior. La integración se encuentra en `infra/notifications` y se administra de forma independiente.

## SonarQube

El archivo [sonar-project.properties](../sonar-project.properties) configura el análisis. El workflow genera `coverage.xml` y, en `main`, analiza el código y espera el resultado del Quality Gate cuando el repositorio tiene configurados los secretos `SONAR_TOKEN` y `SONAR_HOST_URL`. El proyecto en el servidor usa la clave `sistema-web-odontologico`. Si SonarQube está en una red privada, utiliza un runner con acceso al servidor o ejecuta el análisis local. Un runner alojado por GitHub no puede alcanzar `localhost` de tu equipo.

En local, con el servidor y SonarScanner ya en funcionamiento, define `SONAR_TOKEN` y `SONAR_HOST_URL` en tu entorno. Luego ejecuta:

```bash
python -m pip install coverage==7.10.7
python -m coverage run -m unittest discover -s tests -v
python -m coverage combine
python -m coverage xml
sonar-scanner -Dsonar.qualitygate.wait=true
```

## Validación posterior en AWS

1. Abre una sesión por AWS SSO en un entorno académico autorizado y comprueba la cuenta y la región. Mantén las credenciales fuera del repositorio. En SES usa una identidad verificada y, si la cuenta está en sandbox, un destinatario de demostración verificado.
2. Empaqueta la función con el comando anterior. Configura las variables de Terraform `TF_VAR_aws_region`, `TF_VAR_ses_identity_arn` y `TF_VAR_ses_sender` en el entorno local. El entorno predeterminado es `dev`. Revisa que el estado de Terraform quede en una ubicación privada y separada por entorno.
3. Desde la raíz, genera y revisa el plan del componente de integración. El plan debe mostrar la cola FIFO, su cola de fallos (DLQ), Lambda, el rol de ejecución, el enlace SQS–Lambda y los recursos de CloudWatch.

   ```bash
   terraform -chdir=infra/notifications plan -out=notificaciones.tfplan
   ```

4. Una vez validado el plan y autorizados los costos y el entorno, puedes aplicar ese plan. Al productor concédele `sqs:SendMessage` solo para la cola mostrada en `queue_arn`. El trabajador SQS necesita `boto3`, una sesión temporal en la misma región y `ODONTO_QUEUE_URL` con la URL de la cola. Usa una base de demostración independiente mediante `ODONTO_DB`.

   ```bash
   python -m pip install boto3
   python -m backend worker --sqs
   ```

5. Reserva un turno ficticio y verifica el envío en SES. Prueba el recorrido de un mensaje inválido hasta la DLQ y revisa la alarma. En este modo, `done` en `/queue` significa que SQS aceptó el mensaje. El buzón `/notifications` corresponde a la ejecución local. SQS y SES admiten reintentos y el destinatario podría recibir un duplicado si un envío fue aceptado antes de que se perdiera la respuesta.

La red, EC2, el balanceador y RDS de la entrega previa se evalúan por separado. El código actual usa SQLite para la demostración. Conectar la API al servidor de aplicación y a una base compartida, habilitar HTTPS y verificar recuperación y carga son tareas distintas de la prueba SQS–Lambda–SES.

## Datos y publicación

Versiona código, configuraciones y pruebas con `example.test`. Guarda tokens de SonarQube en GitHub Secrets para CI. Conserva credenciales AWS en SSO o en el mecanismo de identidad del entorno. Excluye exportaciones, capturas de consola, estados y planes de Terraform, archivos `.env`, valores `.tfvars`, bases locales y datos de pacientes.
