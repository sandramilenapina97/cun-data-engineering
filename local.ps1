param([ValidateSet("setup","run","test","token")][string]$Action="test")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
foreach ($folder in "data","secrets") {
    if (!(Test-Path $folder)) { New-Item $folder -ItemType Directory | Out-Null }
}
if ($Action -eq "token") {
    $value = Read-Host "PAT de GitHub (oculto)" -AsSecureString
    [IO.File]::WriteAllText("$PSScriptRoot\secrets\github.txt",[Net.NetworkCredential]::new("",$value).Password)
    return
}
$python = $null
foreach ($candidate in @("$PSScriptRoot\.venv\Scripts\python.exe", "py", "python", "python3")) {
    $command = Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (!$command) { continue }
    $options = @()
    if ($candidate -eq "py") { $options = @("-3.12") }
    $exe = & $command.Source @options -c "import sys; print(sys.executable) if sys.version_info[:2] == (3, 12) else None" 2>$null
    if ($LASTEXITCODE -eq 0 -and $exe) {
        $python = $exe
        break
    }
}
if (!$python) { throw "Instala Python 3.12 con pip o crea un entorno .venv con esa version." }
$env:PYTHONPATH="$PSScriptRoot\.deps"
if (!(Test-Path .deps/pgserver)) {
    & $python -m pip install --target .deps -r requirements.txt
    if ($LASTEXITCODE) { throw "Error instalando dependencias" }
}
switch ($Action) {
    "setup" { & $python src/pipeline.py setup }
    "run" { & $python src/local.py }
    "test" { & $python src/test_local.py }
}
if ($LASTEXITCODE) { throw "Error en $Action" }
