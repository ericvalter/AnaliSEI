#Requires -Version 5.1
#Requires -RunAsAdministrator
<#
.SYNOPSIS
Configura http://analisei:8000 para a instalacao local do AnaliSEI.
.DESCRIPTION
Adiciona somente o nome analisei ao arquivo hosts do Windows.
Preserva as outras entradas, cria backup antes da primeira alteracao e
nao substitui um endereco diferente que ja esteja associado a esse nome.
Execute uma vez, em PowerShell aberto como administrador.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$aliasName = 'analisei'
$localAddress = '127.0.0.1'
$hostsPath = Join-Path $env:SystemRoot 'System32\drivers\etc\hosts'

if (-not (Test-Path -LiteralPath $hostsPath -PathType Leaf)) {
    throw "Arquivo hosts nao encontrado: $hostsPath"
}

# Detecta BOM e preserva a codificacao ao acrescentar a entrada.
$reader = [System.IO.StreamReader]::new(
    $hostsPath, [System.Text.Encoding]::Default, $true
)
try {
    $original = $reader.ReadToEnd()
    $encoding = $reader.CurrentEncoding
}
finally {
    $reader.Dispose()
}

$addresses = @(
    foreach ($rawLine in ($original -split '\r?\n')) {
        $line = ($rawLine -split '#', 2)[0].Trim()
        if (-not $line) { continue }
        $parts = $line -split '\s+'
        if ($parts.Count -gt 1 -and $parts[1..($parts.Count - 1)] -contains $aliasName) {
            $parts[0]
        }
    }
)

$conflicts = @($addresses | Where-Object { $_ -ne $localAddress })
if ($conflicts.Count -gt 0) {
    throw "O nome analisei ja aponta para outro endereco ($($conflicts -join ', ')). Confira o arquivo hosts antes de continuar. Nenhuma entrada foi alterada."
}

if ($addresses.Count -eq 0) {
    $timestamp = Get-Date -Format 'yyyyMMddHHmmssfff'
    $backupPath = "$hostsPath.analisei.$timestamp.bak"
    Copy-Item -LiteralPath $hostsPath -Destination $backupPath -ErrorAction Stop
    [System.IO.File]::AppendAllText(
        $hostsPath,
        "`r`n127.0.0.1 analisei # AnaliSEI local`r`n",
        $encoding
    )
    Write-Host "Entrada adicionada. Backup: $backupPath"
}
else {
    Write-Host 'O nome analisei ja esta configurado para 127.0.0.1.'
}

& "$env:SystemRoot\System32\ipconfig.exe" /flushdns | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Warning 'A entrada foi preservada, mas nao foi possivel limpar o cache DNS. Tente novamente apos reiniciar o navegador.'
}
Write-Host 'Com a aplicacao em execucao, abra http://analisei:8000'
