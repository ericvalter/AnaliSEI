#Requires -Version 5.1
<#
.SYNOPSIS
Traz os dados do AnaliSEI do Docker para a versao sem Docker.
.DESCRIPTION
Chamado por exportar-dados-do-docker.bat. Executar uma vez, com o Docker
Desktop aberto. Copia o banco (PostgreSQL -> SQLite) e os PDFs originais
para %LOCALAPPDATA%\AnaliSEI\dados e confere as quantidades. Nada e
apagado: os volumes do Docker continuam intactos, e uma pasta de dados
anterior e renomeada, nunca substituida.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Base = Join-Path $env:LOCALAPPDATA 'AnaliSEI'
$Data = Join-Path $Base 'dados'
$Export = '/tmp/analisei-exportacao'

function Step($text) { Write-Host ''; Write-Host "== $text" -ForegroundColor Cyan }

function Test-Native([scriptblock]$command) {
    # Windows PowerShell trata stderr redirecionado como erro; aqui so importa o codigo de saida.
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & $command *> $null } catch { }
    $ok = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $previous
    return $ok
}

function Invoke-Compose {
    & docker compose @args
    if ($LASTEXITCODE -ne 0) { throw "O comando 'docker compose $args' falhou. Nada foi apagado." }
}

Write-Host 'AnaliSEI - trazer dados do Docker' -ForegroundColor Green
Set-Location -LiteralPath $Root

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw 'Nao encontrei o Docker neste computador.'
}
if (-not (Test-Native { docker info })) {
    throw 'O Docker nao esta respondendo. Abra o Docker Desktop, espere ele terminar de iniciar e rode este arquivo de novo.'
}

# A versao sem Docker nao pode estar aberta durante a copia.
try {
    $health = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 -Uri 'http://127.0.0.1:8001/api/v1/health' |
        Select-Object -ExpandProperty Content | ConvertFrom-Json
    if ($health.task_mode -eq 'local') {
        throw 'Feche a janela do AnaliSEI sem Docker (iniciar.bat) e rode este arquivo de novo.'
    }
}
catch [System.Net.WebException] { }

Step 'Ligando o AnaliSEI do Docker'
Invoke-Compose up -d web
$ready = $false
for ($i = 0; $i -lt 90; $i++) {
    if (Test-Native { docker compose exec -T web python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3)" }) {
        $ready = $true; break
    }
    Start-Sleep -Seconds 2
}
if (-not $ready) { throw 'O AnaliSEI do Docker nao respondeu. Nada foi copiado nem apagado.' }
# Pausa a fila para que nada mude durante a copia.
Invoke-Compose stop worker scheduler

Step 'Copiando o banco'
Invoke-Compose exec -T web rm -rf $Export
Invoke-Compose cp (Join-Path $PSScriptRoot 'docker_para_sqlite.py') 'web:/tmp/docker_para_sqlite.py'
Invoke-Compose exec -T -e PYTHONPATH=/app web python /tmp/docker_para_sqlite.py "$Export/analisei.db"

Step 'Copiando os PDFs originais'
New-Item -ItemType Directory -Force -Path $Base | Out-Null
if (Test-Path -LiteralPath $Data) {
    $previous = Join-Path $Base ('dados-anterior-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
    Rename-Item -LiteralPath $Data -NewName (Split-Path -Leaf $previous)
    Write-Host "A pasta de dados que ja existia foi guardada em $previous"
}
New-Item -ItemType Directory -Force -Path $Data | Out-Null
Invoke-Compose cp 'web:/data/.' $Data
Invoke-Compose cp "web:$Export/analisei.db" (Join-Path $Data 'analisei.db')

$expected = [int]((& docker compose exec -T web sh -c 'ls -1 /data/originals | wc -l') | Out-String).Trim()
$originals = Join-Path $Data 'originals'
$copied = if (Test-Path -LiteralPath $originals) { @(Get-ChildItem -LiteralPath $originals -File).Count } else { 0 }
Write-Host "  PDFs originais: $copied de $expected"
if ($copied -ne $expected) {
    throw 'A quantidade de PDFs copiados nao confere. Os dados do Docker continuam intactos; rode este arquivo de novo.'
}

Step 'Parando o Docker'
Invoke-Compose exec -T web rm -rf $Export /tmp/docker_para_sqlite.py
Invoke-Compose stop

Write-Host ''
Write-Host 'Pronto. Seus dados foram copiados para:' -ForegroundColor Green
Write-Host "  $Data"
Write-Host ''
Write-Host 'Agora:'
Write-Host '  1. Feche o Docker Desktop (icone perto do relogio > Quit).'
Write-Host '  2. Rode iniciar.bat e confira suas analises e PDFs.'
Write-Host ''
Write-Host 'Os dados continuam tambem no Docker. So remova o Docker depois de conferir.'
