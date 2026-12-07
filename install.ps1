# Native Windows bootstrap. No administrator rights or execution policy changes.
# Use: & .\install.ps1 --yes --target codex
$ErrorActionPreference = 'Stop'
$forward = @($args)
$yes = ($forward -contains '--yes') -or ($forward -contains '-y')
$dry = $forward -contains '--dry-run'
$quiet = $forward -contains '--quiet'
function Write-Step([string]$message) { if (-not $quiet) { Write-Host $message } }
$script:activeStage = ''
$script:railCount = 0
$script:rail = $false
$script:railColor = $false
$script:railUtf8 = $false
$script:railVt = $false
function Start-BootstrapUI {
    if ($quiet) { return }
    $script:rail = -not [Console]::IsOutputRedirected -and $env:TERM -ne 'dumb'
    $script:railColor = $script:rail -and $null -eq $env:NO_COLOR
    $script:railUtf8 = $script:rail -and [Console]::OutputEncoding.WebName -match 'utf-8'
    $vtProperty = $Host.UI.PSObject.Properties['SupportsVirtualTerminal']
    $script:railVt = $script:rail -and $vtProperty -and [bool]$vtProperty.Value
    if ($script:rail) {
        $columns = 0
        try { $columns = $Host.UI.RawUI.WindowSize.Width } catch {}
        if ($script:railUtf8 -and $columns -ge 78) {
            $rows = @(
                '  ████      ██████  ████████  ██    ██  ████████  ██    ██  ██████  ████████',
                '██ ░░░██  ██ ░░░░░░ ██░░░░░░░ ████  ██░  ░████░░░ ██░ ██ ░░  ░██░░░  ░████░░░',
                '████████░ ██░ ████  ██████    ██░░████░   ████░   ████ ░░     ██░     ████░',
                '██░░░░██░ ██░  ░██░ ██░░░░░   ██░  ░██░   ████░   ██░░██      ██░     ████░',
                '██░   ██░  ░██████░ ████████  ██░   ██░   ████░   ██░  ░██  ██████    ████░',
                ' ░░    ░░    ░░░░░░  ░░░░░░░░  ░░    ░░    ░░░░    ░░    ░░  ░░░░░░    ░░░░'
            )
            $shades = @(250,247,245,242,240,238)
            $fallbackShades = @('Gray','Gray','DarkGray','DarkGray','DarkGray','DarkGray')
            for ($i = 0; $i -lt $rows.Count; $i++) {
                if ($script:railColor -and $script:railVt) { Write-Host "$([char]27)[38;5;$($shades[$i])m$($rows[$i])$([char]27)[0m" }
                elseif ($script:railColor) { Write-Host $rows[$i] -ForegroundColor $fallbackShades[$i] }
                else { Write-Host $rows[$i] }
            }
            Write-Host ''
        } else {
            if ($script:railColor) { Write-Host 'AGENTKIT' -ForegroundColor White } else { Write-Host 'AGENTKIT' }
            Write-Host ''
        }
    } else { Write-Host 'AGENTKIT' }
}
function Start-Stage([string]$message) {
    $script:activeStage = $message
    $script:railCount++
    if ($quiet) { return }
    if ($script:rail) {
        if ($script:railCount -gt 1) {
            if ($script:railUtf8 -and $script:railColor) { Write-Host '  │' -ForegroundColor DarkGray }
            elseif ($script:railUtf8) { Write-Host '  │' }
            else { Write-Host '  |' }
        }
        if ($script:railUtf8 -and $script:railColor) { Write-Host "  ◆ $message" -ForegroundColor Cyan }
        elseif ($script:railUtf8) { Write-Host "  ◆ $message" }
        elseif ($script:railColor) { Write-Host "  * $message" -ForegroundColor Cyan }
        else { Write-Host "  * $message" }
    } else { Write-Host "$message ..." }
}
function Complete-Stage {
    if ($dry -and $script:activeStage -ne 'Checking prerequisites') {
        if (-not $quiet) { Write-Host "  $script:activeStage`: not changed (dry-run)" }
        $script:activeStage = ''
        return
    }
    if (-not $quiet) {
        if ($script:railUtf8 -and $script:railColor) { Write-Host "  ◇ $script:activeStage complete" -ForegroundColor Green }
        elseif ($script:railUtf8) { Write-Host "  ◇ $script:activeStage complete" }
        elseif ($script:rail -and $script:railColor) { Write-Host "  + $script:activeStage complete" -ForegroundColor Green }
        elseif ($script:rail) { Write-Host "  + $script:activeStage complete" }
        else { Write-Host "$script:activeStage`: complete" }
    }
    $script:activeStage = ''
}
function Fail-Stage {
    if (-not $script:activeStage) { return }
    $mark = if ($script:railUtf8) { '×' } else { 'x' }
    if (-not $quiet) {
        if ($script:railColor) { Write-Host "  $mark $script:activeStage failed" -ForegroundColor Red }
        else { Write-Host "  $mark $script:activeStage failed" }
    }
    $script:activeStage = ''
}
function Skip-Stage {
    if (-not $script:activeStage) { return }
    if (-not $quiet) {
        if ($script:railColor) { Write-Host "  ! $script:activeStage`: skipped" -ForegroundColor Yellow }
        else { Write-Host "  ! $script:activeStage`: skipped" }
    }
    $script:activeStage = ''
}
function Format-DisplayPath([string]$path) {
    $safe = [Text.StringBuilder]::new()
    foreach ($character in $path.ToCharArray()) {
        $code = [int]$character
        if ($code -lt 32 -or $code -eq 127) { [void]$safe.Append(('\x{0:X2}' -f $code)) }
        else { [void]$safe.Append($character) }
    }
    return $safe.ToString()
}
function Confirm-Change([string]$message) {
    if ($yes) { return $true }
    if ([Console]::IsInputRedirected) { return $false }
    return (Read-Host "$message [y/N]") -match '^(y|yes)$'
}
function Assert-NoReparse([string]$path) {
    $current = [IO.Path]::GetFullPath($path)
    while ($current) {
        $item = Get-Item -LiteralPath $current -Force -ErrorAction SilentlyContinue
        if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Refusing to use linked path: $current"
        }
        $current = [IO.Path]::GetDirectoryName($current)
    }
}
try {
    Start-BootstrapUI
    Start-Stage 'Checking prerequisites'
    $python = $null
    $pythonPrefix = @()
    foreach ($candidate in @('python.exe', 'python3.exe', 'py.exe')) {
        $prefix = @()
        if ($candidate -eq 'py.exe') { $prefix = @('-3') }
        foreach ($found in @(Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue)) {
            try {
                & $found.Source @prefix -I -c 'import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)' 2>$null
            } catch { continue }
            if ($LASTEXITCODE -eq 0) { $python = $found.Source; $pythonPrefix = $prefix; break }
        }
        if ($python) { break }
    }
    if (-not $python) { throw 'Python 3.9 or newer is required. Install it from https://www.python.org/downloads/windows/ and reopen your terminal.' }
    $git = Get-Command git -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $git) { throw 'Git is required. Install Git for Windows from https://git-scm.com/download/win and reopen your terminal.' }
    Complete-Stage
    $userHome = $env:USERPROFILE
    if (-not $userHome) { $userHome = $env:HOME }
    if (-not $userHome) { throw 'Cannot determine the user home directory.' }
    $destination = $env:AGENTKIT_HOME
    if (-not $destination) { $destination = Join-Path $userHome '.agentkit' }
    $destination = [IO.Path]::GetFullPath($destination)
    Assert-NoReparse $destination
    Assert-NoReparse (Join-Path $destination '.git')
    Assert-NoReparse (Join-Path $destination 'lib/agentkit.py')
    $repo = $env:AGENTKIT_REPO
    if (-not $repo) { $repo = 'https://github.com/IbrahimHosseini/agentkit.git' }
    Start-Stage 'Preparing checkout'
    if (Test-Path -LiteralPath $destination) {
        if (-not (Test-Path -LiteralPath (Join-Path $destination '.git'))) { throw "$destination exists and is not a Git checkout." }
        if (-not (Test-Path -LiteralPath (Join-Path $destination 'lib/agentkit.py'))) { throw "$destination does not contain the native agentkit entry point." }
        Write-Step "Using checkout: $destination"
    } elseif ($dry) {
        Write-Host "[dry-run] Would clone $repo into $destination and run agentkit install. No files written."
        Complete-Stage
        exit 0
    } else {
        if (-not (Confirm-Change "Clone agentkit into $destination?")) { throw 'Clone declined. Use --yes to accept in a noninteractive terminal.' }
        Write-Step "Downloading agentkit into $destination ..."
        if ($quiet) { & $git.Source clone --quiet --no-hardlinks -- $repo $destination }
        else { & $git.Source clone --progress --no-hardlinks -- $repo $destination }
        if ($LASTEXITCODE -ne 0) { throw "Downloading agentkit failed (exit $LASTEXITCODE). Review Git output, check repository/network access and destination permissions, then retry." }
        Write-Step 'Downloading agentkit: complete'
    }
    $entry = Join-Path $destination 'lib/agentkit.py'
    if (-not (Test-Path -LiteralPath $entry)) { throw 'Native agentkit entry point not found.' }
    Complete-Stage
    $env:AGENTKIT_HOME = $destination
    Start-Stage 'Installing selected agents'
    $previousBootstrap = $env:AGENTKIT_BOOTSTRAP_ACTIVE
    $env:AGENTKIT_BOOTSTRAP_ACTIVE = '1'
    try { & $python @pythonPrefix -I $entry install @forward; $result = $LASTEXITCODE }
    finally { $env:AGENTKIT_BOOTSTRAP_ACTIVE = $previousBootstrap }
    if ($result -ne 0) { Fail-Stage; exit $result }
    Complete-Stage
    Start-Stage 'Setting up launcher'
    $launcher = Join-Path $userHome '.local/bin/agentkit.cmd'
    Assert-NoReparse $launcher
    # The core owns the launcher template and uses these exact bytes for safe purge.
    $launcherCode = "import base64,sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);from agentkit_core.platforms import launcher_bytes;print(base64.b64encode(launcher_bytes(Path(sys.argv[2]))).decode('ascii'))"
    $encodedLauncher = & $python @pythonPrefix -I -c $launcherCode (Join-Path $destination 'lib') $entry
    if ($LASTEXITCODE -ne 0) { throw 'Cannot generate the native launcher.' }
    $launcherBytes = [Convert]::FromBase64String($encodedLauncher.Trim())
    $same = (Test-Path -LiteralPath $launcher) -and ([Convert]::ToBase64String([IO.File]::ReadAllBytes($launcher)) -eq $encodedLauncher.Trim())
    if (-not $same) {
        if ($dry) { Write-Host "[dry-run] Would create launcher $launcher" }
        elseif (Confirm-Change "Create or replace launcher $launcher?") {
            Assert-NoReparse $launcher
            [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($launcher)) | Out-Null
            if (Test-Path -LiteralPath $launcher) {
                $item = Get-Item -LiteralPath $launcher -Force
                if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $item.PSIsContainer) { throw 'Refusing to replace a linked launcher or a directory.' }
                $backup = "$launcher.bak-$([Guid]::NewGuid().ToString('N'))"
                Move-Item -LiteralPath $launcher -Destination $backup
                Write-Host "Backed up launcher to $backup"
            }
            [IO.File]::WriteAllBytes($launcher, $launcherBytes)
        } else {
            Skip-Stage
            Write-Warning "Launcher unchanged. Installed entry path: $(Format-DisplayPath $entry). The agentkit doctor subcommand remains available through this entry if needed."
            exit $result
        }
    }
    if ($dry) { Complete-Stage; exit $result }
    Write-Step "Add $([IO.Path]::GetDirectoryName($launcher)) to your user PATH if needed. No PATH or execution policy setting was changed."
    Write-Step 'Done. Run agentkit doctor to check the setup.'
    Complete-Stage
    exit $result
} catch {
    Fail-Stage
    Write-Error ('Installation incomplete: ' + $_.Exception.Message)
    exit 1
}
