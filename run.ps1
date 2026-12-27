$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (Get-Command py -ErrorAction SilentlyContinue) {
    py -3 main.py @args
} elseif (Get-Command python3 -ErrorAction SilentlyContinue) {
    python3 main.py @args
} else {
    python main.py @args
}
