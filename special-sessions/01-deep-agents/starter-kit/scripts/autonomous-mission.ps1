<#
.SYNOPSIS
  S2-6 목표 기반 Autonomous Deep Agent Mission을 실제 Live로 실행한다.
.NOTES
  사용자는 목표만 입력한다. 계획·검색·Subagent 위임·근거 검증·추가 조사 여부는 Agent가 결정한다.
  로컬 PostgreSQL + pgvector를 읽고, 결과 파일은 실행별 Workspace에 저장한다.
  외부 발송·DB 변경은 하지 않는다. 실제 LLM 호출 비용이 발생한다.
.EXAMPLE
  .\scripts\autonomous-mission.ps1 -Goal "A동 비계 작업의 안전 상태를 조사하고 근거와 개선대책을 보고해 줘."
#>
param(
    [Parameter(Mandatory=$true)]
    [ValidateLength(12, 1000)]
    [string]$Goal
)
. "$PSScriptRoot\_common.ps1"
Invoke-WithEnv (Get-LiveEnv) {
    Write-Step "목표 기반 Autonomous Deep Agent Mission (Live)"
    Invoke-Py -m app.cli.mission --personal --goal $Goal
}
exit $LASTEXITCODE
