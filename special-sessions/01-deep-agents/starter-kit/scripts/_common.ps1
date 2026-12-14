# SS01 Starter Kit 스크립트 공통 설정. 각 스크립트 맨 위에서:  . "$PSScriptRoot\_common.ps1"
# Windows PowerShell 5.1 기준. 비밀 값(API 키·DB 비밀번호)은 화면에 출력하지 않는다.
$ErrorActionPreference = 'Stop'
$Kit = Split-Path -Parent $PSScriptRoot                  # starter-kit 폴더
$Backend = Join-Path $Kit 'backend'
$Frontend = Join-Path $Kit 'frontend'
$Venv = Join-Path $Kit '.venv'
$Py = Join-Path $Venv 'Scripts\python.exe'
$EnvFile = Join-Path $Kit '.env'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }

function Write-Step([string]$msg) { Write-Host "==> $msg" -ForegroundColor Cyan }
function Write-Ok([string]$msg) { Write-Host "  OK  $msg" -ForegroundColor Green }
function Write-Warn2([string]$msg) { Write-Host "  !!  $msg" -ForegroundColor Yellow }
function Write-Result([string]$label, [bool]$ok, [string]$detail = '') {
    $color = 'Red'; $word = 'FAIL'
    if ($ok) { $color = 'Green'; $word = 'PASS' }
    Write-Host ("{0}: {1} {2}" -f $label, $word, $detail) -ForegroundColor $color
}

function Assert-Python {
    if (-not (Test-Path $Py)) { throw "가상환경이 없습니다. 먼저 .\scripts\setup.ps1 을 실행하세요." }
}

function Invoke-Py {
    # backend 폴더에서 venv의 python을 실행한다. 사용 예: Invoke-Py -m app.cli.check_env
    # (일반 함수로 둔다: [Parameter] 특성을 쓰면 '-m' 같은 인자를 PowerShell 매개변수로 해석해 실패한다.)
    $PyArgs = @($args)
    Assert-Python
    Push-Location $Backend
    try {
        & $Py @PyArgs
        $script:LastPyExit = $LASTEXITCODE
    } finally { Pop-Location }
    return
}

function Invoke-WithEnv([hashtable]$__EnvVars, [scriptblock]$__EnvBody) {
    # 환경변수를 잠시 바꿔 Body를 실행하고, 끝나면(오류·Ctrl+C 포함) 원래 값으로 되돌린다($null = 그동안 지움).
    # 변수 이름을 특이하게 둔다: Body 안의 스크립트 변수(예: $K)를 이 함수의 지역 변수가 가리지 않게(PowerShell은 대소문자 무시).
    $__envSaved = @{}
    foreach ($__envName in $__EnvVars.Keys) { $__envSaved[$__envName] = [Environment]::GetEnvironmentVariable($__envName, 'Process') }
    try {
        foreach ($__envName in $__EnvVars.Keys) { [Environment]::SetEnvironmentVariable($__envName, $__EnvVars[$__envName], 'Process') }
        & $__EnvBody
    } finally {
        foreach ($__envName in $__envSaved.Keys) { [Environment]::SetEnvironmentVariable($__envName, $__envSaved[$__envName], 'Process') }
    }
}

function Get-OfflineEnv {
    # 오프라인 데모(키 없음): 격리 DB <메인 DB>_offline, 대본 모델, 합성 코퍼스, outputs\offline 폴더
    @{
        SS01_DATABASE_SUFFIX   = '_offline'
        SS01_DATABASE_NAME     = $null
        SS01_AGENT_MODE        = 'fixture'
        SS01_LANGSMITH_TRACING = 'false'
        SS01_WORKSPACE_ROOT    = (Join-Path $Kit 'outputs\offline\workspaces')
        SS01_OUTBOX_DIR        = (Join-Path $Kit 'outputs\offline\outbox')
        SS01_NOTIFICATIONS_DIR = (Join-Path $Kit 'outputs\offline\notifications')
    }
}

function Get-LiveEnv {
    # Live: 메인 DB. 같은 창에 남은 오프라인 설정이 섞이지 않게 지운다.
    @{ SS01_DATABASE_SUFFIX = $null; SS01_DATABASE_NAME = $null; SS01_AGENT_MODE = 'live'; SS01_FIXTURE_DELAY = $null;
       SS01_WORKSPACE_ROOT = $null; SS01_OUTBOX_DIR = $null; SS01_NOTIFICATIONS_DIR = $null }
}

function Test-PortFree([int]$p) {
    # 127.0.0.1:p 에 잠깐 열어 보고 바로 닫는다(다른 프로세스는 건드리지 않음).
    $l = $null
    try { $l = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $p); $l.Start(); return $true }
    catch { return $false }
    finally { if ($l) { try { $l.Stop() } catch { } } }
}

function Get-PortOwner([int]$p) {
    # 포트를 듣고 있는 프로세스(이름·PID). 알 수 없으면 $null. 종료하지 않는다.
    try {
        $c = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction Stop | Select-Object -First 1
        if ($c) {
            $proc = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
            return [pscustomobject]@{ Pid = $c.OwningProcess; Name = $(if ($proc) { $proc.ProcessName } else { '?' }) }
        }
    } catch { }
    return $null
}

function Find-FreePort([int]$from, [int]$count = 20) {
    for ($p = $from; $p -lt $from + $count; $p++) { if ((Test-PortFree $p) -and -not (Get-PortOwner $p)) { return $p } }
    return $null
}

function Get-LiveViteLock {
    # 이 프로젝트(frontend)의 Vite 개발 서버가 이미 떠 있으면 그 lock 기록을 돌려준다(Vite 8 command lock).
    # (Vite보다 넓게 본다: configFile·mode는 비교하지 않고 경로 대소문자도 무시 → 애매하면 "실행 중"으로 안내하는 안전한 쪽)
    # 기록의 PID가 살아 있고 시작 시각도 같을 때만 '실행 중'으로 본다. lock 파일은 지우지 않는다(Vite가 스스로 정리).
    $dir = Join-Path $Frontend 'node_modules\.vite\lock'
    if (-not (Test-Path $dir)) { return $null }
    $root = ($Frontend -replace '\\', '/').TrimEnd('/')
    foreach ($f in Get-ChildItem $dir -Filter *.json -ErrorAction SilentlyContinue) {
        try { $r = Get-Content $f.FullName -Raw -Encoding utf8 | ConvertFrom-Json } catch { continue }
        if ($r.command -ne 'dev' -or ([string]$r.root).TrimEnd('/') -ine $root) { continue }
        $proc = Get-Process -Id ([int]$r.pid) -ErrorAction SilentlyContinue
        if (-not $proc) { continue }
        if ($r.startTime -and ([string]$r.startTime).StartsWith('win32:')) {
            try { if ("win32:$($proc.StartTime.ToUniversalTime().Ticks)" -ne [string]$r.startTime) { continue } } catch { }
        }
        $url = $null
        if ($r.urls -and $r.urls.local) { $url = @($r.urls.local)[0] } elseif ($r.urls -and $r.urls.network) { $url = @($r.urls.network)[0] }
        if (-not $url) { $url = '(주소 확인 중)' }
        return [pscustomobject]@{ Pid = [int]$r.pid; Url = $url }
    }
    return $null
}

function Get-PortOwnerText($owner) {
    if ($owner) { return "$($owner.Name) (PID $($owner.Pid))" }
    return '알 수 없는 프로그램(또는 Windows 예약 포트 — netsh int ipv4 show excludedportrange protocol=tcp 로 확인)'
}

function Test-StoppedByUser([int]$code) {
    # Ctrl+C로 멈춘 경우의 종료 코드(130, 0xC000013A)는 실패로 보지 않는다.
    return $code -eq 130 -or $code -eq -1073741510 -or $code -eq 3221225786
}

function Get-DotEnvValue([string]$key) {
    # .env에서 값 하나를 읽는다(출력하지 않음).
    if (-not (Test-Path $EnvFile)) { return $null }
    foreach ($line in Get-Content $EnvFile -Encoding utf8) {
        if ($line -match "^\s*$key\s*=\s*(.*)$") { return $Matches[1].Trim() }
    }
    return $null
}
