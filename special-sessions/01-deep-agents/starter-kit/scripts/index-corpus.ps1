<#
.SYNOPSIS  [S1-5] Live 색인: PDF → 로딩(TODO 1-1) → 청킹(1-2) → 임베딩(1-3, OpenAI API 호출·비용 발생) → pgvector 저장(1-4).
.NOTES     메인 DB(.env의 SS01_DATABASE_URL)에 저장한다. 같은 내용은 다시 임베딩하지 않는다(증분·멱등).
           샘플 7개 문서 기준 약 35청크·약 2만 토큰(검증값은 README '측정 시간' 참고).
.EXAMPLE   .\scripts\index-corpus.ps1 -Sample
.EXAMPLE   .\scripts\index-corpus.ps1 -All
#>
param([switch]$Sample, [switch]$All)
. "$PSScriptRoot\_common.ps1"
if (-not ($Sample -or $All)) { throw "-Sample(실습용 7개) 또는 -All(받은 전체)을 지정하세요." }
$sw = [Diagnostics.Stopwatch]::StartNew()
$a = @('-m', 'app.indexing.indexer')
if ($Sample) { $a += '--sample' } else { $a += '--all' }
Invoke-WithEnv (Get-LiveEnv) {
    Write-Step "청킹·임베딩·pgvector 색인 $(if ($Sample) { '(실습용 7개)' } else { '(전체)' })"
    Invoke-Py @a
}
$code = $LASTEXITCODE
Write-Host ("  ({0:N0}초)" -f $sw.Elapsed.TotalSeconds)
exit $code
