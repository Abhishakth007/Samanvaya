$ErrorActionPreference = 'Stop'
$workspace = Split-Path -Parent $PSScriptRoot
$destination = Join-Path $workspace 'Samanvaya_Design_Pack.zip'
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$stream = [System.IO.File]::Open($destination, [System.IO.FileMode]::Create)
$archive = [System.IO.Compression.ZipArchive]::new($stream, [System.IO.Compression.ZipArchiveMode]::Create)
try {
    $files = & rg --files $PSScriptRoot -g '!motion-frames/**' -g '!*.log' -g '!*.blend1'
    foreach ($file in $files) {
        if ($file -match '[\\/]motion-frames[\\/]' -or $file.EndsWith('.log') -or $file.EndsWith('.blend1')) { continue }
        $absolute = [System.IO.Path]::GetFullPath($file)
        if (-not $absolute.StartsWith($PSScriptRoot + [System.IO.Path]::DirectorySeparatorChar)) { throw 'Unexpected path outside design directory.' }
        $relative = [System.IO.Path]::GetRelativePath($workspace, $absolute).Replace('\','/')
        [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $absolute, $relative, [System.IO.Compression.CompressionLevel]::Optimal) | Out-Null
    }
} finally {
    $archive.Dispose()
    $stream.Dispose()
}
Get-Item -LiteralPath $destination | Select-Object FullName, Length
