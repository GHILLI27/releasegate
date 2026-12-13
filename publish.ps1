# Run from anywhere:  powershell -ExecutionPolicy Bypass -File D:\ReleaseGate\publish.ps1
$ErrorActionPreference = "Stop"
Set-Location "D:\ReleaseGate"
if (-not (Test-Path ".git")) { git init | Out-Null }
git branch -M main
git add -A
git commit -m "ReleaseGate: pay-on-release escrow Intelligent Contract with Studio evidence" 2>$null
$remote = git remote
if ($remote -notcontains "origin") { git remote add origin https://github.com/GHILLI27/releasegate.git }
git push -u origin main
Write-Host "Done: https://github.com/GHILLI27/releasegate"
