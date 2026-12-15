<#
.SYNOPSIS  (심화·선택) PDF 표·그림 처리 실습 도구. 기본 실습에는 필요 없다.
           먼저 선택 패키지 설치: .\.venv\Scripts\python -m pip install -r backend\requirements-advanced.txt
           survey  : 문서별 표·그림 개수(파서 기준)                                  — 키 불필요
           tables  : 표 추출·검증·행 청크. -DryRun 이면 저장 안 함(키 불필요), 아니면 임베딩 저장(비용)
           figures : 그림·캡션·검토된 설명. -Mode caption|vision, -VisionApi 는 유료 호출(명시할 때만, -DryRun을 붙여도 Vision 호출은 일어나고 저장만 생략)
           compare : 기본 쪽 청크 vs 표 행 청크 비교(키워드 점수, 키 불필요)
.EXAMPLE   .\scripts\extras.ps1 survey
.EXAMPLE   .\scripts\extras.ps1 tables -Ids D08,D15 -DryRun
.EXAMPLE   .\scripts\extras.ps1 figures -Ids D12,D13 -Mode vision -DryRun
.EXAMPLE   .\scripts\extras.ps1 compare -Cases ..\data\eval\table_cases.json
.EXAMPLE   .\scripts\extras.ps1 compare -Question "김천 추락 사고 공사금액은?" -Ids D08
#>
param(
    [Parameter(Position = 0, Mandatory = $true)][ValidateSet('survey', 'tables', 'figures', 'compare')][string]$Command,
    [string[]]$Ids,
    [switch]$DryRun,
    [ValidateSet('caption', 'vision')][string]$Mode = 'caption',
    [switch]$VisionApi,
    [string]$Question,
    [string]$Cases,
    [string]$CorpusDir
)
. "$PSScriptRoot\_common.ps1"
$PyArgs = @('-m', 'app.cli.extras', $Command)
if ($Ids) { $PyArgs += '--ids'; $PyArgs += $Ids }
if ($CorpusDir) { $PyArgs += @('--corpus-dir', $CorpusDir) }
if ($Command -in @('tables', 'figures') -and $DryRun) { $PyArgs += '--dry-run' }
if ($Command -eq 'figures') {
    $PyArgs += @('--mode', $Mode)
    if ($VisionApi) { $PyArgs += '--vision-api' }
}
if ($Command -eq 'compare') {
    if ($Cases) { $PyArgs += @('--cases', $Cases) }
    elseif ($Question) { $PyArgs += @('--question', $Question) }
    else { throw "compare 에는 -Question <질문> 또는 -Cases <정답 사례 JSON>이 필요합니다." }
}
Invoke-WithEnv (Get-LiveEnv) { Invoke-Py @PyArgs }
exit $script:LastPyExit
