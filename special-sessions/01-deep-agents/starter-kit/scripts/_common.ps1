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
    }
}

function Get-LiveEnv {
    # Live: 메인 DB. 같은 창에 남은 오프라인 설정이 섞이지 않게 지운다.
    @{ SS01_DATABASE_SUFFIX = $null; SS01_DATABASE_NAME = $null; SS01_AGENT_MODE = 'live'; SS01_FIXTURE_DELAY = $null;
       SS01_WORKSPACE_ROOT = $null; SS01_OUTBOX_DIR = $null }
}

function Get-DotEnvValue([string]$key) {
    # .env에서 값 하나를 읽는다(출력하지 않음).
    if (-not (Test-Path $EnvFile)) { return $null }
    foreach ($line in Get-Content $EnvFile -Encoding utf8) {
        if ($line -match "^\s*$key\s*=\s*(.*)$") { return $Matches[1].Trim() }
    }
    return $null
}
