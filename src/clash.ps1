param(
  [Parameter(Mandatory=$true)][ValidateSet("GET","PUT")][string]$Method,
  [Parameter(Mandatory=$true)][string]$Path,
  [string]$Body = ""
)
$pipe = 'verge-mihomo-sidecar-release-5641ec6f6579d2516d9c1428c6fafc6eca24c74592742f1b6bcaebe8e6605a7e'
$bytes = [Text.Encoding]::UTF8.GetBytes($Body)
$sb = New-Object Text.StringBuilder
[void]$sb.Append("$Method $Path HTTP/1.1`r`n")
[void]$sb.Append("Host: localhost`r`n")
[void]$sb.Append("Authorization: Bearer set-your-secret`r`n")
[void]$sb.Append("Content-Type: application/json`r`n")
[void]$sb.Append("Content-Length: $($bytes.Length)`r`n")
[void]$sb.Append("Connection: close`r`n`r`n")
$head = [Text.Encoding]::UTF8.GetBytes($sb.ToString())
$c = New-Object System.IO.Pipes.NamedPipeClientStream('.', $pipe, [System.IO.Pipes.PipeDirection]::InOut)
$c.Connect(4000)
try {
  $c.Write($head, 0, $head.Length)
  if ($bytes.Length -gt 0) { $c.Write($bytes, 0, $bytes.Length) }
  $ms = New-Object System.IO.MemoryStream
  $buf = New-Object byte[] 65536
  while (($n = $c.Read($buf, 0, $buf.Length)) -gt 0) { $ms.Write($buf, 0, $n) }
  $raw = $ms.ToArray()
  # split headers
  $sep = [Text.Encoding]::ASCII.GetBytes("`r`n`r`n")
  $pos = -1
  for ($i = 0; $i -le $raw.Length - 4; $i++) {
    if ($raw[$i] -eq $sep[0] -and $raw[$i+1] -eq $sep[1] -and $raw[$i+2] -eq $sep[2] -and $raw[$i+3] -eq $sep[3]) { $pos = $i; break }
  }
  $headerText = [Text.Encoding]::ASCII.GetString($raw, 0, $pos)
  $status = ($headerText -split "`r`n")[0]
  $chunked = $headerText -match "(?im)^Transfer-Encoding:\s*chunked"
  $bodyStart = $pos + 4
  if ($chunked) {
    $out = New-Object System.IO.MemoryStream
    $p = $bodyStart
    while ($p -lt $raw.Length) {
      $lineEnd = $p
      while ($lineEnd -lt $raw.Length - 1 -and -not ($raw[$lineEnd] -eq 13 -and $raw[$lineEnd+1] -eq 10)) { $lineEnd++ }
      $sizeLine = [Text.Encoding]::ASCII.GetString($raw, $p, $lineEnd - $p).Trim()
      if ($sizeLine -eq "") { break }
      $size = [Convert]::ToInt32(($sizeLine -split ";")[0], 16)
      $p = $lineEnd + 2
      if ($size -eq 0) { break }
      $out.Write($raw, $p, $size)
      $p = $p + $size + 2
    }
    $payload = $out.ToArray()
  } else {
    $payload = New-Object byte[] ($raw.Length - $bodyStart)
    [Array]::Copy($raw, $bodyStart, $payload, 0, $payload.Length)
  }
  if ($status -notmatch "200|204") { Write-Error "$status $([Text.Encoding]::UTF8.GetString($payload))" }
  [Console]::Out.Write([Text.Encoding]::UTF8.GetString($payload))
} finally { $c.Dispose() }
