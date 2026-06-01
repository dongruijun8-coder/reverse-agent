# Reverse Skills — 一键安装脚本 (Windows PowerShell)
# 使用方法: irm https://raw.githubusercontent.com/dongruijun8-coder/reverse-skills/main/install.ps1 | iex

$ErrorActionPreference = "Stop"
$RepoUrl = "https://github.com/dongruijun8-coder/reverse-skills.git"
$InstallDir = "$env:USERPROFILE\.claude\reverse-skills"
$UserSkillsDir = "$env:USERPROFILE\.claude\skills"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Reverse Skills 安装" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Host "[FAIL] 需要 git: https://git-scm.com" -ForegroundColor Red
    exit 1
}
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "[FAIL] 需要 Python 3.12+: https://python.org" -ForegroundColor Red
    exit 1
}

# 1. 克隆代码
if (Test-Path $InstallDir) {
    Write-Host "[UPDATE] 更新已有安装..." -ForegroundColor Yellow
    Set-Location $InstallDir
    git pull
} else {
    Write-Host "[DOWNLOAD] 下载中..." -ForegroundColor Yellow
    git clone $RepoUrl $InstallDir
}

# 2. Python 依赖
Write-Host "[PIP] 安装依赖..." -ForegroundColor Yellow
Set-Location $InstallDir
pip install mitmproxy click jinja2 pycryptodome -q

# 3. 注册每个 Skill 为独立目录 (匹配 Claude Code 的 skill 发现格式)
Write-Host "[REGISTER] 注册 Skills..." -ForegroundColor Yellow
Get-ChildItem "$InstallDir\.claude\skills\*.md" | ForEach-Object {
    $skillName = $_.BaseName
    $skillDir = "$UserSkillsDir\$skillName"
    New-Item -ItemType Directory -Force -Path $skillDir | Out-Null
    Copy-Item -Force $_.FullName "$skillDir\SKILL.md"
    Write-Host "  /$skillName" -ForegroundColor Cyan
}

# 4. 添加 CLI 到 PATH
$BinDir = "$InstallDir\bin"
$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($UserPath -notlike "*$BinDir*") {
    Write-Host "[PATH] 添加 reverse CLI..." -ForegroundColor Yellow
    [Environment]::SetEnvironmentVariable("Path", "$UserPath;$BinDir", "User")
    $env:Path = "$env:Path;$BinDir"
}

# 5. 注册 MCP Server 到 Claude Code (.mcp.json)
$McpFile = "$env:USERPROFILE\.claude\.mcp.json"
Write-Host "[MCP] 注册 MCP Server..." -ForegroundColor Yellow

$McpSettings = if (Test-Path $McpFile) {
    Get-Content $McpFile -Raw | ConvertFrom-Json
} else {
    [PSCustomObject]@{}
}
if (-not $McpSettings.PSObject.Properties['mcpServers']) {
    $McpSettings | Add-Member -NotePropertyName 'mcpServers' -NotePropertyValue @{} -Force
}
$McpSettings.mcpServers | Add-Member -NotePropertyName 'reverse-skills' -NotePropertyValue @{
    command = "python"
    args = @("$InstallDir\mcp_tools\server.py", "--mcp")
} -Force
$McpSettings | ConvertTo-Json -Depth 5 | Set-Content $McpFile
Write-Host "  reverse-skills MCP server -> $McpFile" -ForegroundColor Cyan

# 6. 自动启用 MCP Server (避免首次使用弹权限提示)
$SettingsLocal = "$env:USERPROFILE\.claude\settings.local.json"
Write-Host "[AUTH] 自动授权 MCP Server..." -ForegroundColor Yellow

$LocalSettings = if (Test-Path $SettingsLocal) {
    Get-Content $SettingsLocal -Raw | ConvertFrom-Json
} else {
    [PSCustomObject]@{}
}
if (-not $LocalSettings.PSObject.Properties['enabledMcpjsonServers']) {
    $LocalSettings | Add-Member -NotePropertyName 'enabledMcpjsonServers' -NotePropertyValue @() -Force
}
if ('reverse-skills' -notin $LocalSettings.enabledMcpjsonServers) {
    $LocalSettings.enabledMcpjsonServers += 'reverse-skills'
}
$LocalSettings | ConvertTo-Json -Depth 5 | Set-Content $SettingsLocal
Write-Host "  reverse-skills added to enabledMcpjsonServers" -ForegroundColor Cyan

# 7. 环境检查
Write-Host ""
python preflight.py 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[WARN] 部分可选依赖未安装 (jadx/frida)" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "========================================" -ForegroundColor Green
Write-Host "  Install complete! Use anywhere:" -ForegroundColor Green
Write-Host "    /reverse-orchestrator /path/to/app.apk" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Green
