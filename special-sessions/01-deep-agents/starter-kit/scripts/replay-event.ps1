<#
.SYNOPSIS  [S3-4] 예제 이벤트를 담당자에게 '도착'시킨다(질문 없이 처리 = Event-driven). 처리 결과 표와 마지막 줄 'REPLAY: ...'.
.NOTES     기본은 Live(실제 LLM, 메인 DB, 비용 발생 — 1건 약 1~3분). -Offline은 대본 모델·합성 코퍼스·오프라인 DB(키 불필요).
           같은 이벤트 버전은 한 번만 처리된다(멱등). 처음부터 다시 보려면 -Reset(Offline 또는 실험용 DB에서만 쓴다. Live 메인 DB의 승인·실행 기록이 지워지며, Live -Reset은 OpenAI 키가 준비된 경우에만 실행된다).
           마지막 줄과 종료 코드($LASTEXITCODE):
             REPLAY: PASS            0  새 실행이 정상으로 끝남
             REPLAY: EXISTING        0  모두 이미 정상 처리됨(완료·승인 대기) → 새 실행 없음
             REPLAY: FAIL            1  새 실행 실패, 또는 이전 실행이 실패·중단됨 → 안내대로 -RetryFailed
             REPLAY: INDEX_NOT_READY 2  색인이 비어 모델을 부르지 않음 → 안내된 색인 명령 실행
             REPLAY: IN_PROGRESS     3  다른 창·백엔드에서 아직 실행 중 → 끝난 뒤 다시 확인
           -RetryFailed: 같은 버전의 실패·중단 실행을 새 실행으로 다시 시도(실패 기록 유지, 초기화 불필요, Live 비용 발생).
           -Renew: 승인 요청이 만료(EXPIRED)된 같은 버전을 새 사례로 다시 분석(만료 기록 유지, Live 비용 발생).
.EXAMPLE   .\scripts\replay-event.ps1 -Offline -Reset -All            # 7개 이벤트: ACTION·SILENT·HOLD·중복·정정
.EXAMPLE   .\scripts\replay-event.ps1 -Offline -Event E05_rack_collapse_weak_evidence.json -User u-logistics
.EXAMPLE   .\scripts\replay-event.ps1 -Event E01_scaffold_fall_v1.json   # Live 1건
.EXAMPLE   .\scripts\replay-event.ps1 -Offline -All -Approve            # 승인 요청은 자동 승인
#>
param([string]$User = 'u-construction', [string]$Event, [switch]$All, [switch]$Approve, [switch]$Reject,
      [switch]$Reset, [switch]$Offline, [switch]$RetryFailed, [switch]$Renew)
. "$PSScriptRoot\_common.ps1"
if (-not $Event -and -not $All) { throw "-Event <파일명> 또는 -All 을 지정하세요(파일 목록: data\events)." }
if ($Approve -and $Reject) { throw "-Approve와 -Reject는 함께 쓸 수 없습니다." }
$vars = Get-LiveEnv
if ($Offline) { $vars = Get-OfflineEnv }
Invoke-WithEnv $vars {
    if ($Offline) {
        Invoke-Py -m app.cli.prepare_db --fixture-corpus | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "오프라인 DB 준비 실패. .\scripts\init-db.ps1 결과를 확인하세요." }
    }
    if ($Reset -and -not $Offline) {
        # Live 초기화는 키가 준비된 것을 확인한 뒤에만 한다(키 문제로 재생이 실패하면 기록만 사라지므로)
        Invoke-Py -c "import sys; from app.config import get_settings; sys.exit(0 if get_settings().live_ready else 1)"
        if ($LASTEXITCODE -ne 0) { throw "OPENAI_API_KEY·모델 설정이 없어 초기화하지 않았습니다. .\scripts\check-env.ps1 -Live 를 먼저 PASS로 만드세요." }
    }
    if ($Reset) {
        Write-Step "실행 데이터 초기화(색인·프로필 유지)"
        Invoke-Py -m app.cli.reset_runtime --yes | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "실행 데이터 초기화 실패. 이벤트를 재생하지 않았습니다." }
    }
    $a = @('-m', 'app.cli.replay', '--user', $User)
    if ($Offline) { $a += '--offline' }
    if ($All) { $a += '--all' } else { $a += @('--event', $Event) }
    if ($Approve) { $a += '--approve' }
    if ($Reject) { $a += '--reject' }
    if ($RetryFailed) { $a += '--retry-failed' }
    if ($Renew) { $a += '--renew' }
    Invoke-Py @a
}
exit $LASTEXITCODE
