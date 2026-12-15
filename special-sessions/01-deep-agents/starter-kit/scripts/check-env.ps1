<#
.SYNOPSIS  [S0-3·S0-4] 환경 점검(-Live는 S0-4). 기본은 Node.js·npm 패키지·Python·패키지·.env·DB·pgvector만 확인(비용 없음).
           FAIL 줄이 하나라도 있으면 마지막 줄이 'CHECK-ENV: FAIL'이고 종료 코드가 1이다.
           -Live면 LLM·Embedding·LangSmith에 최소 호출(토큰 수십 개)을 한다. 키 값은 출력하지 않는다(set/missing).
.EXAMPLE   .\scripts\check-env.ps1
.EXAMPLE   .\scripts\check-env.ps1 -Live
#>
param([switch]$Live)
. "$PSScriptRoot\_common.ps1"
Assert-Python
Write-Step "환경 점검$(if ($Live) { ' (Live: 외부 API 최소 호출)' })"
Invoke-WithEnv (Get-LiveEnv) {
    if ($Live) { Invoke-Py -m app.cli.check_env --live } else { Invoke-Py -m app.cli.check_env }
}
$code = $LASTEXITCODE   # check_env가 Node·npm·Python·DB 등 모든 줄을 판정한다. FAIL이 하나라도 있으면 1
exit $code
