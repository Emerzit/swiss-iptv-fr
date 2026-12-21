param([Parameter(Mandatory=$true)][string]$PythonExe)
$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
$scriptPath = Join-Path $projectDirectory 'tools\scheduler_tick.py'
$taskName = 'Swiss IPTV FR - Planificateur'
$arguments = '"' + $scriptPath + '"'
$existing = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($existing -and -not ($existing.Actions.Arguments -contains $arguments)) {
    throw 'Une autre installation utilise déjà ce nom de tâche.'
}
$action = New-ScheduledTaskAction -Execute $PythonExe -Argument $arguments -WorkingDirectory $projectDirectory
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
# The worker has its own task/process job. It survives completion of the short scheduler tick.
$workerName = 'Swiss IPTV FR - Traitement'
$workerScript = Join-Path $projectDirectory 'tools\app_worker.py'
$workerArguments = '"' + $workerScript + '"'
$worker = Get-ScheduledTask -TaskName $workerName -ErrorAction SilentlyContinue
if ($worker -and -not ($worker.Actions.Arguments -contains $workerArguments)) {
    throw 'Une autre installation utilise déjà ce nom de traitement.'
}
$workerAction = New-ScheduledTaskAction -Execute $PythonExe -Argument $workerArguments -WorkingDirectory $projectDirectory
$workerSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 12) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $workerName -Action $workerAction -Principal $principal -Settings $workerSettings -Description 'Traiter la file Swiss IPTV FR à la demande, puis quitter.' -Force | Out-Null
$triggers = @(
    (New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)),
    (New-ScheduledTaskTrigger -AtLogOn -User $identity)
)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Seconds 50) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $triggers -Principal $principal -Settings $settings -Description 'Exécuter les recherches et mises à jour définies dans le centre de contrôle Swiss IPTV FR.' -Force | Out-Null
# Migrate only this project's old task, after the replacement has been registered successfully.
$oldName = 'Swiss IPTV FR - Mise a jour GitHub'
$old = Get-ScheduledTask -TaskName $oldName -ErrorAction SilentlyContinue
$oldScript = Join-Path $projectDirectory 'tools\scheduled_update.py'
if ($old -and ($old.Actions.Arguments -contains ('"' + $oldScript + '"'))) {
    Disable-ScheduledTask -TaskName $oldName | Out-Null
}
Write-Output 'Planificateur activé ; aucune élévation administrateur requise.'
