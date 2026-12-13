<#
.SYNOPSIS  [S2-2] 첫 Deep Agent(basic_agent.py)에게 질문한다: 계획(write_todos) → 검색 Tool → 근거 인용 답변.
.NOTES     기본은 Live(실제 LLM + 1교시 메인 DB 색인, 비용 발생, LangSmith Trace 가능).
           -Offline: 대본 모델 + 합성 교육용 코퍼스(키 불필요, 실제 판단 아님).
.EXAMPLE   .\scripts\ask.ps1 -Offline -Question "비계 작업발판 추락을 막으려면?"
.EXAMPLE   .\scripts\ask.ps1 -Question "비계 작업발판 추락을 막으려면?"
#>
param([Parameter(Mandatory = $true)][string]$Question, [switch]$Offline)
. "$PSScriptRoot\_common.ps1"
$a = @('-m', 'app.cli.ask', '--question', $Question)
if ($Offline) { $a += '--offline' }
Invoke-WithEnv (Get-LiveEnv) { Invoke-Py @a }
exit $LASTEXITCODE
