<#
.SYNOPSIS  [S0-1] 최초 설치: Python 3.12 가상환경 + 고정 버전 패키지 + pip check + npm ci + .env 생성.
.NOTES     기존 .env는 덮어쓰지 않는다. 새 .env는 .env.example을 복사하고 DB 비밀번호만 무작위로 채운다(화면에 표시 안 함).
           DB는 만들지 않는다(Docker는 쓰지 않는다. 로컬 PostgreSQL만 사용). 다음 단계: .\scripts\init-db.ps1
.EXAMPLE   .\scripts\setup.ps1
.EXAMPLE   .\scripts\setup.ps1 -SkipFrontend      # 백엔드만 다시 설치
#>
param([switch]$SkipFrontend)
. "$PSScriptRoot\_common.ps1"
$sw = [Diagnostics.Stopwatch]::StartNew()

# 긴 경로 점검(읽기 전용, 설정은 바꾸지 않는다): node_modules·.venv 안의 깊은 파일은 260자 제한에 걸릴 수 있다.
$longPaths = $null
try { $longPaths = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' -Name LongPathsEnabled -ErrorAction Stop).LongPathsEnabled } catch { }
if ($Kit.Length -gt 90 -and $longPaths -ne 1) {
    Write-Warn2 "Kit 경로가 깁니다($($Kit.Length)자): $Kit"
    Write-Warn2 "Windows 긴 경로(LongPathsEnabled)가 꺼져 있어 npm ci·pip 설치가 '파일 이름이 너무 깁니다' 오류로 실패할 수 있습니다."
    Write-Warn2 "저장소를 짧은 경로(예: C:\ss01 또는 D:\ss01)에 다시 clone한 뒤 실행하는 것을 권장합니다."
}

Write-Step "Python 3.12 가상환경 ($Venv)"
if (-not (Test-Path $Py)) {
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) { py -3.12 -m venv $Venv } else { python -m venv $Venv }
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $Py)) { throw "Python 3.12가 필요합니다. 설치 후 'py -3.12 --version'으로 확인하세요." }
}
$ver = & $Py -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ($ver -ne '3.12') { throw "가상환경 Python이 $ver 입니다. .venv 폴더를 지우고 Python 3.12로 다시 실행하세요." }
Write-Ok "Python $(& $Py --version)"

Write-Step "백엔드 패키지 설치(requirements.txt + constraints.txt, 버전 고정) — 처음에는 2~4분"
& $Py -m pip install --disable-pip-version-check -q -r (Join-Path $Backend 'requirements.txt') -c (Join-Path $Backend 'constraints.txt')
if ($LASTEXITCODE -ne 0) { throw "pip install 실패. 네트워크(프록시)를 확인하고 다시 실행하세요." }
Write-Ok "백엔드 패키지 설치"
& $Py -m pip check
if ($LASTEXITCODE -ne 0) { throw "pip check 실패(의존성 충돌). 강사에게 알려 주세요." }
Write-Ok "pip check"

if (-not $SkipFrontend) {
    Write-Step "프런트엔드 의존성(npm ci, package-lock.json 고정)"
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "Node.js(npm)가 없습니다. Node.js 22.13 이상(22.x) 또는 24 LTS를 설치하세요(최소 20.19)." }
    Push-Location $Frontend
    try {
        npm ci --no-audit --no-fund --loglevel=error
        if ($LASTEXITCODE -ne 0) { throw "npm ci 실패" }
    } finally { Pop-Location }
    Write-Ok "npm 패키지 설치"
}

Write-Step "로컬 설정 파일(.env)"
if (Test-Path $EnvFile) {
    Write-Ok ".env가 이미 있습니다(덮어쓰지 않음)."
} else {
    Copy-Item (Join-Path $Kit '.env.example') $EnvFile
    Write-Ok ".env 생성. 내 PC의 로컬 PostgreSQL 계정·비밀번호로 SS01_DATABASE_URL을 직접 채우세요."
    Write-Ok "Live 실습을 하려면 .env의 OPENAI_API_KEY에 본인 키를 넣으세요(CHAT_MODEL은 gpt-6-luna로 들어 있음)."
}

Write-Host ""
Write-Host "다음 단계:" -ForegroundColor Cyan
Write-Host "  .env의 SS01_DATABASE_URL을 내 PC의 로컬 PostgreSQL(+pgvector 0.8 이상) 값으로 수정 후 .\scripts\init-db.ps1 (Docker는 사용하지 않습니다)"
Write-Result 'SETUP' $true ("({0:N0}초)" -f $sw.Elapsed.TotalSeconds)
