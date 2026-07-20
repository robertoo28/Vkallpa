# Frontend y almacenamiento privados de pruebas

Este despliegue supone que `deploy-backend.ps1` ya creó ACR, Key Vault, VNet y
el backend privado en `rg-vkallpa-test`.

```powershell
.\scripts\azure\deploy-frontend.ps1
```

El script valida Bicep y `what-if`, crea Storage LRS con el contenedor privado
`vkallpa`, agrega Private Endpoint y DNS privado para Blob, construye el
frontend con el SHA de Git y despliega el único endpoint público. Nginx recibe
`BACKEND_HOST` y reenvía `/api/v1` por HTTPS/SNI al backend privado.

Para validar el despliegue real con Cypress, recupere la credencial sin
guardarla en archivos:

```powershell
$vault = az keyvault list --resource-group rg-vkallpa-test `
  --query "[0].name" --output tsv
$password = az keyvault secret show --vault-name $vault `
  --name bootstrap-admin-password --query value --output tsv
$url = az webapp show --resource-group rg-vkallpa-test `
  --name <frontend-app-name> --query defaultHostName --output tsv

Set-Location frontend
npx cypress run --e2e --spec cypress/e2e/azure-deployment.cy.js `
  --config "baseUrl=https://$url" `
  --env "AZURE_SMOKE=true,AZURE_ADMIN_PASSWORD=$password"
Remove-Variable password
```

La actualización y el rollback se realizan ejecutando el script desde el
commit deseado. Para retirar todo el entorno sin afectar el plan compartido ni
la aplicación detenida `test-auth-123`:

```powershell
az group delete --name rg-vkallpa-test
```
