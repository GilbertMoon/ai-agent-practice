<#
.SYNOPSIS  [S1-1] 공공 PDF 원문을 공식 출처에서 내려받고 sha256으로 같은 원본인지 확인한다(API 키 불필요).
.NOTES     원문은 재배포 조건을 확인하지 못해 저장소에 넣지 않는다(DATA.md). 저장 위치: data\corpus\pdf (또는 .env의 SS01_CORPUS_DIR).
           이미 받은 파일은 다시 받지 않는다. D18은 직접 링크가 없어 수동(선택)이다.
.EXAMPLE   .\scripts\fetch-corpus.ps1 -Sample      # 1교시 실습용 7개(D05·D06·D08·D12·D13·D15·D17, 약 17.5MB)
.EXAMPLE   .\scripts\fetch-corpus.ps1             # 전체(약 160MB, D07 한 개가 약 80MB)
.EXAMPLE   .\scripts\fetch-corpus.ps1 -Verify     # 받은 파일 확인만
#>
param([switch]$Sample, [switch]$Verify)
. "$PSScriptRoot\_common.ps1"
$sw = [Diagnostics.Stopwatch]::StartNew()
$cmd = 'fetch'
if ($Verify) { $cmd = 'verify' }
$a = @('-m', 'app.indexing.corpus', $cmd)
if ($Sample) { $a += '--sample' }
Write-Step ("원문 PDF {0}{1}" -f $(if ($Verify) { '확인' } else { '내려받기' }), $(if ($Sample) { '(실습용 7개)' } else { '(전체)' }))
Invoke-Py @a
$code = $LASTEXITCODE
Write-Host ("  ({0:N0}초)" -f $sw.Elapsed.TotalSeconds)
exit $code
