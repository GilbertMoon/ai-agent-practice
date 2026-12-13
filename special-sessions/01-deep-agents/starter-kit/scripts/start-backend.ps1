<#
.SYNOPSIS  [S4-5] FastAPI 백엔드 실행(기본 http://127.0.0.1:8001, API 문서 /docs). 중지: Ctrl+C
.PARAMETER Offline  API 키 없이: 대본 모델·키워드 검색·합성 코퍼스·오프라인 DB(<메인>_offline). 화면·보고서에 '오프라인' 표시.
.PARAMETER Port     기본 8001. 프런트엔드는 같은 포트를 -BackendPort로 받는다.
.NOTES     포트를 다른 프로그램이 쓰고 있으면 그 프로그램 이름·PID와 빈 포트 명령을 알려 주고 종료 코드 1로 끝난다
           (다른 프로그램은 끄지 않는다). 서버가 오류로 끝나면 그 종료 코드를 그대로 돌려준다. Ctrl+C는 정상 종료다.
.EXAMPLE   .\scripts\start-backend.ps1 -Offline
.EXAMPLE   .\scripts\start-backend.ps1            # Live(실제 LLM, 메인 DB)
.EXAMPLE   .\scripts\start-backend.ps1 -Port 8002 # 8001을 다른 프로그램이 쓸 때(프런트엔드는 -BackendPort 8002)
#>
[CmdletBinding()]
param([switch]$Offline, [int]$Port = 8001)
. "$PSScriptRoot\_common.ps1"
Assert-Python
$owner = Get-PortOwner $Port
if ($owner -or -not (Test-PortFree $Port)) {
    $who = Get-PortOwnerText $owner
    $free = Find-FreePort ($Port + 1)
    Write-Host "BACKEND: PORT_IN_USE — 포트 $Port 을(를) $who 이(가) 쓰고 있습니다. 그 프로그램은 끄지 않습니다." -ForegroundColor Yellow
    Write-Host "  이미 켜 둔 백엔드라면 그대로 쓰면 됩니다(http://127.0.0.1:$Port/docs 로 확인)."
    if ($free) {
        $off = if ($Offline) { ' -Offline' } else { '' }
        Write-Host "  빈 포트로 시작:  .\scripts\start-backend.ps1$off -Port $free   (프런트엔드: .\scripts\start-frontend.ps1 -BackendPort $free)"
    }
    exit 1
}
$code = 0
$vars = Get-LiveEnv
if ($Offline) {
    $vars = Get-OfflineEnv
    $vars['SS01_FIXTURE_DELAY'] = '0.4'           # 화면에서 진행 과정을 눈으로 볼 수 있게 호출당 0.4초
}
Invoke-WithEnv $vars {
    if ($Offline) {
        Write-Step "오프라인 DB 준비(합성 교육용 코퍼스)"
        Invoke-Py -m app.cli.prepare_db --fixture-corpus | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "오프라인 DB 준비 실패. .\scripts\init-db.ps1 결과를 확인하세요." }
        Write-Warn2 "오프라인 모드: 이벤트별 고정 대본(판단 품질 시연 아님), 외부 API 호출 없음"
    }
    Write-Step "백엔드 시작 http://127.0.0.1:$Port  (API 문서 /docs, 중지: Ctrl+C)"
    Push-Location $Backend
    try { & $Py -m uvicorn app.main:app --host 127.0.0.1 --port $Port; $script:code = $LASTEXITCODE } finally { Pop-Location }
}
if ($null -ne $code -and (Test-StoppedByUser $code)) { Write-Host "중지했습니다(Ctrl+C)."; exit 0 }
if ($code -ne 0 -and $null -ne $code) {
    Write-Host "BACKEND: FAIL — 서버가 종료 코드 $code 로 끝났습니다. 위 오류 메시지를 확인하세요." -ForegroundColor Red
    exit $code
}
exit 0
