Murder at the Birch Tree Theater (자작나무 극장 살인사건) 한국어 패치
====================================================================

1. 지원 버전
- 플랫폼: Steam (Windows 11 / Windows PowerShell 5.1 환경, 별도 Python 설치 불필요)
- 지원 원본: Steam AppID 2864590 / BuildID 22669308 / 내부 버전 1.06
- 게임 업데이트 등으로 원본 파일 해시가 다르면 패치를 적용하지 않고 안전하게 중단합니다.

2. 설치 전 주의사항
- 패치 설치 또는 복구를 시작하기 전에 게임과, 게임 파일을 변경할 수 있는 프로그램(Steam 업데이트, 모드 관리자 등)을 모두 종료해 주세요.
- 설치 또는 복구가 완료될 때까지 명령 창을 닫거나 컴퓨터 전원을 끄지 마세요.
- 작업 중 강제 종료나 전원 차단 등으로 중단되어 상태가 꼬였다면, Steam 라이브러리에서 게임 속성 > 설치된 파일 > '게임 파일 무결성 검사'를 실행하거나 게임을 재설치해 원본 상태로 되돌릴 수 있습니다.

3. 설치 방법
1) 압축을 풀어 나온 `KoreanPatch` 폴더를 게임 설치 폴더 안에 그대로 복사합니다.
   예: `C:\Program Files (x86)\Steam\steamapps\common\Murder at the Birch Tree Theater\KoreanPatch\`
2) `KoreanPatch\install.cmd`를 실행하고 주의사항을 확인한 뒤 `Y`를 입력합니다.
3) 설치가 완료되면 게임을 평소처럼 실행합니다(별도 언어 설정 불필요).

4. 복구 및 업데이트 방법
- 원본 영문판으로 되돌리려면 `KoreanPatch\restore.cmd`를 실행하고 `Y`를 입력합니다.
- 복구가 완료되면 백업과 설치 기록이 자동으로 정리됩니다.
- 새 패치 버전으로 업데이트할 때는 먼저 `restore.cmd`로 기존 패치를 복구한 뒤 새 버전의 `KoreanPatch` 폴더로 교체해 `install.cmd`를 실행하세요.

5. 폰트 라이선스 안내
- 본 패치에 포함된 한국어 글꼴은 SIL Open Font License 1.1의 Noto Serif KR 및 Noto Sans KR 서브셋입니다.
