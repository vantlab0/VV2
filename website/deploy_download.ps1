param(
    [Parameter(Mandatory = $true)]
    [string]$Server,

    [string]$RemotePath = "/var/www/mingbai/download/omnivoice",

    # Optional: the model-bundled installer (build_setup.bat models)
    [string]$OfflineSetup = ""
)

$ErrorActionPreference = "Stop"

$page = Join-Path $PSScriptRoot "download\omnivoice\index.html"
if (-not (Test-Path $page)) {
    throw "Download page not found: $page"
}

Write-Host "Uploading to ${Server}:${RemotePath} ..."
ssh $Server "mkdir -p '$RemotePath'"
scp $page "${Server}:${RemotePath}/index.html"

if ($OfflineSetup) {
    if (-not (Test-Path $OfflineSetup)) {
        throw "Offline installer not found: $OfflineSetup"
    }
    Write-Host "Uploading offline installer (large) ..."
    ssh $Server "mkdir -p '$RemotePath/offline'"
    scp $OfflineSetup "${Server}:${RemotePath}/offline/vv2-Setup-offline.exe"
}

Write-Host ""
Write-Host "Done. Open: https://mingbai.vantlabltd.com/download/omnivoice/"
