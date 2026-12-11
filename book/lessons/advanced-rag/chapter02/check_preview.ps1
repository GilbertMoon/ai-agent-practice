param([switch]$Local)
$ErrorActionPreference = 'Stop'
$url = if ($Local) { 'http://127.0.0.1:8000' } else { (Read-Host '승인된 개인 Vercel Preview URL').TrimEnd('/') }
Invoke-RestMethod "$url/api/health" | Format-List
foreach ($q in @('법령','예방')) {
    $body = @{question=$q;live=$false} | ConvertTo-Json -Compress
    Invoke-RestMethod "$url/api/query" -Method Post -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body)) | Format-List
}
