<#
.SYNOPSIS  [S0-3] 환경 점검. 기본은 Python·패키지·.env·DB·pgvector만 확인(비용 없음).
           -Live면 LLM·Embedding·LangSmith에 최소 호출(토큰 수십 개)을 한다. 키 값은 출력하지 않는다(set/missing).
.EXAMPLE   .\scripts\check-env.ps1
.EXAMPLE   .\scripts\check-env.ps1 -Live
#>
param([switch]$Live)
. "$PSScriptRoot\_common.ps1"
Assert-Python
Write-Step "환경 점검$(if ($Live) { ' (Live: 외부 API 최소 호출)' })"
$node = Get-Command node -ErrorAction SilentlyContinue
if ($node) { Write-Host ("  PASS  Node.js               {0}" -f (node --version)) } else { Write-Host "  FAIL  Node.js               없음(4교시 화면 실행에 필요)" }
if (Test-Path (Join-Path $Frontend 'node_modules')) { Write-Host "  PASS  npm 패키지            frontend\node_modules" } else { Write-Host "  FAIL  npm 패키지            없음 → .\scripts\setup.ps1" }
Invoke-WithEnv (Get-LiveEnv) {
    if ($Live) { Invoke-Py -m app.cli.check_env --live } else { Invoke-Py -m app.cli.check_env }
}
$code = $LASTEXITCODE
if (-not $node) { $code = 1 }
exit $code
