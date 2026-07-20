[CmdletBinding()]
param(
    [string]$SubscriptionId = "1ddf3841-c7c7-4211-85e7-d023acde0b54",
    [string]$ResourceGroupName = "rg-vkallpa-test",
    [string]$Location = "eastus",
    [string]$ServicePlanResourceGroup = "rg-my-viz",
    [string]$ServicePlanName = "asp-my-viz",
    [string]$AdminUsername = "roberto.alvarado@udla.edu.ec",
    [switch]$SkipSeed,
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

function New-RandomSecret {
    param(
        [int]$Length = 48,
        [string]$RequiredPrefix = ""
    )

    $alphabet = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789-_!@#%"
    $bytes = [byte[]]::new($Length)
    $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $generator.GetBytes($bytes)
    } finally {
        $generator.Dispose()
    }
    $random = -join ($bytes | ForEach-Object { $alphabet[$_ % $alphabet.Length] })
    return "$RequiredPrefix$random"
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

$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$templatePath = Join-Path $repositoryRoot "infra\azure\backend.bicep"

Invoke-AzCli -Arguments @("account", "set", "--subscription", $SubscriptionId) |
    Out-Null
$accountJson = Invoke-AzCli -Arguments @("account", "show", "--output", "json")
$account = ($accountJson -join [Environment]::NewLine) | ConvertFrom-Json
if (-not $account.id) {
    throw "Azure CLI no tiene una sesion activa. Ejecute 'az login'."
}

$deploymentPrincipalId = (Invoke-AzCli -Arguments @(
        "ad", "signed-in-user", "show", "--query", "id", "--output", "tsv"
    ) | Select-Object -First 1).Trim()

$providers = @(
    "Microsoft.Authorization",
    "Microsoft.ContainerRegistry",
    "Microsoft.DocumentDB",
    "Microsoft.KeyVault",
    "Microsoft.Network",
    "Microsoft.Storage",
    "Microsoft.Web"
)
foreach ($provider in $providers) {
    Invoke-AzCli -Arguments @(
        "provider", "register", "--namespace", $provider, "--output", "none"
    ) | Out-Null
}

$providerDeadline = [DateTime]::UtcNow.AddMinutes(10)
do {
    $pendingProviders = @()
    foreach ($provider in $providers) {
        $state = (Invoke-AzCli -Arguments @(
                "provider", "show", "--namespace", $provider,
                "--query", "registrationState", "--output", "tsv"
            ) | Select-Object -First 1).Trim()
        if ($state -ne "Registered") {
            $pendingProviders += $provider
        }
    }
    if ($pendingProviders.Count -eq 0) {
        break
    }
    if ([DateTime]::UtcNow -ge $providerDeadline) {
        throw "Azure no registro a tiempo: $($pendingProviders -join ', ')."
    }
    Start-Sleep -Seconds 5
} while ($true)

$previousErrorAction = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    & $script:AzureCliPython -IBm azure.cli bicep version `
        --only-show-errors *> $null
    $bicepExitCode = $LASTEXITCODE
} finally {
    $ErrorActionPreference = $previousErrorAction
}
if ($bicepExitCode -ne 0) {
    Invoke-AzCli -Arguments @("bicep", "install") | Out-Null
}
Invoke-AzCli -Arguments @(
    "bicep", "build", "--file", $templatePath, "--stdout"
) | Out-Null

$servicePlanId = (Invoke-AzCli -Arguments @(
        "appservice", "plan", "show",
        "--resource-group", $ServicePlanResourceGroup,
        "--name", $ServicePlanName,
        "--query", "id", "--output", "tsv"
    ) | Select-Object -First 1).Trim()
if (-not $servicePlanId) {
    throw "No existe el App Service Plan solicitado."
}

Invoke-AzCli -Arguments @(
    "group", "create",
    "--name", $ResourceGroupName,
    "--location", $Location,
    "--tags", "project=vkallpa", "environment=test", "owner=Roberto Alvarado",
    "--output", "none"
) | Out-Null

$suffix = Get-DeterministicSuffix -Value "$SubscriptionId|vkallpa|test"
$imageTag = (& git -C $repositoryRoot rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or -not $imageTag) {
    throw "No se pudo obtener el SHA de Git para etiquetar la imagen."
}
$deploymentIp = (Invoke-RestMethod -Uri "https://api.ipify.org").Trim()
if ($deploymentIp -notmatch "^\d{1,3}(\.\d{1,3}){3}$") {
    throw "No se pudo determinar una direccion IPv4 valida para el seed."
}

$existingClustersJson = Invoke-AzCli -Arguments @(
    "resource", "list", "--resource-type", "Microsoft.DocumentDB/mongoClusters",
    "--output", "json"
)
$existingClusters = ($existingClustersJson -join [Environment]::NewLine) |
    ConvertFrom-Json
$targetClusterName = "docdb-vk-test-$suffix"
foreach ($cluster in $existingClusters) {
    if ($cluster.name -eq $targetClusterName) {
        continue
    }
    $tier = (Invoke-AzCli -Arguments @(
            "resource", "show", "--ids", $cluster.id,
            "--api-version", "2026-06-01",
            "--query", "properties.compute.tier", "--output", "tsv"
        ) | Select-Object -First 1).Trim()
    if ($tier -eq "Free") {
        throw "Ya existe otro DocumentDB Free Tier: $($cluster.name)."
    }
}

$mongoPassword = New-RandomSecret -Length 36 -RequiredPrefix "Aa1!"
$adminPassword = New-RandomSecret -Length 40 -RequiredPrefix "Vk1!"
$jwtSecret = New-RandomSecret -Length 64
$env:VKALLPA_TEMP_PASSWORD = $adminPassword
try {
    $adminPasswordHash = (& uv run python -c (
            "import os; from backend.app.auth.service import hash_password; " +
            "print(hash_password(os.environ['VKALLPA_TEMP_PASSWORD']))"
        ) | Select-Object -Last 1).Trim()
} finally {
    Remove-Item Env:\VKALLPA_TEMP_PASSWORD -ErrorAction SilentlyContinue
}

$commonParameters = @(
    "uniqueSuffix=$suffix",
    "imageTag=$imageTag",
    "servicePlanResourceId=$servicePlanId",
    "deploymentPrincipalId=$deploymentPrincipalId",
    "deploymentIpAddress=$deploymentIp",
    "mongoAdminPassword=$mongoPassword",
    "allowTemporaryMongoPublicAccess=true",
    "bootstrapAdminUsername=$AdminUsername"
)

Invoke-AzCli -Arguments (@(
        "deployment", "group", "what-if",
        "--resource-group", $ResourceGroupName,
        "--template-file", $templatePath,
        "--parameters"
    ) + $commonParameters + @(
        "--result-format", "ResourceIdOnly",
        "--no-pretty-print", "--output", "none"
    )) | Out-Null

if ($WhatIfOnly) {
    Write-Output "What-if validado. No se crearon recursos de aplicacion."
    return
}

$deploymentJson = Invoke-AzCli -Arguments (@(
        "deployment", "group", "create",
        "--name", "vkallpa-backend-$imageTag",
        "--resource-group", $ResourceGroupName,
        "--template-file", $templatePath,
        "--parameters"
    ) + $commonParameters + @("--output", "json"))
$deployment = ($deploymentJson -join [Environment]::NewLine) | ConvertFrom-Json
$outputs = $deployment.properties.outputs
$registryName = $outputs.registryName.value
$keyVaultName = $outputs.keyVaultName.value
$mongoResourceId = $outputs.mongoClusterResourceId.value
$mongoHost = $outputs.mongoHost.value
$backendAppName = $outputs.backendAppName.value

try {
$mongoUsername = (Invoke-AzCli -Arguments @(
        "resource", "show", "--ids", $mongoResourceId,
        "--api-version", "2026-06-01",
        "--query", "properties.administrator.userName", "--output", "tsv"
    ) | Select-Object -First 1).Trim()
if (-not $mongoUsername) {
    throw "DocumentDB no devolvio el usuario administrador asignado."
}

$escapedMongoUsername = [Uri]::EscapeDataString($mongoUsername)
$escapedMongoPassword = [Uri]::EscapeDataString($mongoPassword)
$mongoUri = (
    "mongodb+srv://${escapedMongoUsername}:${escapedMongoPassword}@${mongoHost}/" +
    "?tls=true&authMechanism=SCRAM-SHA-256&retrywrites=false" +
    "&maxIdleTimeMS=120000"
)

Set-KeyVaultSecretWithRetry -VaultName $keyVaultName `
    -Name "mongo-uri" -Value $mongoUri
Set-KeyVaultSecretWithRetry -VaultName $keyVaultName `
    -Name "bootstrap-admin-password" -Value $adminPassword
Set-KeyVaultSecretWithRetry -VaultName $keyVaultName `
    -Name "bootstrap-admin-password-hash" -Value $adminPasswordHash
Set-KeyVaultSecretWithRetry -VaultName $keyVaultName `
    -Name "jwt-secret" -Value $jwtSecret

$backendResourceId = (
    "/subscriptions/$SubscriptionId/resourceGroups/$ResourceGroupName" +
    "/providers/Microsoft.Web/sites/$backendAppName"
)
Invoke-AzCli -Arguments @(
    "rest", "--method", "post",
    "--url", (
        "https://management.azure.com${backendResourceId}" +
        "/config/configreferences/appsettings/refresh?api-version=2024-11-01"
    ),
    "--output", "none"
) | Out-Null

Publish-ContainerImage -RegistryName $registryName `
    -Repository "vkallpa-backend" -Tag $imageTag `
    -Dockerfile (Join-Path $repositoryRoot "backend\Dockerfile") `
    -BuildContext $repositoryRoot

Invoke-AzCli -Arguments @(
    "webapp", "restart", "--resource-group", $ResourceGroupName,
    "--name", $backendAppName, "--output", "none"
) | Out-Null

    if (-not $SkipSeed) {
        $env:MONGO_URI = $mongoUri
        $env:MONGO_DB_NAME = "vkallpa"
        $env:BOOTSTRAP_ADMIN_USERNAME = $AdminUsername
        $env:BOOTSTRAP_ADMIN_PASSWORD_HASH = $adminPasswordHash
        $env:JWT_SECRET = $jwtSecret
        & uv run python -m backend.app.scripts.seed_demo_dataset --data-only
        if ($LASTEXITCODE -ne 0) {
            throw "El seed de datos demo fallo."
        }
    }
} finally {
    Remove-Item Env:\MONGO_URI -ErrorAction SilentlyContinue
    Remove-Item Env:\MONGO_DB_NAME -ErrorAction SilentlyContinue
    Remove-Item Env:\BOOTSTRAP_ADMIN_USERNAME -ErrorAction SilentlyContinue
    Remove-Item Env:\BOOTSTRAP_ADMIN_PASSWORD_HASH -ErrorAction SilentlyContinue
    Remove-Item Env:\JWT_SECRET -ErrorAction SilentlyContinue
    $previousErrorAction = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $script:AzureCliPython -IBm azure.cli resource delete `
            --ids "$mongoResourceId/firewallRules/deployment-ip" `
            --api-version "2026-06-01" --only-show-errors 2>$null
        & $script:AzureCliPython -IBm azure.cli resource update `
            --ids $mongoResourceId `
            --api-version "2026-06-01" `
            --set properties.publicNetworkAccess=Disabled --output none `
            --only-show-errors
        $closeAccessExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousErrorAction
    }
    if ($closeAccessExitCode -ne 0) {
        throw "No se pudo cerrar el acceso publico de DocumentDB."
    }
    $mongoPassword = $null
    $mongoUri = $null
    $adminPassword = $null
    $adminPasswordHash = $null
    $jwtSecret = $null
}

Write-Output "Backend desplegado con imagen inmutable $imageTag."
Write-Output "La credencial temporal esta en Key Vault: $keyVaultName."
Write-Output "El backend no tiene acceso publico: $backendAppName."
