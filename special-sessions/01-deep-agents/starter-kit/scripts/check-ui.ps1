<#
.SYNOPSIS  [S4-5] 통합 화면 자동 점검: 오프라인 백엔드 + 프런트엔드를 잠시 띄우고 브라우저(Playwright)로
           이벤트 수신 → SSE 타임라인 → 승인 대기 → 승인 → Mock Outbox, 보고서 출처 절, 중복 SILENT를 확인한다. 'UI-CHECK: PASS|FAIL'
.NOTES     외부 API 호출 없음. 오프라인 DB의 실행 이력은 초기화된다(색인·프로필 유지). 끝나면 띄운 서버를 모두 끈다.
           처음 실행 때 Playwright용 Chromium(약 150MB)을 받는다.
.EXAMPLE   .\scripts\check-ui.ps1
.EXAMPLE   .\scripts\check-ui.ps1 -BackendPort 8002 -FrontendPort 5174   # 8001·5173을 다른 프로그램이 쓸 때
#>
param([int]$BackendPort = 8001, [int]$FrontendPort = 5173)
. "$PSScriptRoot\_common.ps1"
Assert-Python
$sw = [Diagnostics.Stopwatch]::StartNew()
$logDir = Join-Path $Kit 'outputs\ui-check'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

function Test-PortBusy([int]$port) {
    $c = New-Object Net.Sockets.TcpClient
    try { $c.Connect('127.0.0.1', $port); return $true } catch { return $false } finally { $c.Close() }
}
function Wait-Http([string]$url, [int]$seconds, $proc) {
    for ($i = 0; $i -lt $seconds; $i++) {
        if ($proc -and $proc.HasExited) { return $false }   # 띄운 스크립트가 바로 끝났으면(포트·DB 문제) 기다리지 않는다
        try { Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 2 | Out-Null; return $true } catch { Start-Sleep 1 }
    }
    return $false
}
$viteLock = Get-LiveViteLock
if ($viteLock) {
    throw "이 프로젝트의 프런트엔드가 이미 실행 중입니다($($viteLock.Url) PID $($viteLock.Pid)). 자동 점검은 프런트엔드를 따로 띄우므로, 그 창에서 Ctrl+C로 먼저 끈 뒤 다시 실행하세요."
}
foreach ($p in @($BackendPort, $FrontendPort)) {
    if (Test-PortBusy $p) { throw "포트 $p 를 이미 쓰고 있습니다. 실행 중인 서버를 끄거나 -BackendPort/-FrontendPort로 다른 포트를 주세요." }
}

Write-Step "오프라인 DB 준비 + 실행 이력 초기화"
Invoke-WithEnv (Get-OfflineEnv) {
    Invoke-Py -m app.cli.prepare_db --fixture-corpus | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "오프라인 DB 준비 실패. .\scripts\init-db.ps1 결과를 확인하세요." }
    Invoke-Py -m app.cli.reset_runtime --yes | Out-Null
}

$procs = @()
$code = 1
try {
    Write-Step "백엔드(오프라인) 127.0.0.1:$BackendPort, 프런트엔드 127.0.0.1:$FrontendPort 시작"
    $procs += Start-Process powershell -PassThru -WindowStyle Hidden `
        -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $PSScriptRoot 'start-backend.ps1'), '-Offline', '-Port', "$BackendPort") `
        -RedirectStandardOutput (Join-Path $logDir 'backend.out.log') -RedirectStandardError (Join-Path $logDir 'backend.err.log')
    $procs += Start-Process powershell -PassThru -WindowStyle Hidden `
        -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $PSScriptRoot 'start-frontend.ps1'), '-Port', "$FrontendPort", '-BackendPort', "$BackendPort") `
        -RedirectStandardOutput (Join-Path $logDir 'frontend.out.log') -RedirectStandardError (Join-Path $logDir 'frontend.err.log')
    if (-not (Wait-Http "http://127.0.0.1:$BackendPort/api/health" 90 $procs[0])) { throw "백엔드가 뜨지 않았습니다. outputs\ui-check\backend.out.log 와 backend.err.log 를 보세요." }
    if (-not (Wait-Http "http://127.0.0.1:$FrontendPort/" 90 $procs[1])) { throw "프런트엔드가 뜨지 않았습니다. outputs\ui-check\frontend.out.log 와 frontend.err.log 를 보세요." }
    Write-Ok "서버 준비"

    Push-Location $Frontend
    # npx는 진행 상황·경고를 stderr로 쓴다. 출력을 파일로 돌릴 때 PowerShell 5.1이 이를 오류로 보고 멈추지 않게
    # 이 구간만 Continue로 두고, 성공 여부는 종료 코드로 판단한다.
    $eapSaved = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        Write-Step "Playwright Chromium 확인(없으면 받기)"
        npx playwright install chromium
        if ($LASTEXITCODE -ne 0) { throw "Playwright Chromium 설치 실패(네트워크·디스크 공간 확인)." }
        Write-Step "브라우저 점검"
        Invoke-WithEnv @{ SS01_E2E_URL = "http://127.0.0.1:$FrontendPort" } { npx playwright test }
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $eapSaved
        Pop-Location
    }
} finally {
    foreach ($p in $procs) { if ($p -and -not $p.HasExited) { taskkill /PID $p.Id /T /F | Out-Null } }
    Write-Ok "띄운 서버를 껐습니다."
}
Write-Result 'UI-CHECK' ($code -eq 0) ("({0:N0}초){1}" -f $sw.Elapsed.TotalSeconds, $(if ($code -ne 0) { ' — 실패한 화면 캡처: outputs\ui-check' } else { '' }))
exit $code
