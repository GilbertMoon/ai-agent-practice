<#
.SYNOPSIS  [S3-4] 예제 이벤트를 담당자에게 '도착'시킨다(질문 없이 처리 = Event-driven). 처리 결과 표와 'REPLAY: PASS|FAIL'.
.NOTES     기본은 Live(실제 LLM, 메인 DB, 비용 발생 — 1건 약 1~3분). -Offline은 대본 모델·합성 코퍼스·오프라인 DB(키 불필요).
           같은 이벤트 버전은 한 번만 처리된다(멱등). 처음부터 다시 보려면 -Reset.
.EXAMPLE   .\scripts\replay-event.ps1 -Offline -Reset -All            # 7개 이벤트: ACTION·SILENT·HOLD·중복·정정
.EXAMPLE   .\scripts\replay-event.ps1 -Offline -Event E05_rack_collapse_weak_evidence.json -User u-logistics
.EXAMPLE   .\scripts\replay-event.ps1 -Event E01_scaffold_fall_v1.json   # Live 1건
.EXAMPLE   .\scripts\replay-event.ps1 -Offline -All -Approve            # 승인 요청은 자동 승인
#>
param([string]$User = 'u-construction', [string]$Event, [switch]$All, [switch]$Approve, [switch]$Reject,
      [switch]$Reset, [switch]$Offline)
. "$PSScriptRoot\_common.ps1"
if (-not $Event -and -not $All) { throw "-Event <파일명> 또는 -All 을 지정하세요(파일 목록: data\events)." }
if ($Approve -and $Reject) { throw "-Approve와 -Reject는 함께 쓸 수 없습니다." }
$vars = Get-LiveEnv
if ($Offline) { $vars = Get-OfflineEnv }
Invoke-WithEnv $vars {
    if ($Offline) { Invoke-Py -m app.cli.prepare_db --fixture-corpus | Out-Null }
    if ($Reset) {
        Write-Step "실행 데이터 초기화(색인·프로필 유지)"
        Invoke-Py -m app.cli.reset_runtime --yes | Out-Null
    }
    $a = @('-m', 'app.cli.replay', '--user', $User)
    if ($Offline) { $a += '--offline' }
    if ($All) { $a += '--all' } else { $a += @('--event', $Event) }
    if ($Approve) { $a += '--approve' }
    if ($Reject) { $a += '--reject' }
    Invoke-Py @a
}
exit $LASTEXITCODE
