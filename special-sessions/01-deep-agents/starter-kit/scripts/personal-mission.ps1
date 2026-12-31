<#
.SYNOPSIS  [S4-6] 나만의 Subagent Mission(Live). student_subagent.py를 자기 주제로 고친 뒤 실행한다.
.NOTES     app.cli.mission과 같은 실행기를 쓴다(research-analyst·safety-analyst·student-specialist 모두 위임 대상).
           실행 예산(상한): 모델 호출 12회, Tool 24회, 검색 4회, Subagent 4회, 토큰 60,000, 180초.
.EXAMPLE   .\scripts\personal-mission.ps1 -Goal "내가 맡은 안전관리 업무에서 점검 기록과 관련 기준의 누락·충돌을 찾아 개선안을 정리해 줘."
#>
param([Parameter(Mandatory = $true)][string]$Goal, [string]$User = 'u-construction')
. "$PSScriptRoot\_common.ps1"
Invoke-WithEnv (Get-LiveEnv) { Invoke-Py -m app.cli.mission --goal $Goal --user $User }
exit $LASTEXITCODE
