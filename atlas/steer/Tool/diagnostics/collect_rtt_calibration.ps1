<#
.SYNOPSIS
Starts limited calibration over OpenOCD RTT and saves binary samples as CSV.
#>
param(
  [string]$OutputPath = "",
  [string]$Purpose = "Acquire limited-sweep data for MA732 angle LUT calibration",
  [ValidateSet("Debug", "Release")]
  [string]$FirmwareConfiguration = "Debug",
  [string]$OpenOcdPath = "openocd",
  [int]$Port = 19021,
  [int]$TimeoutSec = 120
)

$ErrorActionPreference = "Stop"
$packetMagic = [uint32]0x43414C52
$packetSize = 36
$packetTypeSample = 1
$packetTypeComplete = 4
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent (Split-Path -Parent $scriptDir)
$configPath = Join-Path $repoRoot "Tool/openocd/openocd_rtt_stlink.cfg"
$logRoot = Join-Path $repoRoot "Tool/log"
$sessionName = "{0}_rtt_calibration" -f (Get-Date -Format "yyyyMMdd_HHmmss")
$sessionDirectory = Join-Path $logRoot $sessionName
$measurementStartedAt = Get-Date
$measurementFinishedAt = $null
$measurementResult = "running"
$resultSummary = "not summarized"
$gitCommit = (& git -C $repoRoot rev-parse HEAD 2>$null | Select-Object -First 1)
$gitBranch = (& git -C $repoRoot branch --show-current 2>$null | Select-Object -First 1)
$gitStatusLines = @(& git -C $repoRoot status --short 2>$null)
$gitStatusText = if ($gitStatusLines.Count -eq 0) { "clean" } else { $gitStatusLines -join "`n" }
$elfPath = Join-Path $repoRoot "build\$FirmwareConfiguration\G474_SWCLDvier.elf"
$elfHash = if (Test-Path $elfPath) { (Get-FileHash -Algorithm SHA256 $elfPath).Hash } else { "ELF not found" }

if ([string]::IsNullOrWhiteSpace($OutputPath)) {
  $OutputPath = Join-Path $sessionDirectory "measurement.csv"
} else {
  $sessionDirectory = Split-Path -Parent $OutputPath
}
New-Item -ItemType Directory -Force -Path $sessionDirectory | Out-Null
$metadataPath = Join-Path $sessionDirectory "metadata.md"
$stdoutPath = Join-Path $sessionDirectory "openocd_stdout.log"
$stderrPath = Join-Path $sessionDirectory "openocd_stderr.log"
$openOcd = $null
$client = $null
$writer = $null
$stream = $null

function Read-RttPacket([System.IO.BinaryReader]$reader) {
  [uint32]$window = 0
  for ($count = 0; $count -lt 65536; $count++) {
    $window = (($window -shr 8) -bor ([uint32]$reader.ReadByte() -shl 24))
    if ($window -eq $packetMagic) {
      break
    }
  }
  if ($window -ne $packetMagic) {
    throw "RTT packet magic was not found"
  }
  [pscustomobject]@{
    Version = $reader.ReadByte()
    Type = $reader.ReadByte()
    Direction = $reader.ReadSByte()
    Reserved = $reader.ReadByte()
    Sequence = $reader.ReadUInt32()
    TimeMs = $reader.ReadUInt32()
    EncoderCount = $reader.ReadInt32()
    Ma732Raw = $reader.ReadUInt16()
    Ma732CorrectedRaw = $reader.ReadUInt16()
    DutyPermille = $reader.ReadInt16()
    CurrentRaw = $reader.ReadUInt16()
    SpiErrors = $reader.ReadUInt32()
    PositiveSweeps = $reader.ReadUInt16()
    NegativeSweeps = $reader.ReadUInt16()
  }
}

function Write-MeasurementMetadata {
  $finishedText = if ($null -eq $measurementFinishedAt) { "not completed" } else { $measurementFinishedAt.ToString("yyyy-MM-dd HH:mm:ss.fff zzz") }
  $gitStatusIndented = $gitStatusText.Replace("`n", "`n    ")
  $metadata = @"
# RTT calibration measurement metadata

## Measurement purpose

$Purpose

## Time and result

- Started: $($measurementStartedAt.ToString("yyyy-MM-dd HH:mm:ss.fff zzz"))
- Finished: $finishedText
- Result: $measurementResult
- Summary: $resultSummary
- Raw measurement log: measurement.csv

## Measurement conditions

- Transport: ST-LINK / OpenOCD RTT channel 0
- RTT TCP port: $Port
- packet version: 1
- packet size: $packetSize byte
- Commands: c then l; s on completion
- Default FW calibration: 80 permille, +/-340,000 encoder counts, 10 sweeps per direction, 200 Hz
- Timeout: $TimeoutSec s

## Firmware implementation state

- Configuration: $FirmwareConfiguration
- Git branch: $gitBranch
- Git commit: $gitCommit
- ELF: $elfPath
- ELF SHA256: $elfHash

### Git status --short

    $gitStatusIndented

## Related files

- openocd_stdout.log
- openocd_stderr.log
"@
  Set-Content -LiteralPath $metadataPath -Value $metadata -Encoding utf8
}

try {
  $openOcd = Start-Process -FilePath $OpenOcdPath `
    -ArgumentList @("-f", $configPath) `
    -RedirectStandardOutput $stdoutPath `
    -RedirectStandardError $stderrPath `
    -WindowStyle Hidden -PassThru

  $connectDeadline = [DateTime]::UtcNow.AddSeconds(10)
  while ([DateTime]::UtcNow -lt $connectDeadline) {
    try {
      $client = [System.Net.Sockets.TcpClient]::new("127.0.0.1", $Port)
      break
    } catch {
      Start-Sleep -Milliseconds 200
    }
  }
  if ($null -eq $client) {
    throw "OpenOCD RTT server did not open TCP port $Port"
  }
  $client.ReceiveTimeout = 2000
  $stream = $client.GetStream()
  $reader = [System.IO.BinaryReader]::new($stream)
  $writer = [System.IO.StreamWriter]::new($OutputPath, $false, [System.Text.UTF8Encoding]::new($false))
  $writer.WriteLine("t_ms,seq,dir,enc_mid,ma732_raw,ma732_corrected_raw,duty_pm,current_raw,spi_errors,positive_sweeps,negative_sweeps")

  $stream.WriteByte([byte][char]'c')
  Start-Sleep -Milliseconds 200
  $stream.WriteByte([byte][char]'l')
  $stream.Flush()

  $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSec)
  $sampleCount = 0
  $positiveSamples = 0
  $negativeSamples = 0
  $sequenceGaps = 0
  $previousSequence = $null
  $maximumSpiErrors = 0
  $completed = $false
  while ([DateTime]::UtcNow -lt $deadline) {
    try {
      $packet = Read-RttPacket $reader
    } catch [System.IO.IOException] {
      continue
    }
    if ($packet.Version -ne 1) {
      throw "Unsupported RTT packet version: $($packet.Version)"
    }
    if ($packet.Type -eq $packetTypeSample) {
      $writer.WriteLine("$($packet.TimeMs),$($packet.Sequence),$($packet.Direction),$($packet.EncoderCount),$($packet.Ma732Raw),$($packet.Ma732CorrectedRaw),$($packet.DutyPermille),$($packet.CurrentRaw),$($packet.SpiErrors),$($packet.PositiveSweeps),$($packet.NegativeSweeps)")
      $sampleCount++
      if ($packet.Direction -gt 0) { $positiveSamples++ } else { $negativeSamples++ }
      if ($null -ne $previousSequence -and $packet.Sequence -ne ($previousSequence + 1)) {
        $sequenceGaps += [int]($packet.Sequence - $previousSequence - 1)
      }
      $previousSequence = $packet.Sequence
      if ($packet.SpiErrors -gt $maximumSpiErrors) { $maximumSpiErrors = $packet.SpiErrors }
    } elseif ($packet.Type -eq $packetTypeComplete) {
      $completed = $true
      break
    }
  }
  $stream.WriteByte([byte][char]'s')
  $stream.Flush()
  $writer.Flush()
  if (-not $completed) {
    throw "RTT calibration did not complete within $TimeoutSec seconds"
  }
  $measurementFinishedAt = Get-Date
  $measurementResult = "completed"
  $resultSummary = "samples=$sampleCount, positive=$positiveSamples, negative=$negativeSamples, sequence_gaps=$sequenceGaps, spi_errors=$maximumSpiErrors"
  Write-MeasurementMetadata
  Write-Output "rtt_calibration_complete,samples=$sampleCount,positive=$positiveSamples,negative=$negativeSamples,sequence_gaps=$sequenceGaps,spi_errors=$maximumSpiErrors,path=$OutputPath"
} catch {
  $measurementFinishedAt = Get-Date
  $measurementResult = "failed: $($_.Exception.Message)"
  Write-MeasurementMetadata
  throw
} finally {
  if ($null -ne $stream) {
    try {
      $stream.WriteByte([byte][char]'s')
      $stream.Flush()
    } catch {}
  }
  if ($null -ne $writer) { $writer.Dispose() }
  if ($null -ne $client) { $client.Dispose() }
  if ($null -ne $openOcd -and -not $openOcd.HasExited) {
    Stop-Process -Id $openOcd.Id
    $openOcd.WaitForExit()
  }
}
