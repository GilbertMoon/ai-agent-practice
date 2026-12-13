<#
.SYNOPSIS  [S4-6] Deep Agent 실행 기록과 Single-call 비교군(검색 1회 + 모델 1회)을 같은 이벤트로 비교한다(Live, 비용 발생).
.NOTES     먼저 같은 이벤트를 Live로 재생해 두어야 한다: .\scripts\replay-event.ps1 -Event <파일>
.EXAMPLE   .\scripts\compare.ps1 -Event E01_scaffold_fall_v1.json
#>
param([Parameter(Mandatory = $true)][string]$Event, [string]$User = 'u-construction')
. "$PSScriptRoot\_common.ps1"
Invoke-WithEnv (Get-LiveEnv) { Invoke-Py -m app.cli.compare --user $User --event $Event }
exit $LASTEXITCODE
