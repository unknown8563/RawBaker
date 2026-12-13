# RawBaker

**오픈 베타 · Beta-Ver.0.28.0 · 정식 출시 전**

사진 여러 장의 일괄 변환부터 개별 사진 보정과 레이어 디자인까지 한곳에서 작업하는 로컬 데스크톱 앱입니다.

**[다운로드](https://github.com/unknown8563/RawBaker/releases/tag/Beta-Ver.0.28.0)** · **[사용 안내](DEVICE-TEST.md)**

제작: **Unknown** · [홈페이지](https://unknown8563.github.io/) · [YouTube](https://www.youtube.com/@unknown8563)

> Beta-Ver.0.27.0 이하 배포본의 앱 내 업데이트 확인은 동작하지 않습니다. 그 버전에서는 Releases에서 직접 받으세요.

## 기능

- 첫 화면에서 사진·폴더를 끌어다 놓고 공통 보정(노출·대비·색온도·채도·선명도·톤 커브)으로 한꺼번에 변환합니다.
- 일부 사진만 사진 보정 화면에서 자세히 손볼 수 있고, 결과는 일괄 변환에 그대로 반영됩니다.
- 원본은 바꾸지 않는 비파괴 보정입니다.
- 여러 문서와 사진·텍스트·도형 레이어, 마스크·변형을 다룹니다.
- 실행 취소·다시 실행과 프로젝트 저장·복구를 지원합니다.

## 요구사항과 상태

| 항목 | 내용 |
|---|---|
| 실행 환경 | Windows 10/11 x64 · 배포 ZIP 사용 시 Python 설치 불필요 |
| 배포 형태 | Windows ZIP · macOS 빌드용 소스 제공, 앱 미검증 |

개발 Windows PC에서 실제 RAW 9기종과 45MP 문서 출력을 확인했습니다. 다른 Windows PC·macOS·외부 Photoshop/Photon PSD 교환은 미검증입니다. RAW 지원은 카메라와 압축 방식에 따라 다를 수 있습니다.

## 사용법

Windows: `RawBaker-Editor-Beta-Ver.0.28.0-Windows-x64.zip`을 풀고 `RawBaker.exe`를 실행합니다. Python 설치는 필요하지 않습니다.

1. 첫 화면(일괄 변환)에 사진이나 폴더를 끌어다 놓습니다. 원본은 복사하지 않고 목록에만 담습니다.
2. 오른쪽 공통 보정과 출력 설정을 고르고 '변환 시작'을 누릅니다. 따로 손볼 사진은 '자세히 보정 →'으로 사진 보정 화면에서 조절합니다.
3. 디자인 화면에서 문서를 만들고 사진·텍스트·도형 레이어를 배치합니다.
4. `.rbproj`로 저장하면 원본과 편집 내용을 보관하고 다시 열 수 있습니다.
5. JPEG/PNG 등 필요한 형식으로 내보냅니다.

[자세한 기기 검사 및 빌드 안내](DEVICE-TEST.md)

## 개발 환경

Python 3.12, PyQt5, rawpy/LibRaw, NumPy, Pillow, OpenCV, psd-tools, PyInstaller 등을 사용합니다. Windows에서 확인한 버전은 `requirements-windows-studio.txt`를 참조하세요.

Windows 빌드: 가상환경 `venv`에 의존성을 설치하고 `pyinstaller build.spec --clean --noconfirm`을 실행합니다. Mac 빌드는 `bash build_mac.sh`이며 실기 검증 전입니다.

## 버전 기록

### Beta-Ver.0.28.0 · 2026-12-13

- 추가: 일괄 변환을 첫 화면으로 통합(목록·미리보기·공통 보정·출력 설정), 폴더·파일 끌어다 놓기, 실행 파일에 사진·폴더를 넘겨 바로 목록에 담기
- 추가: 공통 보정 톤 커브와 RGB·R·G·B 채널별 곡선(사진 보정 화면에도 적용)
- 추가: '자세히 보정'으로 일부 사진만 사진 보정 화면에서 손보기, 오른쪽 클릭으로 공통 보정으로 되돌리기
- 변경: 곡선을 꺾인 선 대신 매끈한 곡선으로 계산, 슬라이더 드래그 중 숫자·미리보기 즉시 반영, 더블클릭으로 초기화
- 변경: 출력 품질 기본값 100, 새 아이콘(모루와 망치), 프로그램 정보 화면에서 Discord 제거
- 수정: RAW 원본의 EXIF를 유지하거나 GPS만 지울 때 내보내기가 실패하던 문제
- 수정: 손상된 사진의 오류 문구가 라이브러리 원문·전체 경로로 나오던 문제, 작업 중 닫기 무반응
- 알려진 문제: 이번 버전은 실제 카메라 RAW를 다시 확인하지 못했습니다(합성 DNG로 확인). 강제 종료 뒤 다시 켜면 복구 질문이 나옵니다.

## 라이선스·공개 정책

프로젝트: [LICENSE](LICENSE). 동봉 글꼴과 외부 라이브러리는 각각의 라이선스가 적용됩니다. `third-party-licenses`와 `assets/fonts/OFL.txt`를 참조하세요.

[보안 취약점 신고](SECURITY.md) · [게시 전 체크리스트](PUBLICATION_CHECKLIST.md) · [AI 및 자동화 행동 규칙](AI_AUTOMATION_RULES.md)

[공개 정책: VULCAN-0.3](https://github.com/unknown8563/RawBaker/blob/main/PUBLICATION_POLICY.md)

## 앱 정보와 업데이트

상단 `?`에서 버전, 공식 YouTube, 글꼴 라이선스와 업데이트를 확인합니다. 확인만으로 다운로드하지 않습니다. Windows x64 ZIP 업데이트는 다운로드 후 SHA-256을 검증합니다. 자동 설치·재시작은 아직 지원하지 않습니다. 작업을 저장하고 앱을 종료한 뒤 검증된 ZIP을 새 폴더에 풀어 실행하세요. 기존 프로젝트·사진·설정은 삭제하지 마세요.

[업데이트 배포 형식](UPDATE-FORMAT.md) · [Discord](https://discord.gg/fmwEzmCzPz)

---

작성자 : IGNIS - Claude Code / Unknown · YouTube @unknown8563
