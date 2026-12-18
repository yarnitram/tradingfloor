@echo off
setlocal
cd /d "%~dp0"
set "DISCORD_WEBHOOK="
echo Trading Floor - MEXC paper scanner
docker compose -p tradingfloor config --quiet || goto fail
docker info --format "{{.ServerVersion}}" || goto fail
if not exist data\market mkdir data\market
docker compose -p tradingfloor up -d --build || goto fail
docker compose -p tradingfloor ps
echo Waiting for a fresh scanner report...
powershell.exe -NoProfile -Command "$until=(Get-Date).AddMinutes(3); do { try { $page=(Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8787/' -TimeoutSec 4).Content; if ($page -match 'const d=(.+), \$=x=>') { $report=ConvertFrom-Json -InputObject $Matches[1]; if ($report.mode -eq 'Market data' -and $report.checked -gt [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()-120) { if ($report.errors.Count) { Write-Warning ($report.errors -join ' / '); exit 2 }; Write-Host 'Market scan successful' $report.asof; exit 0 } } } catch {} ; Start-Sleep -Seconds 3 } while ((Get-Date) -lt $until); exit 1"
if errorlevel 1 goto check
start "" "http://127.0.0.1:8787/"
exit /b 0
:check
echo No verified clean scan yet. Check the logs below.
docker compose -p tradingfloor logs --tail 15 scanner
:fail
echo Check Docker Desktop and the output above. No live trading is enabled.
pause
exit /b 1
