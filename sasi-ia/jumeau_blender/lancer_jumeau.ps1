# Lance le jumeau numérique sous Windows : les trois services de SASI, puis
# Blender avec la maquette et l'extension. À la fermeture de Blender, les
# services s'arrêtent. Équivalent de lancer_jumeau.sh.
#
#   powershell -ExecutionPolicy Bypass -File jumeau_blender\lancer_jumeau.ps1
#   ... -File jumeau_blender\lancer_jumeau.ps1 -SansSasi
#   ... -File jumeau_blender\lancer_jumeau.ps1 -Vitrine
#
# Blender : variable d'environnement BLENDER, sinon l'emplacement d'installation
# habituel. Journaux des services : jumeau_blender\journaux\

param([switch]$SansSasi, [switch]$Vitrine)
$ErrorActionPreference = "Stop"
$Racine = Split-Path -Parent $PSScriptRoot
Set-Location $Racine

$Blender = $env:BLENDER
if (-not $Blender) {
    $Blender = Get-ChildItem "C:\Program Files\Blender Foundation\Blender*\blender.exe" `
        -ErrorAction SilentlyContinue | Sort-Object FullName | Select-Object -Last 1 -ExpandProperty FullName
}
if (-not $Blender -or -not (Test-Path $Blender)) {
    Write-Error "Blender introuvable : définissez la variable BLENDER (chemin de blender.exe)."
}
$Maquette = if ($Vitrine) { "jumeau_blender\usine_SIM01_vitrine.blend" } else { "jumeau_blender\usine_SIM01.blend" }
$Python = Join-Path $Racine "venv\Scripts\python.exe"
$Services = @()

try {
    if (-not $SansSasi) {
        $Mqtt = Test-NetConnection -ComputerName localhost -Port 1883 -WarningAction SilentlyContinue
        if (-not $Mqtt.TcpTestSucceeded) {
            Write-Error "Le serveur MQTT ne répond pas sur localhost:1883 (service Mosquitto démarré ?)."
        }
        if (-not $env:SASI_SITE) { $env:SASI_SITE = "brasserie" }
        New-Item -ItemType Directory -Force "jumeau_blender\journaux" | Out-Null
        foreach ($Module in "connecteur.main", "ia.service", "alertes.service") {
            $Nom = $Module.Split(".")[0]
            $Services += Start-Process -FilePath $Python -ArgumentList "-u", "-m", $Module `
                -RedirectStandardOutput "jumeau_blender\journaux\$Nom.log" `
                -RedirectStandardError "jumeau_blender\journaux\$Nom.erreurs.log" `
                -NoNewWindow -PassThru
            Write-Host "SASI : $Module démarré (journal : jumeau_blender\journaux\$Nom.log)"
        }
        Start-Sleep -Seconds 3
        if ($Services | Where-Object { $_.HasExited }) {
            Write-Error "Un service s'est arrêté au démarrage : voir jumeau_blender\journaux\"
        }
    }
    Write-Host "Blender : vue 3D, touche N, onglet SASI."
    & $Blender $Maquette -P "jumeau_blender\extension_sasi.py" | Out-Default
}
finally {
    foreach ($Service in $Services) {
        if (-not $Service.HasExited) { Stop-Process -Id $Service.Id -Force }
    }
}
