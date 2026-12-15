<#
.SYNOPSIS  [심화·선택] 해커톤 제출 경로 B(LangChain·LangGraph) 확인 도구. 마지막 줄 'HACKATHON: PASS|FAIL'.
           -Compare D05      : 경로 A(직접 만든 loader·chunker)와 경로 B(PyPDFLoader·RecursiveCharacterTextSplitter) 청킹 비교(키 불필요, PDF 필요)
           -Ingest D05       : 색인 LangGraph를 dry-run으로 실행(임베딩·DB 쓰기 없음). -Path a|b 로 청커 선택
           -Ask "질문"        : 질의응답 LangGraph. -Offline이면 키 없이 격리 DB 합성 코퍼스로 실행
           -DescribeAgent    : 기존 Deep Agents 구성과 경로 B의 대응
.NOTES     먼저 심화 패키지를 설치한다:  .\.venv\Scripts\python -m pip install -r backend\requirements-advanced.txt
           -Ingest에 -Index를 붙이면 실제 임베딩 API를 호출해 .env가 가리키는 DB(실험용 SS01_DATABASE_NAME을 정했으면 그 DB)에 저장한다(비용 발생, 같은 문서의 기존 청크는 교체).
.EXAMPLE   .\scripts\hackathon.ps1 -Compare D05,D06
.EXAMPLE   .\scripts\hackathon.ps1 -Compare sample
.EXAMPLE   .\scripts\hackathon.ps1 -Ingest D05 -Path b
.EXAMPLE   .\scripts\hackathon.ps1 -Ask "비계 작업발판 단부 추락을 막으려면 무엇을 확인해야 하나요?" -Offline
.EXAMPLE   .\scripts\hackathon.ps1 -DescribeAgent
#>
param(
    [string[]]$Compare,
    [string[]]$Ingest,
    [ValidateSet('a', 'b')][string]$Path = 'b',
    [switch]$Index,
    [switch]$ApproveBorderline,
    [string]$Ask,
    [switch]$Offline,
    [switch]$DescribeAgent,
    [string]$PdfDir
)
. "$PSScriptRoot\_common.ps1"
if (-not $Compare -and -not $Ingest -and -not $Ask -and -not $DescribeAgent) {
    throw "-Compare <문서ID…|sample>, -Ingest <문서ID…>, -Ask <질문>, -DescribeAgent 중 하나를 지정하세요."
}

function Get-IdArgs([string[]]$ids) {
    if ($ids.Count -eq 1 -and $ids[0] -eq 'sample') { return @('--sample') }
    return @('--ids') + $ids
}

$a = @('-m', 'app.cli.hackathon')
if ($Compare) { $a += @('compare-chunks') + (Get-IdArgs $Compare) }
elseif ($Ingest) {
    $a += @('ingest') + (Get-IdArgs $Ingest) + @('--path', $Path)
    if (-not $Index) { $a += '--dry-run' }
    if ($ApproveBorderline) { $a += '--approve-borderline' }
}
elseif ($Ask) {
    $a += @('ask', '--question', $Ask)
    if ($Offline) { $a += '--offline' }
}
else { $a += 'describe-agent' }
if ($PdfDir -and ($Compare -or $Ingest)) { $a += @('--pdf-dir', $PdfDir) }

Invoke-WithEnv (Get-LiveEnv) { Invoke-Py @a }
exit $LASTEXITCODE
