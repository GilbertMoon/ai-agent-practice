<#
.SYNOPSIS  [S1-2·S1-3·S1-6] 1교시 확인 도구.
           -Inspect D05 : PDF 1개를 로딩·청킹한 결과를 본다(키 불필요, TODO 1-1·1-2).
           -Search "질의": 메인 DB pgvector 검색 상위 결과(Live: 질의 임베딩 1회, TODO 1-3·1-5).
.EXAMPLE   .\scripts\knowledge.ps1 -Inspect D05
.EXAMPLE   .\scripts\knowledge.ps1 -Search "비계 작업발판 안전난간 설치 기준"
#>
param([string]$Inspect, [string]$Search, [int]$K = 5)
. "$PSScriptRoot\_common.ps1"
if (-not $Inspect -and -not $Search) { throw "-Inspect <문서ID> 또는 -Search <질의>를 지정하세요." }
Invoke-WithEnv (Get-LiveEnv) {
    if ($Inspect) { Invoke-Py -m app.cli.knowledge inspect --doc $Inspect }
    else { Invoke-Py -m app.cli.knowledge search --query $Search --k $K }
}
exit $LASTEXITCODE
