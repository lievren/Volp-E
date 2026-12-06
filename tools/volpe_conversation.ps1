param(
    # Resolve the local hostname, or pass -Robot with the address shown by your router.
    [ValidatePattern('^[a-zA-Z0-9.-]+$')][string]$Robot = 'volpe.local',
    [ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Utilisateur = 'volpe',
    [ValidateRange(1024,65535)][int]$Port = 18766
)
$ErrorActionPreference = 'Stop'
$baseUrl = "http://127.0.0.1:$Port"
function Test-Volpe {
    try {
        $state = Invoke-RestMethod "$baseUrl/conversation/state" -TimeoutSec 2
        return ($state.ok -eq $true -and $null -ne $state.session -and $null -ne $state.health)
    } catch { return $false }
}
try {
    if (-not (Test-Volpe)) {
        $ssh = (Get-Command ssh.exe -ErrorAction Stop).Source
        Write-Host 'Connexion au Raspberry. Saisis son mot de passe dans la nouvelle fenêtre si demandé.'
        $sshArgs = @('-N', '-o', 'ExitOnForwardFailure=yes', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'HostKeyAlias=volpe.local', '-o', 'ConnectTimeout=10',
            '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=3',
            '-L', "127.0.0.1:${Port}:127.0.0.1:8766", "${Utilisateur}@${Robot}")
        $tunnel = Start-Process -FilePath $ssh -ArgumentList $sshArgs -PassThru -WindowStyle Normal
        $ready = $false
        for ($attempt=0; $attempt -lt 60; $attempt++) {
            if (Test-Volpe) { $ready = $true; break }
            if ($tunnel.HasExited) { throw 'Connexion SSH fermée. Vérifie le réseau et le mot de passe du Raspberry.' }
            Start-Sleep -Milliseconds 1000
        }
        if (-not $ready) {
            throw 'Le Brain ne répond pas. Ferme la fenêtre SSH ouverte pour cette tentative et vérifie le Raspberry.'
        }
    }
    Start-Process "$baseUrl/conversation"
    Write-Host 'Page ouverte. Garde la fenêtre SSH ouverte pendant son utilisation.'
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    Read-Host 'Appuie sur Entrée pour fermer'
    exit 1
}
