<#
.SYNOPSIS
  Links src\enhanced_editor into an MO2 install's plugins folder (directory junction, no admin needed),
  so MO2 loads the working copy. Close MO2 first, then restart it after linking.
.EXAMPLE
  .\tools\dev_link.ps1 -MO2 "D:\Modding\Mod Organizer"
  .\tools\dev_link.ps1 -MO2 "D:\Modding\Mod Organizer" -Remove
#>
param(
    [Parameter(Mandatory = $true)][string]$MO2,
    [switch]$Remove
)
$ErrorActionPreference = 'Stop'

$exe = Join-Path $MO2 'ModOrganizer.exe'
if (-not (Test-Path $exe)) { throw "No ModOrganizer.exe in '$MO2'." }
if (Get-Process ModOrganizer -ErrorAction SilentlyContinue) { throw 'MO2 is running. Close it first.' }

$src = Join-Path $PSScriptRoot '..\src\enhanced_editor' | Resolve-Path
$dst = Join-Path $MO2 'plugins\enhanced_editor'
$item = Get-Item $dst -ErrorAction SilentlyContinue

if ($Remove) {
    if (-not $item) { Write-Host 'Nothing to remove.'; return }
    if ($item.LinkType -ne 'Junction') { throw "'$dst' is a real folder, not our junction. Leaving it alone." }
    $item.Delete()   # removes the junction only, never the source files
    Write-Host "Removed junction $dst"
    return
}

if ($item) {
    if ($item.LinkType -eq 'Junction') { Write-Host "Already linked: $dst -> $($item.Target)"; return }
    throw "'$dst' already exists as a real folder (an installed release?). Remove it first."
}
New-Item -ItemType Junction -Path $dst -Target $src | Out-Null
Write-Host "Linked $dst -> $src"
Write-Host 'Start MO2 to load it.'
