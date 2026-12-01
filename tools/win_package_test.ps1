# Windows package test (CI, clean runner: no Qt / Python packages / QGC installed for the app)
#   1. silent install to C:\MLGCS        → files, desktop + start-menu shortcuts, uninstall registry entry
#   2. --simple-boot-test                 → the installed program boots and exits 0
#   3. GUI launch                         → still running after 25 s, screenshot
#   4. portable zip from the installed files (+ portable.txt), unpacked elsewhere → boots, keeps its settings in .\data
#   3c. crash record (v1.3.1)          → a deliberate crash leaves crash-*.txt + .dmp; the next start reports it
#   5. silent uninstall                   → program folder, shortcuts and registry entry gone
#   0. (with -PrevInstaller) upgrade      → the previous release installed and used first; installing this
#                                           version over it keeps the user's settings, missions and logs
# Writes results.json, screenshots and logs to -Out.
param(
    [Parameter(Mandatory = $true)][string]$Installer,
    [Parameter(Mandatory = $true)][string]$Out,
    [Parameter(Mandatory = $true)][string]$Dist,
    [string]$PrevInstaller = ''
)
$ErrorActionPreference = 'Continue'
New-Item -ItemType Directory -Force -Path $Out | Out-Null
$results = [ordered]@{}
$notes = @()
$InstDir = 'C:\MLGCS'

function Shot([string]$name) {
    try {
        Add-Type -AssemblyName System.Windows.Forms, System.Drawing
        $b = [System.Windows.Forms.SystemInformation]::VirtualScreen
        $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
        $g = [System.Drawing.Graphics]::FromImage($bmp)
        $g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size)
        $bmp.Save((Join-Path $Out $name), [System.Drawing.Imaging.ImageFormat]::Png)
        $g.Dispose(); $bmp.Dispose()
    } catch { $script:notes += "screenshot $name failed: $_" }
}

function BootTest([string]$exe, [string]$tag) {
    $p = Start-Process -FilePath $exe -ArgumentList '--simple-boot-test' -PassThru `
        -RedirectStandardOutput (Join-Path $Out "$tag-boot.out.log") -RedirectStandardError (Join-Path $Out "$tag-boot.err.log")
    if (-not $p.WaitForExit(180000)) { Stop-Process -Id $p.Id -Force; return $false }
    $script:notes += "$tag boot exit code $($p.ExitCode)"
    return ($p.ExitCode -eq 0)
}

function GuiTest([string]$exe, [string]$tag) {
    $p = Start-Process -FilePath $exe -PassThru
    Start-Sleep -Seconds 25
    $alive = -not $p.HasExited
    Shot "$tag-gui.png"
    if ($alive) { Stop-Process -Id $p.Id -Force; Start-Sleep -Seconds 3 }
    else { $script:notes += "$tag exited early, code $($p.ExitCode)" }
    return $alive
}

# ---- 0. upgrade from the previous release ---------------------------------------------
$markerIni = Join-Path $env:APPDATA 'MobilityLab\MobilityLabGCS.ini'
$markerPlan = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'MobilityLab\Missions\upgrade_keep_test.plan'
$markerLog = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'MobilityLab\ACACT\guard_upgrade_keep_test.csv'
if ($PrevInstaller -ne '' -and (Test-Path $PrevInstaller)) {
    Start-Process -FilePath $PrevInstaller -ArgumentList '/S', "/D=$InstDir" -Wait
    $prevExe = Get-ChildItem -Path "$InstDir\bin" -Filter 'MobilityLabGCS.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
    $results.prev_installed = [bool]$prevExe
    if ($prevExe) {
        # use it once so it writes its own settings, then add what an operator would have: a setting, a mission, a log
        $p = Start-Process -FilePath $prevExe.FullName -PassThru; Start-Sleep -Seconds 25
        if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force; Start-Sleep -Seconds 3 }
        New-Item -ItemType Directory -Force -Path (Split-Path $markerIni), (Split-Path $markerPlan), (Split-Path $markerLog) | Out-Null
        Add-Content -Path $markerIni -Value "`r`n[MLUpgradeTest]`r`nmarker=keep-1234`r`n"
        Set-Content -Path $markerPlan -Value '{"fileType":"Plan","marker":"keep"}'
        Set-Content -Path $markerLog -Value 't,marker'
        $notes += "previous release installed and used: $PrevInstaller"
    }
}

# ---- 1. install ----------------------------------------------------------------
$t = Measure-Command { Start-Process -FilePath $Installer -ArgumentList '/S', "/D=$InstDir" -Wait }
$notes += "install took $([int]$t.TotalSeconds) s"
$exe = Get-ChildItem -Path "$InstDir\bin" -Filter 'MobilityLabGCS.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
$results.installed = [bool]$exe
$desk = Get-ChildItem -Path "$env:PUBLIC\Desktop" -Filter '*.lnk' -ErrorAction SilentlyContinue | Where-Object { $_.Name -like 'MobilityLab*' }
$start = Get-ChildItem -Path "$env:ProgramData\Microsoft\Windows\Start Menu\Programs" -Recurse -Filter '*.lnk' -ErrorAction SilentlyContinue | Where-Object { $_.Name -like 'MobilityLab*' }
$results.desktop_shortcut = [bool]$desk
$results.start_menu_shortcut = [bool]$start
$reg = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*' -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like 'MobilityLab*' }
$results.uninstall_registered = [bool]$reg
if ($exe) {
    $size = (Get-ChildItem $InstDir -Recurse | Measure-Object -Property Length -Sum).Sum / 1MB
    $notes += ("installed size {0:N0} MB, {1} files" -f $size, (Get-ChildItem $InstDir -Recurse -File).Count)
    # runtime bundled: Qt and the MSVC runtime next to the exe
    $results.runtime_bundled = (Test-Path "$InstDir\bin\Qt6Core.dll") -and ((Test-Path "$InstDir\bin\vcruntime140.dll") -or (Test-Path "$InstDir\bin\msvcp140.dll"))
}

if ($PrevInstaller -ne '' -and $results.Contains('prev_installed')) {
    $results.upgrade_keeps_settings = (Test-Path $markerIni) -and ((Get-Content $markerIni -Raw) -match 'marker=keep-1234')
    $results.upgrade_keeps_missions = Test-Path $markerPlan
    $results.upgrade_keeps_logs = Test-Path $markerLog
    $ver = Get-ChildItem -Path "$InstDir" -Recurse -Filter 'ML_VERSION.txt' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($ver) { $notes += "installed version file: $((Get-Content $ver.FullName -Raw).Trim())" }
}

# ---- 2/3. boot + GUI -----------------------------------------------------------------
if ($exe) {
    $results.boot_test = BootTest $exe.FullName 'installed'
    $results.gui_runs = GuiTest $exe.FullName 'installed'
}

# ---- 3c. crash record (v1.3.1): the program crashes on purpose (MLGCS_CRASH_SELFTEST) and must leave a
# crash record + minidump; the next start must report the abnormal end ----------------------------------
if ($exe) {
    $logDir = Join-Path $env:APPDATA 'MobilityLab\MobilityLabGCS\Logs'
    $env:MLGCS_CRASH_SELFTEST = '15'
    $p = Start-Process -FilePath $exe.FullName -PassThru
    $exited = $p.WaitForExit(120000)
    Remove-Item Env:MLGCS_CRASH_SELFTEST -ErrorAction SilentlyContinue
    if (-not $exited) { Stop-Process -Id $p.Id -Force; Start-Sleep -Seconds 3 } else { $notes += ("crash test exit code 0x{0:X8}" -f $p.ExitCode) }
    $results.crash_selftest_ended = $exited
    $txt = Get-ChildItem $logDir -Filter 'crash-*.txt' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
    $dmp = Get-ChildItem $logDir -Filter 'crash-*.dmp' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
    $results.crash_record_written = [bool]$txt
    $results.crash_minidump_written = [bool]($dmp -and $dmp.Length -gt 10000)
    if ($txt) { Copy-Item $txt.FullName $Out; $notes += "crash record: " + ((Get-Content $txt.FullName -TotalCount 8) -join ' | ') }
    if ($dmp) { $notes += ("minidump {0:N1} MB" -f ($dmp.Length / 1MB)) }
    $p = Start-Process -FilePath $exe.FullName -PassThru
    Start-Sleep -Seconds 30
    Shot 'installed-crash-notice.png'
    if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force; Start-Sleep -Seconds 3 }
    $sess = Get-ChildItem $logDir -Filter 'session-*.log' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
    $sl = if ($sess) { Get-Content $sess.FullName -Raw } else { '' }
    $results.crash_reported_next_start = [bool]($sl -match 'previous run did not end normally' -and $sl -match 'crash-\d{8}-\d{6}\.txt')
    if ($sess) { Copy-Item $sess.FullName (Join-Path $Out 'session-after-crash.log') }
}

# ---- 3b. QGC video (v1.2): UDP H.264 test stream from the GStreamer SDK on the build runner -----
# The installed program is pointed at "UDP h.264 Video Stream" on port 5600 and must report
# "Decoding started"; the screenshot shows the moving test pattern. Reported, does not fail the job
# (a runner without a usable H.264 encoder cannot produce the stream).
if ($exe) {
    $gst = Get-Command gst-launch-1.0 -ErrorAction SilentlyContinue
    $enc = $null
    if ($gst) {
        foreach ($e in @('x264enc tune=zerolatency speed-preset=ultrafast key-int-max=30', 'openh264enc', 'mfh264enc')) {
            $name = $e.Split(' ')[0]
            & (Join-Path (Split-Path $gst.Source) 'gst-inspect-1.0.exe') $name *> $null
            if ($LASTEXITCODE -eq 0) { $enc = $e; break }
        }
    }
    if ($enc) {
        $notes += "video test encoder: $enc"
        $pipe = "videotestsrc pattern=ball is-live=true ! video/x-raw,width=640,height=360,framerate=30/1 ! videoconvert ! $enc ! h264parse ! rtph264pay config-interval=1 pt=96 ! udpsink host=127.0.0.1 port=5600"
        $src = Start-Process -FilePath $gst.Source -ArgumentList $pipe -PassThru -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $Out 'video-src.out.log') -RedirectStandardError (Join-Path $Out 'video-src.err.log')
        New-Item -ItemType Directory -Force -Path (Split-Path $markerIni) | Out-Null
        # which GStreamer plugins the installed program carries (H.264 path: rtph264depay, h264parse, a decoder)
        $gp = Get-ChildItem -Path $InstDir -Recurse -Filter 'gst*.dll' -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'libav|openh264|d3d11|rtp|udp|videoparsers|qml|playback|nvcodec|mediafoundation' } | Select-Object -ExpandProperty Name
        $notes += "bundled H.264-path plugins: $($gp -join ', ')"
        # run 1: QGC defaults (decoder chosen automatically — hardware/D3D11 first)
        # run 2: QGC setting "Force software decoder" (forceVideoDecoder=1) — the runner has no GPU
        $runs = @(@{ tag = 'video'; key = 'video_udp_h264_decoding'; extra = '' },
                  @{ tag = 'video-sw'; key = 'video_udp_h264_decoding_software'; extra = "forceVideoDecoder=1`r`n" })
        foreach ($r in $runs) {
            # one [Video] group only (the program rewrites the file on exit; a second group would be ignored)
            $ini = if (Test-Path $markerIni) { Get-Content $markerIni -Raw } else { '' }
            $ini = [regex]::Replace($ini, '(?ms)^\[Video\]\r?\n.*?(?=^\[|\z)', '')
            Set-Content -Path $markerIni -Value ($ini.TrimEnd() + "`r`n`r`n[Video]`r`nvideoSource=UDP h.264 Video Stream`r`nudpUrl=0.0.0.0:5600`r`n$($r.extra)")
            Copy-Item $markerIni (Join-Path $Out "$($r.tag)-settings.ini")
            $env:QT_FORCE_STDERR_LOGGING = '1'
            $env:QT_LOGGING_RULES = 'Video.*.debug=true'
            $env:MLGCS_NO_ONBOARDING = '1'
            $vp = Start-Process -FilePath $exe.FullName -PassThru `
                -RedirectStandardOutput (Join-Path $Out "$($r.tag)-app.out.log") -RedirectStandardError (Join-Path $Out "$($r.tag)-app.err.log")
            Start-Sleep -Seconds 40
            Shot "installed-$($r.tag).png"   # the test pattern (moving ball) shows when the stream is decoded
            Start-Sleep -Seconds 2
            Shot "installed-$($r.tag)-b.png"
            # moving picture: pixels of the video window (QGC's picture-in-picture, lower left of the map;
            # 37–55 % across, 61–75 % down at the default window size on this runner)
            # that differ between the two screenshots taken 2 s apart — the ball moves, a placeholder does not
            try {
                $b1 = [System.Drawing.Bitmap]::FromFile((Join-Path $Out "installed-$($r.tag).png"))
                $b2 = [System.Drawing.Bitmap]::FromFile((Join-Path $Out "installed-$($r.tag)-b.png"))
                $diff = 0
                for ($x = [int]($b1.Width * 0.37); $x -lt [int]($b1.Width * 0.55); $x += 3) { for ($y = [int]($b1.Height * 0.61); $y -lt [int]($b1.Height * 0.75); $y += 3) {
                    if ($b1.GetPixel($x, $y).ToArgb() -ne $b2.GetPixel($x, $y).ToArgb()) { $diff++ } } }
                $b1.Dispose(); $b2.Dispose()
                $notes += "$($r.tag): changed pixels in video area $diff"
                $results["$($r.key)_moving_picture"] = ($diff -gt 8)   # v1.3.1: the runner screen is 1024x768 now; the ball is small
            } catch { $notes += "$($r.tag): picture compare failed: $_" }
            Stop-Process -Id $vp.Id -Force -ErrorAction SilentlyContinue; Start-Sleep -Seconds 3
            Remove-Item Env:QT_FORCE_STDERR_LOGGING, Env:QT_LOGGING_RULES, Env:MLGCS_NO_ONBOARDING -ErrorAction SilentlyContinue
            $vlog = Get-Content (Join-Path $Out "$($r.tag)-app.err.log") -Raw -ErrorAction SilentlyContinue
            $results[$r.key] = [bool]($vlog -match 'Decoding started')
            $notes += "$($r.tag): stream errors $(([regex]::Matches([string]$vlog, 'Internal data stream error')).Count)"
        }
        Stop-Process -Id $src.Id -Force -ErrorAction SilentlyContinue
    } else {
        $notes += 'video test not run: no gst-launch-1.0 or no H.264 encoder on the runner'
    }
}

# ---- 3e. layout on Windows (v1.3.3): the same layout driver as the Linux layout check -------------
# (ML_LAYOUT_TEST=1: demo 1–4 vehicles × STANDARD/ADVANCED × 한/영, confirm, ACACT warning, resizing;
# every visible text checked for overlap / clipping). Display scale 100 % and 150 % (QT_SCALE_FACTOR,
# as Windows scaling does). Reported, not a gate: the runner is a server with a virtual display.
if ($exe) {
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    try { Set-DisplayResolution -Width 1920 -Height 1080 -Force -ErrorAction Stop; $notes += 'layout: display set to 1920x1080' }
    catch { $notes += "layout: display resolution unchanged ($([System.Windows.Forms.SystemInformation]::VirtualScreen.Width)x$([System.Windows.Forms.SystemInformation]::VirtualScreen.Height))" }
    foreach ($sc in @(@{ tag = 'layout-s100'; f = '1' }, @{ tag = 'layout-s150'; f = '1.5' })) {
        # the steps above stop the program by force; the next start would rightly show the
        # "did not end normally" notice over the screens being checked
        Remove-Item (Join-Path $env:APPDATA 'MobilityLab\MobilityLabGCS\Logs\running.json') -Force -ErrorAction SilentlyContinue
        $env:QT_FORCE_STDERR_LOGGING = '1'; $env:ML_LAYOUT_TEST = '1'; $env:MLGCS_NO_ONBOARDING = '1'; $env:QT_SCALE_FACTOR = $sc.f
        $err = Join-Path $Out "$($sc.tag)-app.err.log"
        $lp = Start-Process -FilePath $exe.FullName -PassThru -RedirectStandardOutput (Join-Path $Out "$($sc.tag)-app.out.log") -RedirectStandardError $err
        $seen = @{}; $deadline = (Get-Date).AddMinutes(11); $done = $false
        while ((Get-Date) -lt $deadline -and -not $lp.HasExited) {
            Start-Sleep -Milliseconds 700
            $txt = Get-Content $err -Raw -ErrorAction SilentlyContinue
            if (-not $txt) { continue }
            foreach ($m in [regex]::Matches($txt, 'MLTOUR shot (L_[0-9A-Za-z_]+)')) {
                $n = $m.Groups[1].Value
                if (-not $seen.ContainsKey($n)) { $seen[$n] = $true; Shot "$($sc.tag)-$n.png" }
            }
            if ($txt -match 'MLLAYOUT done') { $done = $true; break }
        }
        Stop-Process -Id $lp.Id -Force -ErrorAction SilentlyContinue; Start-Sleep -Seconds 3
        Remove-Item Env:QT_FORCE_STDERR_LOGGING, Env:ML_LAYOUT_TEST, Env:MLGCS_NO_ONBOARDING, Env:QT_SCALE_FACTOR -ErrorAction SilentlyContinue
        $txt = [string](Get-Content $err -Raw -ErrorAction SilentlyContinue)
        $probes = @([regex]::Matches($txt, 'MLLAYOUT probe (\{.*?\})(?= - |\r?\n|$)') | ForEach-Object { try { $_.Groups[1].Value | ConvertFrom-Json } catch { $null } } | Where-Object { $_ })
        $clean = @($probes | Where-Object { $_.nOverlaps -eq 0 -and $_.clipped.Count -eq 0 -and $_.offscreen.Count -eq 0 -and $_.panels.Count -eq 0 })
        ($txt -split "`n" | Where-Object { $_ -match 'MLLAYOUT|Binding loop|TypeError|ReferenceError' }) | Set-Content (Join-Path $Out "$($sc.tag).log") -Encoding utf8
        $size = if ($probes.Count) { "$($probes[0].w)x$($probes[0].h)" } else { '?' }
        $notes += "$($sc.tag): $($probes.Count) states probed (window $size), $($clean.Count) with no finding; finished: $done"
        $results["$($sc.tag -replace '-', '_')_ran"] = $done -and $probes.Count -ge 20
    }
}

# ---- 4. portable ------------------------------------------------------------------------
if ($exe) {
    $stage = Join-Path $env:RUNNER_TEMP 'portable\MobilityLabGCS'
    New-Item -ItemType Directory -Force -Path $stage | Out-Null
    Copy-Item -Path "$InstDir\*" -Destination $stage -Recurse -Force
    Get-ChildItem $stage -Filter '*Uninstall*.exe' | Remove-Item -Force
    Set-Content -Path (Join-Path $stage 'portable.txt') -Encoding UTF8 -Value @(
        'MobilityLab GCS portable',
        'This file makes the program keep its settings, logs and ACACT records in the data folder here.',
        'Run bin\MobilityLabGCS.exe. Nothing is written to the registry or the user profile.'
    )
    $zip = Join-Path $Dist 'MobilityLabGCS-portable-win64.zip'
    if (Test-Path $zip) { Remove-Item $zip }
    Compress-Archive -Path $stage -DestinationPath $zip -CompressionLevel Optimal
    $notes += ("portable zip {0:N0} MB" -f ((Get-Item $zip).Length / 1MB))
    $ptest = 'C:\ptest'
    Expand-Archive -Path $zip -DestinationPath $ptest -Force
    $pexe = "$ptest\MobilityLabGCS\bin\MobilityLabGCS.exe"
    $results.portable_boot = BootTest $pexe 'portable'
    $results.portable_gui_runs = GuiTest $pexe 'portable'
    $results.portable_settings_local = [bool](Get-ChildItem "$ptest\MobilityLabGCS\data" -Recurse -Filter '*.ini' -ErrorAction SilentlyContinue)
}

# ---- 5. uninstall ---------------------------------------------------------------------------
$un = Get-ChildItem -Path $InstDir -Filter '*Uninstall*.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($un) {
    Start-Process -FilePath $un.FullName -ArgumentList '/S' -Wait
    # the NSIS uninstaller copies itself to %TEMP% and returns at once: wait for it to finish
    for ($i = 0; $i -lt 60 -and (Test-Path "$InstDir\bin\MobilityLabGCS.exe"); $i++) { Start-Sleep -Seconds 2 }
    Start-Sleep -Seconds 3
    $results.uninstall_removes_files = -not (Test-Path "$InstDir\bin\MobilityLabGCS.exe")
    $results.uninstall_removes_shortcuts = -not (Get-ChildItem -Path "$env:PUBLIC\Desktop" -Filter 'MobilityLab*.lnk' -ErrorAction SilentlyContinue)
    $results.uninstall_removes_start_menu = -not (Get-ChildItem -Path "$env:ProgramData\Microsoft\Windows\Start Menu\Programs" -Recurse -Filter 'MobilityLab*.lnk' -ErrorAction SilentlyContinue)
    $results.start_menu_intact = (Get-ChildItem -Path "$env:ProgramData\Microsoft\Windows\Start Menu\Programs" -Recurse -Filter '*.lnk' -ErrorAction SilentlyContinue).Count -gt 0   # nothing else removed
    $results.uninstall_removes_registry = -not (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*' -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like 'MobilityLab*' })
} else {
    $results.uninstall_removes_files = $false
    $notes += 'uninstaller not found'
}

$os = Get-CimInstance Win32_OperatingSystem
$summary = [ordered]@{ os = "$($os.Caption) $($os.Version)"; checks = $results; notes = $notes }
$summary | ConvertTo-Json -Depth 4 | Set-Content -Path (Join-Path $Out 'results.json') -Encoding UTF8
$summary | ConvertTo-Json -Depth 4
$soft = @('portable_settings_local', 'video_udp_h264_decoding', 'video_udp_h264_decoding_software', 'video_udp_h264_decoding_moving_picture', 'video_udp_h264_decoding_software_moving_picture')   # reported, does not fail the job (QSettings may not flush when killed)
$failed = @($results.GetEnumerator() | Where-Object { -not $_.Value -and $soft -notcontains $_.Name })
if ($failed.Count -gt 0) {
    Write-Host "::error::Windows package test failed: $($failed.Name -join ', ')"
    exit 1
}
