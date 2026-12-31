<#
.SYNOPSIS
  S4-6 학생 개인 Subagent Mission을 실제 Live로 실행한다.
.NOTES
  먼저 backend\app\agents\student_subagent.py의 name, description, system_prompt, tool_names를 수정한다.
  목표와 역할에 맞는 경우 Coordinator가 학생 Subagent에 위임한다.
  실제 LLM 호출 비용이 발생하며, 외부 발송·DB 변경은 하지 않는다.
.EXAMPLE
  .\scripts\personal-mission.ps1 -Goal "A동 비계 작업에서 난간 설치 상태와 점검 기록의 누락을 비교해 줘."
#>
param(
    [Parameter(Mandatory=$true)]
    [ValidateLength(12, 1000)]
    [string]$Goal
)
. "$PSScriptRoot\_common.ps1"
Invoke-WithEnv (Get-LiveEnv) {
    Write-Step "개인 Subagent Mission (Live)"
    Invoke-Py -m app.cli.mission --personal --goal $Goal
}
exit $LASTEXITCODE
