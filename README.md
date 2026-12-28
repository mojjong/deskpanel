# DeskPanel

**서랍 속 안드로이드 공기기를 PC 모니터링 및 제어 패널로.**

Windows PC의 CPU·GPU·RAM 사용률과 온도를 스마트폰으로 확인하고, 프로그램 실행·단축키·전원 제어를 수행하세요. 펫, 하이브리드, 컨트롤 화면과 USB/Wi-Fi/Tailscale 연결을 지원합니다.

[![Open Beta](https://img.shields.io/badge/Open_Beta-v0.5.0--beta.34-278c7b)](https://github.com/mojjong/deskpanel/releases/tag/v0.5.0-beta.34)
[![Windows](https://img.shields.io/badge/Windows-10%20%2F%2011%20x64-0078D4)](https://github.com/mojjong/deskpanel/releases)
[![Android](https://img.shields.io/badge/Android-8.0%2B-3DDC84)](https://github.com/mojjong/deskpanel/releases)

## 다운로드

현재 공개 베타: **v0.5.0-beta.34**

| 플랫폼 | 다운로드 | 요구 사항 |
| --- | --- | --- |
| Windows | [DeskPanelStudio.exe](https://github.com/mojjong/deskpanel/releases/download/v0.5.0-beta.34/DeskPanelStudio.exe) | Windows 10/11 x64 · 별도 Python 설치 불필요 |
| Android | [DeskPanel.apk](https://github.com/mojjong/deskpanel/releases/download/v0.5.0-beta.34/DeskPanel.apk) | Android 8.0(API 26) 이상 |
| 브라우저 | PC 관리 화면에서 브라우저 연결 QR 선택 | 설치 없이 사용 가능 |

[전체 릴리스 및 SHA-256 체크섬](https://github.com/mojjong/deskpanel/releases) · [버그 신고 및 기능 제안](https://github.com/mojjong/deskpanel/issues)

> 현재 무료 공개 베타이며, PRO 테스트 기능은 기본 활성화되어 있습니다. 결제 기능은 포함하지 않습니다.

## beta.34 · 웹사이트 바로 열기

- PC Studio → 버튼 편집 → 웹사이트 등록: 이름, HTTP/HTTPS 주소, 브라우저, 새 탭/새 창을 선택하고 저장 및 동기화하세요.
- 설치된 Chrome / Edge / 네이버 웨일 / Firefox / Brave / Vivaldi 및 기본 브라우저를 지원합니다. 기본 브라우저가 지원 목록 밖이면 새 탭 동작은 OS 설정을 따르며 새 창은 브라우저를 직접 지정해야 합니다.
- 파비콘은 공개 사이트에서 직접 조회해 PNG로 저장합니다. SVG 전용·접근 제한·사설 주소 등은 기본 아이콘을 사용합니다. 실패 시 아이콘 일괄 적용으로 재시도할 수 있습니다.
- 웹사이트 동작은 프로필에 함께 백업됩니다. 등록한 주소·브라우저·열기 방식은 앱 제어 요청에서 수정할 수 없으며 승인 기기만 실행할 수 있습니다.

## beta.33 · 전원 확인 팝업 개선

- 종료·재시작 확인 팝업의 왼쪽 실행 / 오른쪽 취소 버튼을 동일한 크기로 표시합니다. 기본 키보드 포커스는 안전을 위해 취소에 유지합니다.

## beta.32 · 쉬운 상태 표시와 새 버전 안내

- 내부 기기 ID·설정 revision은 일반 화면에서 숨기고 진단 메뉴에 유지합니다.
- PC 및 앱은 실제 다운로드 가능한 새 버전이 있을 때 현재 버전 옆에 표시합니다. PC 자동 업데이트를 꺼도 버전 확인은 유지됩니다.
- 업데이트 검증(서명, 해시, 패키지 ID)과 기존 페어링/프로필은 그대로 유지합니다.

## beta.31 · 통합 프로필 백업 및 이전 PC 설정 복구

- PC Studio의 백업은 선택한 프로필의 버튼 배치·참조하는 프로그램/단축키 정의·자동/수동 아이콘을 함께 저장합니다. 기존 JSON(배치만 포함)도 계속 복원할 수 있습니다.
- 이전 `%APPDATA%\DeskPetAgent`의 로컬 등록 동작을 새 설정에 병합합니다. 새 기기 권한과 새 설정을 덮어쓰지 않으며, 옛 기기의 레이아웃은 `%APPDATA%\DeskPanelStudio\legacy-profiles`에 통합 백업으로 보관합니다. **복원**에서 파일을 선택하고 저장 및 동기화하세요. 이전 파일은 삭제하지 않습니다.
- 다른 PC에서 가져온 프로필은 로컬 실행 경로, 단축키, 옵션을 재검증하고 새 동작을 추가하기 전 확인합니다. ID 충돌은 별도 ID에 매핑하며, 누락된 프로그램은 경고하고 자동 실행하지 않습니다.
- 백업은 실행 경로 등 개인 환경 정보가 포함되므로 공개 공유하지 마세요. 기기 제어 권한, 페어링 토큰은 백업/이전하지 않습니다.
- 날씨는 최초 설정 버튼과 네트워크/HTTP 오류 안내를 표시하고, 요청 제한을 지키며 실패 시 자동 재시도합니다. 위치는 사용자가 선택할 때만 요청합니다.

## beta.30 · DeskPanel 브랜드 통일

- 저장소: `mojjong/deskpanel` · PC: `DeskPanelStudio.exe` · Android: `DeskPanel.apk` / `com.mojjong.deskpanel`.
- **beta.29 이하에서 처음 이전할 때:** 기존 PC Studio에서 자동 실행을 OFF로 바꾸고 종료한 뒤 새 EXE를 실행하세요. 필요한 GIF 원본 파일을 보관하고 기존 PC Studio에서 버튼 프로필을 JSON으로 백업한 뒤 새 앱을 설치해 QR로 다시 페어링하세요. Android 패키지가 달라 기존 앱과 새 앱은 별개이며, 설정은 자동 승계되지 않습니다. 기존 PC 데이터도 별도 폴더에 남습니다.
- 신규 자동 업데이트는 DeskPanel 이름과 저장소를 사용하며, 기존 릴리스 파일은 변경하지 않습니다. 기존 서명키 및 이미 승인된 CPU 센서 브리지의 보호된 내부 식별자는 유지합니다.
- USB 방화벽은 기존 설정을 유지합니다. Windows에서 새 EXE가 차단되는 경우 USB 연결 후 전용 방화벽 설정을 실행하세요.

## beta.29 · USB 연결 분류 및 방화벽 설정

- Windows의 네트워크 어댑터 조회 출력은 UTF-8로 고정하고, 한글 별칭 대신 IPv4 주소로 장치 설명 및 게이트웨이를 매칭합니다. RNDIS USB 테더링을 Wi-Fi로 잘못 표시하던 문제를 개선합니다.
- PC Studio 대시보드의 **USB 방화벽 설정** (QR 창/트레이에도 제공)을 눌러 UAC를 승인하면 현재 켜진 RNDIS/Android/CDC-NCM 테더링 인터페이스에 한해 TCP 서버 포트의 인바운드 연결을 Public/Private 로컬 서브넷으로 제한해 허용합니다. 기존 일반 방화벽 규칙 및 인터넷 기본 경로는 수정하지 않으며, 버튼을 다시 눌러도 앱 관리 규칙을 갱신합니다. USB 테더링이 켜진 상태에서 실행하세요.
- **진단 로그**에 변화한 인터페이스 목록과 실제 인증된 실시간 데이터 요청의 PC IP, 기기 IP, USB/LAN/Tailscale 분류를 기록합니다. 페어링 코드·토큰은 기록하지 않습니다. 대시보드의 연결 주소도 자동 갱신됩니다.
- PC와 앱을 모두 업데이트한 후 재페어링 없이 30초가량 기다려 USB LIVE 표시를 확인하세요. USB 케이블 또는 테더링 해제 시 기존 Wi-Fi/Tailscale 경로로 복귀합니다. 기기 정책/별도 차단 규칙에 따라 연결이 제한될 수 있습니다.

## beta.28 · 전원 제어 기본 동작

- PC Studio → 버튼 편집·프로필에서 원하는 빈 슬롯의 동작을 **PC 종료 / PC 재시작 / PC 절전 / PC 잠금** 중 하나로 선택하고 저장 및 동기화합니다. 앱 편집에서도 선택 가능합니다. 기존 버튼은 변경하지 않습니다. 기존 shutdown.exe 직접 등록 버튼은 안전을 위해 기본 전원 동작으로 다시 선택하세요.
- 종료와 재시작은 앱 확인 팝업에서 승인한 후 서버의 30초 일회용 확인 코드를 검증해야 실행됩니다. 취소/만료/연결 변경/재전송 시 실행하지 않습니다. 종료 및 재시작은 강제 종료 옵션 없이 Windows 기본 명령을 사용합니다.
- 절전과 잠금은 즉시 실행됩니다. 전원 동작은 단일 동작 전용이며 매크로에 추가할 수 없습니다. 기존 기기별 PC 제어 승인이 필요합니다. 절전은 PC의 Windows 전원 정책/지원 상태에 따라 실패할 수 있습니다.
- PC와 앱 모두 beta.28로 업데이트하세요. 전원 기능은 WOL(원격 전원 켜기)을 포함하지 않습니다.

## beta.27 · USB 유선 및 자동 경로 전환

- PC와 Android를 **데이터 전송 가능한 USB 케이블**로 연결하고 Android 설정 → 연결 → 모바일 핫스팟 및 테더링 → USB 테더링을 켭니다. 기종/통신사/펌웨어에 따라 메뉴가 없을 수 있습니다. USB 디버깅은 필요 없습니다.
- PC와 앱을 모두 beta.27로 업데이트하세요. 처음에는 기존처럼 PC QR을 스캔합니다. 이후 확인된 USB → LAN/Wi-Fi → Tailscale 순으로 선택하며, 케이블 연결/해제 시 재페어링 없이 전환합니다. LAN이 다른 네트워크라면 Tailscale로 연결됩니다.
- TCP 8765는 기존 연결과 동일합니다. PC는 로컬 어댑터에서 3초마다 UDP 8766 발견 힌트를 송신합니다(USB 테더링 게이트웨이에도 유니캐스트). 앱은 포그라운드에서만 수신하며, 기존 페어링 키의 HMAC 챌린지를 통과한 주소에만 토큰을 전송합니다. 자동 탐색이 막힌 환경에서는 USB 어댑터 IP가 포함된 PC QR을 이용하세요.
- 화면의 USB LIVE / Wi-Fi LIVE / VPN LIVE는 실제로 선택된 PC 어댑터 종류를 뜻합니다. Wi-Fi LIVE는 일반 LAN도 포함합니다. Android VPN 정책이나 제조사 방화벽에 따라 검색/전환이 제한될 수 있습니다.
- Windows 네트워크 경로, 방화벽, 모바일 데이터 설정은 자동 변경하지 않습니다. USB 테더링이 Windows 기본 인터넷 경로가 되는지는 Windows 설정에 따라 다릅니다. 인터넷 공유 및 충전 여부를 확인하세요.
- 기존 HTTP 전송은 TLS 암호화가 없으므로 신뢰할 수 있는 로컬 네트워크 또는 Tailscale에서만 사용하세요. HMAC 경로 확인은 TLS를 대체하지 않습니다. 제어 POST는 실패 시 자동 재실행하지 않습니다.

## beta.26 · 하이브리드 화면 개선
- 하이브리드 왼쪽은 시계, 날짜, 독립 날씨 줄, 화면을 채우는 CPU/GPU/RAM 3단 카드로 개편했습니다.
- 전원 아이콘은 폰트 없이 직접 그려 표시합니다. 기존 버튼 설정을 수정할 필요가 없습니다.
- 16:10 태블릿 가로 화면에서는 버튼 아이콘과 이름 크기를 더 확대합니다.

## beta.25 · 설치 경로 없이 프로그램 등록

- **프로그램 등록**은 바탕화면에서 Windows 파일 선택기를 열어 EXE와 LNK 바로가기를 그대로 선택합니다. OneDrive 등으로 이동한 바탕화면도 Windows의 실제 폴더 위치를 확인합니다.
- **앱 이름 검색**은 사용자/공용 바탕화면 및 시작 메뉴 바로가기, Windows App Paths 등록 프로그램을 함께 검색합니다. 더블클릭 또는 선택 등록으로 연결할 수 있습니다.
- 바로가기의 대상 EXE, 정상 실행 옵션, 시작 위치를 PC에서 한 번 확인해 등록하고 대상의 아이콘을 자동 추출합니다. 등록은 프로그램 실행을 하지 않습니다.
- 인터넷 바로가기(.url), Microsoft Store 전용 링크, 없는 대상, 네트워크 경로 및 명령·스크립트 실행용 바로가기는 지원하지 않습니다. 기존 승인 정책과 원격 동작 ID만 허용하는 구조는 유지합니다.

## beta.24 · 버튼 편집 및 페이지 이동

- 단축키 등록에서 PC의 입력 칸에 직접 키 조합을 누른 뒤 등록할 수 있습니다. 기존 허용 키 조합만 지원하며 Windows 키·시스템 종료 조합은 등록하지 않습니다.
- 프로그램 등록은 Windows 파일 선택기를 바로 열고, 설치 앱 검색도 별도로 제공합니다. 등록하면 선택 버튼에 자동 배정됩니다.
- 배경색 선택 즉시 PC 미리보기에 반영되며 저장 및 동기화로 앱에 적용됩니다. 기본 아이콘 목록에서 프로그램 자동 아이콘이나 문자 아이콘을 선택할 수 있습니다. 사용자 PNG/GIF는 우선 표시됩니다.
- 앱 하이브리드/컨트롤 화면에 페이지가 2개 이상이면 버튼 영역에서 좌우 스와이프로 이동합니다. 스와이프 중 버튼 실행을 차단하며 기존 화살표도 유지합니다.

## beta.23 · 기기 관리 및 동기화 확인

- 기존 APK/EXE는 삭제하지 않고 업데이트하세요. 연결된 앱은 제조사·모델명을 자동으로 전달합니다. 기존 페어링과 버튼 설정을 그대로 사용합니다.
- Studio의 **PC 제어 권한**에서 LIVE/OFFLINE, 마지막 접속 시간, 기기 ID, 승인 상태를 확인하고 별칭을 지정하거나 오래된 페어링을 개별 해제할 수 있습니다. LIVE는 최근 15초 내 인증 요청 기준이며, 마지막 접속 시간은 약 1분 간격으로 저장합니다.
- **버튼 편집 · 프로필**에서 저장 후 앱 적용 완료(r번호) 표시를 확인하세요. 구버전 앱은 확인 대기로 남을 수 있습니다. 앱 설정 캐시가 적용된 다음 조회에서 확인됩니다.
- 제어 미승인 상태에서도 해당 기기의 버튼에 배정된 프로그램 아이콘은 표시됩니다. 실제 실행은 여전히 PC의 명시적 승인이 필요합니다.
- 페어링 해제는 해당 기기 토큰을 폐기하며 해당 버튼 설정 파일은 보존합니다. 다시 QR 연결하면 새 기기 ID가 생기므로 필요시 기존 프로필 백업/복원을 사용하세요.

## DeskPanel 화면 모드 (beta.23)

- **펫:** 기존 픽셀 펫 + 시계·날씨·PC 상태.
- **하이브리드:** 시계·날씨·PC 상태 + 3×3 제어 버튼.
- **컨트롤:** 5×3 버튼 중심 화면.
- PC 관리 화면의 **PC 제어 권한 설정**에서 페어링된 기기를 선택하고 승인 저장. 프로그램 실행 파일과 단축키는 PC에서 직접 등록합니다. Android 앱에서도 버튼 편집을 눌러 등록된 동작을 선택합니다.
- 제어는 Windows 일반 권한에서만 지원합니다. 온도 센서용 관리자 작업은 별도입니다. 신뢰하는 개인 LAN 또는 Tailscale에서만 제어를 승인하세요. 일반 HTTP는 암호화되지 않습니다. 인터넷에 8765 포트를 공개하지 마세요.
- 무료/PRO 예정 구성 (베타에서는 모두 사용 가능, 결제/영수증 검증 미구현):

| 기능 | 무료 | PRO (예정 6,900원 1회) |
| --- | --- | --- |
| 화면 모드 / PC 모니터 / 기본 펫 GIF | 모두 | 모두 |
| 미디어 버튼 / 사용자 슬롯 | 기본 6 + 사용자 2 | 15개/페이지, 최대 12페이지 |
| 펫 커스텀 GIF | NORMAL 1개 | 3개 |
| 버튼 아이콘·단축키·매크로 | 기본 동작 및 등록 프로그램 | 이미지/GIF, 단축키, 최대 5개 동작 |
| 자동 프로필·설정 백업 | — | 지원 |

## DeskPanel Studio (Windows)

- 대시보드, 기기별 버튼 편집, 프로필, QR 연결, 권한 및 진단 메뉴.
- 연결 기기를 선택한 뒤 하이브리드(3×3) / 컨트롤(5×3)을 개별 편집합니다. 펫 모드는 버튼 없이 표시합니다.
- 버튼 클릭으로 속성을 편집하고, 드래그로 자리 교환. 최대 5개 등록 동작, PNG/GIF 아이콘 및 배경색 설정. Windows App Paths에 등록된 프로그램 검색과 EXE 직접 선택을 지원합니다.
- **버튼 적용 → 저장 및 동기화**를 누르면 연결된 앱이 약 4초 간격으로 변경을 동기화합니다. 앱에서 편집한 설정도 PC에 저장됩니다. 앱은 PC가 꺼져도 마지막 구성을 보존합니다.
- 페이지(최대 12개), 프로필, JSON 백업/복원 지원. PC와 앱에서 동시에 수정하면 PC 설정을 적용하고 앱 변경을 충돌 백업에 보관합니다. PC 편집 중이라면 저장할 때 덮어쓰기 확인을 표시합니다.
- 개인 레이아웃은 PC의 데이터 폴더 `layouts/`에 기기별로 저장되며 통합 백업에는 참조 프로그램 실행 경로가 포함되지만 페어링 토큰과 기기 승인 정보는 포함되지 않습니다. 전체 설정은 512KB 이하, 버튼 아이콘은 64KB/160×160 이하, GIF는 30프레임/15fps 이하입니다.
- 무료 구성에서는 두 화면의 기본 미디어 6개와 사용자 슬롯 2개를 공유하며, PRO 테스트에서는 모드별 자유 배치가 가능합니다. 베타에는 실제 결제 검증이 없습니다.

### 프로그램 아이콘 자동 적용 (beta.22)
- Windows EXE를 등록하면 실행하지 않고 내장 아이콘을 추출합니다. 투명 PNG(최대 128×128, 24KB)를 앱으로 자동 동기화하며 PC와 앱에서 오프라인 캐시를 재사용합니다.
- 기존 등록 프로그램은 Agent 시작 시 자동 검사합니다. 편집 화면의 **아이콘 일괄 적용**으로 누락된 아이콘을 다시 추출할 수 있습니다.
- 자동 아이콘은 무료에도 제공됩니다. PRO 사용자 지정 이미지/GIF가 있으면 우선 표시하며, 이를 제거하면 자동 아이콘으로 돌아갑니다. 매크로는 첫 동작이 프로그램일 때 해당 프로그램 아이콘을 사용합니다.
- 아이콘이 없는 실행 파일은 기본 문자 아이콘을 표시합니다. 외부 다운로드를 하지 않으며, 앱에는 승인된 등록 프로그램 또는 해당 기기 레이아웃에 배정된 프로그램 아이콘만 제공됩니다.

## 주요 기능

- **PC 상태:** CPU·GPU 사용률 및 온도, RAM 사용률, 실시간 연결 상태.
- **반응형 픽셀 펫:** NORMAL / BUSY / HOT 상태별 기본 GIF 3종, SLEEP / OFFLINE 연출, 사용자 GIF 3슬롯 및 테두리 FX 설정.
- **탁상시계:** 날짜·날씨 아이콘, 현재 위치 기반 날씨(선택), AM/PM 또는 24시간제, 야간 저휘도, 픽셀 시프트.
- **Windows 관리 화면:** 실시간 지표, PC 연결 QR, 센서 설정, 자동 실행/업데이트, 진단 로그.
- **간편 연결:** 5분 유효 일회용 QR, 재시작 후 자동 재연결, 일반 LAN 또는 Tailscale 지원.
- **오프라인 사용:** PC가 꺼져도 APK 내장 시계와 픽셀 펫은 계속 표시되며 OFFLINE 상태로 전환.

## 1. 설치 및 연결

### Windows PC

1. 공식 릴리스에서 `DeskPanelStudio.exe`를 다운로드하고 이동하지 않을 폴더에 저장합니다. 자동 업데이트를 위해 현재 사용자가 쓸 수 있는 폴더를 사용하세요.
2. EXE를 더블클릭하면 **CMD 없이 Windows 관리 화면**이 열립니다.
3. 관리 화면에서 **QR 연결 / 주소 복사**를 선택합니다.
4. 일반 Wi-Fi 사용자는 LAN 주소, Tailscale 사용자는 PC와 휴대폰을 같은 신뢰된 tailnet에 연결한 후 Tailscale 주소를 선택합니다.

### Android 공기기

1. 같은 공식 릴리스의 `DeskPanel.apk`를 다운로드합니다.
2. APK를 여는 브라우저 또는 파일 관리자에 **출처를 알 수 없는 앱 설치**를 일시적으로 허용합니다. 설치를 마친 뒤 해당 허용을 다시 끄세요.
3. DeskPanel 앱을 실행하고 우측 상단 메뉴 → **PC 연결 설정 → QR 스캔**을 선택합니다. 최초 카메라 사용 권한을 허용합니다.
4. PC 관리 화면의 QR을 스캔합니다. **LIVE** 표시가 나타나면 연결 완료입니다.

QR은 5분 동안 한 번만 사용할 수 있습니다. 만료되었거나 이미 사용했다면 PC에서 **새 페어링 코드**를 발급하세요. 앱 내 스캔을 권장하며, 외부 QR 스캐너의 앱 실행 지원 여부는 기기에 따라 다릅니다. QR 스캔이 어려우면 앱 PC 연결 설정에서 주소를 직접 입력하세요.

브라우저 방식은 PC QR 창에서 **브라우저 연결**을 선택합니다. APK와 브라우저는 각각 페어링하며, 연결 정보는 재시작 후에도 유지됩니다. 필요 시 연결 해제 후 재등록할 수 있습니다.

PC와 휴대폰이 서로 통신할 수 있는 신뢰된 네트워크여야 합니다. 인터넷 포트포워딩은 필요하지 않으며 사용하지 마세요.

## 2. CPU 온도가 표시되지 않을 때

별도 LibreHardwareMonitor 프로그램 설치 없이 내장 센서 라이브러리를 사용합니다. 다만 CPU와 Windows 보안 환경에 따라 공식 PawnIO 드라이버 및 최초 1회 관리자 권한 설정이 필요할 수 있습니다.

| 상태 | 조치 |
| --- | --- |
| 드라이버 설치 필요 | PC 관리 화면 또는 트레이의 **CPU 온도 드라이버 설정**(GUI에서는 **드라이버**) → 승인 후 공식 PawnIO 설치 |
| 최초 1회 권한 설정 필요 | **CPU 온도 권한 설정**(GUI에서는 **권한 설정**) → 현재 로그인한 관리자 계정으로 승인 |
| 온도 표시 정상 | 추가 설치나 관리자 승인은 필요하지 않음 |
| 여전히 표시되지 않음 | 관리 화면의 센서 상태 및 진단 로그 확인 → [Issues](https://github.com/mojjong/deskpanel/issues) |

센서 권한 설정은 **CPU 수집 프로세스에만** 적용됩니다. 일반 DeskPanelStudio 네트워크 서버는 관리자 권한으로 실행되지 않습니다. 승인 후 작업 스케줄러를 이용해 로그인 시 자동 실행하며, Agent를 종료하면 센서 측정을 멈춥니다. 기존 PawnIO가 설치된 PC는 중복 설치하지 않습니다.

관리자 권한의 CPU 온도 자동 수집을 중지하려면 **CPU 온도 자동 수집 해제**를 이용하세요(예약 작업 제거, 보호된 센서 파일과 PawnIO는 유지하며 일반 권한의 대체 센서는 사용될 수 있음). GPU 지표는 현재 NVIDIA의 `nvidia-smi`를 기반으로 하며 미지원 기기와 온도 센서는 `—`로 표시됩니다. WMI 대체 온도는 CPU Package 온도와 다를 수 있습니다.

## 3. Windows 관리 화면과 트레이

| 동작 | 결과 |
| --- | --- |
| EXE 직접 실행 | 관리 화면 열기 |
| 우측 상단 X / 트레이로 숨기기 | 작업표시줄에서 숨김 · LIVE 연결 유지 |
| 트레이 아이콘 기본 동작 / EXE 재실행 | 기존 관리 화면 다시 열기 |
| Windows 로그인 | 자동 실행이 ON이면 트레이에서 시작 |
| 종료 | Agent와 PC 지표 전송 완전히 종료 |

관리 화면에서 CPU·GPU·RAM, PC 주소, 등록된 기기 수, 센서 상태를 확인할 수 있습니다. **자동 업데이트**, **Windows 자동 실행**을 각각 ON/OFF 할 수 있습니다. 로그인 자동 실행은 첫 일반 배포 EXE 실행 시 등록되며, OFF로 변경하면 임의로 다시 활성화하지 않습니다.

트레이에 아이콘이 보이지 않으면 Windows 알림 영역의 숨겨진 아이콘을 확인하세요.

## 4. 화면·꾸미기와 업데이트

### Android 화면 설정

- 가로 전체화면, 앱 실행 중 화면 자동 꺼짐 방지(사용자가 잠그거나 OS가 종료하는 경우 등은 예외).
- 우측 상단 메뉴에서 사용자 GIF, BUSY/HOT 테두리 FX, 야간 모드, 시간 표시 방식 설정.
- GIF는 기기에 저장되며, 허용 크기·프레임·재생 간격 검사를 거칩니다.
- **화면·절전 → 날씨 설정**에서 도시 직접 선택 또는 현재 위치 자동을 선택할 수 있습니다. 자동 위치는 대략적인 위치 권한이 필요하고 기본적으로 꺼져 있습니다. 날씨는 약 30분마다 갱신되며 인터넷 연결이 필요합니다.

### 새 버전 설치

| 플랫폼 | 업데이트 방법 |
| --- | --- |
| Windows | 관리 화면의 **업데이트 확인** 또는 자동 업데이트 사용. 검증된 EXE 교체 후 자동 재실행 |
| Android | 앱 메뉴의 **앱 업데이트** → 다운로드 → Android 설치 확인 |

Windows 자동 업데이트는 시작 약 15초 후 및 24시간 간격으로 확인합니다. 버전·공개 인증서 지문·서명된 메타데이터·파일 크기·SHA-256을 검증하고, 새 버전 시작에 실패하면 이전 EXE로 복구합니다. 백그라운드 다운로드는 평균 약 1 MiB/s로 제한합니다.

공개 서명된 APK(beta.5 이상)는 동일 앱을 삭제하지 않고 업데이트할 수 있습니다. 최초 임시 디버그 서명 APK(beta.4 이하)나 다른 서명 키로 설치한 APK는 호환되지 않을 수 있으며, 삭제 후 설치하면 기존 설정과 GIF가 지워집니다.

beta.5 이하 Windows EXE는 자동 업데이트 기능이 없으므로 한 번 직접 교체해야 합니다. 업데이트 중 잠시 LIVE 연결이 끊겼다가 다시 연결될 수 있습니다.

## 자주 묻는 질문

| 현상 | 확인할 사항 |
| --- | --- |
| LIVE가 안 뜨거나 OFFLINE | PC Agent 실행 여부, IP 주소, TCP 8765 방화벽, Wi-Fi/LAN 또는 Tailscale 연결 확인 |
| LIVE와 RETRY가 반복 | 앱 메뉴의 PC 모니터 → 실시간 PC에서 최근 오류 및 응답 시간, 자동 복구 횟수 확인 |
| CPU 온도만 비어 있음 | 위 CPU 온도 권한 설정 절차 확인 |
| GPU가 비어 있음 | NVIDIA GPU 및 드라이버/`nvidia-smi` 지원 여부 확인 |
| APK 업데이트가 실패 | 기존 설치 앱과 배포 APK 서명, 버전 비교, 설치 출처 허용 확인 |
| 창이 사라짐 | 트레이 아이콘을 열거나 EXE를 다시 실행 |
| 전체화면/GIF가 깨짐 | Android System WebView 업데이트 및 기기 호환성 확인 |

단발성 네트워크 오류에는 이전 수치를 잠시 유지하고, 반복 실패 시 RETRY, 15초 이상 새 측정값이 없으면 OFFLINE으로 전환합니다. PC 연결이 복귀하면 자동 재시도합니다.

## 보안 및 개인정보

- **SmartScreen:** EXE의 Authenticode 코드 서명은 아직 없습니다. 공식 GitHub 릴리스와 SHA-256 체크섬을 확인하고 출처나 경고가 의심스러우면 실행하지 마세요. 업데이트 메타데이터는 별도로 서명됩니다.
- **방화벽:** TCP 8765 인바운드는 신뢰하는 개인 LAN의 로컬 서브넷 또는 필요한 Tailscale 기기/인터페이스에만 허용하세요. 방화벽 전체 해제, 공용 Wi-Fi 및 인터넷 포트 노출은 피하세요.
- **인증:** 일회용 QR, PC에는 토큰의 SHA-256 해시만 저장합니다. 로컬 HTTP는 암호화되지 않으므로 신뢰하는 네트워크에서만 사용하세요. Tailscale은 필요한 기기만 접근하도록 설정하세요.
- **데이터:** PC 지표와 GIF는 자체 클라우드 서버로 전송하지 않습니다. PC 페어링 정보는 `%APPDATA%\DeskPanelStudio\devices.json`에, 앱 주소·토큰 및 GIF 설정은 앱 내부 저장소에 보관됩니다.
- **날씨:** 선택 기능으로, 외부 날씨 서비스에 IP 및 0.1도 단위로 줄인 대략적인 좌표를 전달합니다.
- **피드백:** [GitHub Issues](https://github.com/mojjong/deskpanel/issues)에 OS, 앱/EXE 버전, 증상과 관련 진단 정보를 알려 주세요. 페어링 QR, 접속 토큰, 개인 IP 주소, `devices.json`은 공유하지 마세요.

## 개발자 문서

<details>
<summary>구조 및 소스 실행</summary>

- `deskpanel_agent.py`: HTTP 서버, 일회용 페어링, 지표 수집.
- `deskpanel_window.py`, `deskpanel_tray.py`: Windows 관리 화면, 트레이.
- `deskpanel_desktop.py`: 창 활성화 및 진단 출력.
- `deskpanel_sensors.py`, `deskpanel_sensor_bridge.py`, `sensor/`: CPU 센서 및 보호된 권한 설정.
- `deskpanel_update.py`, `deskpanel_startup.py`: 서명된 업데이트 및 로그인 자동 실행.
- `index.html`: 브라우저/APK 공용 UI. `android/`: Kotlin WebView 컨테이너.
- `tests/`, `.github/workflows/`: 기능 테스트 및 빌드.

로컬 통신은 TCP 8765의 HTTP JSON 폴링이며 POST `/api/v1/pair`와 인증 GET `/api/v1/metrics`를 사용합니다. CPU/RAM 기본 샘플링 1초, GPU 조회 4초(실패 시 15초). 네트워크 서버는 일반 권한으로 유지합니다.

Python 3.12에서 소스 서버 실행(콘솔):

```powershell
py -3.12 -m pip install psutil==7.2.2 qrcode==8.2
py -3.12 deskpanel_agent.py
```

테스트:

```powershell
py -3.12 deskpanel_agent.py --bind 127.0.0.1 --no-gpu --no-cpu-temp
py -3.12 deskpanel_agent.py --list-devices
py -3.12 tests/smoke_test.py
```

`--qr-ip`는 실제 PC 주소를 지정합니다. `--no-auth` 및 `--legacy-token`은 개발·호환성 테스트 전용이며 일반 사용자에게 권장하지 않습니다. 브라우저 `?pro=0`으로 무료 모드를 테스트할 수 있습니다.

</details>

<details>
<summary>Windows / Android 빌드 및 배포</summary>

**Windows:** Python 3.12 x64, .NET 8 SDK 및 .NET Framework 4.7.2 빌드 대상이 필요합니다. 현재 정식 베타 빌드는 [build-windows.yml](.github/workflows/build-windows.yml)을 기준으로 하며, .NET Framework 및 .NET 8 센서 helper 빌드, 라이선스 수집, 파일 해시 고정, GUI용 PyInstaller `--onefile --windowed` 패키징과 테스트를 수행합니다. Windows만 빌드하려면 GitHub Actions에서 **Build Windows**를 수동 실행하세요. 결과물은 `dist/DeskPanelStudio.exe`입니다.

**Android:** JDK 17, Android SDK 35, Gradle 8.9. Android Studio에서 `android/`를 열거나 아래 명령을 실행하세요. 루트 HTML은 빌드 시 자동 복사됩니다.

```bash
cd android
gradle :app:testDebugUnitTest :app:assembleDebug
```

APK: `android/app/build/outputs/apk/debug/app-debug.apk`.

**릴리스:** [Build Android & Windows](.github/workflows/build-android.yml)가 main 및 버전 태그에서 두 플랫폼과 레이아웃/재연결 테스트를 검증한 뒤 Pre-release에 EXE, APK, 체크섬 및 서명된 업데이트 메타데이터를 게시합니다. 기존 버전 릴리스는 덮어쓰지 않습니다.

**관리자 서명 설정:** `scripts/setup-android-signing.ps1`으로 소유자 키를 생성/재사용하고 Actions Secrets 및 공개 인증서 지문을 설정하세요. 키와 암호는 Git에 저장하지 말고 안전하게 별도 백업하세요. 서명 정보가 없거나 지문이 다르면 공개 배포가 중단되며, 로컬 debug APK는 배포 APK와 서명이 다릅니다. 새 공개 버전마다 Android versionCode를 증가시킵니다. Play Store 출시 시 자체 APK 업데이트 및 설치 권한을 제거하고 Play 업데이트 정책에 맞춰야 합니다.

</details>

<details>
<summary>고급 진단 및 저장소 초기화</summary>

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

</details>

## 오픈소스 및 라이선스

- CPU 센서: [LibreHardwareMonitorLib v0.9.6](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/tree/v0.9.6), [공식 PawnIO 2.2.0](https://github.com/namazso/PawnIO.Setup/releases/tag/2.2.0). 포함 라이선스는 [sensor/licenses](sensor/licenses) 및 트레이의 센서 오픈소스 라이선스에서 확인할 수 있습니다. PawnIO 설치기는 내장 재배포하지 않으며 공식 파일을 크기·SHA-256·Authenticode 검사 후 설치합니다.
- Weather data by [Open-Meteo](https://open-meteo.com/) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). 현재 무료 API 사용은 개인·비상업용 베타 범위이며, 상업적 운영 전에 별도 이용 조건을 검토해야 합니다.
- DeskPanel 프로젝트 자체의 소스 재배포 및 라이선스 정책은 아직 별도로 정해지지 않았습니다.

