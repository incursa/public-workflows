#Requires -Version 7.0

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$validator = Join-Path $repo 'scripts/validate-roadmap-design.ps1'
$templates = Join-Path $repo 'templates/roadmap-design'
$pwsh = (Get-Process -Id $PID).Path
$passed = 0
$failed = 0

function Invoke-Test($Name, [scriptblock] $Test) {
    $root = Join-Path ([IO.Path]::GetTempPath()) "roadmap test $([guid]::NewGuid())"
    $roadmap = Join-Path $root 'ROADMAP.md'
    $star = Join-Path $root 'docs/north-star.md'
    $design = Join-Path $root 'docs/design'
    $note = Join-Path $design '001-some-direction.md'
    try {
        Copy-Item -LiteralPath $templates -Destination $root -Recurse
        & $Test
        $script:passed++
        Write-Host "PASS $Name"
    } catch {
        $script:failed++
        [Console]::Error.WriteLine("FAIL $Name`n$_`n$($_.ScriptStackTrace)")
    } finally {
        if (Test-Path -LiteralPath $root) {
            Remove-Item -LiteralPath $root -Recurse -Force
        }
    }
}

function Assert-Validation([string[]] $Options = @(), [int] $ExitCode = 0, [string[]] $Diagnostics = @()) {
    $start = [Diagnostics.ProcessStartInfo]::new($pwsh)
    $start.WorkingDirectory = $root
    $start.UseShellExecute = $false
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    foreach ($argument in @('-NoProfile', '-File', $validator) + $Options) {
        $start.ArgumentList.Add($argument)
    }
    $process = [Diagnostics.Process]::Start($start)
    try {
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEnd()
        $process.WaitForExit()
        $expected = ($Diagnostics + '') -join [Environment]::NewLine
        if ($process.ExitCode -ne $ExitCode -or $stdout.Result -or !$stderr.Equals($expected)) {
            throw "Expected exit $ExitCode and stderr:`n${expected}Got exit $($process.ExitCode), stdout:`n$($stdout.Result)stderr:`n$stderr"
        }
    } finally {
        $process.Dispose()
    }
}

Invoke-Test 'templates pass strict validation with an explicit root' {
    Assert-Validation -Options '-Strict', $templates
}

Invoke-Test 'copied template note passes in the current directory' {
    Copy-Item -LiteralPath "$design/_template.md" -Destination $note
    Assert-Validation -Options '-Strict'
    Assert-Validation -Options $root, '--strict'
}

Invoke-Test 'missing section' {
    Set-Content -LiteralPath $roadmap -Value "## Now`n## Later`n## Ideas & Explorations"
    Assert-Validation -ExitCode 1 -Diagnostics "ROADMAP.md:2: error: expected '## Next', found '## Later'"
}

Invoke-Test 'wrong section order' {
    Set-Content -LiteralPath $roadmap -Value "## Next`n## Now`n## Later`n## Ideas & Explorations"
    Assert-Validation -ExitCode 1 -Diagnostics "ROADMAP.md:1: error: expected '## Now', found '## Next'"
}

Invoke-Test 'roadmap sections are case-sensitive and ignore fenced headings' {
    Set-Content -LiteralPath $roadmap -Value @(
        '~~~~', '## Now', '~~~', '## Next', '~~~~'
        '## now', '## Next', '## Later', '## Ideas & Explorations'
    )
    Assert-Validation -ExitCode 1 -Diagnostics "ROADMAP.md:6: error: expected '## Now', found '## now'"
}

Invoke-Test 'missing final section and unexpected extra section' {
    Set-Content -LiteralPath "$design/README.md" -Value '# Design notes'
    Set-Content -LiteralPath $roadmap -Value "## Now`r`n## Next`r`n## Later" -NoNewline
    Assert-Validation -ExitCode 1 -Diagnostics "ROADMAP.md:4: error: missing section '## Ideas & Explorations'"
    Add-Content -LiteralPath $roadmap -Value "`n## Ideas & Explorations`n## Extra ###"
    Assert-Validation -ExitCode 1 -Diagnostics "ROADMAP.md:5: error: unexpected section '## Extra'"
}

foreach ($path in 'ROADMAP.md', 'docs/north-star.md', 'docs/design/README.md', 'docs/design/_template.md') {
    Invoke-Test "missing $path" {
        # Isolate the missing file from links to it in the starter files.
        Set-Content -LiteralPath $star, "$design/README.md" -Value ''
        Remove-Item -LiteralPath (Join-Path $root $path)
        Assert-Validation -ExitCode 1 -Diagnostics "${path}:1: error: missing required file"
    }
}

Invoke-Test 'north star line budget' {
    Set-Content -LiteralPath $star -Value ("Line`r`n" * 120) -NoNewline
    Assert-Validation -Options '-Strict'
    Add-Content -LiteralPath $star -Value 'Line' -NoNewline
    Assert-Validation -Diagnostics 'docs/north-star.md:121: warning: north star exceeds 120 lines (121)'
    Assert-Validation -Options '-sTrIcT' -ExitCode 1 -Diagnostics 'docs/north-star.md:121: error: north star exceeds 120 lines (121)'
}

Invoke-Test 'invalid UTF-8 in a required file and a link target' {
    [IO.File]::WriteAllBytes($star, [byte[]] (35, 32, 255))
    [IO.File]::WriteAllBytes("$root/bad.md", [byte[]] (226, 174))
    Set-Content -LiteralPath $note -Value "Status: Idea`n[Bad](../../bad.md#topic)"
    Assert-Validation -ExitCode 1 -Diagnostics @(
        "docs/design/001-some-direction.md:2: error: cannot check ../../bad.md#topic: 'utf-8' codec can't decode bytes in position 0-1: unexpected end of data"
        "docs/north-star.md:1: error: 'utf-8' codec can't decode byte 0xff in position 2: invalid start byte"
    )
}

Invoke-Test 'all statuses inline and under a heading' {
    $index = 0
    foreach ($status in 'Idea', 'Exploring', 'Ready to Spec', 'Adopted', 'Parked') {
        $prefix = '{0:000}' -f $index++
        Set-Content -LiteralPath "$design/$prefix-inline.md" -Value "Status: $status"
        Set-Content -LiteralPath "$design/$prefix-heading.md" -Value "## Status`n`n$status"
    }
    Set-Content -LiteralPath "$design/005-bullet.md" -Value '- Status: Idea'
    Set-Content -LiteralPath "$design/006-bold.md" -Value '* **Status:** Exploring'
    Set-Content -LiteralPath "$design/007-bold.md" -Value '**Status**: **Ready to Spec**'
    Assert-Validation -Options '-Strict'
}

Invoke-Test 'invalid status and case-sensitive values' {
    Set-Content -LiteralPath $note -Value "## Status`n`nIn Progress"
    Set-Content -LiteralPath "$design/002-other.md" -Value 'Status: idea'
    $allowed = 'Idea, Exploring, Ready to Spec, Adopted, Parked'
    Assert-Validation -ExitCode 1 -Diagnostics @(
        "docs/design/001-some-direction.md:3: error: invalid Status 'In Progress', expected $allowed"
        "docs/design/002-other.md:1: error: invalid Status 'idea', expected $allowed"
    )
}

Invoke-Test 'fenced status and empty status heading' {
    Set-Content -LiteralPath $note -Value @('# Direction', '', '```', 'Status: Idea', '```')
    Set-Content -LiteralPath "$design/002-other.md" -Value "# Direction`n## Status`n"
    Assert-Validation -ExitCode 1 -Diagnostics @(
        'docs/design/001-some-direction.md:1: error: missing Status'
        'docs/design/002-other.md:2: error: missing Status'
    )
}

Invoke-Test 'malformed note names' {
    $warnings = foreach ($name in '002-Bad_Name.md', '003-two--words.md', '1-short.md') {
        Set-Content -LiteralPath "$design/$name" -Value 'Status: Idea'
        "docs/design/${name}:1: warning: expected note name NNN-short-title.md"
    }
    Assert-Validation -Diagnostics $warnings
    Assert-Validation -Options '--strict' -ExitCode 1 -Diagnostics ($warnings -replace 'warning:', 'error:')
}

Invoke-Test 'three-digit prefix still requires a status on a malformed name' {
    Set-Content -LiteralPath "$design/004example.md" -Value '# Example'
    Assert-Validation -ExitCode 1 -Diagnostics @(
        'docs/design/004example.md:1: warning: expected note name NNN-short-title.md'
        'docs/design/004example.md:1: error: missing Status'
    )
}

Invoke-Test 'broken inline links and reference definitions' {
    Set-Content -LiteralPath $star -Value '[Missing](missing.md)'
    Set-Content -LiteralPath $note -Value "Status: Idea`n`n[Code](../../missing.txt)"
    Set-Content -LiteralPath $roadmap -Value @(
        '## Now', '## Next', '## Later', '## Ideas & Explorations'
        '[Missing]: docs/missing.md', '[Other]: <docs/missing file.md>'
    )
    Assert-Validation -ExitCode 1 -Diagnostics @(
        'ROADMAP.md:5: error: broken relative link: docs/missing.md'
        'ROADMAP.md:6: error: broken relative link: docs/missing file.md'
        'docs/design/001-some-direction.md:3: error: broken relative link: ../../missing.txt'
        'docs/north-star.md:1: error: broken relative link: missing.md'
    )
}

Invoke-Test 'local and cross-file heading anchors' {
    Set-Content -LiteralPath $star -Value "# Area map`n[Here](#area-map) [Next](../ROADMAP.md#next)"
    Assert-Validation -Options '-Strict'
    Set-Content -LiteralPath $star -Value '[Here](#missing) [There](../ROADMAP.md#missing)'
    Assert-Validation -ExitCode 1 -Diagnostics @(
        'docs/north-star.md:1: error: missing heading anchor: #missing'
        'docs/north-star.md:1: error: missing heading anchor: ../ROADMAP.md#missing'
    )
}

Invoke-Test 'links respect filesystem case and anchors are case-sensitive' {
    Set-Content -LiteralPath $star -Value '[Link](../roadmap.md#next) [Anchor](../ROADMAP.md#Next)'
    $errors = @(
        if (![IO.File]::Exists("$root/roadmap.md")) {
            'docs/north-star.md:1: error: broken relative link: ../roadmap.md#next'
        }
        'docs/north-star.md:1: error: missing heading anchor: ../ROADMAP.md#Next'
    )
    Assert-Validation -ExitCode 1 -Diagnostics $errors
}

Invoke-Test 'escaped paths, queries, Unicode and duplicate heading suffixes' {
    Set-Content -LiteralPath "$root/Area #1.md" -Value @(
        '# Café & map_² ###', '# Topic', '# Topic-1', '## Topic', '~~~', '# Topic', '~~~'
        '# 𐐀 and İ'
    )
    Set-Content -LiteralPath $star -Value @(
        '[Map](<../Area %231.md#caf%C3%A9--map_²>)'
        '[Ref]: <../Area %231.md#topic-1>'
        '[Duplicate](../Area%20%231.md?view=1#topic-2)'
        '[Unicode](../Area%20%231.md#𐐨-and-i)'
    )
    Assert-Validation -Options '-Strict'
    Add-Content -LiteralPath $star -Value '[Fenced](../Area%20%231.md#topic-3)'
    Assert-Validation -ExitCode 1 -Diagnostics 'docs/north-star.md:5: error: missing heading anchor: ../Area%20%231.md#topic-3'
}

Invoke-Test 'fenced examples and external links are ignored' {
    Set-Content -LiteralPath $star -Value @(
        '````markdown', '[Missing](bad.md)', '```', '[Still fenced](bad.md)', '````'
        '~~~text', '[Missing](bad.md)', '~~~'
        '[Site](https://example.org) [Email](mailto:test@example.org) [Host](//example.org) [Root](/bad.md)'
    )
    Assert-Validation -Options '-Strict'
    Add-Content -LiteralPath $star -Value '[Outside](missing.md)'
    Assert-Validation -ExitCode 1 -Diagnostics 'docs/north-star.md:10: error: broken relative link: missing.md'
}

Write-Host "$passed passed, $failed failed"
if ($failed) { exit 1 }
exit 0
