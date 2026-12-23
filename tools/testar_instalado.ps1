# Instala em silêncio, abre o app, copia um item e fotografa a tela. Usado no GitHub Actions.
param([string]$Setup, [string]$Fotos = "fotos")
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force $Fotos | Out-Null
Add-Type -AssemblyName System.Windows.Forms, System.Drawing

function Foto($nome) {
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $img = New-Object System.Drawing.Bitmap $b.Width, $b.Height
    $g = [System.Drawing.Graphics]::FromImage($img)
    $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
    $img.Save((Join-Path (Resolve-Path $Fotos) "$nome.png"))
}

$p = Start-Process $Setup "/SILENT /SUPPRESSMSGBOXES /NORESTART" -PassThru
if (-not $p.WaitForExit(180000)) { Foto "instalador-parado"; throw "O instalador não terminou" }
if ($p.ExitCode -ne 0) { throw "O instalador saiu com código $($p.ExitCode)" }
Start-Sleep 12
Foto "1-aberto"
$app = Get-Process PoE2Veredito -ErrorAction SilentlyContinue
if (-not $app) { throw "O instalador terminou, mas o app não abriu" }
if ($app.MainWindowTitle -ne "PoE2 Veredito") { throw "Janela inesperada: '$($app.MainWindowTitle)'" }

$item = "Item Class: Boots`r`nRarity: Rare`r`nTempest Spark`r`nVelour Shoes`r`n--------`r`nEvasion Rating: 90`r`n--------`r`n" +
        "Item Level: 66`r`n--------`r`n30% increased Movement Speed`r`n+61 to maximum Life`r`n+33% to Cold Resistance"
Set-Clipboard -Value $item
Start-Sleep 2
Foto "2-consultando"
Start-Sleep 12
Foto "3-resultado"
$app.CloseMainWindow() | Out-Null
if (-not $app.WaitForExit(10000)) { throw "O app não fechou" }
