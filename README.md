# DeskPanel

안 쓰는 안드로이드폰이나 태블릿을 가로로 세워 두세요. **픽셀 펫이 PC의 부하와 온도에 반응하고**, 같은 화면에서 시계나 PC 상태를 보거나 손끝으로 PC를 조작할 수 있습니다.

**공개 베타 v0.5.0-beta.65** · [Windows Studio 다운로드][exe] · [Android 앱 다운로드][apk] · [릴리스 및 체크섬][release]

## 처음 연결하기

준비물: Windows 10/11 x64 PC, Android 8.0 이상 기기, 서로 통신할 수 있는 개인 네트워크. 처음에는 같은 공유기에 연결하는 방법이 가장 간단합니다. PC는 유선 LAN이어도 됩니다.

1. **PC:** [DeskPanelStudio.exe][exe]를 현재 사용자가 쓸 수 있는 폴더에 저장하고 실행하세요. Python이나 별도의 센서 프로그램은 설치하지 않아도 됩니다.
2. **Android:** 같은 버전의 [DeskPanel.apk][apk]를 설치하세요. 설치 출처 허용이 필요하면 해당 브라우저나 파일 관리자에만 잠시 허용하고 설치 후 끄세요.
3. **페어링:** PC Studio의 **연결 기기 / QR → 앱 연결**에서 LAN 주소를 선택하세요. Android의 **PC 연결 설정 → QR 스캔**으로 읽으세요. **LIVE**가 뜨면 모니터링이 시작됩니다.

앱 없이 보려면 PC에서 **브라우저 연결**을 선택하고 기기 카메라로 새 QR을 여세요. 앱과 브라우저는 따로 페어링합니다. 현재 iPhone 전용 앱은 없으며 iOS Safari 호환성은 실기기에서 확인하지 않았습니다.

## 어떤 화면으로 쓸까요?

| 모드 | 이렇게 쓰세요 |
| --- | --- |
| **펫** | 픽셀 펫 옆에 시계와 PC 상태를 표시합니다. PC가 꺼져도 Android 앱의 펫과 시계는 남습니다. |
| **하이브리드** | 3×3 버튼 옆에 시계·PC 상태·터치패드 중 원하는 위젯만 둡니다. **버튼 편집 · 프로필 → 하이브리드 → 위젯 설정**에서 표시 여부, 순서와 폭을 정하세요. |
| **컨트롤** | 5×3 버튼에 프로그램 실행, 단축키, 미디어 제어 등을 배치합니다. |

**PC 제어는 선택 사항입니다.** 모니터링만 하면 권한을 줄 필요가 없습니다. 버튼이나 터치패드를 쓰려면 PC Studio의 **PC 제어 권한**에서 해당 기기를 승인하세요. 편집한 배치는 **저장 및 동기화** 후 기기에 적용됩니다. 현재는 무료 공개 베타이며 PRO 테스트 기능에 결제가 필요하지 않습니다.

## 연결이 안 될 때

- **QR이 만료됐나요?** 코드는 5분 동안 한 번만 쓸 수 있습니다. PC에서 새 코드를 발급하거나 Android에 PC 주소와 코드를 직접 입력하세요.
- **LIVE인데 조작이 안 되나요?** 양쪽 버전을 맞추고 Studio에서 해당 기기의 제어 승인 상태를 확인하세요. 앱의 연결 오류와 권한 요청은 다른 상태입니다.
- **온도만 비었나요?** 연결 실패가 아닙니다. 센서·드라이버에 따라 일부 값은 `—`로 표시됩니다. [센서 설정과 문제 해결](docs/usage.md)을 확인하세요.

**안전하게 사용하기:** 개인 LAN이나 신뢰하는 Tailscale 기기끼리만 연결하세요. 로컬 HTTP는 암호화되지 않습니다. 인터넷에 TCP 8765를 공개하거나 방화벽 전체를 끄지 마세요. Windows EXE는 Authenticode 서명이 없으므로 공식 [릴리스 및 SHA-256 체크섬][release]을 확인하세요. QR·접속 코드·토큰은 공유하지 마세요.

[사용 가이드 및 문제 해결](docs/usage.md) · [버전별 변경 이력](CHANGELOG.md) · [개발 및 빌드](docs/development.md) · [문제 신고](https://github.com/mojjong/deskpanel/issues)

[exe]: https://github.com/mojjong/deskpanel/releases/download/v0.5.0-beta.65/DeskPanelStudio.exe
[apk]: https://github.com/mojjong/deskpanel/releases/download/v0.5.0-beta.65/DeskPanel.apk
[release]: https://github.com/mojjong/deskpanel/releases/tag/v0.5.0-beta.65
