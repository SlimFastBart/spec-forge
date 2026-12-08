# build and Automation tests of an Unreal project for the agent's unreal adapter (agent/adapters/unreal/adapter.json).
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File agent/adapters/unreal/ue.ps1 -Build | -Test [-Filter <test name prefix>]
# The engine folder comes from $env:UE_ROOT; the project is the one *.uproject in the project root (two folders above this file).
# Exit 1 when the tool exits non-zero or an output line says Result={Fail; exit 2 when UE_ROOT or the .uproject is missing.
param([switch]$Build, [switch]$Test, [string]$Filter = '')

# Pure (one folder listing): @{ Exe; Args } of the build (Build.bat <Name>Editor Win64 Development) or the Automation test run (UnrealEditor-Cmd).
function Get-UeCommand([string]$mode, [string]$root, [string]$ueRoot, [string]$filter = '') {
    $up = @(Get-ChildItem -LiteralPath $root -Filter '*.uproject' -File -ErrorAction SilentlyContinue)
    if ($up.Count -ne 1) { throw "expected one *.uproject in $root, found $($up.Count)" }
    $proj = $up[0].FullName; $name = [IO.Path]::GetFileNameWithoutExtension($proj)
    if ($mode -eq 'Build') {
        return @{ Exe = (Join-Path $ueRoot 'Engine\Build\BatchFiles\Build.bat'); Args = @("${name}Editor", 'Win64', 'Development', "-Project=$proj", '-WaitMutex') }
    }
    if (-not $filter) { $filter = 'Project' }
    return @{ Exe = (Join-Path $ueRoot 'Engine\Binaries\Win64\UnrealEditor-Cmd.exe')
        Args = @($proj, "-ExecCmds=`"Automation RunTests $filter;Quit`"", '-unattended', '-nopause', '-nullrhi', '-nosplash', '-nosound', '-log', '-TestExit="Automation Test Queue Empty"') }
}

if ($MyInvocation.InvocationName -eq '.') { return }   # dot-sourced by tests: functions only
if (-not $env:UE_ROOT) { Write-Output 'UE_ROOT is not set: point it at the Unreal Engine folder (the one with Engine\)'; exit 2 }
$root = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
try { $c = Get-UeCommand $(if ($Build) { 'Build' } else { 'Test' }) $root $env:UE_ROOT $Filter } catch { Write-Output $_.Exception.Message; exit 2 }
$failed = $false
& $c.Exe @($c.Args) 2>&1 | ForEach-Object { $l = [string]$_; if ($l -match 'Result=\{Fail') { $failed = $true }; $l }
$code = $LASTEXITCODE
if ($code -ne 0 -or $failed) { exit 1 }
exit 0
