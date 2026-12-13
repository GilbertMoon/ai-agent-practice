<#
.SYNOPSIS  [S4-5] FastAPI 백엔드 실행(기본 http://127.0.0.1:8001, API 문서 /docs). 중지: Ctrl+C
.PARAMETER Offline  API 키 없이: 대본 모델·키워드 검색·합성 코퍼스·오프라인 DB(<메인>_offline). 화면·보고서에 '오프라인' 표시.
.PARAMETER Port     기본 8001. 프런트엔드는 같은 포트를 -BackendPort로 받는다.
.EXAMPLE   .\scripts\start-backend.ps1 -Offline
.EXAMPLE   .\scripts\start-backend.ps1            # Live(실제 LLM, 메인 DB)
#>
param([switch]$Offline, [int]$Port = 8001)
. "$PSScriptRoot\_common.ps1"
Assert-Python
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
    try { & $Py -m uvicorn app.main:app --host 127.0.0.1 --port $Port } finally { Pop-Location }
}
