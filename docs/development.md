# DeskPanel 개발 및 빌드

[빠른 시작](../README.md) · [사용 가이드](usage.md) · [변경 이력](../CHANGELOG.md)

## 구조 및 소스 실행

| 경로 | 역할 |
| --- | --- |
| `deskpanel_agent.py` | 기존 소스 실행 및 Windows EXE 패키징 진입점 |
| `deskpanel/agent.py` | PC 서버 시작, 페어링, 측정·제어 연결 |
| `deskpanel/studio/`, `studio_webview/` | PC 편집기, 기본 WebView2 화면과 Windows 호스트 |
| `deskpanel/control/`, `deskpanel/config/` | 기기별 승인·등록 동작과 레이아웃·프로필 |
| `deskpanel/network/`, `deskpanel/monitoring/`, `deskpanel/windows/` | 연결 경로, 하드웨어 수집, Windows 통합 |
| `index.html`, `android/` | 브라우저와 Android가 공유하는 화면, Kotlin WebView 앱 |
| `sensor/` | Windows 센서 헬퍼 및 라이선스 |
| `scripts/`, `tests/`, `.github/workflows/` | 빌드 도구, 기능 검증, 플랫폼별 CI |

로컬 통신은 TCP 8765의 HTTP JSON 폴링이며 POST `/api/v1/pair`와 인증 GET `/api/v1/metrics`를 사용합니다. CPU/RAM 기본 샘플링 1초, GPU 조회 4초(실패 시 15초). 네트워크 서버는 일반 권한으로 유지합니다.

Python 3.12에서 소스 서버를 로컬 콘솔로 시험합니다. 설치된 Studio와 데이터·포트를 공유하지 않도록 다음 예시는 별도 테스트 폴더와 루프백 주소를 사용합니다.

```powershell
py -3.12 -m pip install psutil==7.2.2 qrcode==8.2 pillow==11.3.0 cryptography==45.0.7
py -3.12 deskpanel_agent.py --bind 127.0.0.1 --port 18765 --data-dir "$env:TEMP\DeskPanelDev" --no-gpu --no-cpu-temp
```

테스트:

```powershell
py -3.12 tests/smoke_test.py
```

`--qr-ip`는 실제 PC 주소를 지정합니다. `--no-auth` 및 `--legacy-token`은 개발·호환성 테스트 전용이며 일반 사용자에게 권장하지 않습니다. 브라우저 `?pro=0`으로 무료 모드를 테스트할 수 있습니다.

## Windows / Android 빌드 및 배포

**Windows:** Python 3.12 x64, .NET 8 SDK 및 .NET Framework 4.7.2 빌드 대상이 필요합니다. 현재 정식 베타 빌드는 [build-windows.yml](../.github/workflows/build-windows.yml)을 기준으로 하며, .NET Framework 및 .NET 8 센서 helper 빌드, 라이선스 수집, 파일 해시 고정, GUI용 PyInstaller `--onefile --windowed` 패키징과 테스트를 수행합니다. Windows만 빌드하려면 GitHub Actions에서 **Build Windows**를 수동 실행하세요. 결과물은 `dist/DeskPanelStudio.exe`입니다.

**Android:** JDK 17, Android SDK 35, Gradle 8.9. Android Studio에서 `android/`를 열거나 아래 명령을 실행하세요. 루트 HTML은 빌드 시 자동 복사됩니다.

```bash
cd android
gradle :app:testDebugUnitTest :app:assembleDebug
```

APK: `android/app/build/outputs/apk/debug/app-debug.apk`.

[Studio 렌더러 검증](studio-webview2-preview.md) · [Windows 화면 전환 확인](studio-flicker-check.md)

**릴리스:** [Build Android & Windows](../.github/workflows/build-android.yml)가 main 및 버전 태그에서 두 플랫폼과 레이아웃/재연결 테스트를 검증한 뒤 Pre-release에 EXE, APK, 체크섬 및 서명된 업데이트 메타데이터를 게시합니다. 기존 버전 릴리스는 덮어쓰지 않습니다.

**관리자 서명 설정:** `scripts/setup-android-signing.ps1`으로 소유자 키를 생성/재사용하고 Actions Secrets 및 공개 인증서 지문을 설정하세요. 키와 암호는 Git에 저장하지 말고 안전하게 별도 백업하세요. 서명 정보가 없거나 지문이 다르면 공개 배포가 중단되며, 로컬 debug APK는 배포 APK와 서명이 다릅니다. 새 공개 버전마다 Android versionCode를 증가시킵니다. Play Store 출시 시 자체 APK 업데이트 및 설치 권한을 제거하고 Play 업데이트 정책에 맞춰야 합니다.

## 고급 진단 및 저장소 초기화

Windows 관리 화면의 **진단 로그**에서 최근 기록을 확인할 수 있습니다. CMD 대신 GUI로 빌드되므로 PowerShell에서 파일로 센서 진단을 받으려면 다음 명령을 실행합니다.

```powershell
Start-Process .\DeskPanelStudio.exe -ArgumentList '--sensor-self-test --diagnostic-output sensor-test.txt' -Wait
Get-Content .\sensor-test.txt
```

센서 진단은 두 런타임, PawnIO 버전, CPU 모델과 실제 센서값을 출력합니다. 필요한 경우 동일 관리자 계정의 관리자 PowerShell에서도 비교해 보세요. 일반 권한의 직접 자가 진단 결과가 unavailable이더라도 별도 권한 수집 작업이 정상이라면 앱 온도는 표시될 수 있습니다.

GPU 및 CPU 온도 조회를 제외한 네트워크 비교 테스트는 기존 Agent를 종료한 뒤 실행합니다.

```powershell
.\DeskPanelStudio.exe --console --no-gpu --no-cpu-temp
```

모든 등록 기기를 해제하려면 Agent를 종료하고 실행합니다.

```powershell
Start-Process .\DeskPanelStudio.exe -ArgumentList '--revoke-devices' -Wait
```

일반 GUI 로그에는 페어링 코드를 기록하지 않습니다. 명시적으로 진단 파일을 지정한 서버 실행 로그에는 접속 코드가 포함될 수 있으므로 외부에 공유하지 마세요.
