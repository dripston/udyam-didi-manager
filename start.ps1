# Starts the Udyam Didi backend and a Cloudflare quick tunnel, then prints the public URL.
# Usage:  powershell -ExecutionPolicy Bypass -File start.ps1  [-Seed]
param([switch]$Seed)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force data | Out-Null

if ($Seed) { uv run python -m scripts.seed_demo --reset }

# Stop an earlier backend on port 8000, if any.
Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue |
  ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -Confirm:$false }

Start-Process -WindowStyle Hidden -FilePath "uv" -ArgumentList "run","uvicorn","app.main:app","--port","8000" `
  -RedirectStandardOutput data\server.log -RedirectStandardError data\server.err
Start-Sleep 5
Write-Host "Backend:  http://localhost:8000   (docs at /docs)"

Remove-Item data\tunnel.log -ErrorAction SilentlyContinue
Start-Process -WindowStyle Hidden -FilePath "cloudflared" -ArgumentList "tunnel","--url","http://localhost:8000","--logfile","data\tunnel.log"
$url = $null
for ($i = 0; $i -lt 30 -and -not $url; $i++) {
  Start-Sleep 1
  if (Test-Path data\tunnel.log) {
    $m = Select-String -Path data\tunnel.log -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" | Select-Object -First 1
    if ($m) { $url = $m.Matches[0].Value }
  }
}
if (-not $url) { Write-Host "Tunnel URL not found yet; check data\tunnel.log"; exit 1 }
Write-Host "Tunnel:   $url"

$envFile = Get-Content .env -Raw
$old = ([regex]::Match($envFile, "(?m)^PUBLIC_BASE_URL=(.*)$")).Groups[1].Value.Trim()
if ($old -ne $url) {
  [IO.File]::WriteAllText("$PSScriptRoot\.env", ($envFile -replace "(?m)^PUBLIC_BASE_URL=.*$", "PUBLIC_BASE_URL=$url"))
  Write-Host ""
  Write-Host "The tunnel URL CHANGED (was $old)."
  Write-Host "The Sarvam agent's 10 tools still point at the old URL. Update them to:"
  Write-Host "  $url/voice/..."
  Write-Host "Then restart this script so the backend picks up the new PUBLIC_BASE_URL."
}
