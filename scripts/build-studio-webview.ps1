# Compile the optional Studio preview host with the .NET Framework compiler.
# No runtime installer. The Evergreen WebView2 Runtime must already be installed.
param([string]$SdkDirectory="",[string]$Python="python")
$ErrorActionPreference="Stop"
$root=(Get-Item -LiteralPath (Join-Path $PSScriptRoot "..")).FullName
& $Python (Join-Path $root "scripts/generate-studio-icons.py")
if($LASTEXITCODE -ne 0){throw "Studio icon data generation failed"}
$brandIcon=Join-Path $root "build/DeskPanelStudio.ico"
Push-Location -LiteralPath $root
try {
 & $Python -m deskpanel.studio.branding --output $brandIcon --png (Join-Path $root "studio_webview/assets/brand.png")
 if($LASTEXITCODE -ne 0){throw "Launcher artwork generation failed"}
} finally { Pop-Location }
$version="1.0.3537.50"
if(-not $SdkDirectory){
 $SdkDirectory=Join-Path $root "build/webview2-sdk-$version"
 if(-not (Test-Path -LiteralPath (Join-Path $SdkDirectory "lib/net462/Microsoft.Web.WebView2.Core.dll"))){
  $zip=Join-Path $root "build/webview2-sdk-$version.zip"
  New-Item -ItemType Directory -Path (Join-Path $root "build") -Force|Out-Null
  Invoke-WebRequest -UseBasicParsing -Uri "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$version/microsoft.web.webview2.$version.nupkg" -OutFile $zip
  Expand-Archive -LiteralPath $zip -DestinationPath $SdkDirectory -Force
 }
}
$bin=Join-Path $root "build/studio"
New-Item -ItemType Directory -Path $bin -Force|Out-Null
$core=Join-Path $SdkDirectory "lib/net462/Microsoft.Web.WebView2.Core.dll"
$forms=Join-Path $SdkDirectory "lib/net462/Microsoft.Web.WebView2.WinForms.dll"
$loader=Join-Path $SdkDirectory "runtimes/win-x64/native/WebView2Loader.dll"
Copy-Item -LiteralPath $core,$forms,$loader -Destination $bin
Copy-Item -LiteralPath (Join-Path $SdkDirectory "LICENSE.txt"),(Join-Path $SdkDirectory "NOTICE.txt") -Destination $bin
$csc="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& $csc /nologo /target:winexe /platform:x64 /win32icon:"$brandIcon" /out:"$bin/DeskPanelStudioHost.exe" /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Web.Extensions.dll /reference:"$bin/Microsoft.Web.WebView2.Core.dll" /reference:"$bin/Microsoft.Web.WebView2.WinForms.dll" (Join-Path $root "studio_webview/StudioHost.cs")
if($LASTEXITCODE -ne 0){throw "Studio host compile failed"}
Get-ChildItem -LiteralPath $bin|Select-Object Name,Length
