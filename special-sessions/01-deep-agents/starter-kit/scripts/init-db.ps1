<#
.SYNOPSIS  [S0-2] DB 준비: (없으면) DB 생성 → pgvector·스키마 마이그레이션(반복 실행 안전) → 합성 프로필 적재.
           메인 DB(Live 색인용)와 오프라인 데모 DB(<메인>_offline, 합성 교육용 코퍼스)를 함께 준비한다.
.PARAMETER ResetRuntime  실행 데이터(실행·이벤트·승인·보고서·Outbox·체크포인트)만 비운다. 색인·프로필은 유지.
.PARAMETER Offline       -ResetRuntime의 대상을 오프라인 데모 DB로 한다.
.EXAMPLE   .\scripts\init-db.ps1
.EXAMPLE   .\scripts\init-db.ps1 -ResetRuntime -Offline
#>
param([switch]$ResetRuntime, [switch]$Offline)
. "$PSScriptRoot\_common.ps1"
Assert-Python
$ok = $true
Invoke-WithEnv (Get-LiveEnv) {
    Write-Step "메인 DB 준비(Live 색인이 들어갈 곳)"
    Invoke-Py -m app.cli.prepare_db
    if ($LASTEXITCODE -ne 0) { $script:ok = $false }
}
if ($ok) {
    Invoke-WithEnv (Get-OfflineEnv) {
        Write-Step "오프라인 데모 DB 준비(합성 교육용 코퍼스, 키 불필요)"
        Invoke-Py -m app.cli.prepare_db --fixture-corpus
        if ($LASTEXITCODE -ne 0) { $script:ok = $false }
    }
}
if ($ok -and $ResetRuntime) {
    $vars = Get-LiveEnv
    if ($Offline) { $vars = Get-OfflineEnv }
    Invoke-WithEnv $vars {
        Write-Step ("실행 데이터 초기화" + $(if ($Offline) { " (오프라인 DB)" } else { " (메인 DB)" }))
        Invoke-Py -m app.cli.reset_runtime --yes
        if ($LASTEXITCODE -ne 0) { $script:ok = $false }
    }
}
Write-Result 'INIT-DB' $ok
if (-not $ok) { exit 1 }
