# Validación por etapas en GitHub Actions

La base de esta revisión es `main` después del PR #4. Usa una sola rama de trabajo y publica un commit por vez si quieres dejar una ejecución visible por cada cambio. Las validaciones usan datos ficticios y los planes de Terraform se generan con los proveedores simulados. Los workflows no crean infraestructura en AWS.

## Orden de revisión

| Paso | Cambio | Evidencia de GitHub Actions |
| --- | --- | --- |
| 1 | Selección de validaciones desde el workflow principal | La ejecución automática sigue incluyendo las pruebas de backend, PostgreSQL, Compose, Terraform y Checkov |
| 2 | SonarQube Community temporal | Ejecución independiente y artefacto `sonar-quality-gate` con el resultado del análisis |
| 3 | Servidor Waitress para la imagen del backend | PostgreSQL y restauración ejecuta los flujos HTTP con Waitress, y Compose verifica el arranque de los servicios |
| 4 | Controles Rego en los planes simulados | Terraform obtiene las propuestas de recursos de cada prueba y Conftest verifica los planes de notificaciones y ejecución |
| 5 | Documentación de la secuencia | Guía para reproducir las revisiones y localizar la evidencia |

Usa `git log --reverse --oneline origin/main..HEAD` desde la rama de trabajo para identificar los commits. Desde la carpeta original del proyecto puedes publicar el primero con `git push origin <sha>:refs/heads/feat/validacion-backend-por-etapas`. Sustituye `<sha>` por el identificador del commit que quieres revisar. Espera a que termine la ejecución en **Actions** antes de repetir el comando con el siguiente commit. Puedes importar todos los commits una vez y aplicar esta secuencia sin mover los archivos ni abrir otra carpeta. Cada envío debe ser un avance de la rama remota.

## Ejecutar una validación individual

En el workflow **Validación del sistema odontológico**, abre **Run workflow** y elige `backend`, `postgres`, `compose`, `seguridad`, `terraform` o `todo`. La opción aparece al integrar la versión del workflow que declara el selector en la rama principal. Los envíos normales y las solicitudes de fusión siguen ejecutando la suite completa.

La acción **SonarQube Community temporal** inicia un servidor de prueba en el runner, genera un token de análisis para ese único proyecto y elimina el servidor al terminar. El contenedor escucha localmente en el runner. No requiere `SONAR_HOST_URL`, `SONAR_TOKEN` persistente ni una cuenta de AWS. La evidencia muestra el resultado efectivo del Quality Gate, incluso si la evaluación queda en rojo. La acción automática arranca al publicar el commit que incorpora el workflow. Una vez integrado en `main`, se puede solicitar otra evaluación desde **Run workflow**.

## Qué queda para la prueba en AWS

Usa [el orden de despliegue](validacion-backend.md#orden-de-la-validación-de-pago) cuando esté autorizado el uso de recursos. Comprueba la imagen precargada, RDS, HTTPS, SQS, Lambda, SES, respaldos y alarmas con datos ficticios. Los resultados simulados permiten revisar la configuración antes de esa prueba. La medición de recuperación y rendimiento del entorno real se hace después del despliegue.
