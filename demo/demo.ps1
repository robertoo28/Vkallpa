[CmdletBinding()]
param(
    [ValidateSet(
        "start",
        "seed",
        "reset",
        "verify",
        "alert",
        "tenant-flow",
        "rehearse",
        "quality",
        "status",
        "stop"
    )]
    [string]$Action = "rehearse",
    [string]$TenantId = "demo-andes-campus",
    [string]$Recipient = "",
    [string]$CompanyUsername = "admin@andes-demo.local",
    [string]$CompanyPassword = "Demo2026!",
    [string]$PlatformUsername = "admin",
    [string]$PlatformPassword = "admin",
    [double]$PauseSeconds = 0.5,
    [switch]$SkipWeather,
    [switch]$SkipReportGeneration,
    [switch]$OpenBrowser,
    [switch]$NoBuild
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $repositoryRoot

function Invoke-Compose {
    param(
        [Parameter(Mandatory)]
        [string[]]$Arguments
    )

    & docker compose @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose $($Arguments -join ' ') failed."
    }
}

function Assert-DockerReady {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Docker is not installed or is not available in PATH."
    }

    & docker info --format "{{.ServerVersion}}" *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Desktop is not running."
    }
}

function Wait-DemoEndpoint {
    param(
        [Parameter(Mandatory)]
        [string]$Name,
        [Parameter(Mandatory)]
        [string]$Url,
        [int]$Attempts = 60
    )

    for ($attempt = 1; $attempt -le $Attempts; $attempt++) {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing `
                -TimeoutSec 3
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 300) {
                Write-Host "[OK] $Name" -ForegroundColor Green
                return
            }
        } catch {
            if ($attempt -eq $Attempts) {
                throw "$Name did not become ready at $Url."
            }
        }
        Start-Sleep -Seconds 2
    }
}

function Wait-DemoStack {
    Wait-DemoEndpoint -Name "Backend and Mongo" `
        -Url "http://localhost:8000/api/v1/readiness"
    Wait-DemoEndpoint -Name "Frontend" -Url "http://localhost:8080/healthz"
    Wait-DemoEndpoint -Name "Frontend API proxy" `
        -Url "http://localhost:8080/api/v1/health"
    Wait-DemoEndpoint -Name "Mailpit" `
        -Url "http://localhost:8025/api/v1/info"
}

function Start-DemoStack {
    Assert-DockerReady
    $arguments = @("up", "-d")
    if (-not $NoBuild) {
        $arguments += "--build"
    }
    Invoke-Compose -Arguments $arguments
    Wait-DemoStack
}

function Seed-DemoData {
    param([switch]$Reset)

    $arguments = @(
        "exec", "-T", "backend", "uv", "run", "--no-dev", "python",
        "-m", "backend.app.scripts.seed_demo_dataset"
    )
    if ($Reset) {
        $arguments += "--reset"
    }
    Invoke-Compose -Arguments $arguments
}

function Invoke-DemoVerification {
    param([string]$ExpectedTenantId = $TenantId)

    $arguments = @(
        "exec", "-T", "backend", "uv", "run", "--no-dev", "python",
        "-m", "backend.app.scripts.verify_demo",
        "--api-base", "http://127.0.0.1:8000/api/v1",
        "--company-username", $CompanyUsername,
        "--company-password", $CompanyPassword,
        "--platform-username", $PlatformUsername,
        "--platform-password", $PlatformPassword,
        "--expected-tenant-id", $ExpectedTenantId
    )
    if ($SkipWeather) {
        $arguments += "--skip-weather"
    }
    if ($SkipReportGeneration) {
        $arguments += "--skip-report-generation"
    }
    Invoke-Compose -Arguments $arguments
}

function Invoke-LiveAlertDemo {
    $arguments = @(
        "exec", "-T", "backend", "uv", "run", "--no-dev", "python",
        "-m", "backend.app.scripts.run_live_model_demo", $TenantId,
        "--pause-seconds", $PauseSeconds.ToString(
            [Globalization.CultureInfo]::InvariantCulture
        )
    )
    if (-not [string]::IsNullOrWhiteSpace($Recipient)) {
        $arguments += @("--recipient", $Recipient)
    }
    Invoke-Compose -Arguments $arguments
    Write-Host "[OK] Email captured at http://localhost:8025" `
        -ForegroundColor Green
    Write-Host "[OK] In-app alert visible at http://localhost:8080/alerts" `
        -ForegroundColor Green
}

function Invoke-QualitySuite {
    & uv run ruff format . --check
    if ($LASTEXITCODE -ne 0) { throw "Ruff formatting check failed." }
    & uv run ruff check .
    if ($LASTEXITCODE -ne 0) { throw "Ruff lint failed." }
    & uv run pyright
    if ($LASTEXITCODE -ne 0) { throw "Pyright failed." }
    & uv run pytest
    if ($LASTEXITCODE -ne 0) { throw "Backend tests failed." }

    Push-Location -LiteralPath (Join-Path $repositoryRoot "frontend")
    try {
        & npm ci
        if ($LASTEXITCODE -ne 0) { throw "npm ci failed." }
        & npm run lint
        if ($LASTEXITCODE -ne 0) { throw "Frontend lint failed." }
        & npm run build
        if ($LASTEXITCODE -ne 0) { throw "Frontend build failed." }
        & npm run test:component
        if ($LASTEXITCODE -ne 0) { throw "Cypress component tests failed." }
        & npm run test:e2e
        if ($LASTEXITCODE -ne 0) { throw "Cypress E2E tests failed." }
    } finally {
        Pop-Location
    }
}

function Show-DemoStatus {
    Assert-DockerReady
    Invoke-Compose -Arguments @("ps")
    Wait-DemoStack
    Write-Host "Application: http://localhost:8080"
    Write-Host "API docs:    http://localhost:8000/docs"
    Write-Host "Email inbox: http://localhost:8025"
}

switch ($Action) {
    "start" {
        Start-DemoStack
    }
    "seed" {
        Wait-DemoStack
        Seed-DemoData
    }
    "reset" {
        Wait-DemoStack
        Seed-DemoData -Reset
    }
    "verify" {
        Wait-DemoStack
        Invoke-DemoVerification
    }
    "alert" {
        Wait-DemoStack
        Invoke-LiveAlertDemo
    }
    "tenant-flow" {
        Wait-DemoStack
        Invoke-LiveAlertDemo
        Invoke-DemoVerification -ExpectedTenantId $TenantId
        Show-DemoStatus
    }
    "rehearse" {
        Start-DemoStack
        Seed-DemoData
        Invoke-LiveAlertDemo
        Invoke-DemoVerification -ExpectedTenantId $TenantId
        Show-DemoStatus
    }
    "quality" {
        Invoke-QualitySuite
    }
    "status" {
        Show-DemoStatus
    }
    "stop" {
        Assert-DockerReady
        Invoke-Compose -Arguments @("stop")
        Write-Host "Demo stopped. Mongo and demo artifacts were preserved."
    }
}

if ($OpenBrowser -and $Action -ne "stop" -and $Action -ne "quality") {
    Start-Process "http://localhost:8080"
    Start-Process "http://localhost:8025"
}
