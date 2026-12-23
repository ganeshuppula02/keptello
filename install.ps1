# Installs or updates memlayer on Windows, then runs its setup. In PowerShell:
#
#   powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/ganeshuppula02/memlayer/main/install.ps1 | iex"
#
# Set $env:MEMLAYER_SETUP_ARGS first to pass options to memlayer setup, for example "--yes".
# It needs no administrator rights. It installs uv (a tool that installs Python programs, from astral.sh) if you
# don't have it, and memlayer in its own folder, so nothing else on your computer changes.
#
# $env:MEMLAYER_SOURCE installs from somewhere else (a folder, a file or an address).

function Install-Memlayer {
    $repo = 'https://github.com/ganeshuppula02/memlayer'
    $python = '3.13'

    function Find-Uv {
        $c = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($c) { return $c.Source }
        foreach ($d in @($env:XDG_BIN_HOME, (Join-Path $HOME '.local/bin'), (Join-Path $HOME '.cargo/bin'))) {
            if ($d) { foreach ($n in 'uv.exe', 'uv') { $p = Join-Path $d $n; if (Test-Path $p -PathType Leaf) { return $p } } }
        }
    }

    $uv = Find-Uv
    if (-not $uv) {
        Write-Host 'Installing uv, which memlayer is installed with (from https://astral.sh/uv)...'
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
            # In a process of its own, so that nothing it does can end this one.
            powershell -NoProfile -ExecutionPolicy Bypass -Command 'irm https://astral.sh/uv/install.ps1 | iex' | Out-Host
        } catch { Write-Host "$_" }
        $uv = Find-Uv
        if (-not $uv) { Write-Host 'uv could not be installed. See https://docs.astral.sh/uv/ and then run this again.'; $global:LASTEXITCODE = 1; return }
    }

    # Where to install from, best first. The package isn't on PyPI, and that name isn't ours there, so never use it.
    if ($env:MEMLAYER_SOURCE) { $sources = @($env:MEMLAYER_SOURCE) }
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
            Write-Host 'Installing memlayer (a few minutes the first time)...'
            # Windows PowerShell treats anything a program writes to its error output as a failure, so don't stop on it.
            $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
            $log = & $uv tool install --python $python --force --reinstall-package memlayer-mcp "memlayer-mcp[$extras] @ $src" 2>&1 | ForEach-Object { "$_" }
            $code = $LASTEXITCODE; $ErrorActionPreference = $old
            if ($code -eq 0) { $done = $true; break }
        }
        if ($done) { break }
    }
    Remove-Item Env:GIT_TERMINAL_PROMPT
    if (-not $done) {
        Write-Host 'memlayer could not be installed. The last lines of the problem:'
        $log | Select-Object -Last 12 | ForEach-Object { Write-Host $_ }
        Write-Host "If it says 404 or 'could not read Username', the project isn't open to you yet."
        Write-Host "If it says access is denied, close your AI apps first: they are using memlayer."
        $global:LASTEXITCODE = 1; return
    }
    if ($extras -ne 'all') { Write-Host "Note: search by meaning and encryption aren't available for this computer, so they were left out." }

    $bin = & $uv tool dir --bin
    & $uv tool update-shell 2>&1 | Out-Null   # so that new terminals find the memlayer command
    $exe = Join-Path $bin 'memlayer.exe'
    if (-not (Test-Path $exe)) { $exe = Join-Path $bin 'memlayer' }
    Write-Host "Installed: $exe`n"
    $setup = @('setup') + @("$env:MEMLAYER_SETUP_ARGS".Split(' ', [StringSplitOptions]::RemoveEmptyEntries))
    & $exe @setup
    if (-not (Get-Command memlayer -ErrorAction SilentlyContinue)) { Write-Host "`nOpen a new terminal to use the memlayer command." }
}

Install-Memlayer
