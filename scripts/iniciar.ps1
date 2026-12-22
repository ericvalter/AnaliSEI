#Requires -Version 5.1
<#
.SYNOPSIS
Inicia o AnaliSEI no Windows, sem Docker.
.DESCRIPTION
Chamado por iniciar.bat. Na primeira vez, prepara o que falta (Python,
Node.js para montar a interface e Tesseract com portugues para o OCR),
usando o winget do Windows. Nas proximas vezes, apenas inicia o servidor,
o trabalhador de fila e abre o navegador. Os dados ficam em
%LOCALAPPDATA%\AnaliSEI\dados, ou na pasta escolhida no proprio AnaliSEI
(gravada em local-dos-dados.txt). Fechar a janela encerra o AnaliSEI.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$Frontend = Join-Path $Root 'frontend'
$Base = Join-Path $env:LOCALAPPDATA 'AnaliSEI'
$Data = Join-Path $Base 'dados'
# The user may pick another folder in the app; it is copied at the next start.
$Pointer = Join-Path $Base 'local-dos-dados.txt'
$MoveRequest = Join-Path $Base 'mudar-dados-para.txt'
if (Test-Path -LiteralPath $Pointer) {
    $chosen = (Get-Content -LiteralPath $Pointer -Raw -Encoding UTF8).Trim()
    if ($chosen) { $Data = $chosen }
}
$Venv = Join-Path $Base 'python'
$Port = 8001
$Address = "http://localhost:$Port"

function Say($text) { Write-Host $text }
function Step($text) { Write-Host ''; Write-Host "== $text" -ForegroundColor Cyan }

function Test-Winget {
    return [bool](Get-Command winget -ErrorAction SilentlyContinue)
}

function Install-WithWinget($id, $name, [switch]$User) {
    if (-not (Test-Winget)) {
        throw "Nao encontrei o winget (Instalador de Aplicativos do Windows) para instalar $name. Instale $name manualmente e rode iniciar.bat de novo."
    }
    Say "Instalando $name. Se o Windows pedir permissao, clique em Sim."
    $arguments = @('install', '--id', $id, '-e', '--silent',
        '--accept-package-agreements', '--accept-source-agreements')
    if ($User) { $arguments += @('--scope', 'user') }
    & winget @arguments
    # O winget devolve um codigo diferente de zero quando o pacote ja existe;
    # quem chama confere se o programa ficou disponivel.
}

function Get-PythonCommand {
    $candidates = @(
        @{ exe = 'py'; args = @('-3.12') },
        @{ exe = 'py'; args = @('-3.13') },
        @{ exe = (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'); args = @() },
        @{ exe = (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'); args = @() },
        @{ exe = 'python'; args = @() }
    )
    foreach ($c in $candidates) {
        if (-not (Get-Command $c.exe -ErrorAction SilentlyContinue)) { continue }
        try {
            $ok = & $c.exe @($c.args) -c 'import sys; print(sys.version_info[:2] in ((3, 12), (3, 13)))' 2>$null
            if ($LASTEXITCODE -eq 0 -and "$ok".Trim() -eq 'True') { return $c }
        }
        catch { }
    }
    return $null
}

function Get-FileHashText($path) {
    return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
}

function Get-FrontendStamp($folder) {
    # Arquivos de codigo da interface (sem node_modules e dist).
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $files = @(Get-ChildItem -LiteralPath $folder -File)
    foreach ($sub in @('src', 'public')) {
        $path = Join-Path $folder $sub
        if (Test-Path -LiteralPath $path) { $files += Get-ChildItem -LiteralPath $path -Recurse -File }
    }
    $lines = $files |
        Sort-Object FullName |
        ForEach-Object { $_.FullName.Substring($folder.Length + 1) + ':' + (Get-FileHashText $_.FullName) }
    $bytes = [System.Text.Encoding]::UTF8.GetBytes(($lines -join "`n"))
    return ([BitConverter]::ToString($sha.ComputeHash($bytes))).Replace('-', '')
}

function Get-Health {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 -Uri "http://127.0.0.1:$Port/api/v1/health"
        return ($response.Content | ConvertFrom-Json)
    }
    catch { return $null }
}

function Test-PortBusy {
    $client = New-Object System.Net.Sockets.TcpClient
    try { return $client.ConnectAsync('127.0.0.1', $Port).Wait(700) }
    catch { return $false }
    finally { $client.Dispose() }
}

Write-Host 'AnaliSEI - inicio sem Docker' -ForegroundColor Green
New-Item -ItemType Directory -Force -Path $Base, $Data | Out-Null

# 0. Ja esta aberto, ou o Docker ocupa a porta?
if (Test-PortBusy) {
    $health = Get-Health
    if ($health -and $health.task_mode -eq 'local') {
        Say "O AnaliSEI ja esta aberto em $Address"
        try { Start-Process $Address } catch { }
        exit 0
    }
    if ($health) {
        throw "A versao do Docker do AnaliSEI esta usando a porta $Port. Se ainda nao trouxe seus dados, rode exportar-dados-do-docker.bat. Se ja trouxe, feche o Docker Desktop e rode iniciar.bat de novo."
    }
    throw "Outro programa esta usando a porta $Port. Feche-o e rode iniciar.bat de novo."
}

function Get-FolderSummary($folder) {
    $files = @(Get-ChildItem -LiteralPath $folder -Recurse -File -Force -ErrorAction Stop)
    $bytes = ($files | Measure-Object -Property Length -Sum).Sum
    return @{ count = $files.Count; bytes = [int64]$bytes }
}

# Mudanca de local pedida no AnaliSEI: copia com o aplicativo fechado e preserva a pasta antiga.
if (Test-Path -LiteralPath $MoveRequest) {
    $target = (Get-Content -LiteralPath $MoveRequest -Raw -Encoding UTF8).Trim()
    Step 'Mudando a pasta de dados'
    try {
        if (-not $target -or -not [IO.Path]::IsPathRooted($target)) { throw 'Caminho invalido.' }
        if ((Test-Path -LiteralPath $target) -and
            @(Get-ChildItem -LiteralPath $target -Force).Count -gt 0) {
            throw 'A pasta de destino ja tem arquivos.'
        }
        Say "Copiando $Data para $target ..."
        New-Item -ItemType Directory -Force -Path $target | Out-Null
        & robocopy $Data $target /E /COPY:DAT /R:2 /W:2 /NFL /NDL /NP /NJH | Out-Host
        if ($LASTEXITCODE -ge 8) { throw "A copia falhou (robocopy $LASTEXITCODE)." }
        $from = Get-FolderSummary $Data
        $to = Get-FolderSummary $target
        if ($from.count -ne $to.count -or $from.bytes -ne $to.bytes) {
            throw 'A copia nao confere com a pasta original.'
        }
        Set-Content -LiteralPath $Pointer -Value $target -Encoding UTF8
        Write-Host "Dados copiados para $target ($($to.count) arquivos)." -ForegroundColor Green
        Write-Host "A pasta antiga foi mantida em $Data. Depois de conferir, voce pode apaga-la."
        $Data = $target
    }
    catch {
        Write-Warning "Os dados nao foram mudados de lugar: $($_.Exception.Message) O AnaliSEI continua usando $Data."
    }
    finally {
        Remove-Item -LiteralPath $MoveRequest -Force -ErrorAction SilentlyContinue
    }
}

# Aviso para quem ainda tem os dados no Docker.
$database = Join-Path $Data 'analisei.db'
if (-not (Test-Path -LiteralPath $database) -and (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Host ''
    Write-Host 'Ainda nao ha dados do AnaliSEI neste computador fora do Docker.' -ForegroundColor Yellow
    Write-Host 'Se voce usava o AnaliSEI pelo Docker, responda N e rode antes'
    Write-Host 'exportar-dados-do-docker.bat para trazer suas analises e PDFs.'
    $answer = Read-Host 'Comecar com o AnaliSEI vazio? (S/N)'
    if ($answer -notmatch '^[sS]') { exit 0 }
}

# 1. Python
Step 'Python'
$python = Get-PythonCommand
if (-not $python) {
    Install-WithWinget 'Python.Python.3.12' 'Python 3.12' -User
    $python = Get-PythonCommand
    if (-not $python) {
        throw 'O Python 3.12 nao ficou disponivel. Feche esta janela e rode iniciar.bat de novo; se persistir, instale o Python 3.12 de python.org.'
    }
}
$venvPython = Join-Path $Venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    Say 'Criando o ambiente do AnaliSEI...'
    & $python.exe @($python.args) -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw 'Nao foi possivel criar o ambiente Python.' }
}
$requirements = Join-Path $Backend 'requirements.txt'
$requirementsStamp = Join-Path $Venv 'analisei-requirements.sha256'
$wanted = Get-FileHashText $requirements
$current = if (Test-Path -LiteralPath $requirementsStamp) { (Get-Content -LiteralPath $requirementsStamp -Raw).Trim() } else { '' }
if ($wanted -ne $current) {
    Say 'Instalando os componentes do AnaliSEI (alguns minutos na primeira vez)...'
    & $venvPython -m pip install --disable-pip-version-check -q --upgrade pip
    & $venvPython -m pip install --disable-pip-version-check --no-warn-script-location -q -r $requirements
    if ($LASTEXITCODE -ne 0) { throw 'A instalacao dos componentes Python falhou. Confira a internet e rode iniciar.bat de novo.' }
    Set-Content -LiteralPath $requirementsStamp -Value $wanted
}
Say 'Pronto.'

# 2. Interface (montada com Node.js somente quando o codigo muda)
Step 'Interface'
$dist = Join-Path $Frontend 'dist'
$webStamp = Join-Path $Base 'interface.sha256'
$wantedWeb = Get-FrontendStamp $Frontend
$currentWeb = if (Test-Path -LiteralPath $webStamp) { (Get-Content -LiteralPath $webStamp -Raw).Trim() } else { '' }
if ($wantedWeb -ne $currentWeb -or -not (Test-Path -LiteralPath (Join-Path $dist 'index.html'))) {
    $nodeDir = $null
    $node = Get-Command node -ErrorAction SilentlyContinue
    if ($node) { $nodeDir = Split-Path -Parent $node.Source }
    elseif (Test-Path (Join-Path $env:ProgramFiles 'nodejs\node.exe')) { $nodeDir = Join-Path $env:ProgramFiles 'nodejs' }
    if ($nodeDir) {
        $major = [int]((& (Join-Path $nodeDir 'node.exe') --version).TrimStart('v').Split('.')[0])
        if ($major -lt 22) { $nodeDir = $null }
    }
    if (-not $nodeDir) {
        Install-WithWinget 'OpenJS.NodeJS.LTS' 'Node.js'
        $nodeDir = Join-Path $env:ProgramFiles 'nodejs'
        if (-not (Test-Path (Join-Path $nodeDir 'node.exe'))) {
            throw 'O Node.js nao ficou disponivel. Feche esta janela e rode iniciar.bat de novo.'
        }
    }
    $env:PATH = "$nodeDir;$env:PATH"
    $npm = Join-Path $nodeDir 'npm.cmd'
    Say 'Montando a interface...'
    Push-Location $Frontend
    try {
        & $npm ci --no-audit --no-fund --loglevel=error
        if ($LASTEXITCODE -ne 0) { throw 'A instalacao da interface falhou.' }
        & $npm run build
        if ($LASTEXITCODE -ne 0) { throw 'A montagem da interface falhou.' }
    }
    finally { Pop-Location }
    Set-Content -LiteralPath $webStamp -Value $wantedWeb
}
Say 'Pronto.'

# 3. OCR em portugues (opcional: PDFs com texto funcionam sem ele)
Step 'OCR (Tesseract)'
$tesseractDir = $null
foreach ($dir in @((Join-Path $env:ProgramFiles 'Tesseract-OCR'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Tesseract-OCR'))) {
    if (Test-Path (Join-Path $dir 'tesseract.exe')) { $tesseractDir = $dir; break }
}
if (-not $tesseractDir) {
    $found = Get-Command tesseract -ErrorAction SilentlyContinue
    if ($found) { $tesseractDir = Split-Path -Parent $found.Source }
}
if (-not $tesseractDir) {
    try {
        Install-WithWinget 'UB-Mannheim.TesseractOCR' 'Tesseract (OCR)'
    }
    catch { Write-Warning $_.Exception.Message }
    if (Test-Path (Join-Path $env:ProgramFiles 'Tesseract-OCR\tesseract.exe')) {
        $tesseractDir = Join-Path $env:ProgramFiles 'Tesseract-OCR'
    }
}
if ($tesseractDir) {
    $env:PATH = "$tesseractDir;$env:PATH"
    $installedData = Join-Path $tesseractDir 'tessdata'
    if (-not (Test-Path (Join-Path $installedData 'por.traineddata'))) {
        # Pasta propria com o idioma portugues e os arquivos do instalador.
        $tessdata = Join-Path $Base 'tessdata'
        New-Item -ItemType Directory -Force -Path $tessdata | Out-Null
        if (Test-Path $installedData) {
            Get-ChildItem -LiteralPath $installedData -Filter '*.traineddata' |
                Where-Object { -not (Test-Path (Join-Path $tessdata $_.Name)) } |
                Copy-Item -Destination $tessdata
        }
        $por = Join-Path $tessdata 'por.traineddata'
        if (-not (Test-Path $por)) {
            Say 'Baixando o idioma portugues do OCR...'
            try {
                Invoke-WebRequest -UseBasicParsing -OutFile "$por.part" `
                    -Uri 'https://github.com/tesseract-ocr/tessdata_fast/raw/main/por.traineddata'
                Move-Item -LiteralPath "$por.part" -Destination $por
            }
            catch { Write-Warning 'Nao foi possivel baixar o portugues do OCR; tentarei na proxima vez.' }
        }
        $env:TESSDATA_PREFIX = $tessdata
    }
    Say 'Pronto.'
}
else {
    Write-Warning 'OCR indisponivel: PDFs com texto funcionam; paginas digitalizadas ficarao como leitura parcial.'
}

# 4. Banco e inicio
Step 'Iniciando'
Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
$env:DATA_DIR = $Data
$env:ANALISEI_HOME = $Base
$env:TASK_MODE = 'local'
$env:WEB_DIR = $dist
$env:OCR_LANG = 'por'
$env:PYTHONUTF8 = '1'
Push-Location $Backend
try {
    & $venvPython -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'A atualizacao do banco falhou; nada foi apagado.' }
    $worker = Start-Process -FilePath $venvPython -ArgumentList '-m', 'app.worker' `
        -WorkingDirectory $Backend -NoNewWindow -PassThru
    $api = Start-Process -FilePath $venvPython -WorkingDirectory $Backend -NoNewWindow -PassThru `
        -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$Port", '--log-level', 'warning'
    $ready = $false
    for ($i = 0; $i -lt 60 -and -not $api.HasExited; $i++) {
        if (Get-Health) { $ready = $true; break }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) { throw 'O AnaliSEI nao respondeu. Veja as mensagens acima.' }
    Write-Host ''
    Write-Host "AnaliSEI aberto em $Address" -ForegroundColor Green
    Write-Host "Dados em $Data"
    Write-Host 'Deixe esta janela aberta enquanto usa o AnaliSEI. Feche-a para encerrar.'
    try { Start-Process $Address } catch { Write-Host "Abra $Address no navegador." }
    $api.WaitForExit()
}
finally {
    Pop-Location
    foreach ($p in @($api, $worker)) {
        if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
    }
}
