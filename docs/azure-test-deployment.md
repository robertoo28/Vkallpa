# Despliegue privado de pruebas en Azure

Este entorno usa el App Service Plan Linux B1 existente `asp-my-viz`, pero crea
el resto de recursos dentro de `rg-vkallpa-test` en East US. El backend no
expone red publica: el frontend lo alcanza mediante VNet, Private Endpoint y la
zona DNS privada de App Service.

Azure DocumentDB se solicita exclusivamente con `compute.tier = Free`, 32 GB,
sin alta disponibilidad ni respaldo administrado. El script se detiene si ya
existe otro clúster Free y nunca cambia a un SKU de pago. Estos recursos deben
contener solamente datos demo.

## Backend y datos

Desde PowerShell, en la raíz del repositorio:

```powershell
.\scripts\azure\deploy-backend.ps1
```

El script registra proveedores, valida Bicep y `what-if`, crea nombres
deterministas, genera los secretos en memoria, despliega, construye la imagen
con el SHA de Git, carga el dataset con `--data-only` y cierra el acceso público
temporal de DocumentDB. Es seguro volver a ejecutarlo con el mismo commit.

Para validar sin desplegar recursos de aplicación:

```powershell
.\scripts\azure\deploy-backend.ps1 -WhatIfOnly
```

## Credencial temporal

La contraseña inicial nunca aparece en la salida del despliegue. Un usuario con
permisos de lectura de secretos puede recuperarla de forma explícita:

```powershell
$vault = az keyvault list --resource-group rg-vkallpa-test `
  --query "[0].name" --output tsv
az keyvault secret show --vault-name $vault `
  --name bootstrap-admin-password --query value --output tsv
```

El único usuario inicial es `roberto.alvarado@udla.edu.ec`. SMTP, OAuth y el
dominio personalizado permanecen deshabilitados.

## Operación

```powershell
az webapp log tail --resource-group rg-vkallpa-test `
  --name <backend-app-name>

az acr repository show-tags --name <acr-name> `
  --repository vkallpa-backend --orderby time_desc --output table
```

Para actualizar o hacer rollback, ejecute el script desde el commit deseado; la
etiqueta de imagen siempre es el SHA completo. Para eliminar todo el entorno de
pruebas sin tocar `rg-my-viz` ni `test-auth-123`:

```powershell
az group delete --name rg-vkallpa-test
```
