$ErrorActionPreference = "Stop"

$Python = "C:\Users\lorin\AppData\Local\Programs\Python\Python310\python.exe"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path

Set-Location $ProjectDir

& $Python -m pip install -r requirements.txt

if (Test-Path -LiteralPath "$ProjectDir\dist") {
    Remove-Item -LiteralPath "$ProjectDir\dist" -Recurse -Force
}

if (Test-Path -LiteralPath "$ProjectDir\build") {
    Remove-Item -LiteralPath "$ProjectDir\build" -Recurse -Force
}

& $Python -m PyInstaller --clean --noconfirm ContadorFluxoV2.spec

Copy-Item -LiteralPath "$ProjectDir\config.json" -Destination "$ProjectDir\dist\ContadorFluxoV2\config.json" -Force
Copy-Item -LiteralPath "$ProjectDir\yolov8n.pt" -Destination "$ProjectDir\dist\ContadorFluxoV2\yolov8n.pt" -Force
Copy-Item -LiteralPath "$ProjectDir\app_icon.ico" -Destination "$ProjectDir\dist\ContadorFluxoV2\app_icon.ico" -Force

Write-Host ""
Write-Host "Build concluido em:"
Write-Host "$ProjectDir\dist\ContadorFluxoV2"
Write-Host ""
Write-Host "Executaveis:"
Write-Host "  ContadorFluxoV2.exe --no-preview"
Write-Host "  CalibradorFluxoV2.exe"
Write-Host "  ContadorFluxoV2Tray.exe"
