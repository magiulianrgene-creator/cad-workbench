# Use the project virtual environment when present, then the active Python.
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (!(Test-Path -LiteralPath $python)) {
    $python = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
}
& $python -X utf8 -m cad_workbench @args
exit $LASTEXITCODE
