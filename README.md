# KNUE Admin Tools

한국교원대학교 행정 업무에 쓰는 Python 도구 두 가지를 모았습니다. 두 도구는 서로 독립적이며 각각 `pyproject.toml`, `uv.lock`, 가상 환경을 따로 관리합니다.

## 설치와 실행

Python 3.12 이상과 uv가 필요합니다. 아래 예시와 GitHub Actions에서는 Python 3.12를 사용합니다.
사용할 도구의 디렉터리로 이동해 `uv sync --locked --python 3.12`로 의존성을 설치한 뒤 같은 디렉터리에서 실행하세요.

| 도구 | 작업 디렉터리 | 실행 명령 |
| --- | --- | --- |
| [초과근무 월 집계](overtime-checker/README.md) | `overtime-checker/` | `uv run --locked --python 3.12 src/app.py` |
| [KORUS 개인정보 접속기록 점검](personal-info-checker/README.md) | `personal-info-checker/` | `uv run --locked korus-checker` |

- **초과근무 월 집계**는 승인 내역과 월별 집계표를 읽어 직원별 초과근무 건수를 집계하고 매식비 검토 자료를 만듭니다. 실행 중 입력한 설정은 `src/config.json`에 저장합니다.
- **KORUS 접속기록 점검**은 다운로드 사유, 로그인, 개인 파일 접근, 권한 부여 기록을 검사하고 Excel 보고서와 HWPX 점검 대장을 만듭니다. `.env.example`을 `.env`로 복사한 뒤 입력 폴더(`DOWNLOAD_DIR`)와 결과 폴더(`SAVE_DIR`)를 지정하세요. 권한 부여 기록 파일(`NCMARM001_YYYYMM.xlsx`)이 없으면 해당 검사를 건너뜁니다. `NCMARM001_AUTHORIZED_IDS`를 비워 두면 권한 부여 기록 전체가 검출됩니다.

입력 파일 형식과 설정 방법은 표의 도구 이름을 눌러 확인하세요. Excel 원본, KORUS 로그, HWPX 서식, 결과 보고서와 로컬 설정 파일은 Git에 올리지 마세요.

## 검증

저장소 루트에서 다음 명령으로 각 도구의 테스트를 따로 실행할 수 있습니다.

```sh
(cd overtime-checker && PYTHONPATH=src uv run --locked --python 3.12 pytest)
(cd personal-info-checker && uv run --locked --extra dev pytest)
```

GitHub Actions는 `main` 대상 PR과 `main` 푸시마다 초과근무 테스트를 실행합니다.
KORUS는 Ruff로 `src`, `tests`, `scripts`의 코드와 서식을 검사하고 mypy와 Bandit으로 `src`를 분석한 뒤 pytest와 하네스 검증 스크립트를 실행합니다.
초과근무 도구의 Bandit 워크플로는 같은 시점과 매주 월요일에 실행하며 결과는 SARIF 형식으로 볼 수 있습니다.

Dependabot은 각 도구의 `uv.lock`을 따로 확인하고 저장소 루트에서 공통 GitHub Actions 워크플로에 쓸 새 버전을 찾습니다.

## 통합 당시 원본 커밋

- [overtime-checker `d3c9134`](https://github.com/kadragon/overtime-checker/tree/d3c91348886aa134bc7da21eae0d33e472406ab0)
- [korus-personal-info-checker `7fc3b7e`](https://github.com/kadragon/korus-personal-info-checker/tree/7fc3b7e080a0eeb6fd9d7ba85f9f0d3635c6e74d)
