Write-Host "Starting Nuaver Yang-En POS & QR Ordering System..." -ForegroundColor Green
Write-Host "POS: http://127.0.0.1:8000/pos" -ForegroundColor Cyan
Write-Host "Customer QR Example (Table 1): http://127.0.0.1:8000/t/table-1" -ForegroundColor Cyan
Set-Location $PSScriptRoot
& "$PSScriptRoot\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8000
