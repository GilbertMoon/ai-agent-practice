<#
.SYNOPSIS  (선택 심화) 외부 안전 공지 수집 + 변경 감지. 마지막 줄 'COLLECT: PASS|FAIL — new X, changed Y, duplicate Z, stale W, failures F'.
.NOTES     기본 출처는 fixture(합성 스냅샷, 외부 요청 없음, 오프라인 DB *_offline).
           실제 출처(moel-notice, moel-lawinfo)는 -Source 로 직접 고를 때만 외부 요청을 한다(공식 RSS, 키 불필요).
           데이터 출처(합성/실제)와 모델 실행(대본/실제 API)은 별개다:
             -Source fixture            → 오프라인 DB + 대본 모델(항상)
             -Source moel-notice        → 메인 DB + Live 모델(전달할 때만 모델 호출)
             -Source moel-notice -Offline → 오프라인 DB + 대본 모델(실제 공지 수집, 모델은 대본)
           첫 수집은 기준선(알림 없음). 전달(-DispatchUser)은 기본 꺼짐.
           종료 코드: 0 = PASS, 1 = FAIL(수집 실패·전달 오류 — 이전 상태는 보존됨)
.EXAMPLE   .\scripts\collect-notices.ps1 -Once -Snapshot 1          # 기준선 3건(알림 없음)
.EXAMPLE   .\scripts\collect-notices.ps1 -Once -Snapshot 2          # 신규 1·실질 변경 1·표기 변경 1·중복 1
.EXAMPLE   .\scripts\collect-notices.ps1 -Watch -Snapshot 1 -Interval 5 -MaxCycles 3
.EXAMPLE   .\scripts\collect-notices.ps1 -Once -Snapshot 2 -DispatchUser u-construction
.EXAMPLE   .\scripts\collect-notices.ps1 -Source moel-notice -Once  # 실제 외부 요청 1회
#>
param([string]$Source = 'fixture', [switch]$Once, [switch]$Watch, [int]$Interval = 300, [int]$MaxCycles = 0,
      [int]$Snapshot = 1, [string]$DispatchUser, [int]$IncludeRecent = 0, [switch]$Offline)
. "$PSScriptRoot\_common.ps1"
if ($Once -and $Watch) { throw "-Once와 -Watch는 함께 쓸 수 없습니다." }
$useOffline = ($Source -eq 'fixture') -or $Offline
$vars = Get-LiveEnv
if ($useOffline) { $vars = Get-OfflineEnv }
Invoke-WithEnv $vars {
    $a = @('-m', 'app.cli.collect', '--source', $Source, '--interval', $Interval, '--max-cycles', $MaxCycles,
           '--include-recent', $IncludeRecent)
    if ($Watch) { $a += '--watch' } else { $a += '--once' }
    if ($Source -eq 'fixture') { $a += @('--snapshot', $Snapshot) }
    if ($useOffline) { $a += '--offline' }
    if ($DispatchUser) { $a += @('--dispatch-user', $DispatchUser) }
    Invoke-Py @a
}
if (Test-StoppedByUser $LASTEXITCODE) { exit 0 }
exit $LASTEXITCODE
