#Requires -Version 7.0

<#
.SYNOPSIS
Check a repository's roadmap, north star, and design notes.
.PARAMETER Root
Repository root (default: current directory).
.PARAMETER Strict
Treat warnings as errors. Also accepts --strict.
.PARAMETER Help
Show usage and exit.
#>
param(
    [Parameter(Position = 0)]
    [string] $Root = '.',
    [Alias('-strict')]
    [switch] $Strict,
    [Alias('h', '-help')]
    [switch] $Help
)

$ErrorActionPreference = 'Stop'
if ($Help) {
    Get-Help $PSCommandPath -Detailed
    exit 0
}

$Root = [IO.Path]::GetFullPath($Root, $PWD.ProviderPath)
$sections = 'Now', 'Next', 'Later', 'Ideas & Explorations'
[string[]] $statuses = 'Idea', 'Exploring', 'Ready to Spec', 'Adopted', 'Parked'
$northStarLimit = 120
$roadmap = 'ROADMAP.md'
$northStar = 'docs/north-star.md'
$design = 'docs/design'
[string[]] $required = $roadmap, $northStar, "$design/README.md", "$design/_template.md"
$utf8 = [Text.UTF8Encoding]::new($false, $true)
# Inline destinations and reference definitions, including <paths with spaces>.
$linkPattern = [regex] '(?:\]\(\s*|^ {0,3}\[[^\]]+\]:\s*)(?:<([^>]+)>|((?:[^\s()]|\([^()]*\))+))'
$failed = $false

function Write-Diagnostic($Path, $Number, $Message, [switch] $Warning) {
    $level = 'warning'
    if (-not $Warning -or $Strict) {
        $level = 'error'
        $script:failed = $true
    }
    [Console]::Error.WriteLine("${Path}:${Number}: ${level}: $Message")
}

function Read-Utf8Text($Path) {
    $bytes = [IO.File]::ReadAllBytes($Path)
    try {
        return $utf8.GetString($bytes)
    } catch [Text.DecoderFallbackException] {
        $failure = $_.Exception.GetBaseException()
        $first = $failure.Index
        $last = $first + $failure.BytesUnknown.Length - 1
        $reason = if ($bytes[$first] -lt 0xc2 -or $bytes[$first] -gt 0xf4) {
            'invalid start byte'
        } elseif ($last -eq $bytes.Length - 1) {
            'unexpected end of data'
        } else {
            'invalid continuation byte'
        }
        $location = if ($first -eq $last) {
            "byte 0x{0:x2} in position $first" -f $bytes[$first]
        } else {
            "bytes in position $first-$last"
        }
        throw "'utf-8' codec can't decode ${location}: $reason"
    }
}

function Read-Markdown($Path) {
    $text = Read-Utf8Text $Path
    $lines = $text -split '\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]'
    $count = $lines.Count
    if ($lines[-1] -eq '') { $count-- }

    $prose = [Collections.Generic.List[object]]::new()
    $headings = [Collections.Generic.List[object]]::new()
    $fence = $null
    for ($i = 0; $i -lt $count; $i++) {
        $line = $lines[$i]
        if ($fence) {
            $marker = $line.Trim()
            if ($marker.StartsWith($fence) -and $marker.Trim($fence[0]) -eq '') {
                $fence = $null
            }
            continue
        }
        if ($line -cmatch '^ {0,3}(`{3,}|~{3,})') {
            $fence = $Matches[1]
            continue
        }

        $prose.Add([pscustomobject]@{ Number = $i + 1; Text = $line })
        if ($line -cmatch '^ {0,3}(#{1,6})[ \t]+(.+?)\s*$') {
            $headings.Add([pscustomobject]@{
                Number = $i + 1
                Level = $Matches[1].Length
                Title = ($Matches[2] -replace '\s+#+$', '')
            })
        }
    }
    return [pscustomobject]@{ LineCount = $count; Prose = $prose; Headings = $headings }
}

function Test-Roadmap($Document) {
    $index = 0
    foreach ($heading in $Document.Headings) {
        if ($heading.Level -ne 2) { continue }
        $title = $heading.Title
        if ($index -eq $sections.Count) {
            Write-Diagnostic $roadmap $heading.Number "unexpected section '## $title'"
            return
        }
        $expected = $sections[$index]
        if (!$title.Equals($expected)) {
            Write-Diagnostic $roadmap $heading.Number "expected '## $expected', found '## $title'"
            return
        }
        $index++
    }
    if ($index -lt $sections.Count) {
        Write-Diagnostic $roadmap ($Document.LineCount + 1) "missing section '## $($sections[$index])'"
    }
}

function Test-DesignNote($Path, $Lines) {
    $name = [IO.Path]::GetFileName($Path)
    if ($name -cnotmatch '^[0-9]{3}-[a-z0-9]+(?:-[a-z0-9]+)*\.md\z') {
        Write-Diagnostic $Path 1 'expected note name NNN-short-title.md' -Warning
    }
    if ($name -cnotmatch '^[0-9]{3}') { return }

    $number = 1
    $status = ''
    $underHeading = $false
    foreach ($line in $Lines) {
        $text = $line.Text.Trim()
        if (!$text) { continue }
        if ($underHeading) {
            $number = $line.Number
            $status = $text
            break
        }
        if ($text -cmatch '^##\s+Status$') {
            $number = $line.Number
            $underHeading = $true
        } elseif ($text.Replace('**', '') -cmatch '^(?:[-*] )?Status:\s*(.*)$') {
            $number = $line.Number
            $status = $Matches[1]
            break
        }
    }
    if (!$status) {
        Write-Diagnostic $Path $number 'missing Status'
    } elseif (!$statuses.Contains($status)) {
        Write-Diagnostic $Path $number "invalid Status '$status', expected $($statuses -join ', ')"
    }
}

function Get-HeadingAnchors($Path) {
    $names = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    foreach ($heading in (Read-Markdown $Path).Headings) {
        # Keep Unicode letters and numbers, including those outside the BMP.
        $title = $heading.Title.Replace('İ', 'i').ToLowerInvariant().Replace(' ', '-')
        $characters = foreach ($rune in $title.EnumerateRunes()) {
            if ([Text.Rune]::IsLetter($rune) -or [Text.Rune]::IsNumber($rune) -or $rune.ToString() -cin '-', '_') {
                $rune.ToString()
            }
        }
        $slug = -join $characters
        $name = $slug
        $suffix = 1
        while (!$names.Add($name)) {
            $name = "$slug-$suffix"
            $suffix++
        }
    }
    return ,$names
}

function Get-LinkError($Source, $Destination) {
    # Split before decoding so escaped delimiters remain part of the filename.
    if ($Destination -cmatch '^(?:[A-Za-z][A-Za-z0-9+.\-]*:|/)') { return }
    $url, $fragment = $Destination -split '#', 2
    $relative = ($url -split '\?', 2)[0]
    $target = $Source
    if ($relative) {
        $target = [IO.Path]::Combine([IO.Path]::GetDirectoryName($Source), [Uri]::UnescapeDataString($relative))
    }
    if ([IO.Directory]::Exists($target)) { return }
    if (![IO.File]::Exists($target)) {
        return "broken relative link: $Destination"
    }
    if ($fragment -and [IO.Path]::GetExtension($target) -ieq '.md') {
        $anchors = Get-HeadingAnchors $target
        if (!$anchors.Contains([Uri]::UnescapeDataString($fragment))) {
            return "missing heading anchor: $Destination"
        }
    }
}

$paths = [Collections.Generic.SortedSet[string]]::new([StringComparer]::Ordinal)
$paths.UnionWith($required)
$directory = [IO.Path]::Combine($Root, $design)
if ([IO.Directory]::Exists($directory)) {
    foreach ($entry in [IO.Directory]::EnumerateFileSystemEntries($directory, '*.md')) {
        $path = "$design/$([IO.Path]::GetFileName($entry))"
        if ($IsWindows -and $path -in $required) { continue }
        [void] $paths.Add($path)
    }
}

foreach ($path in $paths) {
    $source = [IO.Path]::Combine($Root, $path)
    if (![IO.File]::Exists($source)) {
        Write-Diagnostic $path 1 'missing required file'
        continue
    }
    try {
        $document = Read-Markdown $source
    } catch {
        Write-Diagnostic $path 1 $_.Exception.GetBaseException().Message
        continue
    }

    if ($path -ceq $roadmap) {
        Test-Roadmap $document
    } elseif ($path -ceq $northStar -and $document.LineCount -gt $northStarLimit) {
        Write-Diagnostic $path ($northStarLimit + 1) "north star exceeds $northStarLimit lines ($($document.LineCount))" -Warning
    } elseif (!$required.Contains($path)) {
        Test-DesignNote $path $document.Prose
    }

    foreach ($line in $document.Prose) {
        foreach ($link in $linkPattern.Matches($line.Text)) {
            $destination = $link.Groups[1].Value + $link.Groups[2].Value
            try {
                $message = Get-LinkError $source $destination
            } catch {
                $message = "cannot check ${destination}: $($_.Exception.GetBaseException().Message)"
            }
            if ($message) { Write-Diagnostic $path $line.Number $message }
        }
    }
}

if ($failed) { exit 1 }
exit 0
