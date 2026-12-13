<#
.SYNOPSIS  [S4-5] React 대시보드 개발 서버(기본 http://127.0.0.1:5173). /api 요청은 백엔드로 프록시한다(SSE 포함). 중지: Ctrl+C
.NOTES     시작 전에 확인한다(다른 프로세스를 끄거나 파일을 지우지 않는다).
             - 이 프로젝트의 Vite 개발 서버가 이미 떠 있으면: 그 주소와 PID를 알려 주고 종료 코드 1로 끝난다.
               (Vite는 같은 프로젝트의 두 번째 개발 서버를 포트와 관계없이 막는다. 일부러 하나 더 띄울 때만 -BypassViteLock)
             - 포트를 다른 프로그램이 쓰고 있으면: 프로그램 이름·PID와 바로 쓸 수 있는 빈 포트 명령을 알려 주고 종료 코드 1.
             - 백엔드(-BackendPort)가 응답하지 않으면 경고만 한다(화면은 뜨지만 데이터가 안 보인다).
           Vite가 오류로 끝나면 그 종료 코드를 그대로 돌려준다($LASTEXITCODE). Ctrl+C로 끄는 것은 정상 종료다.
.EXAMPLE   .\scripts\start-frontend.ps1
.EXAMPLE   .\scripts\start-frontend.ps1 -Port 5174 -BackendPort 8002
#>
[CmdletBinding()]
param([int]$Port = 5173, [int]$BackendPort = 8001, [switch]$BypassViteLock)
. "$PSScriptRoot\_common.ps1"
if (-not (Test-Path (Join-Path $Frontend 'node_modules'))) { throw "프런트엔드 의존성이 없습니다. .\scripts\setup.ps1 을 실행하세요." }

if (-not $BypassViteLock) {
    $lock = Get-LiveViteLock
    if ($lock) {
        Write-Host "FRONTEND: ALREADY_RUNNING — 이 프로젝트의 프런트엔드가 이미 실행 중입니다: $($lock.Url) (PID $($lock.Pid))" -ForegroundColor Yellow
        Write-Host "  그 주소를 브라우저에서 그대로 쓰세요. 새로 띄우려면 그 창에서 Ctrl+C로 먼저 끄세요(이 스크립트는 끄지 않습니다)."
        exit 1
    }
}
$owner = Get-PortOwner $Port
if ($owner -or -not (Test-PortFree $Port)) {
    $who = Get-PortOwnerText $owner
    $free = Find-FreePort ($Port + 1)
    Write-Host "FRONTEND: PORT_IN_USE — 포트 $Port 을(를) $who 이(가) 쓰고 있습니다. 그 프로그램은 끄지 않습니다." -ForegroundColor Yellow
    if ($free) { Write-Host "  빈 포트로 시작:  .\scripts\start-frontend.ps1 -Port $free -BackendPort $BackendPort" }
    exit 1
}
try {
    $null = Invoke-WebRequest "http://127.0.0.1:$BackendPort/api/health" -UseBasicParsing -TimeoutSec 3
    Write-Ok "백엔드 응답 확인 127.0.0.1:$BackendPort"
} catch {
    Write-Warn2 "백엔드 127.0.0.1:$BackendPort 가 응답하지 않습니다. 다른 창에서 .\scripts\start-backend.ps1 -Port $BackendPort 을 먼저 켜세요(화면은 뜨지만 데이터가 비어 보입니다)."
}

Write-Step "프런트엔드 시작 http://127.0.0.1:$Port → 백엔드 127.0.0.1:$BackendPort  (중지: Ctrl+C = 정상 종료)"
$code = 0
Invoke-WithEnv @{ SS01_BACKEND_URL = "http://127.0.0.1:$BackendPort" } {
    Push-Location $Frontend
    try {
        $viteArgs = @('vite', '--host', '127.0.0.1', '--port', $Port, '--strictPort')
        if ($BypassViteLock) { $viteArgs += '--bypass-lock' }
        & npx @viteArgs
        $script:code = $LASTEXITCODE
    } finally { Pop-Location }
}
if ($null -ne $code -and (Test-StoppedByUser $code)) { Write-Host "중지했습니다(Ctrl+C)."; exit 0 }
if ($code -ne 0 -and $null -ne $code) {
    Write-Host "FRONTEND: FAIL — Vite가 종료 코드 $code 로 끝났습니다. 위 오류 메시지를 확인하세요." -ForegroundColor Red
    exit $code
}
exit 0
