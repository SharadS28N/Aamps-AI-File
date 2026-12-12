<#
.SYNOPSIS
    Jarvis Assistant Desktop Client for Windows Laptop.
.DESCRIPTION
    Sends text commands directly to Jarvis AI server (100.86.58.47:8088),
    executing quick intents, reasoning models, and 50 native hardware tools.
.EXAMPLE
    .\scripts\jarvis.ps1 "what is my wifi and network health"
    .\scripts\jarvis.ps1 "check my emails"
    .\scripts\jarvis.ps1 "who is my family"
    .\scripts\jarvis.ps1 "play lofi" -Speak
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $false, Position = 0, ValueFromRemainingArguments = $true)]
    [string[]]$Command,

    [Parameter(Mandatory = $false)]
    [switch]$Speak,

    [Parameter(Mandatory = $false)]
    [string]$Server = "http://100.86.58.47:8088"
)

[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

$prompt = ($Command -join " ").Trim()

if (-not $prompt) {
    Write-Host "==========================================================" -ForegroundColor Cyan
    Write-Host " JARVIS PERSONAL ASSISTANT - DESKTOP CLIENT" -ForegroundColor Yellow
    Write-Host " Connected to: $Server" -ForegroundColor DarkGray
    Write-Host "==========================================================" -ForegroundColor Cyan
    Write-Host "Type your command or query below (type 'exit' to quit):" -ForegroundColor Gray
    
    while ($true) {
        Write-Host "`nJarvis > " -NoNewline -ForegroundColor Green
        $line = Read-Host
        if (-not $line -or $line -eq "exit" -or $line -eq "quit") {
            break
        }
        
        $body = @{
            prompt = $line
            speak = $Speak.IsPresent
        } | ConvertTo-Json

        try {
            $resp = Invoke-RestMethod -Uri "$Server/api/assistant/chat" -Method Post -Body $body -ContentType "application/json" -TimeoutSec 20
            Write-Host "`n[$($resp.model)]" -ForegroundColor Magenta
            Write-Host "$($resp.response)" -ForegroundColor White
        } catch {
            Write-Host "Error connecting to Jarvis server: $_" -ForegroundColor Red
        }
    }
    return
}

$body = @{
    prompt = $prompt
    speak = $Speak.IsPresent
} | ConvertTo-Json

try {
    $resp = Invoke-RestMethod -Uri "$Server/api/assistant/chat" -Method Post -Body $body -ContentType "application/json" -TimeoutSec 20
    Write-Host "[$($resp.model)] " -NoNewline -ForegroundColor Magenta
    Write-Host "$($resp.response)" -ForegroundColor White
} catch {
    Write-Host "Error communicating with Jarvis ($Server): $_" -ForegroundColor Red
}
