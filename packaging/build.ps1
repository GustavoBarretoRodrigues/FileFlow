<#
  Gera o FileFlow: testes -> executavel (PyInstaller) -> autoteste -> instalador (Inno Setup).

  Uso (PowerShell, na raiz do projeto):
    powershell -ExecutionPolicy Bypass -File packaging\build.ps1
  Opcoes:
    -SkipTests       nao roda o pytest
    -SkipInstaller   para depois do executavel/autoteste
    -Console         gera o .exe com janela de console (diagnostico de erros de inicio)
#>
param(
    [switch]$SkipTests,
    [switch]$SkipInstaller,
    [switch]$Console
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Step($n, $text) { Write-Host "`n== [$n/6] $text" -ForegroundColor Cyan }

Step 1 "Ambiente virtual de build (.venv-build)"
$py = ".venv-build\Scripts\python.exe"
if (-not (Test-Path $py)) {
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv .venv-build } else { python -m venv .venv-build }
}
& $py -m pip install --upgrade pip --quiet
& $py -m pip install -r requirements.txt "pyinstaller>=6.6" --quiet
if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar dependencias." }

Step 2 "Testes"
if ($SkipTests) { Write-Host "(ignorado)" } else {
    & $py -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "Testes falharam. Corrija antes de gerar o instalador." }
}

Step 3 "Versao e propriedades do executavel"
$version = (& $py packaging\make_version_info.py).Trim()
Write-Host "Versao: $version"

Step 4 "PyInstaller (dist\FileFlow\FileFlow.exe)"
if ($Console) { $env:FILEFLOW_CONSOLE = "1" } else { Remove-Item Env:FILEFLOW_CONSOLE -ErrorAction SilentlyContinue }
& $py -m PyInstaller packaging\FileFlow.spec --noconfirm --clean --distpath dist --workpath build\pyinstaller
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falhou." }

Step 5 "Autoteste do executavel"
New-Item -ItemType Directory -Force build | Out-Null
$selftest = Join-Path $root "build\selftest.txt"
Remove-Item $selftest -ErrorAction SilentlyContinue
$proc = Start-Process -FilePath "dist\FileFlow\FileFlow.exe" -ArgumentList "--selftest", "--selftest-out", "`"$selftest`"" -Wait -PassThru
if (Test-Path $selftest) { Get-Content $selftest } else { Write-Warning "O autoteste nao gerou resultado (o app fechou ao iniciar?). Rode com -Console." }
if ($proc.ExitCode -ne 0) { throw "Autoteste falhou (codigo $($proc.ExitCode)). Veja build\selftest.txt." }

Step 6 "Instalador (Inno Setup)"
if ($SkipInstaller) { Write-Host "(ignorado)"; exit 0 }
$candidates = @(
    (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source,
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
) | Where-Object { $_ -and (Test-Path $_) }
if (-not $candidates) {
    Write-Warning "Inno Setup 6 nao encontrado. Instale em https://jrsoftware.org/isdl.php e rode de novo."
    exit 0
}
& $candidates[0] "/DMyAppVersion=$version" packaging\installer.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup falhou." }

$setup = Get-ChildItem dist-installer -Filter "FileFlow-Setup-*.exe" | Sort-Object LastWriteTime | Select-Object -Last 1
Write-Host "`nPronto: $($setup.FullName)" -ForegroundColor Green
Write-Host ("Tamanho: {0:N1} MB" -f ($setup.Length / 1MB))
Write-Host ("SHA-256: " + (Get-FileHash $setup.FullName -Algorithm SHA256).Hash)
