<#
.SYNOPSIS  [S0-2 옵션 B] Docker로 PostgreSQL 17 + pgvector를 실행한다(컨테이너 ss01-student-pgvector, 127.0.0.1:5433).
.NOTES     이미 PostgreSQL + pgvector가 있으면(옵션 A) 이 스크립트는 필요 없다. 비밀번호는 .env의 SS01_PG_PASSWORD.
           이미 실행 중이면 그대로 둔다. 데이터는 볼륨 ss01_student_pgdata에 남는다.
.EXAMPLE   .\scripts\start-db-docker.ps1
.EXAMPLE   .\scripts\start-db-docker.ps1 -Stop
#>
param([switch]$Stop)
. "$PSScriptRoot\_common.ps1"
$ErrorActionPreference = 'Continue'   # docker는 진행 상황·경고를 stderr로 쓴다. 성공 여부는 종료 코드로 판단한다.
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw "Docker가 없습니다. Docker Desktop을 설치·실행하거나 옵션 A(기존 PostgreSQL)를 쓰세요." }
docker info *> $null
if ($LASTEXITCODE -ne 0) { throw "Docker 엔진에 연결할 수 없습니다. Docker Desktop을 실행한 뒤 다시 시도하세요." }
$pw = Get-DotEnvValue 'SS01_PG_PASSWORD'
if (-not $pw -or $pw.StartsWith('<')) { throw ".env의 SS01_PG_PASSWORD가 비어 있습니다. 먼저 .\scripts\setup.ps1 을 실행하세요." }
Push-Location $Kit
try {
    if ($Stop) {
        docker compose stop
        if ($LASTEXITCODE -ne 0) { throw "DB 컨테이너 중지 실패. 'docker compose ps'로 상태를 확인하세요." }
        Write-Ok "DB 컨테이너 중지(데이터 유지)"
        return
    }
    Write-Step "PostgreSQL 17 + pgvector 컨테이너 시작 (ss01-student-pgvector, 127.0.0.1:5433)"
    docker compose up -d
    if ($LASTEXITCODE -ne 0) { throw "docker compose up 실패. 5433 포트를 다른 프로그램이 쓰는지 확인하세요." }
    for ($i = 0; $i -lt 60; $i++) {
        $state = docker inspect -f '{{.State.Health.Status}}' ss01-student-pgvector 2>$null
        if ($state -eq 'healthy') { Write-Ok "DB 준비됨"; Write-Result 'DB-DOCKER' $true; return }
        Start-Sleep -Seconds 1
    }
    throw "DB가 60초 안에 준비되지 않았습니다. 'docker logs ss01-student-pgvector'로 확인하세요."
} finally { Pop-Location }
