param(
    [Parameter(Mandatory = $true)][int]$WorkerProcessId,
    [Parameter(Mandatory = $true)][string]$Output,
    [ValidateRange(1, 1080)][int]$Seconds = 540
)

if (Test-Path -LiteralPath $Output) { throw "Choose a fresh resource capture path." }
$targets = @{ worker = $WorkerProcessId }
foreach ($item in @{ receiver = 8001; intake = 8000; vite = 5173; postgres = 5432 }.GetEnumerator()) {
    $listener = Get-NetTCPConnection -State Listen -LocalPort $item.Value -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($listener) { $targets[$item.Key] = $listener.OwningProcess }
}
$end = [DateTime]::UtcNow.AddSeconds($Seconds)
$samples = [System.Collections.Generic.List[object]]::new()
while ([DateTime]::UtcNow -lt $end) {
    $stamp = [DateTime]::UtcNow.ToString('o')
    foreach ($role in $targets.Keys) {
        $proc = Get-Process -Id $targets[$role] -ErrorAction SilentlyContinue
        if ($proc) {
            $samples.Add([pscustomobject]@{
                utc = $stamp
                role = $role
                pid = $proc.Id
                cpu_seconds = $proc.CPU
                working_set_mib = [math]::Round($proc.WorkingSet64 / 1mb, 2)
            })
        }
    }
    Start-Sleep -Seconds 1
}
$samples | Export-Csv -NoTypeInformation -Path $Output
