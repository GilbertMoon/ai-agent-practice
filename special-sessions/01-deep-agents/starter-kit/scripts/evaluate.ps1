<#
.SYNOPSIS  [선택 심화 · S4-6 추가 평가] 평가셋 5종으로 검색 오류와 답변 오류를 나눠 본다.
.EXAMPLE   .\scripts\evaluate.ps1 retrieval                 # 1단계: 전처리·색인 버전 비교(키 불필요, 원문 PDF 필요)
.EXAMPLE   .\scripts\evaluate.ps1 run -Offline              # 2단계 흐름 연습(대본 모델 — 측정값 아님)
.EXAMPLE   .\scripts\evaluate.ps1 run -Live -Cases EV-S1,EV-H1   # 2단계 Live(유료 호출, 사례를 골라서)
.EXAMPLE   .\scripts\evaluate.ps1 score                     # 2단계 출력 채점 → outputs\eval\eval_sheet.csv
.EXAMPLE   .\scripts\evaluate.ps1 score -Scoring v2         # 저장된 같은 출력을 v2로 다시 채점(모델 호출 없음) → eval_sheet_v2.csv
.EXAMPLE   .\scripts\evaluate.ps1 template                  # 빈 기록표
#>
param([Parameter(Position = 0, Mandatory = $true)][ValidateSet('retrieval', 'run', 'score', 'template')][string]$Command,
      [ValidateSet('single_call', 'deep_agent', 'both')][string]$System = 'both',
      [switch]$Live, [switch]$Offline, [string[]]$Cases, [string]$CorpusDir, [string]$Outputs,
      [ValidateSet('v1', 'v2')][string]$Scoring = 'v1')
. "$PSScriptRoot\_common.ps1"
# 상대 경로는 지금 폴더 기준으로 읽는다(Python은 backend 폴더에서 실행된다)
if ($Outputs) { $Outputs = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Outputs) }
if ($PSBoundParameters.ContainsKey('Cases') -and -not (($Cases -join '') -replace '[,\s]', '')) {
    throw "-Cases가 비어 있습니다. 사례 ID를 적거나, 전체를 실행하려면 -Cases를 빼세요."
}
$vars = Get-LiveEnv
if ($Offline) { $vars = Get-OfflineEnv }
Invoke-WithEnv $vars {
    $a = @('-m', 'app.cli.evaluate', $Command)
    switch ($Command) {
        'retrieval' { if ($CorpusDir) { $a += @('--corpus-dir', $CorpusDir) } }
        'run' {
            if ($Live -eq $Offline) { throw "-Live(유료) 또는 -Offline(대본 모델) 중 하나를 지정하세요." }
            $a += @('--system', $System)
            if ($Live) { $a += '--live' } else { $a += '--offline' }
            $a += @('--scoring', $Scoring)
            if ($Cases) { $a += '--cases'; $a += $Cases }
        }
        'score' { $a += @('--scoring', $Scoring); if ($Outputs) { $a += @('--outputs', $Outputs) } }
    }
    Invoke-Py @a
}
exit $LASTEXITCODE