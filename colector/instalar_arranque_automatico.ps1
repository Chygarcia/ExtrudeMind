# Instala el VIGILANTE del colector: una tarea programada que cada 5 minutos arranca el
# colector si no está en marcha (si ya lo está, el colector nuevo no arranca: instancia
# única). Así la captura se recupera sola si se cae.
#
#  - Ejecutado COMO ADMINISTRADOR: la tarea corre como SYSTEM, arranca al iniciar el PC
#    (sin iniciar sesión) y cada 5 min. Es la opción buena para semanas sin vigilancia.
#  - Ejecutado SIN administrador: la tarea es del usuario actual; arranca al iniciar
#    sesión y cada 5 min, pero SOLO con la sesión iniciada (bloquear con Win+L está bien;
#    cerrar sesión o reiniciar el PC sin volver a entrar la detiene).
#
# No para la captura en marcha. Para quitarlo:
#   Unregister-ScheduledTask -TaskName "Colector CV OPC UA" -Confirm:$false

$ErrorActionPreference = "Stop"
$carpeta = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonw = Join-Path (Split-Path (Get-Command python).Source) "pythonw.exe"
$config  = Join-Path $carpeta "inventario\config_proceso.yaml"
$nombre  = "Colector CV OPC UA"
$admin   = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
           ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

Write-Host "Carpeta:  $carpeta"
Write-Host "Python:   $pythonw"
Write-Host "Administrador: $admin"

# Parar limpiamente el colector en marcha para que arranque la versión actual desde la tarea
Remove-Item (Join-Path $carpeta "PAUSADO") -ErrorAction SilentlyContinue
$enMarcha = { Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
              Where-Object { $_.CommandLine -like "*collector.py*" } }
if (& $enMarcha) {
    Write-Host "Parando la captura actual (se reanuda en unos segundos)..."
    New-Item -ItemType File (Join-Path $carpeta "PARAR") -Force | Out-Null
    $t0 = Get-Date
    while ((& $enMarcha) -and ((Get-Date) - $t0).TotalSeconds -lt 30) { Start-Sleep 1 }
}

$accion = New-ScheduledTaskAction -Execute $pythonw `
          -Argument "`"$carpeta\collector.py`" --config `"$config`"" -WorkingDirectory $carpeta
# Cada 5 minutos, indefinidamente (vigilante)
$cada5 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
         -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Days 3650)
$ajustes = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
           -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew `
           -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)

if ($admin) {
    $inicio = New-ScheduledTaskTrigger -AtStartup
    $inicio.Delay = "PT1M"   # 1 minuto tras arrancar Windows, para que la red esté lista
    $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
    $disparadores = @($inicio, $cada5)
} else {
    $usuario = "$env:USERDOMAIN\$env:USERNAME"
    $sesion = New-ScheduledTaskTrigger -AtLogOn -User $usuario
    $principal = New-ScheduledTaskPrincipal -UserId $usuario -LogonType Interactive -RunLevel Limited
    $disparadores = @($sesion, $cada5)
}
Register-ScheduledTask -TaskName $nombre -Action $accion -Trigger $disparadores `
    -Settings $ajustes -Principal $principal -Force | Out-Null
Write-Host "Tarea '$nombre' instalada (vigilante cada 5 min)."

# Evitar que el PC se duerma (con corriente). Puede requerir administrador.
try {
    powercfg /change standby-timeout-ac 0
    powercfg /change hibernate-timeout-ac 0
    Write-Host "Suspensión con corriente desactivada."
} catch { Write-Host "AVISO: no se pudo cambiar la suspensión: $_" }

# Arrancar ya y comprobar
Start-ScheduledTask -TaskName $nombre
Write-Host "Comprobando (20 s)..."
Start-Sleep 20
$log = Get-Content (Join-Path $carpeta "logs\collector.log") -Tail 3
$log | ForEach-Object { Write-Host "  $_" }
if ((& $enMarcha) -and ($log -match "Conectado")) {
    Write-Host ""
    Write-Host "OK: CAPTURA EN MARCHA." -ForegroundColor Green
} else {
    Write-Host ""
    Write-Host "ATENCION: revisar logs\collector.log" -ForegroundColor Red
}
