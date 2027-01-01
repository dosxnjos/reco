param(
    [switch]$Clean,
    [string]$Icon = ""
)

Write-Host ""
Write-Host "=== Reco - Build executable ===" -ForegroundColor Cyan
Write-Host ""

$python = (Get-Command python -ErrorAction SilentlyContinue)
if (-not $python) {
    Write-Host "ERROR: Python not found on PATH. Install from https://python.org" -ForegroundColor Red
    exit 1
}
$pythonExe = $python.Source
Write-Host "Python: $pythonExe" -ForegroundColor Green

Write-Host ""
Write-Host "Installing PyInstaller..." -ForegroundColor Yellow
& $pythonExe -m pip install "pyinstaller>=6.0" --quiet --upgrade
if ($LASTEXITCODE -ne 0) { Write-Host "ERROR: failed to install PyInstaller." -ForegroundColor Red; exit 1 }

Write-Host "Installing dependencies..." -ForegroundColor Yellow
& $pythonExe -m pip install soundcard==0.4.6 lameenc numpy scipy av huggingface_hub openvino openvino-genai openvino-tokenizers onnxruntime==1.27.0 --quiet
if ($LASTEXITCODE -ne 0) { Write-Host "WARNING: a dependency failed to install." -ForegroundColor Yellow }

if ($Clean) {
    foreach ($d in @("dist", "build")) {
        if (Test-Path $d) { Remove-Item $d -Recurse -Force; Write-Host "Cleaned: $d" }
    }
}

# Fetch the Whisper model to bundle (offline first run). Rarely updated, so shipped.
# Also records its HF revision so the in-app update check has a baseline and
# doesn't re-download an already-current model on first run.
$modelDir = "$PSScriptRoot\models\whisper-small-int8-ov"
if (-not (Test-Path "$modelDir\openvino_encoder_model.xml")) {
    Write-Host "Downloading Whisper model to bundle..." -ForegroundColor Yellow
    & $pythonExe -c "from huggingface_hub import snapshot_download, HfApi; r='OpenVINO/whisper-small-int8-ov'; d=r'$modelDir'; snapshot_download(r, local_dir=d); open(d+r'\.hf_revision','w').write(HfApi().model_info(r).sha or '')"
    if ($LASTEXITCODE -ne 0) { Write-Host "WARNING: model download failed; exe will download on first use." -ForegroundColor Yellow }
}

$spec = "$PSScriptRoot\reco.spec"
$specToUse = $spec
if ($Icon -and (Test-Path $Icon)) {
    $iconAbs = (Resolve-Path $Icon).Path
    $content = Get-Content $spec -Raw -Encoding utf8
    $content = $content -replace "# icon='reco.ico'", "icon='$iconAbs'"
    $specToUse = "$PSScriptRoot\reco_build.spec"
    Set-Content $specToUse $content -Encoding utf8
}

Write-Host ""
Write-Host "Building... (1-3 min the first time)" -ForegroundColor Yellow
& $pythonExe -m PyInstaller $specToUse --noconfirm
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "ERROR: build failed." -ForegroundColor Red
    exit 1
}

$exe = "$PSScriptRoot\dist\Reco\Reco.exe"
Write-Host ""
Write-Host "==========================================" -ForegroundColor Green
Write-Host " Build complete!" -ForegroundColor Green
Write-Host " $exe"
$distDir = "$PSScriptRoot\dist\Reco"
if (Test-Path $distDir) {
    $mb = [math]::Round(((Get-ChildItem $distDir -Recurse | Measure-Object Length -Sum).Sum) / 1MB, 1)
    Write-Host " Folder size: $mb MB"
}
Write-Host "==========================================" -ForegroundColor Green
Write-Host ""
Write-Host "NOTE: transcription runs in-process via OpenVINO GenAI (NPU/iGPU/CPU)."
Write-Host "      The Whisper model is bundled (fully offline). Ship the whole"
Write-Host "      dist\Reco\ folder; run Reco.exe inside it."
