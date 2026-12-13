# Build a standalone MesaDock.exe with PyInstaller.
# Usage: powershell -ExecutionPolicy Bypass -File build.ps1 [-Install]
#
# -Install closes the running MesaDock through `mesadock quit`, swaps the whole
# folder in %LOCALAPPDATA%\Programs\MesaDock (keeping the previous one until the
# new build proves it starts) and launches it again.
#
# The build runs in its own virtual environment (.venv-build) holding only the
# project's runtime dependencies, so the exe does not pick up whatever else is
# installed in the global Python (numpy, requests, ...). Only the asset files
# tracked by git are bundled, never local scratch folders under assets\.
#
# Output: dist\MesaDock\ (MesaDock.exe + _internal\) and dist\MesaDock-<version>.zip
# (that folder plus README in PT and EN).
#
# The build is ONEDIR, not ONEFILE, on purpose. A --onefile exe unpacks the whole
# program into %TEMP%\_MEIxxxxx on every launch; when Windows denies that (Temp
# full of leftovers, a permission problem, antivirus) the PyInstaller bootloader
# shows "Could not create temporary directory!" and dies before any Python code
# runs, so nothing reaches the log. A onedir build never touches %TEMP% and also
# starts faster. The trade-off is that the exe is no longer a single file: the
# MesaDock folder must be kept together.
#
# The app is built into build\out first and then copied over dist\MesaDock;
# if MesaDock is running, that copy fails and the build stops with an error
# instead of reporting success on the old files.
param([switch]$Install)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$root = $PSScriptRoot

function Fail($message) {
    Write-Host "ERRO: $message" -ForegroundColor Red
    exit 1
}

# 1. Isolated build environment ------------------------------------------------
$venv = Join-Path $root ".venv-build"
$py = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Host "Criando ambiente de build em .venv-build..." -ForegroundColor Cyan
    python -m venv $venv
    if ($LASTEXITCODE -ne 0) { Fail "nao foi possivel criar o ambiente virtual." }
}
Write-Host "Instalando dependencias no ambiente de build..." -ForegroundColor Cyan
& $py -m pip install --quiet --upgrade pip
& $py -m pip install --quiet -r (Join-Path $root "requirements.txt") "pyinstaller>=6.0"
if ($LASTEXITCODE -ne 0) { Fail "falha ao instalar as dependencias." }

# 2. Tests ---------------------------------------------------------------------
Write-Host "Rodando os testes..." -ForegroundColor Yellow
& $py -m pytest -q tests
if ($LASTEXITCODE -ne 0) { Fail "os testes falharam; o exe nao foi gerado." }

# 3. Stage only the tracked asset files ---------------------------------------
$stage = Join-Path $root "build\assets_stage"
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Force $stage | Out-Null
$tracked = git -C $root ls-files "mesadock/assets"
if ($LASTEXITCODE -ne 0 -or -not $tracked) { Fail "nao foi possivel listar os assets pelo git." }
foreach ($file in $tracked) {
    Copy-Item (Join-Path $root $file) $stage
}
$icon = Join-Path $stage "mesadock.ico"
if (-not (Test-Path $icon)) { Fail "mesadock\assets\mesadock.ico nao encontrado." }

# 4. PyInstaller -----------------------------------------------------------------
# A fresh work path avoids the "Access denied" rmtree failure that --clean can hit.
$workPath = Join-Path $root ("build\wp_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
$outDir = Join-Path $root "build\out"
$built = Join-Path $outDir "MesaDock\MesaDock.exe"
if (Test-Path (Join-Path $outDir "MesaDock")) { Remove-Item (Join-Path $outDir "MesaDock") -Recurse -Force }

Write-Host "Gerando MesaDock (onedir)..." -ForegroundColor Cyan
& $py -m PyInstaller `
    --noconfirm --onedir --windowed `
    --name MesaDock `
    --icon $icon `
    --add-data "$stage;mesadock/assets" `
    --hidden-import PIL._tkinter_finder `
    --collect-all mesadock.core `
    --collect-all mesadock.ui `
    --collect-all mesadock.win32 `
    --distpath $outDir --workpath $workPath --specpath (Join-Path $root "build") `
    (Join-Path $root "launcher.py")
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $built)) { Fail "o PyInstaller nao gerou o exe." }

# 5. Publish to dist -------------------------------------------------------------
# The whole MesaDock folder is published, and the old single-file dist\MesaDock.exe
# is removed so nobody keeps launching the build that needed %TEMP%.
$dist = Join-Path $root "dist"
New-Item -ItemType Directory -Force $dist | Out-Null
$appDir = Join-Path $dist "MesaDock"
$oldExe = Join-Path $dist "MesaDock.exe"
try {
    if (Test-Path $appDir) { Remove-Item $appDir -Recurse -Force }
    Copy-Item (Join-Path $outDir "MesaDock") $appDir -Recurse -Force
} catch {
    Fail "nao foi possivel substituir dist\MesaDock. Feche o MesaDock e rode de novo. O build novo esta em build\out\MesaDock."
}
if (Test-Path $oldExe) { Remove-Item $oldExe -Force }
$exe = Join-Path $appDir "MesaDock.exe"

$version = & $py -c "import mesadock; print(mesadock.__version__)"
$zip = Join-Path $dist ("MesaDock-" + $version + ".zip")
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path $appDir, (Join-Path $root "README.md"), (Join-Path $root "README.en.md") -DestinationPath $zip

$size = [math]::Round(((Get-ChildItem $appDir -Recurse -File | Measure-Object Length -Sum).Sum) / 1MB, 1)
Write-Host "Pronto: dist\MesaDock\MesaDock.exe (pasta com $size MB), versao $version" -ForegroundColor Green
Write-Host "Para enviar: $zip" -ForegroundColor Green

# 6. Install (-Install) -----------------------------------------------------------
if ($Install) {
    $target = Join-Path $env:LOCALAPPDATA "Programs\MesaDock"
    $targetExe = Join-Path $target "MesaDock.exe"
    Write-Host "Fechando o MesaDock em execucao..." -ForegroundColor Cyan
    # The installed exe runs at Medium integrity; .venv-build lives under
    # PROGRAMAS, whose Low label blocks both the message and the APPDATA file.
    if (Test-Path $targetExe) {
        $quit = Start-Process -FilePath $targetExe -ArgumentList "quit" -PassThru -Wait
        if ($quit.ExitCode -ne 0) {
            Write-Host ("Aviso: quit retornou " + $quit.ExitCode) -ForegroundColor Yellow
        }
    } else {
        & $py -m mesadock quit --timeout 15
    }
    $deadline = (Get-Date).AddSeconds(20)
    while ((Get-Process MesaDock -ErrorAction SilentlyContinue) -and (Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 250
    }
    if (Get-Process MesaDock -ErrorAction SilentlyContinue) {
        Fail "o MesaDock nao fechou; saia pelo icone da bandeja (Sair do MesaDock) e rode de novo."
    }

    # Swap whole folders: a half-copied _internal is an installation that dies on
    # start. The previous folder stays on the same drive and is kept until the
    # new build proves it runs.
    $parent = Split-Path $target -Parent
    $stamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $stage = Join-Path $parent ("MesaDock.stage-" + $stamp)
    $old = Join-Path $parent ("MesaDock.previous-" + $stamp)
    Write-Host "Instalando em $target..." -ForegroundColor Cyan
    Copy-Item $appDir $stage -Recurse -Force
    if (Test-Path $target) { Move-Item $target $old }
    try {
        Move-Item $stage $target
    } catch {
        if (Test-Path $old) { Move-Item $old $target }
        Fail "nao foi possivel instalar em $target; a versao anterior foi restaurada."
    }

    Start-Process -FilePath (Join-Path $target "MesaDock.exe")
    $proc = $null
    $deadline = (Get-Date).AddSeconds(20)
    while (-not $proc -and (Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 300
        $proc = Get-Process MesaDock -ErrorAction SilentlyContinue | Select-Object -First 1
    }
    if (-not $proc) {
        if (Test-Path $target) {
            # Stop whatever half-started before replacing the folder: a mapped exe
            # makes Remove-Item fail and would leave a broken installation.
            Get-Process MesaDock -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
            Start-Sleep -Milliseconds 500
            Remove-Item $target -Recurse -Force -ErrorAction SilentlyContinue
        }
        if (Test-Path $old) { Move-Item $old $target }
        Fail "o novo MesaDock nao subiu; a versao anterior foi restaurada."
    }
    if (Test-Path $old) { Remove-Item $old -Recurse -Force }
    Add-Type -TypeDefinition @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class MDWin {
    public delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowTextW(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    public static int CountDocks(uint pid) {
        int count = 0;
        EnumWindows((h, l) => {
            uint owner; GetWindowThreadProcessId(h, out owner);
            if (owner == pid) {
                var title = new StringBuilder(256); GetWindowTextW(h, title, 256);
                if (title.ToString().StartsWith("MesaDock dock ") && IsWindowVisible(h)) count++;
            }
            return true;
        }, IntPtr.Zero);
        return count;
    }
}
"@
    $dockCount = 0
    $deadline = (Get-Date).AddSeconds(10)
    while ($dockCount -le 0 -and (Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 500
        $current = Get-Process MesaDock -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($current) { $dockCount = [MDWin]::CountDocks([uint32]$current.Id) }
    }
    if ($dockCount -gt 0) {
        Write-Host "MesaDock instalado e aberto com $dockCount dock(s)." -ForegroundColor Green
    } else {
        # A profile without docks is valid: warn, never roll back for this.
        Write-Host "MesaDock instalado e aberto; nenhum dock visivel. Se houver docks, rode: MesaDock.exe doctor --windows" -ForegroundColor Yellow
    }
}
