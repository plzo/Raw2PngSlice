param(
    [string]$TargetDirectory,
    [switch]$Silent,
    [switch]$TestMode
)
# Portable deployment helper; no Python or administrator rights required.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$source = $PSScriptRoot
$name = 'RAW转PNG切片工具'
$key = if ($TestMode) { 'HKCU:\Software\Raw2PngSlicePortable-PackagingTest' } else { 'HKCU:\Software\Raw2PngSlicePortable' }
try {
    $saved = (Get-ItemProperty -LiteralPath $key -ErrorAction SilentlyContinue).InstallDir
    $target = if ($TargetDirectory) { $TargetDirectory } elseif ($saved) { $saved } else { "D:\yang.xie\software\$name" }
    $answer = 'Yes'
    if (-not $Silent) {
        $answer = [System.Windows.Forms.MessageBox]::Show(
            "将安装或更新到：`n$target`n`n选择[是]继续；[否]选择其他目录；[取消]退出。`n请先关闭正在运行的切片工具。",
            '便携版安装 / 更新', 'YesNoCancel', 'Question')
    }
    if ($answer -eq 'Cancel') { exit }
    if ($answer -eq 'No') {
        $dialog = New-Object System.Windows.Forms.FolderBrowserDialog
        $dialog.Description = '选择 RAW 转 PNG 切片工具的目标目录'
        $dialog.SelectedPath = $target
        if ($dialog.ShowDialog() -ne 'OK') { exit }
        $target = $dialog.SelectedPath
    }
    $target = [IO.Path]::GetFullPath($target).TrimEnd('\')
    if ($target -eq [IO.Path]::GetPathRoot($target).TrimEnd('\')) { throw '不能选择磁盘根目录。' }
    if ($target.StartsWith($source.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw '安装目录不能位于当前解压目录内部，请选择其他位置。'
    }
    $exe = Join-Path $target "$name.exe"
    $running = Get-Process -Name $name -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe }
    if ($running) { throw '工具正在运行，请关闭后再更新。' }
    if ($target -ne $source.TrimEnd('\')) {
        New-Item -ItemType Directory -Path $target -Force | Out-Null
        # Copy only distributed files. Unrelated RAW, PNG and user files are preserved.
        Get-ChildItem -LiteralPath $source -Force | ForEach-Object {
            Copy-Item -LiteralPath $_.FullName -Destination $target -Recurse -Force
        }
    }
    New-Item -Path $key -Force | Out-Null
    Set-ItemProperty -LiteralPath $key -Name InstallDir -Value $target
    $shell = New-Object -ComObject WScript.Shell
    $shortcutDirectory = if ($TestMode) { Join-Path $target '测试快捷方式' } else { [Environment]::GetFolderPath('Desktop') }
    New-Item -ItemType Directory -Path $shortcutDirectory -Force | Out-Null
    $shortcut = $shell.CreateShortcut((Join-Path $shortcutDirectory "$name.lnk"))
    $shortcut.TargetPath = $exe
    $shortcut.WorkingDirectory = $target
    $shortcut.Save()
    if (-not $Silent) {
        [System.Windows.Forms.MessageBox]::Show("安装 / 更新完成：`n$target`n`n已创建桌面快捷方式。", '完成', 'OK', 'Information') | Out-Null
    }
} catch {
    if ($Silent) { Write-Error $_ } else {
        [System.Windows.Forms.MessageBox]::Show($_.Exception.Message, '安装 / 更新失败', 'OK', 'Error') | Out-Null
    }
    exit 1
}
