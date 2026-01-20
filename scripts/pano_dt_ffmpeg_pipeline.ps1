param(
  [Alias('Input')][Parameter(Mandatory=$true)][string]$InputPath,
  [string]$Style = $null,
  [string]$DtConfigDir = $null,
  [string]$WorkDir = "storage/projects/smoke/rooms/room1/pano/work/dt_pipeline",
  [int]$Face = 2048,
  [switch]$Ensure2to1,
  [ValidateSet('edge','blur')][string]$PadMode = 'edge',
  [string]$Ffmpeg = $null,
  [string]$DarktableCli = $null
)

$ErrorActionPreference = 'Stop'

$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$py = Join-Path $repo '.venv\Scripts\python.exe'

if (-not (Test-Path $py)) {
  throw "Python venv introuvable: $py (crée .venv à la racine, ou adapte ce script)"
}

$script = Join-Path $repo 'backend\scripts\pano_dt_ffmpeg_pipeline.py'

$argsList = @(
  $script,
  $InputPath,
  '--work-dir', $WorkDir,
  '--face', "$Face",
  '--pad-mode', $PadMode
)

if ($Style) {
  $argsList += @('--style', $Style)
  if ($DtConfigDir) {
    $argsList += @('--dt-configdir', $DtConfigDir)
  }
}

if ($Ensure2to1) { $argsList += '--ensure-2to1' }
if ($Ffmpeg) { $argsList += @('--ffmpeg', $Ffmpeg) }
if ($DarktableCli) { $argsList += @('--darktable-cli', $DarktableCli) }

& $py @argsList
