<#
.SYNOPSIS  [선택 확장 · S4-1·S4-5] 승인 요청 확인 도구(상태를 바꾸지 않는 조회 + 알림 재전송).
           -List                : 내 승인 요청·만료 시각·종료 사유·알림 상태 목록
           -Check -Ref R-XXXXXX : 지정 시각(-At)에 승인할 수 있는지 서버 규칙으로 확인만 한다(승인·발송 없음)
           -NotifyRetry -Ref …  : 실패한 승인 대기 알림 재전송(승인 상태는 바뀌지 않음)
.EXAMPLE   .\scripts\approval.ps1 -List
.EXAMPLE   .\scripts\approval.ps1 -Check -Ref R-1A2B3C -At "2026-12-15T09:00:00+09:00"
.EXAMPLE   .\scripts\approval.ps1 -NotifyRetry -Ref R-1A2B3C
#>
param([string]$User = 'u-construction', [switch]$List, [switch]$Check, [switch]$NotifyRetry, [string]$Ref, [string]$At,
      [switch]$ConfirmUnknown, [switch]$Offline)
. "$PSScriptRoot\_common.ps1"
if (-not ($List -or $Check -or $NotifyRetry)) { throw "-List, -Check, -NotifyRetry 중 하나를 지정하세요." }
if (($Check -or $NotifyRetry) -and -not $Ref) { throw "-Ref R-XXXXXX(화면·알림의 요청 번호)를 지정하세요." }
$vars = Get-LiveEnv
if ($Offline) { $vars = Get-OfflineEnv }
Invoke-WithEnv $vars {
    if ($List) { Invoke-Py -m app.cli.approval list --user $User }
    elseif ($Check) {
        $a = @('-m', 'app.cli.approval', 'check', '--user', $User, '--ref', $Ref)
        if ($At) { $a += @('--at', $At) }
        Invoke-Py @a
    }
    else {
        $a = @('-m', 'app.cli.approval', 'notify-retry', '--user', $User, '--ref', $Ref)
        if ($ConfirmUnknown) { $a += '--confirm-unknown' }
        Invoke-Py @a
    }
}
exit $LASTEXITCODE