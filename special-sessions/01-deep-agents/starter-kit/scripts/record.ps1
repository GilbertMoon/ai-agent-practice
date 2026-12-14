<#
.SYNOPSIS  [선택 확장 · 8·14·19·20번 뒤 분석 활동] RAG 품질 기록표 1행을 만든다(앱 기록값 + 학생 판정 빈 칸).
.EXAMPLE   .\scripts\record.ps1 -Latest -Practice 14 -QuestionId Q01
.EXAMPLE   .\scripts\record.ps1 -RunId <run_id> -Practice 19
.EXAMPLE   .\scripts\record.ps1 -Template
#>
param([string]$User = 'u-construction', [string]$RunId, [switch]$Latest, [string]$Practice = 'N/A',
      [string]$QuestionId = 'Q01', [switch]$Template, [switch]$Offline)
. "$PSScriptRoot\_common.ps1"
$vars = Get-LiveEnv
if ($Offline) { $vars = Get-OfflineEnv }
Invoke-WithEnv $vars {
    if ($Template) { Invoke-Py -m app.cli.record template }
    else {
        if (-not $RunId -and -not $Latest) { throw "-RunId <실행 ID> 또는 -Latest 를 지정하세요." }
        $a = @('-m', 'app.cli.record', 'run', '--user', $User, '--practice', $Practice, '--question-id', $QuestionId)
        if ($Latest) { $a += '--latest' } else { $a += @('--run-id', $RunId) }
        Invoke-Py @a
    }
}
exit $LASTEXITCODE