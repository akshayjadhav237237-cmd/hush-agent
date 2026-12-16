<#
.SYNOPSIS
  Collect read-only, redacted Hush diagnostics into a single zip archive.
.DESCRIPTION
  Gathers OS version, Python/Node/Chrome/Antigravity versions, boolean status of
  relevant environment variables (NEVER their values), the newest run's REPORT.md
  and redacted tail of audit.jsonl, and recent verification/selftest_*.json &
  doctor_*.json files. Never reads or includes .env* files.
#>
[CmdletBinding()]
param(
  [string]$AgentDir = (Join-Path (Split-Path -Parent $PSScriptRoot) "agent"),
  [string]$OutZip = "",
  [int]$AuditTailLines = 60
)

$ErrorActionPreference = "Stop"

function Redact-Text {
  param([string]$Text)
  if ([string]::IsNullOrEmpty($Text)) { return $Text }
  $out = $Text
  $patterns = @(
    '(?<![A-Za-z0-9])Bearer[ \t]+[A-Za-z0-9_.\-~+/=]+',
    '(?<![A-Za-z0-9])bearer[ \t]+[A-Za-z0-9_.\-~+/=]{20,}',
    '(?<![A-Za-z0-9])eyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+=*',
    '(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{20,}',
    '(?<![A-Za-z0-9])AQ\.[A-Za-z0-9_-]{20,}',
    '(?<![A-Za-z0-9])sk[-_](?:proj|ant|svcacct|admin|live|test)[-_][A-Za-z0-9_-]{8,}',
    '(?<![A-Za-z0-9])sk[-_][A-Za-z0-9_-]{16,}',
    '(?<![A-Za-z0-9])[rp]k[-_](?:live|test)[-_][A-Za-z0-9_-]{16,}',
    '(?<![A-Za-z0-9])gh[pousr]_[A-Za-z0-9_-]{20,}',
    '(?<![A-Za-z0-9])github_pat_[A-Za-z0-9_-]{20,}',
    '(?<![A-Za-z0-9])xox[abeoprs]-[A-Za-z0-9-]{10,}',
    '(?<![A-Za-z0-9])AKIA[0-9A-Z]{16}(?![A-Za-z0-9])',
    '(?<![A-Za-z0-9])npm_[A-Za-z0-9]{20,}',
    '(?<![A-Za-z0-9])vcp_[A-Za-z0-9]{20,}'
  )
  foreach ($pat in $patterns) {
    $out = [System.Text.RegularExpressions.Regex]::Replace($out, $pat, '[REDACTED]')
  }
  # Also scrub literal values of known secret env vars if present in process environment.
  foreach ($name in @('GEMINI_API_KEY', 'OPENAI_API_KEY', 'HUSH_ACCESS_TOKEN', 'NTFY_TOPIC')) {
    $val = [System.Environment]::GetEnvironmentVariable($name)
    if (-not [string]::IsNullOrEmpty($val) -and $val.Length -ge 6) {
      $out = $out.Replace($val, '[REDACTED]')
    }
  }
  return $out
}

function Get-ToolVersion {
  param([string]$Exe, [string[]]$CmdArgs)
  try {
    $cmd = Get-Command $Exe -ErrorAction SilentlyContinue
    if (-not $cmd) { return "not found" }
    $v = (& $cmd.Source @CmdArgs 2>&1 | Select-Object -First 1)
    if ($null -eq $v) { return "present (no version output)" }
    return (Redact-Text ([string]$v).Trim())
  } catch {
    return "error reading version"
  }
}

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
if (-not $OutZip) {
  $OutZip = Join-Path (Get-Location) "hush-diagnostics-$stamp.zip"
}

$stage = Join-Path $env:TEMP "hush-diag-$stamp-$([guid]::NewGuid().ToString('N').Substring(0,8))"
New-Item -ItemType Directory -Force -Path $stage | Out-Null

try {
  # 1. System and tool versions (no secrets)
  $chromeVersion = "not found"
  foreach ($cp in @(
    "C:\Program Files\Google\Chrome\Application\chrome.exe",
    "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
  )) {
    if (Test-Path $cp) {
      $chromeVersion = (Get-Item $cp).VersionInfo.ProductVersion
      break
    }
  }
  $agVersion = "not found"
  foreach ($ap in @(
    "$env:LOCALAPPDATA\Programs\antigravity\Antigravity.exe",
    "$env:LOCALAPPDATA\Programs\Antigravity\Antigravity.exe"
  )) {
    if (Test-Path $ap) {
      $agVersion = (Get-Item $ap).VersionInfo.ProductVersion
      break
    }
  }

  $envStatus = [ordered]@{}
  foreach ($name in @('GEMINI_API_KEY', 'OPENAI_API_KEY', 'HUSH_ACCESS_TOKEN', 'NTFY_TOPIC', 'HUSH_PROVIDER', 'HUSH_MODEL', 'GEMMA_MODEL', 'GEMMA_FALLBACK_MODEL', 'OPENAI_MODEL', 'HUSH_HOME', 'HUSH_BROWSER', 'HUSH_BROWSER_PATH', 'HUSH_IMPORT_PROFILE')) {
    $val = [System.Environment]::GetEnvironmentVariable($name)
    $envStatus[$name + '_SET'] = (-not [string]::IsNullOrEmpty($val))
  }

  $osReg = Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion" -ErrorAction SilentlyContinue
  $osCaption = if ($osReg) { "$($osReg.ProductName) $($osReg.DisplayVersion)".Trim() } else { "Windows" }
  $osInfo = [ordered]@{
    timestamp = (Get-Date -Format "o")
    os_caption = $osCaption
    os_version = [System.Environment]::OSVersion.VersionString
    ps_version = $PSVersionTable.PSVersion.ToString()
    python_version = (Get-ToolVersion "python" @("--version"))
    node_version = (Get-ToolVersion "node" @("--version"))
    chrome_version = $chromeVersion
    antigravity_version = $agVersion
    env_vars_set = $envStatus
    note = "No secret values or .env* files are included in this bundle."
  }
  $osInfo | ConvertTo-Json -Depth 4 | Set-Content -Path (Join-Path $stage "system.json") -Encoding UTF8

  # 2. Latest run REPORT.md and redacted audit.jsonl tail
  $runsDir = Join-Path $AgentDir "runs"
  if (Test-Path $runsDir) {
    $lastRun = Get-ChildItem -Path $runsDir -Directory | Sort-Object Name -Descending | Select-Object -First 1
    if ($lastRun) {
      $runOut = Join-Path $stage "last_run"
      New-Item -ItemType Directory -Force -Path $runOut | Out-Null
      Set-Content -Path (Join-Path $runOut "run_id.txt") -Value $lastRun.Name -Encoding UTF8

      $reportPath = Join-Path $lastRun.FullName "REPORT.md"
      if (Test-Path $reportPath) {
        $rawReport = Get-Content -Path $reportPath -Raw -Encoding UTF8
        Set-Content -Path (Join-Path $runOut "REPORT.md") -Value (Redact-Text $rawReport) -Encoding UTF8
      }

      $auditPath = Join-Path $lastRun.FullName "audit.jsonl"
      if (Test-Path $auditPath) {
        $tailLines = Get-Content -Path $auditPath -Tail $AuditTailLines -Encoding UTF8
        $redactedTail = ($tailLines | ForEach-Object { Redact-Text $_ }) -join "`n"
        Set-Content -Path (Join-Path $runOut "audit_tail.jsonl") -Value $redactedTail -Encoding UTF8
      }
    }
  }

  # 3. Recent verification/selftest_*.json and doctor_*.json (redacted)
  $repoRoot = Split-Path -Parent $AgentDir
  $verifDirs = @(
    (Join-Path $repoRoot "verification"),
    (Join-Path $AgentDir "verification")
  ) | Where-Object { Test-Path $_ } | Select-Object -Unique
  $verifOut = Join-Path $stage "verification"
  foreach ($vd in $verifDirs) {
    $files = Get-ChildItem -Path $vd -File -ErrorAction SilentlyContinue |
      Where-Object { $_.Name -match '^(selftest_|doctor_).+\.json$' } |
      Sort-Object LastWriteTime -Descending |
      Select-Object -First 5
    foreach ($f in $files) {
      if (-not (Test-Path $verifOut)) {
        New-Item -ItemType Directory -Force -Path $verifOut | Out-Null
      }
      $raw = Get-Content -Path $f.FullName -Raw -Encoding UTF8
      Set-Content -Path (Join-Path $verifOut $f.Name) -Value (Redact-Text $raw) -Encoding UTF8
    }
  }

  # Never copy any .env* file or *-profile directories even if someone passed an unusual directory.
  Get-ChildItem -Path $stage -Recurse -Directory -Force -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -like '*-profile' -or $_.Name -like '*_profile' } |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
  Get-ChildItem -Path $stage -Recurse -File -Force |
    Where-Object { $_.Name -like '.env*' -or $_.Name -in @('Cookies', 'Local State', 'Login Data', 'Preferences', 'Secure Preferences') } |
    Remove-Item -Force

  if (Test-Path $OutZip) { Remove-Item -Force $OutZip }
  Compress-Archive -Path (Join-Path $stage "*") -DestinationPath $OutZip -CompressionLevel Optimal
  Write-Output "Diagnostics archive written: $OutZip"
} finally {
  if (Test-Path $stage) {
    Remove-Item -Recurse -Force $stage -ErrorAction SilentlyContinue
  }
}
