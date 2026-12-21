param(
    [Parameter(Mandatory = $true)]
    [string[]]$Path,

    [string]$Pfx = $env:VV2_PFX_PATH,
    [string]$Password = $env:VV2_PFX_PASSWORD
)

$ErrorActionPreference = "Stop"

if (-not $Pfx) {
    throw "No certificate. Set VV2_PFX_PATH (and VV2_PFX_PASSWORD) to a .pfx file."
}

$signtool = (
    Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" |
    Sort-Object FullName -Descending |
    Select-Object -First 1
).FullName
if (-not $signtool) {
    throw "signtool.exe not found. Install the Windows SDK."
}

foreach ($file in $Path) {
    Write-Host "Signing $file"
    & $signtool sign /f $Pfx /p $Password /fd SHA256 `
        /tr http://timestamp.digicert.com /td SHA256 $file
    if ($LASTEXITCODE -ne 0) {
        throw "Signing failed for $file"
    }
}

Write-Host "Signed: $($Path -join ', ')"
