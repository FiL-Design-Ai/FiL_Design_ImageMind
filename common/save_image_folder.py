"""Local Windows folder picker and ComfyUI output-path normalization."""

import asyncio
import ipaddress
import os
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from .save_image_storage import TOKEN, output_folder_parts, reject_links, safe_parts

LOCAL_ONLY = "Folder selection is available on the local Windows server."
OUTSIDE_OUTPUT = "Select a folder inside the configured ComfyUI output directory."
PICKER_POLICY = r"""
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath($env:FIL_SAVE_IMAGE_PICKER_ROOT)
$rootPrefix = $root.TrimEnd('\') + '\'
$pathComparison = [StringComparison]::OrdinalIgnoreCase
$ru = [Globalization.CultureInfo]::CurrentUICulture.TwoLetterISOLanguageName -eq 'ru'
$labels = @{
    'FiL Save Image - Folder' = 'FiL Save Image - Выбор папки'
    'FiL Save Image - New folder' = 'FiL Save Image - Новая папка'
    'Up' = 'Вверх'
    'New folder' = 'Новая папка'
    'Select folder' = 'Выбрать папку'
    'Cancel' = 'Отмена'
    'Create' = 'Создать'
    'Folder name' = 'Имя папки'
    'Enter a single folder name without slashes, reserved names, or template tags.' =
        'Введи одно имя папки без разделителей, системных имён и тегов шаблона.'
    'Choose a folder inside the configured ComfyUI output directory.' =
        'Выбери папку внутри выходной папки ComfyUI.'
    'Symbolic links and junctions are not allowed in save paths.' =
        'В путях сохранения нельзя использовать ссылки и точки соединения.'
    'A file or folder with that name already exists.' =
        'Файл или папка с этим именем уже существует.'
}

function Get-FolderLabel([string]$key) {
    if ($ru -and $labels.ContainsKey($key)) { return $labels[$key] }
    return $key
}

function Assert-FolderName([string]$name) {
    if (!$name -or $name.EndsWith('.') -or $name.EndsWith(' ') -or
        $name.IndexOfAny([IO.Path]::GetInvalidFileNameChars()) -ge 0 -or
        $name -cmatch '\{[a-z]+\}' -or
        $name -match '^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])([.]|$)') {
        throw (Get-FolderLabel 'Enter a single folder name without slashes, reserved names, or template tags.')
    }
}

function Assert-OutputFolder([string]$folder) {
    $full = [IO.Path]::GetFullPath($folder)
    if (!$full.Equals($root, $pathComparison) -and !$full.StartsWith($rootPrefix, $pathComparison)) {
        throw (Get-FolderLabel 'Choose a folder inside the configured ComfyUI output directory.')
    }
    # Walk from the volume to the target, inspecting every ancestor before
    # looking into it. GetAttributes exposes a junction instead of entering it.
    $volume = [IO.Path]::GetPathRoot($full)
    $current = $volume
    foreach ($part in $full.Substring($volume.Length).Split('\', [StringSplitOptions]::RemoveEmptyEntries)) {
        $current = [IO.Path]::Combine($current, $part)
        $attributes = [IO.File]::GetAttributes($current)
        if (($attributes -band [IO.FileAttributes]::ReparsePoint) -or
            !($attributes -band [IO.FileAttributes]::Directory)) {
            throw (Get-FolderLabel 'Symbolic links and junctions are not allowed in save paths.')
        }
    }
    return $full
}

function New-OutputSubfolder([string]$parent, [string]$name) {
    Assert-FolderName $name
    $parent = Assert-OutputFolder $parent
    $child = [IO.Path]::Combine($parent, $name)
    if ([IO.Directory]::Exists($child) -or [IO.File]::Exists($child)) {
        throw (Get-FolderLabel 'A file or folder with that name already exists.')
    }
    [void][IO.Directory]::CreateDirectory($child)
    return Assert-OutputFolder $child
}
"""

PICKER_SCRIPT = PICKER_POLICY + r"""
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()

$dialog = New-Object Windows.Forms.Form
$dialog.Text = Get-FolderLabel 'FiL Save Image - Folder'
$dialog.AccessibleName = 'FiL Save Image - Folder'
$dialog.TopMost = $true
$dialog.ShowInTaskbar = $false
$dialog.StartPosition = 'CenterScreen'
$dialog.Font = New-Object Drawing.Font('Segoe UI', 10)
$dialog.ClientSize = New-Object Drawing.Size(620, 420)
$dialog.FormBorderStyle = 'FixedDialog'
$dialog.MaximizeBox = $false
$dialog.MinimizeBox = $false

$path = New-Object Windows.Forms.Label
$path.Location = New-Object Drawing.Point(16, 16)
$path.Size = New-Object Drawing.Size(588, 45)
$path.AutoEllipsis = $true
$path.AccessibleName = 'Current folder'
$list = New-Object Windows.Forms.ListBox
$list.Location = New-Object Drawing.Point(16, 67)
$list.Size = New-Object Drawing.Size(588, 292)
$list.IntegralHeight = $false
$list.AccessibleName = 'Folders'
$dialog.Controls.AddRange(@($path, $list))

function Add-FolderButton($form, $label, $x, $y, $width) {
    $button = New-Object Windows.Forms.Button
    $button.Text = Get-FolderLabel $label
    $button.AccessibleName = $label
    $button.Location = New-Object Drawing.Point($x, $y)
    $button.Size = New-Object Drawing.Size($width, 33)
    $form.Controls.Add($button)
    return $button
}

$up = Add-FolderButton $dialog 'Up' 16 373 74
$create = Add-FolderButton $dialog 'New folder' 102 373 118
$select = Add-FolderButton $dialog 'Select folder' 365 373 130
$cancel = Add-FolderButton $dialog 'Cancel' 505 373 99
$cancel.DialogResult = 'Cancel'
$dialog.CancelButton = $cancel

function Set-FolderView([string]$folder) {
    $full = Assert-OutputFolder $folder
    $script:folder = $full
    $path.Text = $full
    $up.Enabled = !$full.Equals($root, $pathComparison)
    $list.Items.Clear()
    foreach ($child in [IO.Directory]::GetDirectories($full) | Sort-Object) {
        try {
            $name = [IO.Path]::GetFileName($child)
            Assert-FolderName $name
            [void](Assert-OutputFolder $child)
            [void]$list.Items.Add($name)
        } catch { continue }
    }
}

function Show-FolderError($exception) {
    [void][Windows.Forms.MessageBox]::Show($dialog, $exception.Message, 'FiL Save Image', 'OK', 'Warning')
}

function Open-FolderItem {
    if ($null -eq $list.SelectedItem) { return }
    try { Set-FolderView ([IO.Path]::Combine($script:folder, [string]$list.SelectedItem)) }
    catch { Show-FolderError $_.Exception }
}

$list.Add_DoubleClick({ Open-FolderItem })
$list.Add_KeyDown({
    param($source, $eventArgs)
    if ($eventArgs.KeyCode -eq 'Enter') {
        $eventArgs.SuppressKeyPress = $true
        Open-FolderItem
    }
})
$up.Add_Click({
    if ($up.Enabled) {
        try { Set-FolderView ([IO.Path]::GetDirectoryName($script:folder)) }
        catch { Show-FolderError $_.Exception }
    }
})
$select.Add_Click({
    try {
        $target = $script:folder
        if ($null -ne $list.SelectedItem) {
            $target = [IO.Path]::Combine($target, [string]$list.SelectedItem)
        }
        $script:selection = Assert-OutputFolder $target
        $dialog.DialogResult = 'OK'
    } catch { Show-FolderError $_.Exception }
})
$create.Add_Click({
    $entry = New-Object Windows.Forms.Form
    $entry.Text = Get-FolderLabel 'FiL Save Image - New folder'
    $entry.AccessibleName = 'FiL Save Image - New folder'
    $entry.Font = $dialog.Font
    $entry.StartPosition = 'CenterParent'
    $entry.FormBorderStyle = 'FixedDialog'
    $entry.MaximizeBox = $false
    $entry.MinimizeBox = $false
    $entry.ShowInTaskbar = $false
    $entry.ClientSize = New-Object Drawing.Size(420, 115)
    $name = New-Object Windows.Forms.TextBox
    $name.AccessibleName = 'Folder name'
    $nameLabel = New-Object Windows.Forms.Label
    $nameLabel.Text = Get-FolderLabel 'Folder name'
    $nameLabel.Location = New-Object Drawing.Point(15, 8)
    $nameLabel.AutoSize = $true
    $entry.Controls.Add($nameLabel)
    $name.Location = New-Object Drawing.Point(15, 32)
    $name.Width = 390
    $entry.Controls.Add($name)
    $make = Add-FolderButton $entry 'Create' 190 64 102
    $back = Add-FolderButton $entry 'Cancel' 303 64 102
    $back.DialogResult = 'Cancel'
    $entry.CancelButton = $back
    $entry.AcceptButton = $make
    $make.Add_Click({
        try {
            Set-FolderView (New-OutputSubfolder $script:folder $name.Text)
            $entry.DialogResult = 'OK'
        } catch {
            [void][Windows.Forms.MessageBox]::Show($entry, $_.Exception.Message, 'FiL Save Image', 'OK', 'Warning')
        }
    })
    try { [void]$entry.ShowDialog($dialog) }
    finally { $entry.Dispose() }
})
try {
    try { Set-FolderView $env:FIL_SAVE_IMAGE_PICKER_START }
    catch { Set-FolderView $root }
    if ($dialog.ShowDialog() -eq 'OK') { [Console]::Write($script:selection) }
}
finally { $dialog.Dispose() }
"""


def local_windows_client(request):
    if os.name != "nt":
        return False
    try:
        if not ipaddress.ip_address(request.remote or "").is_loopback:
            return False
        host = urlsplit("//" + request.host).hostname
        return host == "localhost" or ipaddress.ip_address(host or "").is_loopback
    except ValueError:
        return False


def _picker_parts(folder, root, outside_message=OUTSIDE_OUTPUT):
    folder = folder.strip()
    if Path(folder).is_absolute():
        return output_folder_parts(folder, root, outside_message=outside_message)
    if folder.startswith(("/", "\\")):
        raise ValueError(outside_message)
    parts = safe_parts(folder.rstrip("/\\"))
    if parts and parts[0].lower() == "output":
        parts.pop(0)
    return parts


def initial_folder(folder, root):
    """Preselect the deepest existing parent of a safe current folder."""
    try:
        parts = _picker_parts(folder, root)
        start = root
        for part in parts:
            if TOKEN.search(part):
                break
            candidate = start / part
            output_folder_parts(str(candidate), root)
            if not candidate.is_dir():
                break
            start = candidate
        return start
    except (OSError, ValueError):
        return root


def selected_folder(value, root, outside_message=OUTSIDE_OUTPUT):
    parts = output_folder_parts(value, root, outside_message=outside_message)
    if not root.joinpath(*parts).is_dir():
        raise ValueError("The selected folder is no longer available.")
    if any(TOKEN.search(part) for part in parts):
        raise ValueError("Choose a folder without filename template tags in its name.")
    return "/".join(["output", *parts])


def folder_view(root, folder, *, initial=False, name=None, outside_message=OUTSIDE_OUTPUT):
    """Return one level of the folder tree, optionally after creating a child."""
    if initial:
        current = initial_folder(folder, root)
    else:
        current = root.joinpath(*_picker_parts(folder, root, outside_message))
    path = selected_folder(str(current), root, outside_message)
    if name is not None:
        if len(safe_parts(name)) != 1 or TOKEN.search(name):
            raise ValueError("Enter a single folder name without filename template tags.")
        current = current / name
        current.mkdir()
        path = selected_folder(str(current), root, outside_message)

    folders = []
    with os.scandir(current) as entries:
        for entry in entries:
            if not entry.is_dir(follow_symlinks=False) or TOKEN.search(entry.name):
                continue
            try:
                safe_parts(entry.name)
                reject_links(Path(entry.path))
            except ValueError:
                continue
            folders.append(entry.name)
    return {"folder": path, "root": str(root), "folders": sorted(folders, key=str.casefold)}


async def pick_folder(start, root):
    executable = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    process = await asyncio.create_subprocess_exec(
        str(executable), "-NoProfile", "-NonInteractive", "-STA", "-Command", PICKER_SCRIPT,
        env={
            **os.environ,
            "FIL_SAVE_IMAGE_PICKER_START": str(start),
            "FIL_SAVE_IMAGE_PICKER_ROOT": str(root),
        },
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=180)
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()
    if process.returncode != 0:
        raise RuntimeError(f"Folder picker exited with code {process.returncode}")
    return stdout.decode("utf-8") or None
