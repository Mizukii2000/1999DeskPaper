$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$project = [IO.Path]::GetFullPath($PSScriptRoot)
$scriptPath = Join-Path $project 'desk.py'
$launchPath = Join-Path $project 'launch.bat'
$runKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$runName = '1999DeskPaper'
$localData = [Environment]::GetFolderPath('LocalApplicationData')

function Show-Error($message) {
    [void][System.Windows.Forms.MessageBox]::Show(
        $message, '1999Desk uninstall',
        [System.Windows.Forms.MessageBoxButtons]::OK,
        [System.Windows.Forms.MessageBoxIcon]::Error)
}

if (-not $localData -or -not (Test-Path -LiteralPath $scriptPath -PathType Leaf)) {
    Show-Error 'Cannot identify the 1999Desk installation or user data folder.'
    exit 1
}
$dataPath = Join-Path $localData '1999Desk'

# ---- 1. Confirm removal from startup ----
$answer = [System.Windows.Forms.MessageBox]::Show(
    "This closes 1999Desk and removes this copy from Windows startup.`n`nProject: $project`n`nContinue?",
    '1999Desk uninstall',
    [System.Windows.Forms.MessageBoxButtons]::YesNo,
    [System.Windows.Forms.MessageBoxIcon]::Question,
    [System.Windows.Forms.MessageBoxDefaultButton]::Button2)
if ($answer -ne [System.Windows.Forms.DialogResult]::Yes) { exit 0 }

# ---- 2. Stop running copies of this installation ----
$scriptPattern = '(?i)(?:^|\s)"?' + [regex]::Escape($scriptPath) + '"?(?=\s|$)'
$processes = Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" |
    Where-Object { $_.CommandLine -match $scriptPattern }
foreach ($entry in $processes) {
    $process = Get-Process -Id $entry.ProcessId -ErrorAction SilentlyContinue
    if (-not $process) { continue }
    if ($process.CloseMainWindow() -and $process.WaitForExit(3000)) { continue }
    if (-not $process.HasExited) {
        Stop-Process -InputObject $process
        if (-not $process.WaitForExit(3000)) {
            Show-Error '1999Desk did not exit. Close it from the tray and retry.'
            exit 1
        }
    }
}

# ---- 3. Drop the startup entry ----
if (Test-Path -LiteralPath $runKey) {
    $command = (Get-ItemProperty -LiteralPath $runKey -Name $runName -ErrorAction SilentlyContinue).$runName
    $launchPattern = '(?i)(?:^|[\s"])' + [regex]::Escape($launchPath) + '(?=[\s"]|$)'
    if ($command -match $launchPattern) {
        Remove-ItemProperty -LiteralPath $runKey -Name $runName
    }
}

# ---- 4. Optionally delete shared settings and cache ----
$deletedData = $false
if (Test-Path -LiteralPath $dataPath -PathType Container) {
    $ask = [System.Windows.Forms.MessageBox]::Show(
        "Also delete shared settings and cache used by every 1999Desk copy?`n`n$dataPath`n`nChoose No to keep them.",
        '1999Desk uninstall',
        [System.Windows.Forms.MessageBoxButtons]::YesNo,
        [System.Windows.Forms.MessageBoxIcon]::Question,
        [System.Windows.Forms.MessageBoxDefaultButton]::Button2)
    if ($ask -eq [System.Windows.Forms.DialogResult]::Yes) {
        $folder = Get-Item -LiteralPath $dataPath -Force
        $isLink = $folder.Attributes -band [IO.FileAttributes]::ReparsePoint
        if ($folder.FullName -ne $dataPath -or $isLink -or
            @(Get-ChildItem -LiteralPath $dataPath -Force -Recurse -Attributes ReparsePoint).Count) {
            Show-Error 'Refusing to remove a data directory containing a redirected path.'
            exit 1
        }
        Remove-Item -LiteralPath $dataPath -Recurse -Force
        $deletedData = $true
    }
}

$summary = if ($deletedData) {
    "1999Desk was removed from startup and its settings and cache were deleted.`n`nTo finish, delete the program folder:`n$project"
} else {
    "1999Desk was removed from startup. Settings and cache were kept.`n`nTo finish, delete the program folder:`n$project"
}
[void][System.Windows.Forms.MessageBox]::Show(
    $summary, '1999Desk uninstall',
    [System.Windows.Forms.MessageBoxButtons]::OK,
    [System.Windows.Forms.MessageBoxIcon]::Information)
exit 0
