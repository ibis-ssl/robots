param(
    [switch]$WithProcessor,
    [switch]$Install,
    [string]$WslNdk,
    [string]$Sdk = $env:ANDROID_HOME,
    [string]$BuildTools = "36.0.0"
)
$ErrorActionPreference = "Stop"
function Check-BuildStep {
    if ($LASTEXITCODE) { throw "Build step failed (exit $LASTEXITCODE)" }
}

if (!$Sdk) { $Sdk = "$env:LOCALAPPDATA\Android\Sdk" }
$tools = "$Sdk\build-tools\$BuildTools"
$jar = "$Sdk\platforms\android-28\android.jar"
$key = "$HOME\.android\debug.keystore"
if (!(Test-Path $jar) -or !(Test-Path "$tools\d8.bat")) {
    throw "Install Android SDK Platform 28 and Build Tools $BuildTools or set -Sdk / -BuildTools."
}

Push-Location $PSScriptRoot
try {
    $out = (New-Item -ItemType Directory -Force build/android).FullName
    $files = @("classes.dex")
    $name = "MobileVision"
    if ($WithProcessor) {
        $name = "MobileVision-VP"
        wsl --exec sh src/native/build.sh $WslNdk
        Check-BuildStep
        $files += "lib/arm64-v8a/libhomevp.so"
        Copy-Item src/native/LICENSE-processor.md "$out/LICENSE-processor.md"
        $files += "LICENSE-processor.md"
    }
    # Test classes compile separately in a temporary directory.
    $classes = (New-Item -ItemType Directory -Path "$out/classes" -Force).FullName
    $sources = (Get-ChildItem src/android/*.java).FullName
    javac --release 8 -encoding UTF-8 -cp $jar -d $classes $sources
    Check-BuildStep
    & "$tools\d8.bat" --lib $jar --min-api 28 --output $out (Get-ChildItem "$classes/local/ssl/home" -Filter *.class).FullName
    Check-BuildStep
    & "$tools\aapt.exe" package -f -M src/android/AndroidManifest.xml -I $jar -F "$out/raw.apk"
    Check-BuildStep
    if (!(Test-Path $key)) {
        New-Item -ItemType Directory -Force "$HOME\.android" | Out-Null
        keytool -genkeypair -keystore $key -storepass android -keypass android -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Android Debug,O=Android,C=US"
        Check-BuildStep
    }
    Set-Location $out
    & "$tools\aapt.exe" add raw.apk $files
    Check-BuildStep
    & "$tools\zipalign.exe" -f 4 raw.apk aligned.apk
    Check-BuildStep
    & "$tools\apksigner.bat" sign --ks $key --ks-pass pass:android --out "$name.apk" aligned.apk
    Check-BuildStep
    & "$tools\apksigner.bat" verify "$name.apk"
    Check-BuildStep
    Write-Host "$out\$name.apk"
    if ($Install) {
        # Replacing an APK during high-speed capture can crash the Pixel camera provider.
        $adb = "$Sdk\platform-tools\adb.exe"
        $activities = & $adb shell dumpsys activity activities
        Check-BuildStep
        $camera = & $adb shell dumpsys media.camera
        Check-BuildStep
        if (($activities -match 'ResumedActivity.*local[.]ssl[.]home/') -or
            ($camera -match 'Client Package Name: local[.]ssl[.]home(?:,|$)')) {
            throw "Close MobileVision and wait for the camera to stop before installing the APK."
        }
        & $adb install -r -g "$name.apk"
        Check-BuildStep
    }
} finally {
    Pop-Location
}
