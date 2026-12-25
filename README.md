# Murder at the Birch Tree Theater (자작나무 극장 살인사건) 한글 패치

이 저장소는 *Murder at the Birch Tree Theater* 한국어 패치의 설치·복구 런타임과 패치 조립·리소스 처리 도구 소스를 제공합니다. 실제 설치에 필요한 패치 데이터는 GitHub Releases의 ZIP 파일로 제공합니다.

## 적용 대상 Steam 빌드

- **Steam 빌드 ID: `22669308`**
- 게임 내부 버전: `version.txt` `1.06`
- 지원 환경: Windows 11, 기본 Windows PowerShell 5.1 (별도 Python 설치 불필요)
- 패치 파일: `birch-tree-theater-ko-22669308.zip`

설치기는 대상 게임 파일이 이 빌드와 일치할 때만 설치합니다. 게임이 업데이트되어 원본 파일 해시가 달라지면 설치하지 않고 안전하게 중단합니다.

## 마지막 릴리스 이후 업데이트 내역

Steam 빌드 `22669308` 대상 첫 공개 릴리스입니다.

- 전체 10개 챕터(프롤로그 ~ 챕터 9)와 공통 UI·신문·코다·엔딩·자막 1,557개 텍스트 단위 100% 한국어화(최종 `.pck` 재읽기 기준 누락 0건)
- 포스터·악보·도해도·단서 소품·타이틀 로고·그리드 이름표 등 이미지 85종 한글 식질
- SIL OFL 1.1 Noto Serif KR / Noto Sans KR 기반 메트릭 보정 한국어 폰트 5종 적용 및 줄간격·팝업 박스 경계 보정
- 한국어 어순에 맞춘 추리 문단 재배치·조사 삽입, `ClueRTLabel` 활용형 클릭 매핑, Inset 팝업 클릭 가로채기 버그 수정, `AudioClue` 음성 단서 타일 동기화, 구버전 세이브 자동 복구 적용

**확인한 범위 및 확인하지 못한 범위:**
- 확인 완료: Windows 11 격리 사본에서 `install.cmd` → `restore.cmd` → 재설치 전체 사이클, 타이틀·옵션·챕터 선택(신문)·프롤로그·챕터 1·4·5·6·7·9 실게임 화면 및 전 챕터 플레이 검증 완료.
- 미실행(정적 검증 대체): 일부 코다·피날레·크레딧 및 미방문 세부 화면은 최종 `.pck` 재읽기(1,557/1,557)와 전체 313개 추리 슬롯·팝업 경계 정적 검증으로 대체했습니다.

## 설치 방법

1. Releases에서 `birch-tree-theater-ko-22669308.zip`을 내려받습니다.
2. 게임과 Steam 업데이트, 모드 관리자 등 게임 파일을 바꿀 수 있는 프로그램을 모두 종료합니다.
3. ZIP 안의 `KoreanPatch` 폴더를 게임 설치 폴더에 넣습니다. `Murder at the Birch Tree Theater.exe`와 `KoreanPatch`가 같은 위치에 있어야 합니다.
4. `KoreanPatch/install.cmd`를 실행하고 안내를 확인한 뒤 `Y`를 입력해 진행합니다. 끝날 때까지 창을 닫거나 PC를 끄지 마세요.
5. 설치가 완료되면 게임을 평소처럼 실행합니다. 이 게임은 영어 단일 언어 구조여서 원본 영어 슬롯을 직접 대체하므로 별도 언어 설정이 필요하지 않습니다.

이전 패치가 설치돼 있으면 이전 버전의 `KoreanPatch/restore.cmd`로 먼저 복구하세요. 패치를 제거하려면 현재 패치의 `restore.cmd`를 실행합니다. 복구가 끝나기 전에 백업이나 상태 파일을 직접 지우지 마세요.

## 누적 업데이트 내역

<details>
<summary>변경 내역 펼치기</summary>

- **Steam 빌드 `22669308` / 게임 버전 `1.06`:** 첫 공개 릴리스 — 전체 10개 챕터(1,557개 텍스트 단위) 및 이미지 85종 한국어화, 메트릭 보정 OFL 한국어 폰트 5종 적용, 한국어 어순 추리 문단·클릭 하이라이트·팝업 입력/경계 보정 반영.

</details>

## 소스와 재현 범위

**이 저장소의 소스 파일만으로는 한글 패치를 재현할 수 없습니다.** 게임 원문 텍스트·이미지, 번역문과 작업 파일, 수정한 게임 리소스, 패치 데이터(`KPDIF001` 차분 payload)는 저장소에 넣지 않았습니다. 리소스 처리 도구를 실행하려면 Python 3, `Pillow`, `fontTools`와 SIL OFL 1.1 한국어 글꼴(`Noto Serif KR`, `Noto Sans KR`, Google Fonts 배포)이 필요합니다. 설치에 필요한 패치 데이터는 Releases ZIP에 들어 있습니다.

- `runtime/windows/`: Windows 설치·복구 런타임(`KoreanPatch/`) 및 패키지 조립 스크립트(`build_package.py`)
- `packaging/`: `README.ko.txt`, `patch-spec.json`, `manifest.json` 원본
- `tools/`: Godot 4.2.2 PCK v2 / RSRC / `.ctex` 코덱 및 추출·폰트·주입 도구 소스
- `LICENSES/`: 번들 폰트 라이선스 안내
