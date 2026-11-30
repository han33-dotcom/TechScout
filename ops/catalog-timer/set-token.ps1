# Stores the GitHub token for the catalogue timer (#372) as the Worker secret GITHUB_TOKEN.
# The token is read at a hidden prompt, checked against the GitHub API, passed to wrangler through stdin
# and never printed or written to disk. Run once after `npx --yes wrangler@4.162.0 login` and the first deploy:
#   powershell -ExecutionPolicy Bypass -File ops/catalog-timer/set-token.ps1
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

$secure = Read-Host -AsSecureString 'Paste the GitHub token (input is hidden) and press Enter'
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
$token = $null
try {
    $token = ([Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)).Trim()
    if ($token.Length -lt 20) { throw 'That does not look like a token. Nothing was stored.' }

    # The token must reach this repository's catalogue workflow. Only the outcome is shown.
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $check = @{
        Uri     = 'https://api.github.com/repos/han33-dotcom/TechScout/actions/workflows/catalog.yml'
        Headers = @{ Authorization = "Bearer $token"; Accept = 'application/vnd.github+json';
                     'X-GitHub-Api-Version' = '2022-11-28'; 'User-Agent' = 'techscout-catalog-timer-setup' }
    }
    try { $null = Invoke-RestMethod @check }
    catch { throw 'GitHub refused the token for the catalogue workflow. Check its repository and Actions permission. Nothing was stored.' }
    Write-Host 'GitHub accepted the token. Storing it as the Worker secret...'

    $token | npx --yes wrangler@4.162.0 secret put GITHUB_TOKEN
    if ($LASTEXITCODE -ne 0) { throw "wrangler secret put failed (exit $LASTEXITCODE)." }
    Write-Host 'Done: GITHUB_TOKEN is stored on the techscout-catalog-timer Worker. You can close the token page.'
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    $token = $null
    $secure.Dispose()
}
