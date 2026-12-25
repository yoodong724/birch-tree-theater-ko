# Windows 설치·복구 런타임과 패키지 빌더

이 폴더는 `framework/PACKAGING.ko.md`의 계약 `koreanpatch-windows-v2`를 구현한 공통 코드입니다. 게임마다 새로 만드는 것은 패치 데이터(payload)를 만드는 어댑터, 패치 사양(spec), `README.ko.txt`뿐입니다. 런타임과 빌더는 고치지 않고 그대로 씁니다.

## 구성

| 경로 | 역할 |
|---|---|
| `KoreanPatch/install.cmd`, `KoreanPatch/restore.cmd` | 사용자가 실행하는 진입점 |
| `KoreanPatch/tools/KoreanPatch.ps1` | 설치·복구 런타임. Windows PowerShell 5.1로 실행 |
| `build_package.py` | 패치 사양·원본 게임·payload로 manifest를 계산하고 KoreanPatch ZIP을 조립 |
| `tests/test_runtime.py` | 런타임 계약 시험. Windows에서 실행 |
| `tests/test_build_package.py` | 빌더 시험. 운영체제와 관계없이 Python 3.11 이상에서 실행 |

## 지원 범위

- Windows 11과 기본 Windows PowerShell 5.1에서 시험했습니다. 사용자 PC에 Python이나 다른 프로그램을 설치할 필요가 없습니다.
- 파일 작업은 게임 폴더 안 파일의 추가(`add`)와 교체(`replace`)입니다. 교체는 완성 파일 전체 또는 고정 `KPDIF001` COPY/ADD 차분을 payload로 지원합니다. 차분은 원본을 확인해 작업 영역에 최종 파일을 생성·검증한 뒤 기존 교체·복구 경로를 사용합니다. 원본 삭제·이동, 게임 폴더 밖 파일, 레지스트리는 지원하지 않습니다.
- 게임 폴더는 드라이브 문자가 있는 경로(예: `C:\`)여야 합니다. `\\`로 시작하는 네트워크·WSL 경로에서는 아무것도 바꾸지 않고 거부합니다.
- 대상 파일·임시 파일·백업·상태 파일의 전체 경로가 Windows 경로 한도(259자, 폴더 247자)를 넘으면 변경 전에 거부합니다.
- 화면 안내는 영어입니다. 한국어 안내는 패키지의 `README.ko.txt`에 적습니다.
- Steam Deck 등 Linux용 설치기는 없습니다.

## 패치 사양

게임별로 다음과 같은 JSON을 만듭니다. 경로는 모두 `/`로 구분한 상대 경로입니다.

```json
{
  "format": "koreanpatch-windows-v2/spec-v1",
  "game_id": "example-game-steam-12345678",
  "patch_id": "example-game-ko-12345678",
  "requirements": ["version.txt", "Example/Binaries/Win64/Example.exe"],
  "operations": [
    {"kind": "replace", "path": "Example_Data/resources.assets", "payload": "resources.assets"},
    {"kind": "add", "path": "Example/Content/Paks/example-ko_P.pak", "payload": "example-ko_P.pak"}
  ],
  "runtime_preconditions": {"os": "Windows 11"},
  "verification_scope": {"note": "확인한 범위"}
}
```

| 항목 | 내용 |
|---|---|
| `requirements` | 지원하는 게임 빌드를 식별할 원본 파일. 설치할 때 해시가 다르면 거부합니다. 게임 전체가 아니라 실행 파일·버전 파일처럼 빌드를 가려내는 파일 몇 개면 됩니다. `replace` 대상은 각자의 원본 해시로 따로 확인합니다. |
| `operations` | `kind`(`add` 또는 `replace`), 게임 폴더 기준 `path`, `--payload-dir` 기준 `payload`. 설치는 이 순서대로, 복구는 역순으로 처리합니다. 다른 파일을 참조하는 목록 파일(예: Unity Addressables의 catalog)은 마지막에 두어 설치할 때 마지막, 복구할 때 처음에 처리되게 합니다. |
| `runtime_preconditions`, `verification_scope` | 선택. manifest에 그대로 옮기는 안내용 정보입니다. |

## 패키지 만들기

키트 루트에서 실행합니다. `--game`에는 패치하지 않은 원본 게임 폴더(또는 그 사본)를 줍니다.

```powershell
py -3 runtime/windows/build_package.py --spec patch-spec.json --game <원본 게임 폴더> --payload-dir <payload 폴더> --readme <README.ko.txt> --out <새 ZIP 경로> --report <새 보고서 경로> --date 2026-11-01
```

사양 JSON은 BOM이 있어도 읽습니다. `README.ko.txt`는 UTF-8이어야 하며, BOM이 없으면 빌더가 붙여서 넣습니다. UTF-8이 아니면(예: Windows PowerShell 5.1의 `Set-Content`가 쓴 cp949) `README_INVALID`로 거부합니다(`framework/PACKAGING.ko.md` 1절).

빌더는 원본 파일과 payload의 SHA-256으로 manifest를 계산하고, 최상위가 `KoreanPatch/` 하나인 ZIP을 만듭니다. 차분 교체는 사양에서 별도로 지정한 최종 결과 크기와 SHA-256도 manifest에 넣습니다. payload는 `payload/0001.bin`처럼 짧은 이름으로 넣습니다. 런타임이 설치할 때 거부할 경로 규칙과 충돌(상대 경로 형식, Windows 예약 이름, 대소문자만 다른 중복, 겹치는 경로, `KoreanPatch` 아래 대상, 없는 원본, 이미 있는 추가 대상, 없는 payload)은 빌드할 때 먼저 거부합니다.

결과는 JSON으로 출력되며 ZIP·manifest·런타임의 SHA-256, 작업 수, 가장 긴 대상 경로 길이를 담습니다. 같은 내용을 `--report` 파일로도 저장하므로, 결과를 읽어 쓸 때는 콘솔 출력 대신 그 파일을 씁니다. 같은 입력과 같은 `--date`로 다시 실행하면 바이트가 같은 ZIP이 만들어집니다. 출력 파일이 이미 있으면 덮어쓰지 않고 종료 코드 2로 끝납니다.

## 런타임 동작

| 단계 | 설치(`install.cmd`) | 복구(`restore.cmd`) |
|---|---|---|
| 시작 | 드라이브 문자 확인, 게임 폴더 단위 잠금, 경고 표시와 확인 | 같음 |
| 사전 검사 | manifest 형식·경로·길이, 식별 파일, payload, 대상 원본, 여유 공간, 기록에 없는 백업 | 설치 기록과 현재 파일 대조 |
| 변경 | 원본 백업 → 파일 적용 → 전체 확인 → 설치 완료 기록 | 역순으로 원본 복원·추가 파일 제거 → 원상 확인 → 백업·임시 파일 정리 |
| 실패 | 이미 바꾼 범위를 원복하고, 원복도 실패하면 백업과 기록을 남김 | 백업과 기록을 남기고, 정리만 실패했으면 다시 실행할 때 마저 정리 |

같은 패치를 다시 설치하거나 복구하면 상태를 확인하고 변경 없이 끝납니다. 설치 기록은 `KoreanPatch/state/`, 백업은 `KoreanPatch/backup/`에 생기며 복구가 끝나면 백업이 정리됩니다. 파일이 100개 이상이면 100개마다 진행 상황을 표시합니다.

## 자동화에서 진입점 실행

화면 조작 스레드처럼 사람 대신 설치·복구를 실행할 때는 확인 입력을 파이프로 넘깁니다. PowerShell 7과 Windows PowerShell 5.1에서 같게 동작합니다.

```powershell
'Y' | & '<게임 폴더>\KoreanPatch\install.cmd'
'Y' | & '<게임 폴더>\KoreanPatch\restore.cmd'
```

`Y`가 경고 뒤의 확인에 쓰이고, 진입점 끝의 `pause`는 입력이 끝났으므로 바로 넘어갑니다. 결과는 `$LASTEXITCODE`(0이면 성공)와 실제 파일·`KoreanPatch/state/active.json`으로 확인합니다. `N`을 넘기면 파일을 바꾸지 않고 1로 끝납니다.

## 시험

- 빌더: 키트 루트에서 `py -3 -B -m unittest discover -s runtime\windows\tests -p test_build_package.py -v`
- 런타임: Windows 로컬 드라이브에 키트를 두고 키트 루트에서 `py -3 -B -m unittest discover -s runtime\windows\tests -p test_runtime.py -v`. 콘솔 코드 페이지(949·65001)와 관계없이 실행됩니다. 시험용 게임 사본은 Windows 임시 폴더에 만들고 끝나면 지웁니다. 다른 KoreanPatch 폴더를 시험하려면 `KOREANPATCH_RUNTIME_DIR`, UNC 거부 시험을 하려면 `KOREANPATCH_TEST_UNC_DIR`에 쓸 수 있는 `\\` 경로를 지정합니다.

런타임이나 진입점을 고치면 런타임 시험 전체를 다시 실행하고 결과를 키트의 `VALIDATION.ko.md`에 기록합니다. 런타임을 고치지 않고 쓰는 프로젝트는 이 시험 결과를 재사용하고, 실제 패키지의 설치→복구→재설치는 화면 조작 스레드가 게임 사본에서 진입점으로 확인합니다(`framework/PACKAGING.ko.md` 7절).

## 출처

Queen's Domain 프로젝트에서 계약 v2에 맞춰 만들고 여러 패치 후보에 같은 해시로 쓴 런타임(`KoreanPatch.ps1` SHA-256 `f9d4a7393d31fabe85d7b707c07a96f6609df0888fc4948181fabf115e001a07`)을 옮겼습니다. 키트 v0.6.0에서 경로 길이 사전 검사, 진행 표시, 역순 복구, 드라이브 문자가 없는 경로의 사전 거부를 더했습니다. 키트 v0.7.0에서 Funeral for the Sun 프로젝트가 만든 `KPDIF001` 차분 교체를 더했습니다. 앞의 세 기능은 Unity 게임 Trials of Innocence 프로젝트의 런타임에서 필요했던 기능을 게임과 무관한 형태로 옮긴 것입니다. 진입점 두 파일은 원본과 같습니다.

## COPY/ADD 차분 교체

게임별 어댑터가 원본 파일과 최종 결과에서 차분을 만들고 결과 크기와 SHA-256을 고정합니다. 공통 키트는 차분 생성기나 임의 실행 훅을 제공하지 않습니다. 기존 `add`와 전체 파일 `replace` 사양·manifest는 그대로 사용할 수 있습니다. 차분 `replace` 사양은 다음 세 필드를 추가합니다.

```json
{"kind":"replace","path":"Example_Data/resources.assets","payload":"resources.kpd",
 "delta_format":"KPDIF001","result_size":12345,
 "after_sha256":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"}
```

모든 경로는 기존 사양과 같은 상대 경로입니다. `result_size`는 양의 정수 바이트 수이며 `after_sha256`은 최종 결과 파일의 소문자 SHA-256입니다. 예시 해시는 실제 파일 값으로 바꿔야 합니다. 빌더는 차분 헤더의 결과 크기를 사양과 대조하고 payload 해시와 별도로 `after_sha256`을 manifest에 남깁니다. 빌더의 헤더 검사는 전체 차분 적용·최종 해시 검증을 대신하지 않습니다. 설치기는 원본·차분 해시를 검사한 뒤 `KoreanPatch/work/`에 결과를 만들어 크기·형식·결과 해시를 검증하고 백업·교체합니다. 복구는 기존 원본 백업을 씁니다. 임시 결과와 대상 교체용 임시 파일의 공간이 추가로 필요합니다.

`KPDIF001`은 little-endian 형식입니다. 처음 8바이트 ASCII `KPDIF001`, 명령 수 `uint64`, 결과 크기 `uint64` 뒤에 명령이 이어집니다. COPY는 `00`과 원본 오프셋 `uint64`, 길이 `uint64`, ADD는 `01`과 길이 `uint64`, 해당 길이의 데이터입니다. 길이 0, 원본 범위 밖 COPY, 잘린 데이터와 후행 데이터는 거부합니다. 원본·payload·결과의 SHA-256은 manifest에 있으며 형식 헤더에는 없습니다. 제작자는 지정된 원본에서 정확한 결과를 재구성하는지와 배포할 바이트의 권한을 별도로 확인해야 합니다.
