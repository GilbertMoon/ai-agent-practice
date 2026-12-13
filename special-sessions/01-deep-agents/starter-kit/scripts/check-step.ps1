<#
.SYNOPSIS  교시별 자동 검사. TODO별 PASS / FAIL / TODO(미구현) 표와 마지막 줄 'STEP N: PASS|FAIL'을 출력한다.
.NOTES     기본 검사는 API 키·PDF·외부 네트워크 없이 돈다(시험 DB <메인 DB>_test, 합성 시험 코퍼스, 대본 모델).
           -Live: Step 1은 메인 DB 색인·검색 확인(질의 임베딩 1회), Step 2는 실제 LLM으로 ask 1회(비용 발생).
.EXAMPLE   .\scripts\check-step.ps1 -Step 1
.EXAMPLE   .\scripts\check-step.ps1 -Step 1 -Todo 1-3
.EXAMPLE   .\scripts\check-step.ps1 -Step 1 -Live
.EXAMPLE   .\scripts\check-step.ps1 -Step 3 -Todo 3-1 -Detail   # 실패 위치(파일·줄)와 오류 내용을 자세히
#>
param(
    [Parameter(Mandatory = $true)][ValidateRange(1, 4)][int]$Step,
    [string]$Todo,
    [switch]$Live,
    [switch]$Detail
)
. "$PSScriptRoot\_common.ps1"
Assert-Python
$sw = [Diagnostics.Stopwatch]::StartNew()
$a = @('-m', 'pytest', '-m', "step$Step", '--tb=no', '--show-capture=no', '-rN')
if ($Detail) { $a = @('-m', 'pytest', '-m', "step$Step", '--tb=short') }
if ($Todo) {
    if ($Todo -notmatch '^[1-4]-[1-5]$') { throw "-Todo 형식은 1-3 처럼 '교시-번호'입니다." }
    if ([int]$Todo.Substring(0, 1) -ne $Step) { throw "TODO $Todo 는 $($Todo.Substring(0,1))교시 항목입니다. -Step $($Todo.Substring(0,1)) 로 실행하세요." }
    $a += @('-k', ('todo_' + $Todo.Replace('-', '_')))
}
Write-Step ("{0}교시 자동 검사{1}" -f $Step, $(if ($Todo) { " (TODO $Todo)" } else { '' }))
$vars = Get-LiveEnv
$vars['SS01_CHECK_STEP'] = "$Step"
$vars['SS01_CHECK_TODO'] = $Todo
Invoke-WithEnv $vars { Invoke-Py @a }
$code = $LASTEXITCODE
if ($code -eq 5) { Write-Warn2 "선택된 검사가 없습니다(TODO 번호 확인)." }
Write-Host ("  (자동 검사 {0:N1}초)" -f $sw.Elapsed.TotalSeconds)

if ($Live) {
    Write-Step "Live 검사(외부 API 호출)"
    Invoke-WithEnv (Get-LiveEnv) {
        switch ($Step) {
            1 { Invoke-Py -m app.cli.knowledge live-check }
            2 { Invoke-Py -m app.cli.ask --question "비계 작업발판 단부 추락을 막으려면 무엇을 확인해야 하나요?" }
            default { Write-Warn2 "Step $Step 의 Live 확인은 STEPS.md의 명령(replay-event.ps1 / compare.ps1)을 직접 실행합니다." }
        }
    }
    if ($LASTEXITCODE -ne 0) { $code = 1 }
}
exit $code
