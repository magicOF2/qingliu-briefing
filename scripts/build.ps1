[CmdletBinding()]
param(
    [switch]$SkipTests,
    [string]$OutputDir = "dist"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "==> 构建前端"
Push-Location frontend
if (-not (Test-Path "node_modules")) {
    npm ci
}
npm run build
Pop-Location

if (-not $SkipTests) {
    Write-Host "==> 运行后端测试"
    if (-not (Test-Path ".venv\Scripts\python.exe")) {
        python -m venv .venv
        .\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
    }
    .\.venv\Scripts\python.exe -m pytest -q
}

Write-Host "==> PyInstaller 打包"
if (-not (Test-Path ".venv\Scripts\pyinstaller.exe")) {
    throw "未找到 PyInstaller，请先执行 .\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt"
}
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean --distpath $OutputDir --workpath build\pyinstaller scripts\QingliuBrief.spec

Write-Host "==> 完成：$OutputDir\QingliuBrief\QingliuBrief.exe"
