# Registers the two scheduled tasks for the jobs tool with laptop-friendly settings:
# run on battery, don't stop when unplugged, and catch up on a missed 9 AM run when the PC wakes.
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path

$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 3)

# Daily search at 9:00 AM
$daily = New-ScheduledTaskAction -Execute "$dir\run.bat" -WorkingDirectory $dir
$at9 = New-ScheduledTaskTrigger -Daily -At "9:00"
Register-ScheduledTask -TaskName "JadaratJobs" -Action $daily -Trigger $at9 -Settings $settings -Force | Out-Null
Write-Host "OK: JadaratJobs (daily 09:00)"

# "Update now" watcher every 5 minutes, no window
$py = "$dir\.venv\Scripts\pythonw.exe"
if (Test-Path $py) {
    $watch = New-ScheduledTaskAction -Execute $py -Argument "`"$dir\refresh_watch.py`"" -WorkingDirectory $dir
    $every5 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
    Register-ScheduledTask -TaskName "JadaratJobsRefresh" -Action $watch -Trigger $every5 -Settings $settings -Force | Out-Null
    Write-Host "OK: JadaratJobsRefresh (every 5 minutes)"
} else {
    Write-Host "Missing .venv - run install.bat first"
}
