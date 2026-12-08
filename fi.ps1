# PowerShell equivalent of `make <target>` for Windows machines without make.
#   .\fi.ps1 setup ; .\fi.ps1 up ; .\fi.ps1 seed ; .\fi.ps1 dev
param([Parameter(Mandatory = $true)][string]$Task)
$py = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "python" }
& $py scripts\tasks.py $Task
exit $LASTEXITCODE
