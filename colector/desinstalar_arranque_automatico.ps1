# Para la captura y QUITA la tarea programada de este PC.
# Usar al pasar la captura a otro PC: solo puede haber UN PC capturando a la vez
# (el PLC tiene un cupo limitado de variables vigiladas).
#
# EJECUTAR COMO ADMINISTRADOR: clic derecho en 7_desinstalar_arranque_automatico.bat ->
# "Ejecutar como administrador".

$carpeta = Split-Path -Parent $MyInvocation.MyCommand.Path
$nombre  = "Colector CV OPC UA"

# 1. Pausa (que nada lo vuelva a arrancar) y parada limpia
New-Item -ItemType File (Join-Path $carpeta "PAUSADO") -Force | Out-Null
New-Item -ItemType File (Join-Path $carpeta "PARAR") -Force | Out-Null
Write-Host "Parando la captura..."
$t0 = Get-Date
while ((Test-Path (Join-Path $carpeta "PARAR")) -and ((Get-Date) - $t0).TotalSeconds -lt 30) {
    Start-Sleep 1
}
if (Test-Path (Join-Path $carpeta "PARAR")) {
    Remove-Item (Join-Path $carpeta "PARAR")
    Write-Host "La captura no respondió (quizá no estaba en marcha)."
} else {
    Write-Host "Captura detenida limpiamente (el PLC libera la sesión al momento)."
}

# 2. Quitar la tarea programada
if (Get-ScheduledTask -TaskName $nombre -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $nombre -Confirm:$false
    Write-Host "Tarea '$nombre' eliminada."
} else {
    Write-Host "No había tarea '$nombre'."
}
Get-Content (Join-Path $carpeta "logs\collector.log") -Tail 2
Write-Host ""
Write-Host "Este PC ya NO captura. Se puede arrancar la captura en el PC nuevo." -ForegroundColor Green
