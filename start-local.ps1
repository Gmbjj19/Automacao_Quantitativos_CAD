# AI Structural Quantity Intelligence — Local Dev Launcher
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Iniciando Backend FastAPI em http://127.0.0.1:8000 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location '$Root\backend'; .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
)

Write-Host "Iniciando Frontend Enterprise em http://localhost:5174 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location '$Root\frontend'; npm.cmd run dev"
)

Write-Host "Swagger OpenAPI: http://127.0.0.1:8000/docs" -ForegroundColor Green
Write-Host "Interface Web:   http://localhost:5174" -ForegroundColor Green
