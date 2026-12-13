<#
.SYNOPSIS  [S4-5] React 대시보드 개발 서버(기본 http://127.0.0.1:5173). /api 요청은 백엔드로 프록시한다(SSE 포함). 중지: Ctrl+C
.EXAMPLE   .\scripts\start-frontend.ps1
.EXAMPLE   .\scripts\start-frontend.ps1 -Port 5174 -BackendPort 8002
#>
param([int]$Port = 5173, [int]$BackendPort = 8001)
. "$PSScriptRoot\_common.ps1"
if (-not (Test-Path (Join-Path $Frontend 'node_modules'))) { throw "프런트엔드 의존성이 없습니다. .\scripts\setup.ps1 을 실행하세요." }
Write-Step "프런트엔드 시작 http://127.0.0.1:$Port → 백엔드 127.0.0.1:$BackendPort  (중지: Ctrl+C)"
Invoke-WithEnv @{ SS01_BACKEND_URL = "http://127.0.0.1:$BackendPort" } {
    Push-Location $Frontend
    try { npx vite --host 127.0.0.1 --port $Port --strictPort } finally { Pop-Location }
}
