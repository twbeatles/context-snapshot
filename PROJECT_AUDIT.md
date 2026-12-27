# CtxSnap 프로젝트 감사 보고서 (기능 및 런타임 안정성)

- 감사 기준일: 2026-12-27
- 대상: `context-snapshot` (Windows 전용 PySide6 작업 컨텍스트 스냅샷 앱)
- 방식: 제품 코드 수정 없이 보고서만 작성. 운영 데이터(`%APPDATA%\ctxsnap`)를 건드리지 않았고, 재현 프로브는 `%TEMP%\ctxsnap_audit` 격리 경로에서만 실행했다.

## 1. Executive Summary

전체 상태는 양호하다. `pytest` 37개가 전부 통과했고 `pyright`도 오류 0개라서, 게이트가 커버하는 범위 안에서는 회귀가 없다. 저장 계층은 원자적 쓰기(`tempfile` + `os.replace`)와 스냅샷·인덱스·설정 동시 변경 시 롤백을 갖추고 있고, 경로 탈출 방지 validator, tombstone 기반 삭제 전파, DPAPI 민감정보 분리 등 설계가 일관된다.

그렇지만 복원 진입점 2곳에 `KeyError`가 확정적으로 재현됐고(비정상 스냅샷 파일 1개로 복원 동작이 예외로 중단된다), 동기화 엔진은 로컬 저장 실패를 무시한 채 원격 push와 상태 저장을 계속한다(재현됨). 삭제 흐름은 파일 선삭제·인덱스 후저장이라 인덱스 저장 실패 시 tombstone이 유실되고, 복원 시 실행되는 외부 프로그램 경로는 백업 가져오기 단계에서 검증되지 않는다. 데이터 손상 가능성은 낮지만 0은 아니다. 단일 인스턴스 가드가 없어서 프로세스를 2개 띄우면 last-writer-wins로 인덱스 갱신이 손실될 수 있다.

가장 먼저 고칠 문제는 `[ISSUE-001] root 누락 스냅샷 복원 KeyError`, `[ISSUE-002] 동기화 로컬 저장 실패 무시`, `[ISSUE-003] 삭제 시 tombstone 유실 가능` 3개다. 모두 수정 난이도가 낮고 영향 범위가 명확하다.

## 2. Project Understanding

### 목적

작업 맥락(폴더, 메모, TODO 3개, 태그, 최근 파일, 프로세스, 실행 중 앱)을 스냅샷으로 저장하고 나중에 폴더·터미널·VSCode·앱을 한 번에 복원하는 Windows 데스크톱 앱이다.

### 구조와 실행 흐름

- 진입점 [`ctxsnap_win.py`](ctxsnap_win.py:89)는 Qt 앱·트레이·핫키를 초기화하고 `ensure_storage()`로 저장소를 보장한 뒤 [`MainWindow`](ctxsnap/ui/main_window.py:463)를 띄운다.
- `MainWindow`는 섹션 믹스인 구조다. 스냅샷 CRUD는 [`snapshot_crud.py`](ctxsnap/ui/main_window_sections/snapshot_crud.py), 복원 액션은 [`restore_actions.py`](ctxsnap/ui/main_window_sections/restore_actions.py), 자동화(타이머·백업·Git 감지·동기화)는 [`automation.py`](ctxsnap/ui/main_window_sections/automation.py)에 있다.
- 서비스 레이어는 `SnapshotService`(rev·마이그레이션·tombstone), `RestoreService`(프로필), `SearchService`(자유/필드 검색), `BackupService`(가져오기·내보내기)다. 보안(`SecurityService`, DPAPI)과 동기화(`SyncEngine` + local/cloud_stub provider)는 `core/`에 있다.
- 저장 방식은 DB 없이 JSON 파일이다. `%APPDATA%\ctxsnap\` 아래 `snapshots/<id>.json`, `index.json`(검색 캐시), `settings.json`, `restore_history.json`(최대 200개), `sync_conflicts.json`(최대 500개), `sync_state.json`, `logs/ctxsnap.log`를 둔다.

### 외부 의존성

- 런타임: `PySide6==6.12.1`, `psutil>=5.9`. 빌드: `pyinstaller>=6.5`. 개발: `pytest`, `pytest-qt`, `pyright`.
- OS 종속 호출이 많다. `os.startfile`, `ctypes.windll`(실행 앱 열거·핫키·DPAPI), `RegisterHotKey`, `cmd.exe`/`wt`/`code` 실행이다. Windows 전용 설계이며 CI도 Windows에서만 돈다.
- 네트워크 의존성은 사실상 없다. 동기화 provider는 로컬 파일 기반이고, cloud provider는 stub이라 호출하면 `SyncProviderError`를 낸다. Git은 `git -C` 서브프로세스(타임아웃 5초)로만 조회한다.

## 3. Audit Coverage & Limitations

### 확인한 모듈

- 저장·마이그레이션·백업: [`app_storage.py`](ctxsnap/app_storage.py) 전체, [`snapshot_service.py`](ctxsnap/services/snapshot_service.py), [`backup_service.py`](ctxsnap/services/backup_service.py).
- 보안·동기화: [`core/security.py`](ctxsnap/core/security.py) 전체, [`core/sync/engine.py`](ctxsnap/core/sync/engine.py) 전체, `local.py`·`cloud_stub.py`.
- 복원: [`restore.py`](ctxsnap/restore.py) 전체, [`restore_actions.py`](ctxsnap/ui/main_window_sections/restore_actions.py) 전체, [`restore_service.py`](ctxsnap/services/restore_service.py).
- 생성·자동화: [`snapshot_crud.py`](ctxsnap/ui/main_window_sections/snapshot_crud.py) 전체, [`automation.py`](ctxsnap/ui/main_window_sections/automation.py) 전체, [`worker.py`](ctxsnap/core/worker.py), [`utils.py`](ctxsnap/utils.py) 전체.
- UI·검색: [`list_view.py`](ctxsnap/ui/main_window_sections/list_view.py), [`settings_backup.py`](ctxsnap/ui/main_window_sections/settings_backup.py) 전체, `dialogs/snapshot.py` 검증부, [`search_service.py`](ctxsnap/services/search_service.py), [`hotkey.py`](ctxsnap/ui/hotkey.py).
- 문서·설정: `README.md` 전체, `CLAUDE.md`, `gpt.md`, `requirements.txt`, `requirements-dev.txt`, `ctxsnap_win.spec`, `pyrightconfig.json`, `ruff.toml`, `.github/workflows/ci.yml`.

### 분석 도구와 수행한 테스트

- CodeGraph MCP(`codegraph_explore`)를 4회 사용했다. 진입점·저장 흐름, 복원 흐름, 보안·동기화, 다이얼로그 검증 흐름의 caller/callee와 영향 범위를 확인했고, 반환된 원문 소스를 그대로 인용 근거로 썼다. `muse.search`는 `shell=True`·`Popen` 등 위험 호출 전수에 썼다.
- `python -m pytest -q`를 실행했고 **37 passed**가 나왔다. DPAPI 테스트는 Windows라 스킵 없이 돌았다.
- `pyright`를 실행했고 **0 errors, 0 warnings**가 나왔다.
- 격리 재현 프로브 2건을 `%TEMP%\ctxsnap_audit`에서 실행했다. 결과는 아래 `ISSUE-001`·`ISSUE-002`에 기록했다.
- `AGENTS.md`·`GEMINI.md`는 저장소에 없어서 확인하지 못했다. `.specify/`도 없다고 나온다(6장 참조).

### 미확인 영역

- 두 개 프로세스 동시 실행, 디스크 가득 참, DPAPI 사용자 변경 같은 환경 결함은 실제로 일으키지 않았다. 관련 이슈는 코드 근거로만 `Likely`로 분류했다.
- `cloud_stub` provider는 의도된 stub이라 연동 테스트 대상에서 제외했다.
- Qt UI 전수 클릭 테스트는 하지 않았다. 대신 `offscreen` 기존 테스트와 코드 경로 추적으로 커버했다.
- 설치 프로그램(`installer/ctxsnap.iss`)과 빌드 산출물(`dist/`)은 감사 범위에서 제외했다.

## 4. Findings

### [ISSUE-001] `root`가 없는 스냅샷을 복원·열기하면 `KeyError`로 중단된다

- 위치: [`restore_actions.py:383`](ctxsnap/ui/main_window_sections/restore_actions.py:383) `_restore_by_id`, [`restore_actions.py:157`](ctxsnap/ui/main_window_sections/restore_actions.py:157) `open_selected_root`
- 심각도 및 우선순위: **Medium / 높음**
- 신뢰도: **Confirmed**
- 문제 및 발생 조건: 스냅샷 파일이 JSON으로는 유효하지만 `root` 키가 없으면(수동 편집·손상·구버전 잔재) 복원 실행이 `Path(snap["root"])`에서 `KeyError`를 낸다. `migrate_snapshot`은 `root`·`title`·`todos`를 보충하지 않아서 결함 파일이 그대로 통과한다.
- 실제 영향: 해당 스냅샷의 복원이 불가하고, 슬롯 예외라 사용자에게 원인 안내도 안 뜬다. 정상 파일의 복원에는 영향이 없다.
- 코드·테스트 근거: `_restore_by_id`는 `if not snap: return`만 검사하고 바로 `snap["root"]`를 인덱싱한다. 기존 테스트는 `root`가 항상 있는 픽스처만 쓴다.
- 반증 검토 및 보호 장치: `_create_snapshot`은 항상 `root`를 채우므로 정상 생성 경로에서는 발생하지 않는다. `resolve_vscode_target`은 `.get`으로 방어돼 있어서 같은 파일도 VSCode 타깃 판별은 죽지 않는다. 다이얼로그의 폴더 검증도 이 경로와 무관하다.
- 호출 관계 및 영향 범위: `_restore_by_id` ← `restore_selected`·`restore_last`·복원 기록 재실행. `open_selected_root` ← 목록 액션. 둘 다 같은 결함 파일을 만나면 죽는다.
- 권장 수정 방향: `snap.get("root", "")`로 읽고 비어 있으면 "스냅샷 파일 손상" 경고를 띄운 뒤 중단한다. `vscode_workspace`·`todos` 접근도 같은 방식으로 방어한다.
- 회귀 테스트: `root` 키가 없는 스냅샷 파일을 넣고 미리보기 OFF 상태에서 `_restore_by_id`를 호출하면, 예외 없이 경고 경로를 타고 복원 기록에 실패가 남지 않아야 한다. 정상 스냅샷은 기존처럼 복원돼야 한다.

### [ISSUE-002] 동기화가 로컬 저장 실패를 무시하고 push·상태 저장까지 진행한다

- 위치: [`engine.py:266-324`](ctxsnap/core/sync/engine.py:266) `SyncEngine.sync`
- 심각도 및 우선순위: **Medium / 높음**
- 신뢰도: **Confirmed**
- 문제 및 발생 조건: 병합 결과를 디스크에 쓰는 `save_snapshot_file`(267행)과 `save_json`(291·323행)의 반환값을 검사하지 않는다. 디스크 가득 참·권한 오류 등으로 로컬 저장이 실패해도 원격 push와 `sync_state.json` 저장이 계속되고, 결과는 `snapshot_count` 정상으로 보고된다.
- 실제 영향: 로컬과 원격이 엇갈린 채 "동기화됨" 상태가 기록된다. 다음 동기화는 성공한 것처럼 보이는 커서를 기준으로 돌아서 유실된 로컬 반영을 감지하지 못할 수 있다.
- 코드·테스트 근거: 격리 프로브에서 `save_snapshot_file`을 실패로 주입하고 실제 `sync()`를 돌렸더니 원격 payload에 1건이 push됐다(`REPRO2: pushed= 1 snapshot_count= 1`). 기존 `test_sync_engine.py` 5건은 저장 실패 경로를 다루지 않는다.
- 반증 검토 및 보호 장치: 호출부 `_run_scheduled_sync`는 `sync()` 예외는 잡지만, 이 경우는 예외가 아니라 정상 반환이라 보호가 안 된다. `provider.push` 자체의 예외는 호출부에서 처리된다.
- 호출 관계 및 영향 범위: `_run_scheduled_sync` ← 동기화 타이머·설정 다이얼로그 수동 동기화. `sync_state.last_cursor`와 원격 payload가 함께 오염된다.
- 권장 수정 방향: 세 군데 저장 실패 중 하나라도 나면 예외를 내서 push 전에 중단하고, 호출부가 "동기화 실패"로 보고하게 한다. `_record_conflicts`의 저장 실패도 최소 로그 + 상태 반영을 한다.
- 회귀 테스트: 로컬 스냅샷 저장을 실패로 주입한 채 `sync()`를 돌리면, 예외가 나고 원격 payload 파일이 갱신되지 않으며 `sync_state.json` 커서도 그대로여야 한다.

### [ISSUE-003] 삭제가 파일 선삭제·인덱스 후저장이라 tombstone이 유실될 수 있다

- 위치: [`snapshot_crud.py:735-758`](ctxsnap/ui/main_window_sections/snapshot_crud.py:735) `delete_selected`
- 심각도 및 우선순위: **Medium / 높음**
- 신뢰도: **Likely**
- 문제 및 발생 조건: 파일을 먼저 `unlink`하고 그 다음에 tombstone 포함 인덱스를 저장한다. 인덱스 저장이 실패하면 파일은 이미 지워졌는데 tombstone은 디스크에 남지 않는다.
- 실제 영향: 다음 동기화 때 원격에 살아 있는 같은 id 스냅샷이 로컬에 다시 내려와서(부활), 사용자가 지운 스냅샷이 되살아난다. 디스크 인덱스에는 삭제된 항목이 그대로 남아 "파일 없음" 유령 항목으로도 보인다.
- 코드·테스트 근거: 저장 실패 분기가 `return`만 하고 파일 복구를 시도하지 않는 순서가 코드에 그대로 보인다. 삭제·tombstone 관련 테스트가 없다.
- 반증 검토 및 보호 장치: `save_json` 자체는 원자적이라 인덱스 파일이 반쯤 쓰이지는 않는다. `save_snapshot`·`_update_snapshot` 등 다른 쓰기 경로는 롤백을 갖추고 있어서, 이 삭제 경로만 순서가 역전돼 있다.
- 호출 관계 및 영향 범위: 목록 삭제 ← `delete_selected` 한 곳. 유실된 tombstone은 `SyncEngine._merge_tombstones`의 판단 재료라 동기화 전체에 파급된다.
- 권장 수정 방향: 순서를 뒤집는다. 인덱스(tombstone 포함) 저장 성공을 먼저 확정하고, 그 다음에 파일을 지운다. 파일 삭제 실패는 경고 후 유지한다.
- 회귀 테스트: 인덱스 저장을 실패로 주입한 채 삭제하면 스냅샷 파일이 그대로 있고 인덱스·tombstone도 변경 전과 같아야 한다. 저장 성공 시에는 파일 삭제 + tombstone 기록이 함께 있어야 한다.

### [ISSUE-004] 복원 시 실행되는 프로그램 경로가 백업 가져오기 단계에서 검증되지 않는다

- 위치: [`utils.py:273-323`](ctxsnap/utils.py:273) `restore_running_apps` ← [`restore_actions.py:408-418`](ctxsnap/ui/main_window_sections/restore_actions.py:408), 가져오기 검증 [`settings_backup.py:181-197`](ctxsnap/ui/main_window_sections/settings_backup.py:181)
- 심각도 및 우선순위: **Medium / 중간**
- 신뢰도: **Likely**
- 문제 및 발생 조건: 스냅샷의 `running_apps[].exe`·`cmdline`이 복원 시 그대로 `subprocess.Popen`으로 실행된다. 백업 가져오기는 `id`만 basename-safe로 검증하고 `exe`·`cmdline` 내용은 검사하지 않는다. 공격자가 만든 백업을 가져온 사용자가 "앱 복원"에 체크하고 복원하면 임의 로컬 프로그램이 실행된다.
- 실제 영향: 존재하는 경로라는 검사(`Path.exists`)는 있지만, `cmd.exe` 같은 정상 바이너리에 악성 인자를 붙인 형태는 막지 못한다. 다만 파일 선택·가져오기·체크·복원 확인까지 사용자 행동이 여러 단계 필요해서 원격 단독 익스플로잇은 아니다.
- 코드·테스트 근거: `restore_running_apps`는 `launch_cmd = cmdline or [exe]`를 존재 검사만 하고 실행한다. `apply_imported_backup`의 per-snapshot 검증은 `is_valid_snapshot_id`와 `migrate_snapshot`뿐이다. 관련 테스트는 redaction만 다룬다.
- 반증 검토 및 보호 장치: 기본값 `open_running_apps=False`라서 사용자가 직접 켜야 한다. 미리보기 다이얼로그에서 실행 대상을 고를 수 있다. 정상 사용(자신이 만든 스냅샷)에서는 문제가 없다.
- 호출 관계 및 영향 범위: `_restore_by_id` → `restore_running_apps` → `Popen`. 오염원은 외부 백업 파일 1곳이다.
- 권장 수정 방향: 가져오기 시 `exe`는 절대경로·존재 여부, `cmdline`은 길이·인자 개수 상한으로 정규화하고, 의심 항목은 가져오기 결과에 경고한다. 복원 미리보기에서 실행 대상 전체 경로를 보여준다.
- 회귀 테스트: `cmdline`에 비정상 인자가 든 백업을 가져오면 해당 항목이 제거되거나 경고되고, 복원 미리보기에는 정리된 대상만 나와야 한다.

### [ISSUE-005] VSCode 열기에 `shell=True`로 스냅샷 경로를 넘긴다

- 위치: [`restore.py:98-100`](ctxsnap/restore.py:98) `open_vscode_at`
- 심각도 및 우선순위: **Low / 중간**
- 신뢰도: **Likely**
- 문제 및 발생 조건: `subprocess.Popen([code, str(target)], shell=True)`에서 `target`은 스냅샷의 `vscode_workspace`·`root`에서 온다. Windows에서는 `&`가 파일명에 합법이라, 그런 이름의 디렉터리를 가리키는 스냅샷을 복원하면 `cmd.exe`가 메타문자를 해석할 여지가 있다.
- 실제 영향: 공격자가 피해자 PC에 해당 이름의 디렉터리를 미리 만들어야 해서 단독 악용은 어렵다. 그래도 `shell=True`는 불필요하다(`.cmd` 실행 때문이라는 주석이 있으나 리스트 인자라 `shell=False`로도 동작한다).
- 코드·테스트 근거: `rg` 전수에서 `shell=True`는 이 1곳뿐이고, 터미널·앱 복원은 이미 `shell=False`다. 관련 테스트가 없다.
- 반증 검토 및 보호 장치: `resolve_vscode_target`이 존재하지 않는 경로는 버리고 홈으로 폴백해서, 존재하지 않는 주입 문자열은 실행까지 안 간다.
- 호출 관계 및 영향 범위: `open_selected_vscode`·`_restore_by_id`(기본값 ON) → `open_vscode_at`.
- 권장 수정 방향: `shell=False`로 바꾼 뒤 `.cmd`·`code` 경로에서 동작을 확인한다.
- 회귀 테스트: 이름에 `&`·공백이 든 디렉터리를 스냅샷 root로 복원해도 의도한 경로 1곳만 열리고, `code`가 없으면 "설치 필요" 안내가 나와야 한다.

### [ISSUE-006] Git 조회 출력이 로케일로 디코딩돼 한글이 깨질 수 있다

- 위치: [`utils.py:360-369`](ctxsnap/utils.py:360) `git_title_suggestion`, [`utils.py:382-401`](ctxsnap/utils.py:382) `git_state_details`
- 심각도 및 우선순위: **Low / 낮음**
- 신뢰도: **Likely**
- 문제 및 발생 조건: `subprocess.check_output(..., text=True)`에 `encoding` 지정이 없어서 한국어 Windows(cp949)에서는 git이 낸 UTF-8 출력(한글 브랜치명·커밋 제목)이 잘못 디코딩된다.
- 실제 영향: 제목 자동 추천과 `git_state` 표시가 깨진다. 상태 비교 키(`git_state_key`)는 브랜치·sha 위주라 자동 스냅샷 중복 판단이 오작동할 정도는 아니지만, 한글 제목이 깨진 채 저장될 수 있다.
- 코드·테스트 근거: 7차례 `check_output` 호출 모두 `encoding`이 없다. `test_git_helpers`는 ASCII 픽스처만 쓴다.
- 반증 검토 및 보호 장치: 호출마다 `timeout=5`가 있고 예외는 `None` 반환으로 흡수된다. `porcelain` 파싱은 ASCII라 영향이 없다.
- 호출 관계 및 영향 범위: 스냅샷 생성·자동 스냅샷·제목 추천. 읽기 전용 조회라 쓰기 손상은 없다.
- 권장 수정 방향: 모든 git 호출에 `encoding="utf-8", errors="replace"`를 지정한다.
- 회귀 테스트: 한글 브랜치·한글 커밋 메시지가 든 임시 저장소에서 `git_title_suggestion`이 깨지지 않고 `git_state_details`가 정상 파싱돼야 한다.

### [ISSUE-007] 백그라운드 최근 파일 갱신이 삭제와 경합하면 삭제된 파일이 부활한다

- 위치: [`automation.py:306-351`](ctxsnap/ui/main_window_sections/automation.py:306) `_on_recent_files_ready` ↔ [`snapshot_crud.py:718-760`](ctxsnap/ui/main_window_sections/snapshot_crud.py:718) `delete_selected`
- 심각도 및 우선순위: **Low / 중간**
- 신뢰도: **Likely**
- 문제 및 발생 조건: 백그라운드 스캔(`recent_files_background=True`)이 도는 동안 사용자가 같은 스냅샷을 삭제하면, 완료 콜백이 파일을 다시 쓰고 인덱스에도 올린다(삭제 검사가 없다). 다음 동기화의 `_load_local_snapshots`는 이 고아 파일을 정상 스냅샷으로 읽어들인다.
- 실제 영향: 지운 스냅샷이 목록·동기화에 다시 나타난다. 스캔 기본 제한이 2초라 경합 창은 짧지만, 큰 폴더에서는 매번 열린다.
- 코드·테스트 근거: `_on_recent_files_ready`는 `load_snapshot_raw`가 `None`이면 복귀하지만, 삭제가 그 사이(로드 후 저장 전)에 나면 막지 못한다. 워커·삭제 경합 테스트가 없다.
- 반증 검토 및 보호 장치: 스캔 시작 시 `_recent_workers` 중복 방지가 있고, 종료 시 스레드 정리도 한다. `delete_selected`가 확인 다이얼로그를 거쳐서 우연한 동시성은 드물다.
- 호출 관계 및 영향 범위: `RecentFilesWorker.finished` → `_on_recent_files_ready` → 스냅샷 파일+인덱스 쓰기. `closeEvent`는 대기 중 워커를 정리하지만 삭제 경합은 안 막는다.
- 권장 수정 방향: 저장 직전에 "id가 인덱스에 아직 있는가"를 확인하고, 없으면 파일 쓰기를 건너뛴다. 삭제 시 진행 중 워커(`_recent_workers[sid]`)가 있으면 완료를 기다리거나 취소한다.
- 회귀 테스트: 스캔 대기 중 삭제한 뒤 완료 신호를 보내면 파일이 다시 생기지 않고 인덱스에도 항목이 없어야 한다.

### [ISSUE-008] 스냅샷 id가 같은 초에 충돌할 수 있다

- 위치: [`app_storage.py:540-543`](ctxsnap/app_storage.py:540) `gen_id`
- 심각도 및 우선순위: **Low / 낮음**
- 신뢰도: **Likely**
- 문제 및 발생 조건: id가 `"%Y%m%d-%H%M%S-3자리 난수"`라서 같은 초에 2건을 만들면 1/900 확률로 충돌한다. 수동 다이얼로그는 모달이라 드물지만, 타이머·Git 자동 스냅샷과 수동 생성이 같은 초에 겹치면 가능하다.
- 실제 영향: 같은 파일명을 덮어써서 먼저 만든 스냅샷이 조용히 사라지고, 인덱스에는 같은 id 항목이 2개 쌓인다(선택·삭제가 첫 항목에만 걸린다).
- 코드·테스트 근거: `save_snapshot`은 id 중복 검사를 안 하고 인덱스 선두에 무조건 `insert`한다. id 생성·충돌 테스트가 없다.
- 반증 검토 및 보호 장치: `_create_snapshot`의 중복 검사는 title+root 기준이라 id 충돌과 무관하지만, 같은 초에 같은 title+root면 먼저 걸러질 수도 있다. 자동 스냅샷 제목에는 분 단위 시각이 들어가서 수동 건과 title이 다르면 검사를 통과한다.
- 호출 관계 및 영향 범위: `_create_snapshot` ← 수동·빠른·자동 3경로, 전부 `gen_id` 1곳을 쓴다.
- 권장 수정 방향: 난수를 6자리 이상으로 늘리거나 `uuid4().hex[:8]`를 붙인다. `save_snapshot`에서 인덱스 id 중복을 방어한다.
- 회귀 테스트: 같은 초에 1000건을 연속 생성해도 파일·인덱스 id가 전부 유일해야 한다.

### [ISSUE-009] 검색어 입력마다 스냅샷 파일 전체를 UI 스레드에서 읽는다

- 위치: [`list_view.py:145-151`](ctxsnap/ui/main_window_sections/list_view.py:145) `refresh_list` → [`search_service.py:58-139`](ctxsnap/services/search_service.py:58) `matches_item`
- 심각도 및 우선순위: **Low / 낮음**
- 신뢰도: **Likely**
- 문제 및 발생 조건: 필드 검색·자유 검색 모두 캐시(`search_blob`)에 없으면 항목마다 `load_snapshot`(파일 읽기 + DPAPI 복호화)을 동기 호출한다. 키 입력마다 전체 목록을 스캔하므로 스냅샷 수백 개 + 암호화 조합에서 입력이 버벅인다.
- 실제 영향: 기능 오작동이 아니라 반응성 저하다. DPAPI 복호화는 항목마다 수 ms라 체감이 될 수 있다.
- 코드·테스트 근거: `SearchService` 테스트는 1건 매칭만 하고, 목록 규모·스레딩 테스트는 없다. 워커로 빼야 한다는 CLAUDE.md 규칙이 있지만 검색은 예외로 남아 있다.
- 반증 검토 및 보호 장치: 페이지네이션(`list_page_size`) 덕분에 렌더는 잘리지만, 필터 스캔 자체는 전체를 돈다. DPAPI 미사용·소규모에서는 체감이 없다.
- 호출 관계 및 영향 범위: 검색 입력 → `refresh_list` → 전 항목 `matches_item` → 디스크·DPAPI. 복원·저장 경로와는 무관하다.
- 권장 수정 방향: 디바운스(예: 200ms) + 백그라운드 매칭 후 결과만 UI 반영을 권장한다. 당장은 복호화 실패 항목 캐싱만으로도 완화된다.
- 회귀 테스트: 스냅샷 500건 + DPAPI 조건에서 검색어 입력 후 500ms 안에 목록이 갱신되고, 입력 중 UI가 멈추지 않아야 한다.

### [ISSUE-010] 자동 스냅샷 중복 검사가 구형 root 표기와 안 맞는다

- 위치: [`snapshot_crud.py:196-207`](ctxsnap/ui/main_window_sections/snapshot_crud.py:196) `_is_duplicate_auto_snapshot`
- 심각도 및 우선순위: **Low / 낮음**
- 신뢰도: **Likely**
- 문제 및 발생 조건: 비교식이 `str(it.get("root", "")) != str(root_path.resolve())`라서, 인덱스에 절대경로가 아닌 형태로 남은 구형 항목과는 절대 일치하지 않는다. 지문(`auto_fingerprint`)이 같아도 root 문자열이 다르면 중복 저장을 막지 못한다.
- 실제 영향: 같은 내용의 자동 스냅샷이 주기마다 쌓인다. 보관 정책(`archive_after_days`)이 꺼져 있으면(기본값 0) 그대로 방치된다.
- 코드·테스트 근거: `_create_snapshot`은 항상 `str(root_path.resolve())`로 저장하지만, 구형·가져온 항목은 그 보장이 없다. `_safe_path_equals` 같은 정규화 비교가 바로 옆 함수에 있는데 여기만 쓰지 않았다.
- 반증 검토 및 보호 장치: 새 버전에서 만든 항목끼리는 형식이 통일돼서 재현이 안 된다. 타이머 대기(`_auto_snapshot_prompt`)라 영향도 시간당 1건 수준이다.
- 호출 관계 및 영향 범위: `_run_auto_snapshot` → `_is_duplicate_auto_snapshot`. 자동 경로 전용이다.
- 권장 수정 방향: `_safe_path_equals`로 비교하거나, 비교 전에 양쪽을 `resolve()` 정규화한다.
- 회귀 테스트: root가 `C:/Repo`·`c:/repo/` 등 표기만 다른 인덱스 항목이 있어도 같은 지문이면 자동 저장이 생략돼야 한다.

### [ISSUE-011] 단일 인스턴스 가드가 없어 두 프로세스가 인덱스를 덮어쓴다

- 위치: [`ctxsnap_win.py:89-115`](ctxsnap_win.py:89) `main`, [`app_storage.py:232-261`](ctxsnap/app_storage.py:232) `save_json`
- 심각도 및 우선순위: **Medium / 중간**
- 신뢰도: **Likely**
- 문제 및 발생 조건: 앱 중복 실행을 막는 잠금·단일 인스턴스 검사가 없다. 트레이 상주 + 창 닫기 최소화 모델이라 사용자가 실수로 2개를 띄우기 쉽고, 두 프로세스가 각자 읽은 인덱스를 `save_json`으로 덮어쓰면 한쪽 갱신이 조용히 사라진다.
- 실제 영향: 스냅샷 파일 자체는 남지만 인덱스 항목·설정 변경이 손실된다. 파일 단위 원자성(`os.replace`)은 보장되지만 프로세스 간 조정은 없다.
- 코드·테스트 근거: 진입점에 잠금 관련 코드가 없고, `QSystemTrayIcon` 중복도 허용된다. 관련 테스트가 없다.
- 반증 검토 및 보호 장치: 자동 스냅샷 타이머가 프로세스마다 돌지만 내용은 지문 중복 검사로 걸러질 수 있다. 설정·인덱스는 그렇지 않다.
- 호출 관계 및 영향 범위: 전역. 모든 쓰기 경로(`save_json` 호출 35곳)가 같은 경쟁에 노출된다.
- 권장 수정 방향: 시작 시점 파일 잠금(예: `msvcrt.locking` on lockfile) 또는 `QLocalServer` 단일 인스턴스로 묶고, 두 번째 실행은 기존 창을 앞으로 가져온다.
- 회귀 테스트: 인스턴스 A·B를 띄우고 각각 스냅샷을 만들면, 두 항목이 모두 인덱스에 남아야 한다. 두 번째 실행은 새 창 대신 기존 창 활성화로 끝나야 한다.

### 도달하지 못한 코드·과장하지 않기로 한 항목

- `load_json`의 손상 파일 rename은 Windows에서 대상이 이미 있으면 예외가 나지만, 바깥 `except`가 받아서 기본값으로 복귀한다. 크래시는 아니라 이슈로 올리지 않았다.
- `ensure_storage` 초기 생성 쓰기가 비원자적이지만 첫 실행 1회에 한하고 `load_json`이 손상을 흡수하므로 제외했다.
- 자동 백업 파일명의 초 단위 충돌은 덮어쓰기 1건 수준이라 제외했다.
- `migrate_settings`가 `schema_version`을 `max(2, ...)`로만 올리는 것은 구버전 다운그레이드 지원 포기로 보이며 결함이 아니다.

## 5. Potential Functional Gaps

### 확인된 공백

- **프로세스 간 쓰기 조정 없음.** 파일 잠금·단일 인스턴스가 없어서 [ISSUE-011]로 연결된다. JSON 파일 저장 방식의 구조적 한계다.
- **동기화 저장 실패 시 중단 없음.** [ISSUE-002]와 같다. 엔진이 저장 결과를 안 본다.
- **삭제-동기화 순서 보장 없음.** [ISSUE-003]과 같다.

### 가능성 높은 공백

- **가져온 스냅샷 내용 검증 부족.** id 검증·마이그레이션만 있고 `exe`·`cmdline`·초대형 필드에 상한이 없다. [ISSUE-004]의 한 원인이다. 초대형 백업(`import_backup_from_file`이 파일 전체를 메모리에 올린다)도 같은 범주다.
- **클라우드 동기화 미구현.** stub이 `SyncProviderError`를 내는 건 문서화된 단계적 구현이라 결함은 아니지만, 설정 UI에서 provider를 `cloud_stub`으로 고르면 예약된 동기화가 매번 실패 상태로 뜬다. 선택지 비활성화나 안내가 없다.

### 검증 필요 가설 (Speculative)

- **DPAPI 사용자·PC 변경 시 복호화 실패.** `CryptProtectData` 기본값은 사용자 범위라서 프로필 이전·도메인 변경 시 기존 암호 스냅샷이 `_security_error`로만 남을 수 있다. 실패 경고 경로는 갖춰져 있어서 데이터 손실은 아니지만, 복구 가이드(재암호화 절차)가 문서에 없다. 실제 이전 환경이 없어서 검증하지 않았다.
- **동기화 양쪽 rev·updated_at 동점 + 내용 동일 시 해시 비교 비용.** 동일 판정 로직은 있으나 대규모 목록에서 매 동기화마다 전수 해시를 돌린다. 수천 건 규모에서 느려질 수 있다는 가설이며 측정하지 않았다.

## 6. Documentation Mismatches

- **`.specify/`가 없다.** `CLAUDE.md`는 "Spec Kit 초기화: `.specify/` 있음", "활성 기능 없음 — `.specify/`만 준비"라고 쓰지만, 저장소 루트에 `.specify/`가 없다(`Test-Path` False). 스킬 경로(`.grok/skills` 등) 언급도 현재 트리와 안 맞는다.
- **`AGENTS.md`·`GEMINI.md`가 없다.** 감사 요청문에 두 파일 확인이 있었으나 저장소에 존재하지 않는다. 에이전트 규칙은 `CLAUDE.md` 1곳에만 있다.
- **"TODO 3개 필수" 표현.** `README.md`는 TODO 3개를 필수로 설명하지만, 설정에서 `capture_todos`를 끄면 TODO 없이 저장된다. 다이얼로그 동작과 일치하는 단서(`todos_enabled=False` 허용 테스트 존재)라서, 문서에 "설정으로 끌 수 있음" 한 줄이 빠진 정도다.
- 위 3건 외에 동작 메모(CLAUDE.md 운영 규칙 9개)와 코드·`gpt.md`는 일치했다. DPAPI search_blob 미저장, raw 저장 시 envelope 보존, redacted export 범위, tombstone 30일, `git -C` 판별, tombstone 미덮어쓰기 모두 코드와 같다.

## 7. Recommended Fix Plan

### 즉시 수정 (작고 확정적)

1. [ISSUE-001] 복원·열기 경로 `snap.get("root", "")` 방어 + 손상 안내. 예상 반나절.
2. [ISSUE-002] `SyncEngine.sync` 저장 실패 시 예외 후 중단. 예상 반나절. 1번과 의존성 없음.
3. [ISSUE-003] 삭제 순서 뒤집기(인덱스 저장 성공 후 파일 삭제). 예상 반나절. 2번과 함께 동기화 신뢰를 묶어서 검증한다.

### 안정성 개선 (이번 릴리스 권장)

4. [ISSUE-004] 백업 가져오기 검증(`exe`·`cmdline` 상한 + 경고) 및 복원 미리보기 전체 경로 표시. 예상 1-2일.
5. [ISSUE-005] `shell=False` 전환 + `.cmd` 동작 확인. 예상 반나절.
6. [ISSUE-007] 백그라운드 완료 콜백에 인덱스 존재 확인 + 삭제 시 워커 정리. 예상 반나절.
7. [ISSUE-011] 단일 인스턴스 잠금. 예상 1일. 2·3번과 묶으면 "저장 신뢰" 테마로 테스트가 깔끔하다.

### 구조 개선 (다음 릴리스)

8. [ISSUE-009] 검색 디바운스 + 백그라운드 매칭. 예상 2-3일.
9. [ISSUE-006] git 호출 UTF-8 고정. 예상 1시간. 자잘해서 먼저 해도 된다.
10. [ISSUE-008]·[ISSUE-010] id·지문 비교 정규화. 예상 반나절씩.
11. 클라우드 provider 선택 시 안내, 초대형 백업 상한, DPAPI 이전 가이드 문서화.

## 8. Test Recommendations

- **단위:** root 누락 스냅샷 복원(ISSUE-001), 저장 실패 주입 동기화(ISSUE-002), 삭제 실패 주입(ISSUE-003), 악성 `cmdline` 백업 가져오기(ISSUE-004), `&` 경로 VSCode 열기(ISSUE-005), 한글 git 저장소(ISSUE-006), 워커-삭제 경합(ISSUE-007), id 대량 생성 유일성(ISSUE-008), 표기 차이 root 중복 검사(ISSUE-010). 기존 `tests/` 패턴(`tmp_path`, `offscreen`) 그대로 확장하면 된다.
- **통합:** 백업 내보내기→가져오기→복원 전주기, 동기화 푸시→풀 왕복 + tombstone 부활 방지, DPAPI 켜고 끄고 마이그레이션 왕복.
- **E2E:** 미리보기 ON/OFF 복원, 삭제→동기화→재실행, 설정 가져오기 3전략(merge/overwrite/replace) 롤백 확인.
- **동시성:** 워커 실행 중 삭제·편집·앱 종료, 타이머 자동 스냅샷과 수동 생성 동시, 두 인스턴스 기동(ISSUE-011 수정 후).
- **플랫폼:** Windows 10/11 + 한국어 로케일을 기준으로 삼는다. macOS·Linux는 공식 미지원(README 향후 계획)이라 "동작 안 함"이 정상이며, 대신 비Windows에서 친절한 종료 메시지가 나오는지만 확인한다.

## 9. Final Assessment

- **기능 정확성:** 핵심(저장·복원·검색·백업·동기화)은 의도대로 동작하고 테스트 37건이 받친다. 결함은 비정상 입력·드문 타이밍에 몰려 있다.
- **안정성:** 정상 경로에서는 안정적이다. [ISSUE-001]처럼 결함 파일 1개가 UI 동작을 예외로 끊는 지점이 가장 체감된다.
- **데이터 무결성:** 원자적 쓰기·롤백이 잘 돼 있지만 [ISSUE-002]·[ISSUE-003]·[ISSUE-011] 세 곳이 구멍이다. 셋 다 "실패를 못 보고 지나간다"는 공통점이 있다.
- **오류 복구:** 설정·스냅샷·가져오기 경로의 롤백과 안전 백업은 충실하다. 동기화·삭제 경로만 복구가 약하다.
- **호환성:** Windows 전용으로 일관되게 짜여 있다. 한글 환경에서 git 제목 깨짐(ISSUE-006) 1건만 로케일 이슈다.
- **테스트 신뢰도:** `pytest` 37 passed + `pyright` 0 errors를 직접 확인했다. 다만 저장 실패·삭제·경합·보안 경계 테스트가 비어 있어서, 이번 보고서의 회귀 테스트 목록이 그 빈곳을 메운다.

**가장 먼저 수정할 3개:** [ISSUE-001] root 누락 복원 `KeyError`, [ISSUE-002] 동기화 저장 실패 무시, [ISSUE-003] 삭제 시 tombstone 유실 가능. 이유는 세 가지다. 재현·근거가 가장 확실하고, 수정이 작으며, 데이터 손상·동기화 오염과 직결된다.

## 10. 조치 결과 (2026-12-27)

보고서 지적 11건이 모두 코드에 반영됐고, 제품 코드 외에 테스트·문서만 손댔다.

- [ISSUE-001] 복원·열기 경로가 `snap.get("root", "")`로 읽고 손상 경고를 띄운다. 신규 i18n 키 `Snapshot file damaged`(en/ko) 추가.
- [ISSUE-002] `SyncEngine.sync`가 스냅샷·인덱스·상태 저장 실패 시 예외로 중단하고 push 전에 멈춘다. 충돌 큐 저장 실패는 경고 로그로 남긴다.
- [ISSUE-003] 삭제가 인덱스(tombstone 포함) 저장 성공을 먼저 확정한 뒤 파일을 지운다. 파일 삭제 실패 시 인덱스를 롤백한다.
- [ISSUE-004] 가져오기 단계와 복원 실행 단계 모두 `sanitize_restorable_apps`로 `exe`·`cmdline`을 검증·상한 처리한다. 미리보기 목록에 실행 인자도 표시하고 비-dict 항목을 건너뛴다.
- [ISSUE-005] `open_vscode_at`의 `shell=True`를 제거했다. `.cmd`·`.bat`는 `cmd.exe /d /s /c`에 인용된 형태로 넘기고 따옴표를 걷어낸다.
- [ISSUE-006] git 조회 7곳에 `encoding="utf-8", errors="replace"`를 지정했다.
- [ISSUE-007] 백그라운드 최근 파일 완료 콜백이 저장 직전 인덱스 존재를 확인하고, 삭제된 id면 쓰기를 건너뛴다.
- [ISSUE-008] `gen_id`를 `uuid4` 8자리 접미사로 바꿨고, 생성 시 인덱스·파일 중복을 확인한다.
- [ISSUE-009] 검색 입력에 200ms 디바운스를 걸었다. 전체 비동기 매칭은 목록 모델·선택 경합 위험이 커서 이번에는 제외하고 후속 과제로 남긴다.
- [ISSUE-010] 자동 스냅샷 중복 검사가 `_safe_path_equals`로 정규화 비교한다.
- [ISSUE-011] `QLocalServer` 단일 인스턴스 가드를 진입점에 추가했다. 두 번째 실행은 안내 후 종료되고, 기존 창이 앞으로 나온다. 실제 프로세스 2개로 감지를 검증했다.
- 문서: `CLAUDE.md`의 `.specify/` 초기화 표기를 현실(미초기화)으로 고쳤고, `README.md` TODO 필수 문구에 설정 면제 단서를 달았다.

검증: `pytest` **50 passed**(신규 13건 포함), `pyright` **0 errors**, `ruff check` 통과. `test_single_instance.py`는 격리된 서버 이름으로만 검증해서 상용 인스턴스와 간섭하지 않는다.
