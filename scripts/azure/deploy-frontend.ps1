[CmdletBinding()]
param(
    [string]$SubscriptionId = "1ddf3841-c7c7-4211-85e7-d023acde0b54",
    [string]$ResourceGroupName = "rg-vkallpa-test",
    [string]$Location = "eastus",
    [string]$ServicePlanResourceGroup = "rg-my-viz",
    [string]$ServicePlanName = "asp-my-viz",
    [switch]$WhatIfOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$azureCliCommand = Get-Command az -ErrorAction Stop
$azureCliRoot = Split-Path (Split-Path $azureCliCommand.Source -Parent) -Parent
$script:AzureCliPython = Join-Path $azureCliRoot "python.exe"
if (-not (Test-Path -LiteralPath $script:AzureCliPython)) {
    throw "No se encontro el runtime seguro de Azure CLI."
}

function Invoke-AzCli {
    param(
        [Parameter(Mandatory)]
        [string[]]$Arguments
    )

    $previousErrorAction = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $output = & $script:AzureCliPython -IBm azure.cli @Arguments 2>&1
        $exitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousErrorAction
    }
    if ($exitCode -ne 0) {
        throw ($output -join [Environment]::NewLine)
    }
    return $output
}

function Publish-ContainerImage {
    param(
        [Parameter(Mandatory)]
        [string]$RegistryName,
        [Parameter(Mandatory)]
        [string]$Repository,
        [Parameter(Mandatory)]
        [string]$Tag,
        [Parameter(Mandatory)]
        [string]$Dockerfile,
        [Parameter(Mandatory)]
        [string]$BuildContext
    )

    $loginServer = (Invoke-AzCli -Arguments @(
            "acr", "show", "--name", $RegistryName,
            "--query", "loginServer", "--output", "tsv"
        ) | Select-Object -First 1).Trim()
    if (-not $loginServer) {
        throw "ACR no devolvio un servidor de inicio de sesion."
    }

    Invoke-AzCli -Arguments @(
        "acr", "login", "--name", $RegistryName, "--output", "none"
    ) | Out-Null
    $imageReference = "${loginServer}/${Repository}:${Tag}"
    try {
        & docker build --file $Dockerfile --tag $imageReference $BuildContext
        if ($LASTEXITCODE -ne 0) {
            throw "La compilacion local de $Repository fallo."
        }
        & docker push $imageReference
        if ($LASTEXITCODE -ne 0) {
            throw "La publicacion de $Repository en ACR fallo."
        }
    } finally {
        & docker logout $loginServer *> $null
    }
}

function Get-DeterministicSuffix {
    param(
        [Parameter(Mandatory)]
        [string]$Value
    )

    $bytes = [System.Text.Encoding]::UTF8.GetBytes($Value)
    $algorithm = [System.Security.Cryptography.SHA256]::Create()
    try {
        $hash = $algorithm.ComputeHash($bytes)
    } finally {
        $algorithm.Dispose()
    }
    $hex = -join ($hash | ForEach-Object { $_.ToString("x2") })
    return $hex.Substring(0, 8)
}

function Set-KeyVaultSecretWithRetry {
    param(
        [Parameter(Mandatory)]
        [string]$VaultName,
        [Parameter(Mandatory)]
        [string]$Name,
        [Parameter(Mandatory)]
        [string]$Value
    )

    for ($attempt = 1; $attempt -le 12; $attempt++) {
        $previousErrorAction = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            & $script:AzureCliPython -IBm azure.cli keyvault secret set `
                --vault-name $VaultName --name $Name `
                --value $Value --output none --only-show-errors 2>$null
            $exitCode = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $previousErrorAction
        }
        if ($exitCode -eq 0) {
            return
        }
        Start-Sleep -Seconds 5
    }
    throw "No se pudo guardar el secreto '$Name' en Key Vault."
}

$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$templatePath = Join-Path $repositoryRoot "infra\azure\frontend.bicep"

Invoke-AzCli -Arguments @("account", "set", "--subscription", $SubscriptionId) |
    Out-Null
$servicePlanId = (Invoke-AzCli -Arguments @(
        "appservice", "plan", "show",
        "--resource-group", $ServicePlanResourceGroup,
        "--name", $ServicePlanName,
        "--query", "id", "--output", "tsv"
    ) | Select-Object -First 1).Trim()

$suffix = Get-DeterministicSuffix -Value "$SubscriptionId|vkallpa|test"
$imageTag = (& git -C $repositoryRoot rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or -not $imageTag) {
    throw "No se pudo obtener el SHA de Git para etiquetar la imagen."
}

$registryName = "acrvkallpatest$suffix"
$keyVaultName = "kv-vk-test-$suffix"
$backendAppName = "app-vk-back-$suffix"
foreach ($resourceCheck in @(
        @("acr", "show", "--name", $registryName, "--output", "none"),
        @("keyvault", "show", "--name", $keyVaultName, "--output", "none"),
        @(
            "webapp", "show", "--resource-group", $ResourceGroupName,
            "--name", $backendAppName, "--output", "none"
        )
    )) {
    Invoke-AzCli -Arguments $resourceCheck | Out-Null
}

Invoke-AzCli -Arguments @(
    "bicep", "build", "--file", $templatePath, "--stdout"
) | Out-Null

$parameters = @(
    "uniqueSuffix=$suffix",
    "imageTag=$imageTag",
    "servicePlanResourceId=$servicePlanId"
)
Invoke-AzCli -Arguments (@(
        "deployment", "group", "what-if",
        "--resource-group", $ResourceGroupName,
        "--template-file", $templatePath,
        "--parameters"
    ) + $parameters + @(
        "--result-format", "ResourceIdOnly",
        "--no-pretty-print", "--output", "none"
    )) | Out-Null

if ($WhatIfOnly) {
    Write-Output "What-if de frontend y Storage validado."
    return
}

$deploymentJson = Invoke-AzCli -Arguments (@(
        "deployment", "group", "create",
        "--name", "vkallpa-frontend-$imageTag",
        "--resource-group", $ResourceGroupName,
        "--template-file", $templatePath,
        "--parameters"
    ) + $parameters + @("--output", "json"))
$deployment = ($deploymentJson -join [Environment]::NewLine) | ConvertFrom-Json
$outputs = $deployment.properties.outputs
$frontendAppName = $outputs.frontendAppName.value
$storageAccountName = $outputs.storageAccountName.value
$publicUrl = $outputs.publicUrl.value

$storageKey = (Invoke-AzCli -Arguments @(
        "storage", "account", "keys", "list",
        "--resource-group", $ResourceGroupName,
        "--account-name", $storageAccountName,
        "--query", "[0].value", "--output", "tsv"
    ) | Select-Object -First 1).Trim()
$storageConnectionString = (
    "DefaultEndpointsProtocol=https;AccountName=$storageAccountName;" +
    "AccountKey=$storageKey;EndpointSuffix=core.windows.net"
)
Set-KeyVaultSecretWithRetry -VaultName $keyVaultName `
    -Name "storage-connection-string" -Value $storageConnectionString

$storageReference = (
    "@Microsoft.KeyVault(VaultName=$keyVaultName;" +
    "SecretName=storage-connection-string)"
)
Invoke-AzCli -Arguments @(
    "webapp", "config", "appsettings", "set",
    "--resource-group", $ResourceGroupName,
    "--name", $backendAppName,
    "--settings",
    "AZURE_STORAGE_CONNECTION_STRING=$storageReference",
    "AZURE_STORAGE_CONTAINER_NAME=vkallpa",
    "--output", "none"
) | Out-Null

Publish-ContainerImage -RegistryName $registryName `
    -Repository "vkallpa-frontend" -Tag $imageTag `
    -Dockerfile (Join-Path $repositoryRoot "frontend\Dockerfile") `
    -BuildContext $repositoryRoot

Invoke-AzCli -Arguments @(
    "webapp", "restart", "--resource-group", $ResourceGroupName,
    "--name", $backendAppName, "--output", "none"
) | Out-Null
Invoke-AzCli -Arguments @(
    "webapp", "restart", "--resource-group", $ResourceGroupName,
    "--name", $frontendAppName, "--output", "none"
) | Out-Null

Write-Output "Frontend desplegado con imagen inmutable $imageTag."
Write-Output "URL publica: $publicUrl"
Write-Output "Blob privado: $storageAccountName/vkallpa"
