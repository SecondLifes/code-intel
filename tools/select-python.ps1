<#
.SYNOPSIS
    Code-Intel'in desteklediği sistem Python'unu bulur — install.ps1,
    start-system.ps1 ve uninstall.ps1'in ortak seçicisi (dot-source edilir).

.DESCRIPTION
    Eskiden üç betik de PATH'teki İLK 'python'u alıp sürümünü kontrol ediyordu.
    Windows sistem (Machine) PATH'ini kullanıcı PATH'inden ÖNCE okur; makinede
    desteklenmeyen bir Python (ör. sistem genelinde kurulmuş 3.15 RC) PATH'te
    öndeyse, desteklenen 3.14 kurulu olsa bile kurulum duruyordu.

    Arama sırası — desteklenen ilk eşleşme kazanır:
      1. CODEINTEL_PYTHON ortam değişkeni — açık seçim. Desteklenmiyorsa ya da
         çalışmıyorsa sessizce başka adaya geçilmez, HATA verilir.
      2. Python Launcher (py.exe): py -3.14, py -3.13, py -3.12 — en yenisi önce.
      3. PATH'teki her python.exe, PATH sırasıyla (Microsoft Store takma adı
         olan WindowsApps\python.exe atlanır; kurulu değilse Store'u açar).

    Dönen yol, launcher değil yorumlayıcının kendi sys.executable'ıdır —
    Start-Process ve 'pip' çağrıları doğrudan o exe ile yapılır.
#>

# En yeni önce: launcher aramasında öncelik sırası da budur.
$script:CodeIntelSupportedPyMinors = @(14, 13, 12)
$script:CodeIntelPythonCandidates = New-Object System.Collections.Generic.List[string]

function Get-CodeIntelPythonInfo {
    # Yorumlayıcıyı çalıştırıp "3.14|C:\...\python.exe" okur; çalışmazsa $null.
    param([string]$Exe, [string[]]$PrefixArgs = @())
    try {
        $out = & $Exe @PrefixArgs -c "import sys; print('%d.%d|%s' % (sys.version_info[0], sys.version_info[1], sys.executable))" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $out) { return $null }
        $ver, $path = (($out | Select-Object -First 1) -split '\|', 2)
        if (-not $path) { return $null }
        return [pscustomobject]@{ Version = $ver.Trim(); Path = $path.Trim() }
    } catch {
        return $null
    }
}

function Test-CodeIntelPythonVersion {
    param([string]$Version)
    $p = $Version -split '\.'
    return ($p.Count -eq 2) -and ($p[0] -eq '3') -and
           ($script:CodeIntelSupportedPyMinors -contains [int]$p[1])
}

function Find-SupportedPython {
    # Döner: [pscustomobject]@{ Path; Version; Source } — desteklenen yoksa $null.
    # Bakılan her yorumlayıcı $script:CodeIntelPythonCandidates'e yazılır
    # (hata mesajında kullanıcıya ne bulunduğunu göstermek için).
    $script:CodeIntelPythonCandidates.Clear()

    if ($env:CODEINTEL_PYTHON) {
        $info = Get-CodeIntelPythonInfo $env:CODEINTEL_PYTHON
        if (-not $info) {
            throw "CODEINTEL_PYTHON ile verilen yorumlayıcı çalıştırılamadı: $env:CODEINTEL_PYTHON"
        }
        if (-not (Test-CodeIntelPythonVersion $info.Version)) {
            throw "CODEINTEL_PYTHON desteklenmeyen bir sürüme işaret ediyor: $($info.Version) ($($info.Path)) — 3.12, 3.13 ya da 3.14 gerekir."
        }
        return [pscustomobject]@{ Path = $info.Path; Version = $info.Version; Source = 'CODEINTEL_PYTHON' }
    }

    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) {
        foreach ($minor in $script:CodeIntelSupportedPyMinors) {
            $info = Get-CodeIntelPythonInfo $launcher.Source @("-3.$minor")
            if ($info) {
                $script:CodeIntelPythonCandidates.Add("$($info.Version)  $($info.Path)  (py -3.$minor)")
                if (Test-CodeIntelPythonVersion $info.Version) {
                    return [pscustomobject]@{ Path = $info.Path; Version = $info.Version; Source = "py -3.$minor" }
                }
            }
        }
    }

    foreach ($cmd in @(Get-Command python -All -CommandType Application -ErrorAction SilentlyContinue)) {
        if ($cmd.Source -like '*\WindowsApps\*') { continue }
        $info = Get-CodeIntelPythonInfo $cmd.Source
        if (-not $info) { continue }
        $script:CodeIntelPythonCandidates.Add("$($info.Version)  $($info.Path)  (PATH)")
        if (Test-CodeIntelPythonVersion $info.Version) {
            return [pscustomobject]@{ Path = $info.Path; Version = $info.Version; Source = 'PATH' }
        }
    }

    return $null
}

function Get-UnsupportedPythonMessage {
    # Find-SupportedPython $null döndüğünde gösterilecek ortak hata metni.
    $found = if ($script:CodeIntelPythonCandidates.Count) {
        ($script:CodeIntelPythonCandidates | ForEach-Object { "  - $_" }) -join "`n"
    } else {
        "  (hiç Python bulunamadı)"
    }
    return @"
Desteklenen bir Python bulunamadı. Bulunanlar:
$found

Code-Intel'in pinlenmiş bağımlılıkları yalnızca Python 3.12, 3.13 ve 3.14 için
önceden derlenmiş (wheel) Windows paketi sunuyor. 3.15'te onnxruntime (hem CPU
hem GPU sürümü) için hiç wheel yok, py-rust-stemmers ve tree-sitter için de
yok; kaynaktan derleme Rust ve C/C++ derleyici gerektiriyor ve onnxruntime için
pratik değil.

Çözüm: Python 3.14'ü kurun -> https://www.python.org/downloads/windows/
PATH sırası önemli değil — bu betik kurulu 3.14'ü Python Launcher (py.exe)
üzerinden de bulur. Belirli bir yorumlayıcıyı zorlamak için:
  `$env:CODEINTEL_PYTHON = 'C:\...\python.exe'
"@
}
