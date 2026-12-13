<#
.SYNOPSIS  체크포인트(cp01~cp04 완성 상태, cp00 처음 상태)로 학생 파일을 되돌린다. 기본은 '미리보기'(아무것도 바꾸지 않음).
.NOTES     -Apply를 붙여야 실제로 바꾼다. 바꾸기 전에 지금 파일을 backups\<시각>-before-<체크포인트>\ 에 백업하고,
           바꾼 파일 목록과 되돌리는 명령을 출력한다. DB·색인·.env는 건드리지 않는다.
.EXAMPLE   .\scripts\restore-checkpoint.ps1 -Checkpoint cp02            # 무엇이 바뀌는지만 보기
.EXAMPLE   .\scripts\restore-checkpoint.ps1 -Checkpoint cp02 -Apply     # 백업 후 복구
#>
param(
    [Parameter(Mandatory = $true)][ValidateSet('cp00', 'cp01', 'cp02', 'cp03', 'cp04')][string]$Checkpoint,
    [switch]$Apply
)
. "$PSScriptRoot\_common.ps1"
$src = Join-Path $Kit "checkpoints\$Checkpoint"
if (-not (Test-Path $src)) { throw "체크포인트 폴더가 없습니다: checkpoints\$Checkpoint" }
$srcFull = (Resolve-Path $src).Path
$plan = @()
foreach ($f in Get-ChildItem -Path $srcFull -Recurse -File) {
    $rel = $f.FullName.Substring($srcFull.Length).TrimStart('\')
    $target = Join-Path $Kit $rel
    $state = 'NEW'
    if (Test-Path $target) {
        $same = (Get-FileHash $target -Algorithm SHA256).Hash -eq (Get-FileHash $f.FullName -Algorithm SHA256).Hash
        $state = if ($same) { 'SAME' } else { 'CHANGE' }
    }
    $plan += [pscustomobject]@{ Rel = $rel; Source = $f.FullName; Target = $target; State = $state }
}
$changes = @($plan | Where-Object { $_.State -ne 'SAME' })
Write-Step "체크포인트 $Checkpoint 와 비교: 파일 $($plan.Count)개 중 바뀔 파일 $($changes.Count)개"
foreach ($p in $plan) {
    $label = @{ SAME = '같음  '; CHANGE = '바뀜  '; NEW = '새 파일' }[$p.State]
    Write-Host ("  {0}  {1}" -f $label, $p.Rel)
}
if (-not $Apply) {
    Write-Host ""
    Write-Warn2 "미리보기만 했습니다(파일 변경 없음). 실제로 바꾸려면: .\scripts\restore-checkpoint.ps1 -Checkpoint $Checkpoint -Apply"
    Write-Warn2 "바뀜으로 표시된 파일에 내가 쓴 코드가 있다면 -Apply 전에 따로 복사해 두세요(-Apply도 자동 백업은 합니다)."
    exit 0
}
if ($changes.Count -eq 0) { Write-Result "RESTORE $Checkpoint" $true "(이미 같은 상태, 변경 없음)"; exit 0 }
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$backup = Join-Path $Kit "backups\$stamp-before-$Checkpoint"
New-Item -ItemType Directory -Force -Path $backup | Out-Null
$log = @("restore $Checkpoint at $stamp", "")
foreach ($p in $changes) {
    if ($p.State -eq 'CHANGE') {
        $dst = Join-Path $backup $p.Rel
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
        Copy-Item -LiteralPath $p.Target -Destination $dst -Force
    }
}
foreach ($p in $changes) {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $p.Target) | Out-Null
    Copy-Item -LiteralPath $p.Source -Destination $p.Target -Force
    $log += "$($p.State)  $($p.Rel)"
    Write-Ok "복구: $($p.Rel)"
}
[IO.File]::WriteAllLines((Join-Path $backup 'RESTORE-LOG.txt'), [string[]]$log, (New-Object Text.UTF8Encoding $false))
Write-Host ""
Write-Host "백업 위치: backups\$stamp-before-$Checkpoint  (바뀐 파일의 복구 전 내용)" -ForegroundColor Cyan
Write-Host "되돌리기: Copy-Item -Recurse -Force backups\$stamp-before-$Checkpoint\backend .\" -ForegroundColor Cyan
Write-Result "RESTORE $Checkpoint" $true "($($changes.Count)개 파일 변경)"
