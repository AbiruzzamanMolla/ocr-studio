# OCR Studio setup for Windows.
# Creates .venv, installs the right PyTorch build for your GPU, and downloads
# the Bangla / Arabic / English Tesseract models into .\tessdata (no admin needed).
#
#   powershell -ExecutionPolicy Bypass -File setup.ps1
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -Device cpu   # force CPU build

param([ValidateSet("auto", "xpu", "cuda", "cpu")][string]$Device = "auto")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

# 1. Tesseract ---------------------------------------------------------------
Step "Checking Tesseract"
$tess = (Get-Command tesseract -ErrorAction SilentlyContinue).Source
if (-not $tess) {
    foreach ($p in "C:\Program Files\Tesseract-OCR\tesseract.exe", "C:\Program Files (x86)\Tesseract-OCR\tesseract.exe") {
        if (Test-Path $p) { $tess = $p }
    }
}
if (-not $tess) {
    Write-Host "Tesseract not found - installing with winget (UB-Mannheim build)..."
    winget install --id UB-Mannheim.TesseractOCR -e --accept-source-agreements --accept-package-agreements
    $tess = "C:\Program Files\Tesseract-OCR\tesseract.exe"
}
Write-Host "Tesseract: $tess"

# 2. uv + virtual environment ------------------------------------------------
Step "Creating Python 3.12 environment"
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv..."
    winget install --id astral-sh.uv -e --accept-source-agreements --accept-package-agreements
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + $env:Path
}
uv venv --python 3.12 .venv
$py = ".venv\Scripts\python.exe"

# 3. PyTorch for this machine -------------------------------------------------
if ($Device -eq "auto") {
    $gpus = (Get-CimInstance Win32_VideoController).Name -join " | "
    if ($gpus -match "NVIDIA") { $Device = "cuda" }
    elseif ($gpus -match "Intel.*(Arc|Iris Xe)") { $Device = "xpu" }
    else { $Device = "cpu" }
    Write-Host "GPUs: $gpus"
}
Step "Installing PyTorch ($Device build)"
# torch 2.8.x is required on Intel XPU: newer XPU builds produce corrupted Surya results.
$index = @{ xpu = "xpu"; cuda = "cu128"; cpu = "cpu" }[$Device]
uv pip install --python $py "torch==2.8.0" "torchvision==0.23.0" `
    --index-url "https://download.pytorch.org/whl/$index"

# 4. App dependencies -------------------------------------------------------
Step "Installing app dependencies"
uv pip install --python $py -r requirements.txt `
    --extra-index-url "https://download.pytorch.org/whl/$index" --index-strategy unsafe-best-match

# 5. Tesseract language models (tessdata_best) --------------------------------
Step "Downloading Tesseract models: Bangla, Arabic, English"
New-Item -ItemType Directory -Force tessdata | Out-Null
foreach ($l in "ben", "ara", "eng") {
    $dst = "tessdata\$l.traineddata"
    if (-not (Test-Path $dst)) {
        Invoke-WebRequest "https://github.com/tesseract-ocr/tessdata_best/raw/main/$l.traineddata" -OutFile $dst
    }
}
$sysData = Join-Path (Split-Path $tess) "tessdata"
if (-not (Test-Path "tessdata\osd.traineddata")) { Copy-Item "$sysData\osd.traineddata" tessdata\ }
if (-not (Test-Path "tessdata\configs")) { Copy-Item -Recurse "$sysData\configs" tessdata\ }

# 6. Check ------------------------------------------------------------------
Step "Checking install"
& $py -c "import torch, surya, pymupdf, PySide6; d='xpu' if hasattr(torch,'xpu') and torch.xpu.is_available() else ('cuda' if torch.cuda.is_available() else 'cpu'); print('torch', torch.__version__, '| Surya device:', d)"

Write-Host "`nDone. Start the app with run.bat" -ForegroundColor Green
