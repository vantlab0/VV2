# Download site for mingbai.vantlabltd.com/download/omnivoice

The static page is deployed to the VPS; the installer is hosted on GitHub
Releases.

```
website/
├── download/omnivoice/index.html   # served at /download/omnivoice/
├── deploy_download.ps1             # upload the page from Windows
├── deploy_download.sh              # upload the page from Linux/macOS
└── README.md
```

## How the download works

The page links to:

```
https://github.com/vantlab0/VV2/releases/latest/download/vv2-Setup.exe
```

The **Build vv2 Windows installer** workflow publishes every successful build
as the `latest` GitHub release (with a `checksums.txt`). The page therefore
always points at the newest build without being redeployed.

If the repository is not `vantlab0/VV2`, update the two links in
`download/omnivoice/index.html`.

## Deploy the page

From Windows:

```powershell
.\deploy_download.ps1 -Server user@your-server
```

From Linux/macOS:

```bash
./deploy_download.sh user@your-server
```

The server path defaults to `/var/www/mingbai/download/omnivoice`.

## Server configuration (nginx)

The VPS serves the míngbai app with an SPA fallback, so the static download
location must come before it:

```nginx
location = /download/omnivoice {
    return 301 /download/omnivoice/;
}

location ^~ /download/omnivoice/ {
    alias /var/www/mingbai/download/omnivoice/;
    index index.html;
    autoindex off;
    add_header Cache-Control "no-cache";
}
```

Reload nginx after editing:

```bash
sudo nginx -t && sudo systemctl reload nginx
```
