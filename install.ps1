# Installs or updates Keptello on Windows, then runs its setup. In PowerShell:
#
#   powershell -ExecutionPolicy Bypass -c "(irm https://raw.githubusercontent.com/ganeshuppula02/keptello/main/install.ps1) -join [char]10 | iex"
#
# Set $env:KEPTELLO_SETUP_ARGS first to pass options to keptello setup, for example "--yes".
# It needs no administrator rights. It installs uv (a tool that installs Python programs, from astral.sh) if you
# don't have it, and Keptello in its own folder, so nothing else on your computer changes.
#
# $env:KEPTELLO_SOURCE installs from somewhere else (a folder, a file or an address).

function Install-Keptello {
    $repo = 'https://github.com/ganeshuppula02/keptello'
    $python = '3.13'
    # Windows PowerShell treats anything a program writes to its error output as a failure. Exit codes are checked
    # instead, so don't stop on it. This holds only inside this function.
    $ErrorActionPreference = 'Continue'

    function Find-Uv {
        $c = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($c) { return $c.Source }
        foreach ($d in @($env:XDG_BIN_HOME, (Join-Path $HOME '.local/bin'), (Join-Path $HOME '.cargo/bin'))) {
            if ($d) { foreach ($n in 'uv.exe', 'uv') { $p = Join-Path $d $n; if (Test-Path $p -PathType Leaf) { return $p } } }
        }
    }

    # Windows can't replace a program that is running. Your browser and AI apps keep Keptello running in the
    # background, so stop those copies, and only those: programs in Keptello's own folder.
    function Stop-Keptello {
        if ($env:OS -ne 'Windows_NT') { return }
        $own = (Join-Path "$(& $uv tool dir)" 'keptello') + '\'
        $commands = Join-Path "$(& $uv tool dir --bin)" 'keptello*.exe'
        $running = @(Get-Process | Where-Object {
            $_.Path -and ($_.Path.StartsWith($own, [StringComparison]::OrdinalIgnoreCase) -or $_.Path -like $commands) })
        if ($running) {
            $running | Stop-Process -Force -ErrorAction SilentlyContinue
            $running | Wait-Process -Timeout 10 -ErrorAction SilentlyContinue
        }
    }

    $uv = Find-Uv
    if (-not $uv) {
        Write-Host 'Installing uv, which Keptello is installed with (from https://astral.sh/uv)...'
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
            # In a process of its own, so that nothing it does can end this one.
            powershell -NoProfile -ExecutionPolicy Bypass -Command '(irm https://astral.sh/uv/install.ps1) -join [char]10 | iex' | Out-Host
        } catch { Write-Host "$_" }
        $uv = Find-Uv
        if (-not $uv) { Write-Host 'uv could not be installed. See https://docs.astral.sh/uv/ and then run this again.'; $global:LASTEXITCODE = 1; return }
    }

    # Where to install from, best first. The package isn't on PyPI, and that name isn't ours there, so never use it.
    if ($env:KEPTELLO_SOURCE) { $sources = @($env:KEPTELLO_SOURCE) }
    elseif ($PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot 'pyproject.toml'))) { $sources = @($PSScriptRoot) }
    else {
        $sources = @("$repo/archive/refs/heads/main.tar.gz")
        # With your own access to the repository, while it isn't public.
        if (Get-Command git -ErrorAction SilentlyContinue) { $sources += "git+$repo" }
    }

    $done = $false
    $env:GIT_TERMINAL_PROMPT = '0'
    # Every part, or without the ones that have no ready-made version for this computer.
    foreach ($extras in 'all', 'sync') {
        foreach ($src in $sources) {
            if (Test-Path $src) {
                $parts = (Resolve-Path $src).ProviderPath.Replace('\', '/').TrimStart('/').Split('/')
                $src = 'file:///' + (($parts | ForEach-Object { [Uri]::EscapeDataString($_) }) -join '/').Replace('%3A', ':')
            }
            Write-Host 'Installing Keptello (a few minutes the first time)...'
            foreach ($try in 1..4) {
                Stop-Keptello
                $log = & $uv tool install --python $python --force --reinstall-package keptello "keptello[$extras] @ $src" 2>&1 | ForEach-Object { "$_" }
                $done = $LASTEXITCODE -eq 0
                # "Access is denied" or "in use": an app started it again in the meantime.
                $busy = -not $done -and "$log" -match 'os error (5|32)\b'
                if (-not $busy) { break }
                Start-Sleep -Seconds 1
            }
            if ($done -or $busy) { break }
        }
        if ($done -or $busy) { break }
    }
    Remove-Item Env:GIT_TERMINAL_PROMPT
    if (-not $done) {
        Write-Host 'Keptello could not be installed. The last lines of the problem:'
        $log | Select-Object -Last 12 | ForEach-Object { Write-Host $_ }
        if ($busy) { Write-Host 'Keptello is in use. Restart your computer, then run this again before you open your browser or AI apps. Your memory is safe.' }
        else { Write-Host "If it says 404 or 'could not read Username', the project isn't open to you yet." }
        $global:LASTEXITCODE = 1; return
    }
    if ($extras -ne 'all') { Write-Host "Note: search by meaning and encryption aren't available for this computer, so they were left out." }

    $bin = & $uv tool dir --bin
    & $uv tool update-shell 2>&1 | Out-Null   # so that new terminals find the keptello command
    $exe = Join-Path $bin 'keptello.exe'
    if (-not (Test-Path $exe)) { $exe = Join-Path $bin 'keptello' }
    Write-Host "Installed: $exe`n"
    $setup = @('setup') + @("$env:KEPTELLO_SETUP_ARGS".Split(' ', [StringSplitOptions]::RemoveEmptyEntries))
    & $exe @setup
    if (-not (Get-Command keptello -ErrorAction SilentlyContinue)) { Write-Host "`nOpen a new terminal to use the keptello command." }
}

Install-Keptello
