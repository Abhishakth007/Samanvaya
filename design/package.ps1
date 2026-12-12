# Run from a checkout with PowerShell 7. Build from tracked paths and current working bytes.
$ErrorActionPreference = 'Stop'
$workspace = Split-Path -Parent $PSScriptRoot
$destination = Join-Path $workspace 'Samanvaya_Design_Pack.zip'
$references = @('README.md', 'docs/architecture.md', 'contracts/README.md')
$files = @(git -C $workspace -c "safe.directory=$($workspace.Replace('\','/'))" ls-files -- design/ $references)
if ($LASTEXITCODE -ne 0 -or $files -notcontains 'design/package.ps1') {
    throw 'Run the packager from the tracked design directory in the repository.'
}
foreach ($reference in $references) {
    if ($files -notcontains $reference) { throw "Missing tracked reference $reference" }
}

# Preserve local links between bundled documents. Point readers to the repository for
# further references outside the pack, without bundling application or operations files.
function Get-BundledReference([string] $relative) {
    $source = Join-Path $workspace $relative
    $directory = Split-Path -Parent $source
    $content = [IO.File]::ReadAllText($source)
    return [regex]::Replace($content, '\]\((?![a-z]+:|#)([^)]+)\)', {
        param($match)
        $absolute = [IO.Path]::GetFullPath($match.Groups[1].Value, $directory)
        $target = [IO.Path]::GetRelativePath($workspace, $absolute).Replace('\','/')
        if ($files -ccontains $target) { return $match.Value }
        return "](https://github.com/Abhishakth007/Samanvaya/blob/main/$target)"
    })
}

# Replace the previous pack only after checking every entry against its source.
$temporary = "$destination.$([guid]::NewGuid()).tmp"
$hashes = @{}
try {
    $archive = [IO.Compression.ZipFile]::Open($temporary, 'Create')
    try {
        foreach ($file in $files) {
            $entry = $archive.CreateEntry($file)
            $inputStream = if ($file -in $references) {
                [IO.MemoryStream]::new([Text.Encoding]::UTF8.GetBytes((Get-BundledReference $file)))
            } else {
                [IO.File]::OpenRead((Join-Path $workspace $file))
            }
            try {
                $hashes[$file] = (Get-FileHash -InputStream $inputStream -Algorithm SHA256).Hash
                $inputStream.Position = 0
                $outputStream = $entry.Open()
                try { $inputStream.CopyTo($outputStream) } finally { $outputStream.Dispose() }
            } finally { $inputStream.Dispose() }
        }
    } finally { $archive.Dispose() }
    $check = [IO.Compression.ZipFile]::OpenRead($temporary)
    try {
        if ($check.Entries.Count -ne $files.Count) { throw 'Unexpected archive entry count.' }
        foreach ($file in $files) {
            $entryStream = $check.GetEntry($file).Open()
            try {
                $actual = (Get-FileHash -InputStream $entryStream -Algorithm SHA256).Hash
                if ($actual -ne $hashes[$file]) { throw "Archive mismatch for $file" }
            } finally { $entryStream.Dispose() }
        }
    } finally { $check.Dispose() }
    [IO.File]::Move($temporary, $destination, $true)
} finally {
    if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary }
}
Get-Item -LiteralPath $destination | Select-Object FullName, Length
