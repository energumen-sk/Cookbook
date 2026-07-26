#requires -Version 5.1
<#
Clean one-step installer for the recipe book.
Creates a NEW public GitHub repository, enables GitHub Pages and runs deployment.
No GitHub password is stored in this script. Authentication uses GitHub CLI.
#>

[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

try {
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
    $OutputEncoding = [Console]::OutputEncoding
} catch {}

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$ConfigPath = Join-Path $Root "site\config.json"
$RecipesPath = Join-Path $Root "content\recipes"
$WorkflowName = "deploy-pages.yml"
$LogPath = Join-Path $Root "install-log.txt"
$ApiVersion = "2022-11-28"
$FullRepository = ""
$InstallerVersion = "1.1.1"

function Write-Step([string]$Text) {
    Write-Host ""
    Write-Host "==> $Text" -ForegroundColor Cyan
}

function Write-Ok([string]$Text) {
    Write-Host "[OK] $Text" -ForegroundColor Green
}

function Write-Warn([string]$Text) {
    Write-Host "[!] $Text" -ForegroundColor Yellow
}

function Test-Command([string]$Name) {
    return $null -ne (Get-Command $Name -ErrorAction SilentlyContinue)
}

function Refresh-Path {
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = (($machine, $user) | Where-Object { $_ }) -join ";"
}

function Read-Default([string]$Prompt, [string]$Default) {
    $value = Read-Host "$Prompt [$Default]"
    if ([string]::IsNullOrWhiteSpace($value)) { return $Default }
    return $value.Trim()
}

function Read-YesNo([string]$Prompt, [bool]$DefaultYes = $true) {
    $suffix = if ($DefaultYes) { "[A/n]" } else { "[a/N]" }
    while ($true) {
        $answer = (Read-Host "$Prompt $suffix").Trim().ToLowerInvariant()
        if ([string]::IsNullOrWhiteSpace($answer)) { return $DefaultYes }
        if ($answer -in @("a", "ano", "y", "yes")) { return $true }
        if ($answer -in @("n", "nie", "no")) { return $false }
        Write-Warn "Zadaj A alebo N."
    }
}

function Invoke-NativeProbe {
    param(
        [Parameter(Mandatory = $true)][string]$Command,
        [Parameter(Mandatory = $false)][string[]]$Arguments = @()
    )

    $oldPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        $captured = & $Command @Arguments 2>&1
        $code = $LASTEXITCODE
        return [PSCustomObject]@{
            ExitCode = $code
            Output = (($captured | ForEach-Object { $_.ToString() }) -join [Environment]::NewLine)
        }
    } catch {
        return [PSCustomObject]@{ ExitCode = 1; Output = $_.Exception.Message }
    } finally {
        $ErrorActionPreference = $oldPreference
    }
}

function Invoke-NativeChecked {
    param(
        [Parameter(Mandatory = $true)][string]$Command,
        [Parameter(Mandatory = $false)][string[]]$Arguments = @()
    )

    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Prikaz zlyhal: $Command $($Arguments -join ' ')"
    }
}

function Ensure-Tool {
    param(
        [string]$Command,
        [string]$Name,
        [string]$WingetId,
        [string]$Url
    )

    if (Test-Command $Command) {
        Write-Ok "$Name je nainstalovany."
        return
    }

    Write-Warn "$Name nebol najdeny."
    if (Test-Command "winget") {
        if (Read-YesNo "Nainstalovat $Name cez winget?" $true) {
            Invoke-NativeChecked "winget" @(
                "install", "--id", $WingetId, "--exact",
                "--accept-package-agreements", "--accept-source-agreements"
            )
            Refresh-Path
            if (Test-Command $Command) {
                Write-Ok "$Name bol nainstalovany."
                return
            }
            throw "$Name je nainstalovany, ale toto okno ho este nevidi. Zavri ho a spusti START-INSTALL.cmd znova."
        }
    }

    Write-Host "Nainstaluj $Name z adresy: $Url" -ForegroundColor Yellow
    throw "Po instalacii spusti START-INSTALL.cmd znova."
}

function Connect-GitHub {
    Write-Step "Prihlasenie do GitHubu"

    $status = Invoke-NativeProbe "gh" @("auth", "status", "--hostname", "github.com")
    if ($status.ExitCode -ne 0) {
        Write-Host "Prihlasenie sa otvori v oficialnom GitHub okne prehliadaca." -ForegroundColor White
        Invoke-NativeChecked "gh" @(
            "auth", "login", "--hostname", "github.com",
            "--git-protocol", "https", "--web", "--scopes", "workflow"
        )
    } else {
        Write-Ok "GitHub CLI uz je prihlaseny."
        Write-Host "Overujem opravnenie na nahratie GitHub workflow suborov..." -ForegroundColor DarkGray
        Invoke-NativeChecked "gh" @(
            "auth", "refresh", "--hostname", "github.com", "--scopes", "workflow"
        )
    }

    Invoke-NativeChecked "gh" @("auth", "setup-git", "--hostname", "github.com")
    $login = Invoke-NativeProbe "gh" @("api", "user", "--jq", ".login")
    if ($login.ExitCode -ne 0 -or [string]::IsNullOrWhiteSpace($login.Output)) {
        throw "Prihlasenie do GitHubu nebolo dokoncene."
    }
    $name = $login.Output.Trim()
    Write-Ok "Prihlaseny ucet: $name"
    return $name
}

function Update-Config {
    param([string]$Owner, [string]$Repository, [string]$Title, [string]$Description)

    $config = Get-Content -Raw -LiteralPath $ConfigPath -Encoding UTF8 | ConvertFrom-Json
    $config.title = $Title
    $config.description = $Description
    $config.repository = "$Owner/$Repository"
    $config.footerText = "$Title - obsah ulozeny na GitHube"

    $json = $config | ConvertTo-Json -Depth 20
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [IO.File]::WriteAllText($ConfigPath, $json + [Environment]::NewLine, $utf8)
}

function Remove-Samples {
    $names = @(
        "brokolicova-polievka.json",
        "kremove-cestoviny-s-hraskom.json",
        "nadychane-palacinky.json",
        "pecena-zelenina-s-fetou.json"
    )
    foreach ($name in $names) {
        $path = Join-Path $RecipesPath $name
        if (Test-Path $path) { Remove-Item -LiteralPath $path -Force }
    }
}

function Wait-ForRepository([string]$Repository) {
    for ($i = 1; $i -le 20; $i++) {
        $probe = Invoke-NativeProbe "gh" @(
            "api", "--header", "Accept: application/vnd.github+json",
            "--header", "X-GitHub-Api-Version: $ApiVersion",
            "repos/$Repository"
        )
        if ($probe.ExitCode -eq 0) { return }
        Start-Sleep -Seconds 2
    }
    throw "GitHub repozitar sa po vytvoreni neda nacitat."
}

function Enable-Pages([string]$Repository) {
    Write-Step "Zapinam GitHub Pages"

    $payload = Join-Path ([IO.Path]::GetTempPath()) ("receptar-pages-" + $PID + ".json")
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [IO.File]::WriteAllText($payload, '{"build_type":"workflow"}', $utf8)

    try {
        $last = ""
        for ($i = 1; $i -le 15; $i++) {
            $get = Invoke-NativeProbe "gh" @(
                "api", "--header", "Accept: application/vnd.github+json",
                "--header", "X-GitHub-Api-Version: $ApiVersion",
                "repos/$Repository/pages"
            )

            $method = if ($get.ExitCode -eq 0) { "PUT" } else { "POST" }
            $set = Invoke-NativeProbe "gh" @(
                "api", "--method", $method,
                "--header", "Accept: application/vnd.github+json",
                "--header", "X-GitHub-Api-Version: $ApiVersion",
                "--input", $payload,
                "repos/$Repository/pages"
            )

            if ($set.ExitCode -eq 0) {
                Write-Ok "GitHub Pages je nastaveny na GitHub Actions."
                return
            }

            $last = $set.Output
            Start-Sleep -Seconds 3
        }
        throw "GitHub Pages sa nepodarilo zapnut. Detail: $last"
    } finally {
        Remove-Item -LiteralPath $payload -Force -ErrorAction SilentlyContinue
    }
}

function Run-Deployment([string]$Repository) {
    Write-Step "Spustam publikovanie"

    $started = $false
    for ($i = 1; $i -le 15; $i++) {
        $probe = Invoke-NativeProbe "gh" @(
            "workflow", "run", $WorkflowName,
            "--repo", $Repository, "--ref", "main"
        )
        if ($probe.ExitCode -eq 0) {
            $started = $true
            break
        }
        Start-Sleep -Seconds 2
    }
    if (-not $started) {
        throw "Workflow $WorkflowName sa nepodarilo spustit."
    }

    $runId = ""
    for ($i = 1; $i -le 20; $i++) {
        $run = Invoke-NativeProbe "gh" @(
            "run", "list", "--repo", $Repository,
            "--workflow", $WorkflowName, "--event", "workflow_dispatch",
            "--limit", "1", "--json", "databaseId", "--jq", ".[0].databaseId"
        )
        if ($run.ExitCode -eq 0 -and -not [string]::IsNullOrWhiteSpace($run.Output)) {
            $runId = $run.Output.Trim()
            break
        }
        Start-Sleep -Seconds 2
    }

    if ([string]::IsNullOrWhiteSpace($runId)) {
        throw "Publikovanie bolo spustene, ale nepodarilo sa nacitat jeho ID."
    }

    Write-Host "Cakam na dokoncenie GitHub Actions..." -ForegroundColor DarkGray
    $watch = Invoke-NativeProbe "gh" @(
        "run", "watch", $runId, "--repo", $Repository, "--exit-status"
    )
    if ($watch.ExitCode -ne 0) {
        Write-Host $watch.Output -ForegroundColor DarkYellow
        throw "GitHub Actions workflow skoncil chybou."
    }
    Write-Ok "Web bol uspesne publikovany."
}

function Get-PagesUrl([string]$Owner, [string]$Repository) {
    $probe = Invoke-NativeProbe "gh" @(
        "api", "--header", "Accept: application/vnd.github+json",
        "--header", "X-GitHub-Api-Version: $ApiVersion",
        "repos/$Owner/$Repository/pages", "--jq", ".html_url"
    )
    if ($probe.ExitCode -eq 0 -and -not [string]::IsNullOrWhiteSpace($probe.Output)) {
        return $probe.Output.Trim()
    }
    return "https://$Owner.github.io/$Repository/"
}

try {
    Clear-Host
    Write-Host "============================================================" -ForegroundColor DarkGreen
    Write-Host "  CISTA INSTALACIA OSOBNEHO RECEPTARA" -ForegroundColor Green
    Write-Host "  Verzia instalatora: $InstallerVersion" -ForegroundColor DarkGray
    Write-Host "============================================================" -ForegroundColor DarkGreen
    Write-Host ""

    try { Start-Transcript -Path $LogPath -Force | Out-Null } catch {}

    if (-not (Test-Path $ConfigPath)) {
        throw "V baliku chyba site\config.json. Spusti skript iba z celeho rozbaleneho ZIPu."
    }
    if (-not (Test-Path (Join-Path $Root ".github\workflows\$WorkflowName"))) {
        throw "V baliku chyba GitHub Pages workflow."
    }

    Write-Step "Kontrolujem programy"
    Ensure-Tool "git" "Git" "Git.Git" "https://git-scm.com/download/win"
    Ensure-Tool "gh" "GitHub CLI" "GitHub.cli" "https://cli.github.com/"

    $owner = Connect-GitHub

    Write-Step "Nastavenia receptara"
    $repository = Read-Default "Nazov noveho repozitara" "Cookbook"
    if ($repository -notmatch '^[A-Za-z0-9._-]+$' -or $repository.EndsWith(".git")) {
        throw "Nazov repozitara obsahuje nepovolene znaky."
    }
    $title = Read-Default "Nazov receptara" "Moj receptar"
    $description = Read-Default "Kratky popis" "Osobna zbierka receptov pre mobil a tablet."

    $FullRepository = "$owner/$repository"
    $existing = Invoke-NativeProbe "gh" @("repo", "view", $FullRepository, "--json", "nameWithOwner")
    if ($existing.ExitCode -eq 0) {
        throw "Repozitar $FullRepository uz existuje. Vymaz ho alebo spusti instalaciu znova s inym nazvom."
    }

    if (-not (Read-YesNo "Vytvorit VEREJNY repozitar ${FullRepository}?" $true)) {
        throw "Instalacia bola zrusena."
    }

    if (-not (Read-YesNo "Ponechat styri vzorove recepty?" $true)) {
        Remove-Samples
    }

    Update-Config $owner $repository $title $description

    Write-Step "Pripravujem lokalny Git repozitar"
    $gitDir = Join-Path $Root ".git"
    if (Test-Path $gitDir) {
        Remove-Item -LiteralPath $gitDir -Recurse -Force
    }

    Push-Location $Root
    try {
        Invoke-NativeChecked "git" @("init")
        Invoke-NativeChecked "git" @("config", "user.name", $owner)
        Invoke-NativeChecked "git" @("config", "user.email", "$owner@users.noreply.github.com")
        Invoke-NativeChecked "git" @("add", "--all")
        Invoke-NativeChecked "git" @("commit", "-m", "Initial recipe book [skip ci]")
        Invoke-NativeChecked "git" @("branch", "-M", "main")

        Write-Step "Vytvaram GitHub repozitar"
        Invoke-NativeChecked "gh" @(
            "repo", "create", $FullRepository, "--public",
            "--description", $description, "--source", ".",
            "--remote", "origin", "--push"
        )
    } finally {
        Pop-Location
    }

    Write-Ok "Repozitar bol vytvoreny: https://github.com/$FullRepository"
    Wait-ForRepository $FullRepository
    Enable-Pages $FullRepository
    Run-Deployment $FullRepository

    $siteUrl = Get-PagesUrl $owner $repository
    $home = Invoke-NativeProbe "gh" @("repo", "edit", $FullRepository, "--homepage", $siteUrl)
    if ($home.ExitCode -ne 0) {
        Write-Warn "Adresu webu sa nepodarilo zapisat do metadat repozitara."
    }

    Write-Host ""
    Write-Host "============================================================" -ForegroundColor DarkGreen
    Write-Host "  HOTOVO" -ForegroundColor Green
    Write-Host "============================================================" -ForegroundColor DarkGreen
    Write-Host "Repozitar: https://github.com/$FullRepository"
    Write-Host "Receptar:   $siteUrl"
    Write-Host "Actions:    https://github.com/$FullRepository/actions"
    Write-Host ""

    if (Read-YesNo "Otvorit receptar v prehliadaci?" $true) {
        Start-Process $siteUrl
    }

    exit 0
} catch {
    Write-Host ""
    Write-Host "INSTALACIA SA NEPODARILA" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    if (-not [string]::IsNullOrWhiteSpace($FullRepository)) {
        Write-Host "Repozitar mohol byt vytvoreny: https://github.com/$FullRepository" -ForegroundColor Yellow
    }
    Write-Host "Log: $LogPath" -ForegroundColor Yellow
    exit 1
} finally {
    try { Stop-Transcript | Out-Null } catch {}
}
