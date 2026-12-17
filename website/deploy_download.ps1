param(
    [Parameter(Mandatory = $true)]
    [string]$Server,

    [string]$RemotePath = "/var/www/mingbai/download/omnivoice"
)

$ErrorActionPreference = "Stop"

$page = Join-Path $PSScriptRoot "download\omnivoice\index.html"
if (-not (Test-Path $page)) {
    throw "Download page not found: $page"
}

Write-Host "Uploading to ${Server}:${RemotePath} ..."
ssh $Server "mkdir -p '$RemotePath'"
scp $page "${Server}:${RemotePath}/index.html"

Write-Host ""
Write-Host "Done. Open: https://mingbai.vantlabltd.com/download/omnivoice/"
