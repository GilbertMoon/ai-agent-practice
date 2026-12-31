<#
.SYNOPSIS  [S2-6] 목표만 입력하는 Autonomous Mission(Live). app.cli.mission을 실제 LLM으로 실행한다.
.NOTES     research-analyst·safety-analyst·student-specialist(backend\app\agents\student_subagent.py)에 위임할 수 있다.
           실행 예산(상한): 모델 호출 12회, Tool 24회, 검색 4회, Subagent 4회, 토큰 60,000, 180초.
.EXAMPLE   .\scripts\autonomous-mission.ps1 -Goal "A동 비계 작업의 안전 상태를 조사하고 관련 기준과 점검 기록을 비교해 위험요인, 확인이 필요한 사항, 개선대책을 보고해 줘."
#>
param([Parameter(Mandatory = $true)][string]$Goal, [string]$User = 'u-construction')
. "$PSScriptRoot\_common.ps1"
Invoke-WithEnv (Get-LiveEnv) { Invoke-Py -m app.cli.mission --goal $Goal --user $User }
exit $LASTEXITCODE
