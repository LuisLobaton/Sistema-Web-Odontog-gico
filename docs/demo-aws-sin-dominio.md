# Demostración del backend en AWS sin dominio

Este recorrido conserva EC2, ALB, RDS PostgreSQL y SQS → Lambda → SES. La URL pública de API Gateway sirve HTTPS en el puerto 443. El balanceador es interno, su listener HTTP acepta conexiones del grupo de seguridad del VPC Link y la política de la API restringe las solicitudes al rango IPv4 autorizado. El mecanismo de autenticación de la aplicación sigue disponible. Usa únicamente datos ficticios.

La modalidad del dominio existente sigue disponible con los pasos de [validación del backend](validacion-backend.md). La modalidad siguiente está limitada a `dev`.

## Preparar antes de incurrir en cargos

- Verifica tu propio correo en **SES → Configuración → Identidades verificadas** en `us-east-1`. Usa esa misma dirección para el remitente y el destinatario de la cita ficticia. Si el instructor acepta evidencia del simulador, se puede usar como destinatario el simulador de SES. El remitente requiere verificación.
- Revisa permisos para la construcción de EC2 y para Terraform. Usa una sesión AWS autorizada y temporal.
- Para la AMI, identifica una subred pública con salida a Internet en la que esté permitido crear una instancia de construcción temporal. La subred de construcción puede ser distinta de las subredes privadas de la API.
- Reserva tiempo para la construcción de la AMI y el aprovisionamiento de RDS. Consulta la estimación antes de ejecutar cualquier comando que cree recursos.

## Construir la AMI con el código publicado

La plantilla Packer usa Amazon Linux 2023, crea una instancia temporal y restringe el acceso SSH a la IP del equipo que ejecuta la compilación. La imagen resultante incluye el contenedor del backend, el cliente `psql` y la CA de RDS. La AMI conserva su snapshot hasta que se elimine mediante una acción autorizada.

Desde la raíz y con Packer instalado, obtén primero la AMI pública base:

```bash
aws ssm get-parameter --region us-east-1 \
  --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
  --query Parameter.Value --output text
packer init infra/ami
packer validate -syntax-only infra/ami
```

Tras revisar el coste, ejecuta `packer build` con la subred autorizada, el ID anterior y el SHA completo del commit en GitHub:

```bash
packer build \
  -var 'aws_region=us-east-1' \
  -var 'subnet_id=<subred-publica-autorizada>' \
  -var 'source_ami=<ami-publica-base>' \
  -var 'source_revision=<sha-del-commit-en-github>' \
  infra/ami
```

## Desplegar y verificar por etapas

1. Aplica primero el [módulo de notificaciones](agenda-notificaciones.md#validación-posterior-en-aws) con la identidad de SES verificada. Conserva `queue_arn` y `queue_url` en tu sesión privada.
2. En el plan de `infra/runtime` selecciona `use_gateway_endpoint=true`, `environment="dev"`, la AMI creada, tu IPv4 pública autorizada en CIDR y la cola. Para una VPC dedicada, indica dos zonas disponibles en tu cuenta. Omite `api_certificate_arn` en esta modalidad.
3. Para preparar RDS desde EC2 activa `enable_compute=true`, `enable_session_manager=true` y `bootstrap_database=true`. Puedes empezar con `desired_capacity=1` durante la configuración y recuperar la capacidad requerida para la entrega después. EC2 permanece estable durante la preparación, incluso mientras la API espera el secreto. El plan incluye dos endpoints adicionales de Systems Manager y cobra su uso.
4. Abre **EC2 → Instancias → Conectar → Session Manager** en la instancia de DEV. Desde ahí usa `psql` con el usuario administrador de RDS, `sslmode=verify-full` y `sslrootcert=/etc/odonto/rds-ca.pem`. El endpoint privado está en `database_address`. Escribe la contraseña en el prompt de `psql`, nunca en la línea de comandos.
5. Crea el rol y esquema de aplicación según la [guía de validación](validacion-backend.md#orden-de-la-validación-de-pago). Guarda el JSON `database_url` en el secreto de aplicación desde Secrets Manager. La URL debe usar el rol `odontologia_app` y TLS con verificación completa. En Session Manager, reinicia los servicios:

   ```bash
   sudo systemctl restart odonto-config.service
   sudo systemctl restart odonto-api.service odonto-worker.service
   ```

6. Comprueba `GET /health` en la URL de `terraform -chdir=infra/runtime output -raw api_gateway_https_url`. Regresa a `bootstrap_database=false` para que el grupo vuelva a usar el health check del ALB. Configura la capacidad exigida para la entrega. Crea el administrador desde Session Manager con `sudo docker exec -it odonto-api python -m backend create-admin admin@example.test`. Registra una cita ficticia y captura la respuesta de la API, el estado de notificaciones y el correo de confirmación. En la modalidad AWS, el estado `done` del trabajador confirma la entrega a SQS. Verifica la entrega de correo por separado.
7. Guarda evidencia de la prueba y revisa el costo antes de mantener el entorno en línea. Para retirar la demo, con autorización revisa y aplica primero el cambio a `protect_resources=false`. Decide si conservar la copia final con `retain_final_snapshot`. Revisa el plan de destrucción sobre el estado de DEV antes de actuar. Revisa también snapshots, copias de AWS Backup, AMI y logs que puedan seguir generando cargos. Conserva fuera de GitHub los secretos, identificadores de cuenta, estado y planes de AWS.
