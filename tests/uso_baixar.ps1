# O que o Windows e o antivírus fazem com o CaixaAJ.exe baixado da internet.
param([string]$exe)
$ErrorActionPreference = "Continue"
New-Item -ItemType Directory -Force prints, C:\Baixados | Out-Null
$alvo = "C:\Baixados\CaixaAJ.exe"
# as máquinas do GitHub vêm com o antivírus afrouxado: volta ao padrão de um Windows comum
foreach ($p in (Get-MpPreference).ExclusionPath) { Remove-MpPreference -ExclusionPath $p }
Set-MpPreference -DisableRealtimeMonitoring $false -MAPSReporting Advanced -SubmitSamplesConsent NeverSend -PUAProtection Enabled
Get-Service WinDefend, WdNisSvc | Format-Table Name, Status, StartType
foreach ($i in 1..8) {
  Start-Service WinDefend -ErrorAction SilentlyContinue
  Update-MpSignature
  $s = Get-MpComputerStatus
  if ($s.RealTimeProtectionEnabled) { break }
  Set-MpPreference -DisableRealtimeMonitoring $false
  Start-Sleep 15
}
"Defender: tempo real=$($s.RealTimeProtectionEnabled) assinaturas=$($s.AntivirusSignatureVersion) de $($s.AntivirusSignatureLastUpdated)"
$k = "HKLM:\SOFTWARE\Policies\Microsoft\Windows\System"
New-Item -Force $k | Out-Null
Set-ItemProperty $k EnableSmartScreen 1 -Type DWord
Set-ItemProperty $k ShellSmartScreenLevel Warn
Copy-Item $exe $alvo
"Assinatura: $((Get-AuthenticodeSignature $alvo).Status)  tamanho: $((Get-Item $alvo).Length)  SHA-256: $((Get-FileHash $alvo).Hash)"
& "$env:ProgramFiles\Windows Defender\MpCmdRun.exe" -Scan -ScanType 3 -File $alvo -DisableRemediation
"Resultado do antivírus (0 = nada encontrado): $LASTEXITCODE"
"Deteccoes: $((Get-MpThreatDetection | Measure-Object).Count)"
# a mesma marca que o navegador põe no que vem da internet
Set-Content -Path $alvo -Stream Zone.Identifier -Value "[ZoneTransfer]`r`nZoneId=3`r`nHostUrl=https://github.com/"
python tests/uso_baixar.py $alvo
"Deteccoes depois de abrir: $((Get-MpThreatDetection | Measure-Object).Count)"
exit 0
