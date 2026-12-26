# Local guide. No private credentials are required or stored.
[CmdletBinding()]
param([ValidateSet('Guide','Create','Status')][string]$Action = 'Guide')
$ErrorActionPreference = 'Stop'
if ($Action -eq 'Status') {
    $endpoint = 'http://127.0.0.1:8101'
    try {
        $accounts = Invoke-RestMethod "$endpoint/accounts" -TimeoutSec 5 -MaximumRedirection 0
        $channels = Invoke-RestMethod "$endpoint/channels" -TimeoutSec 5 -MaximumRedirection 0
        [pscustomobject]@{
            Collector = 'RedTraces Telegram user session'
            State = (@($accounts | ForEach-Object { $_.status }) -join ', ')
            MonitoredChannels = @($channels).Count
        }
    } catch {
        throw 'Collector unavailable. Check docker compose ps telegram in the RedTraces directory.'
    }
    return
}
Write-Output 'Open https://t.me/BotFather and confirm the verified @BotFather account.'
Write-Output 'Send /newbot in Telegram. Choose a name and a unique username ending in bot.'
Write-Output 'Keep the token in your own password manager. Never share login codes or tokens.'
Write-Output 'Ask the channel admin to add the bot. Save its token in private/telegram-bot/.env as TELEGRAM_BOT_TOKEN.'
Write-Output 'Use scripts/telegram_bot_reader.py with the same local database as the public history reader. See INTEGRATIONS.md.'
if ($Action -eq 'Create') {
    Start-Process 'https://t.me/BotFather'
}
