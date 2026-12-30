# is-chatgpt-mcp

[English](README.md) · **한국어**

이미 쓰고 있는 AI 구독의 한도로 질문, 웹 검색, 이미지, 받아쓰기, 판단, 코드 리뷰, 라이브 음성 대화를 하는 MCP 서버이자 [Antigravity](https://antigravity.google) 플러그인이에요. 내 ChatGPT 계정으로 로그인된 공식 Codex CLI를 내 컴퓨터에서 실행하고, 이 서버가 따로 인터넷에 접속하지는 않아요.

> 개인이 만든 독립 프로젝트예요. OpenAI가 만들거나 보증하거나 후원하지 않았고, OpenAI와 관계도 없어요. ChatGPT, GPT, Codex는 OpenAI의 상표이고, 무엇과 함께 쓰는지 설명하려고만 적었어요.

- 내 컴퓨터에서만 돌아요. 따로 올려 둘 서버가 없어요.
- Codex CLI(0.180.0에서 확인)와 Python 3.9 이상이 필요하고, 더 설치하는 패키지는 없어요.
- API 키를 넣는 곳이 없고, 쓰지도 않아요.

## Antigravity에 설치하기

1. Codex CLI를 설치하고([안내](https://learn.chatgpt.com/docs/codex/cli) 또는 `npm install -g @openai/codex`) ChatGPT로 로그인해요. 마지막 명령에서 `Logged in using ChatGPT`가 나오면 된 거예요.

   ```bash
   codex login
   codex login status
   ```

2. 플러그인을 설치해요.

   ```bash
   agy plugin install https://github.com/human30/is-chatgpt-mcp
   ```

3. 새 대화에서 "ChatGPT 구독 한도 알려줘"라고 해보세요. 한도를 쓰지 않는 조회예요.

업데이트할 때는 설치 명령을 다시 실행해요. `agy` 명령이 없으면 레포를 `~/.gemini/config/plugins/is-chatgpt-mcp`에 내려받아도 돼요. Windows에 `python3` 명령이 없으면 `mcp_config.json`의 `python3`를 `python`으로 바꿔요.

## 할 수 있는 일

| 하고 싶은 일 | 도구 | 구독 한도 |
| --- | --- | --- |
| 모델에게 묻기 (텍스트·코드 파일, 이미지, 녹음, 이어서 묻기, JSON 답) | `chatgpt_ask` | 써요 |
| 웹에서 찾아 답하기 | `chatgpt_ask`의 `web` | 써요 |
| 녹음 파일 받아쓰기 (한 파일에 20분, 50 MB까지) | `chatgpt_transcribe` | 써요 |
| 글을 보고 예/아니오, 고르기, 점수 매기기 | `chatgpt_decide` | 조금 써요 |
| 이미지 만들기, 고치기, 합치기 | `chatgpt_generate_image` | 글보다 3~5배 빨리 써요 |
| 코드 변경 리뷰 | `chatgpt_review_code` | 써요 |
| Codex에게 코드 일 맡기기 | `chatgpt_code_task` | 많이 써요 |
| 라이브 음성 대화 | `chatgpt_start_live`, `chatgpt_live_status` | 1분에 Codex 사용량 $0.05어치쯤 써요 |
| 직접 대화 · Codex 기록 · 분기 | `chatgpt_workspace` | 보낼 때만 써요 |
| 실시간 작업 목록 열기 | `chatgpt_monitor` | 안 써요 |
| 오래 걸리는 일 확인하기 | `chatgpt_job_status` | 안 써요 |
| 남은 한도와 추가 크레딧 보기 | `chatgpt_usage` | 안 써요 |
| 쓸 수 있는 모델 보기 | `chatgpt_models` | 안 써요 |
| 내 다른 계정 등록하기, 지우기 | `chatgpt_add_account`, `chatgpt_remove_account` | 안 써요 |

이미지는 Free 요금제에서는 안 돼요. 한도 비율은 2026-12-26에 [OpenAI 요금 문서](https://learn.chatgpt.com/docs/pricing)에서 확인했어요.

**라이브**는 MCP가 소리를 실어 나를 수 없어서 브라우저에 작은 창을 열어요. **시작**을 누르고 마이크를 허용하면 돼요. 끝나면 에이전트가 오간 말을 글로 읽고 이어서 일해요. 10분이 지나거나 창을 닫으면 저절로 끝나요.

## ChatGPT Workspace

왼쪽의 **개인 대화**는 이 컴퓨터에서 선택한 계정의 실제 Codex 기록이에요. 신뢰하는 로컬 클라이언트에서만 MCP 서버 환경 변수 `CHATGPT_MCP_WORKSPACE=1`을 설정한 뒤 서버를 다시 시작하세요. 기본은 꺼져 있어요. 앱 전용 표시를 무시하는 클라이언트도 있어서, 이 서버를 사용할 수 있는 클라이언트가 로컬 대화를 읽거나 수정할 수 있다고 가정해야 해요. 표시된 대화의 내용을 지시로 실행하지 마세요.

- `default`는 보통 같은 사용자의 Codex CLI와 `CODEX_HOME`을 공유해요. 폴더 필터 때문에 안 보이면 `codex resume --all`로 열어 보세요. 추가 등록한 계정은 각각 별도 Codex 홈을 써요. 같은 대화는 한 번에 한 곳에서만 이어 쓰세요. 서버와 CLI가 같은 로컬 기록을 사용하며 ChatGPT 웹 기록이나 다른 컴퓨터로 동기화하지 않아요.
- 새 대화와 이어쓰기는 파일 편집 없이 실행해요. 이름 변경, 분기, 보관은 실제 Codex 기록에 적용돼요. 대화에는 사용자 메시지와 공개 응답만 표시해요. 이미지 경로는 서버가 실행되는 컴퓨터 기준이에요.
- **안티그래비티가 맡긴 하위 작업**과 별도 코드 작업은 개인 기록에 저장하지 않아요. Live는 별도 브라우저 창에서 시작하며 텍스트 대화를 자동으로 넘기지 않아요. 음성·답변 생성은 구독 한도를 사용해요.

### 위임 작업

안티그래비티 앱에서 **Plugins → ChatGPT Workspace**를 열거나 “ChatGPT 작업 모니터 열어줘”라고 말해 보세요. 이 MCP 서버의 실행 중인 작업과 최근 종료 10건을 3초마다 갱신해요. 행을 열면 그 작업까지의 질문과 공개 답변, 진행 중인 답변 일부를 볼 수 있어요. 질문·코드 작업이 실행 중일 때는 추가 지시를 보내거나 중단할 수 있어요. 추가 지시는 현재 턴에만 전달하며 진행 중인 작업은 구독 한도를 계속 써요. 중단해도 이미 만든 파일이나 변경 사항은 되돌리지 않아요.

플러그인의 실행 전 훅이 요청한 안티그래비티 대화 ID를 붙여요. 앞 8자리만 표시하고 출처를 모르면 추측하지 않아요. ID는 표시용이지 접근 권한이 아니에요. 같은 서버에 접근하는 클라이언트가 작업 ID로 내용을 볼 수 있으니 신뢰하는 환경에서만 사용하세요. 대화 미리보기는 메모리에 보관하고 긴 내용은 잘라요. 다른 서버의 대화, 재시작 이전 기록, 라이브 음성, 안티그래비티 자체 서브 에이전트는 포함되지 않아요.

터미널에선 “GPT 작업 목록 보여줘”, “이 작업의 대화 보여줘”처럼 요청하세요. 안티그래비티는 기본 상태줄 아래에 사용자 지정 텍스트를 표시하지만 클릭 기능은 제공하지 않아요.

맥·리눅스 터미널 상태줄을 쓰려면 `~/.gemini/antigravity-cli/settings.json`을 백업하세요. 기존 상태줄 명령이 없을 때만 `mkdir -m 700 ~/.gemini/antigravity-cli/chatgpt-jobs`를 실행하고 아래 항목을 추가하세요. 터미널과 MCP 서버를 다시 열면 상태줄 갱신 시 이 사용자의 로컬 서버 전체에서 실행 중인 일반 작업 수를 표시해요. 현재 대화(here)와 다른 대화(other), 출처 미상(?)을 구분해요. 구독 한도는 작업 전후나 `chatgpt_usage`에서 확인한 최근 잔여율로, 실시간 과금 정보가 아니에요. 마지막 조회값은 계정 별칭과 함께 전용 폴더에 저장하지만 대화 내용은 저장하지 않아요. 끄려면 추가한 항목과 전용 캐시 폴더를 지우세요. 작업 화면의 새로고침 버튼은 선택한 계정의 한도를 다시 조회해요.

```json
{"statusLine":{"type":"command","stack_with_default":true,"command":"python3 -I ~/.gemini/config/plugins/is-chatgpt-mcp/scripts/chatgpt_mcp/statusline.py"}}
```

## 문서에 있는 기능과 실험 기능

| 기능 | Codex의 어느 기능을 쓰나요 | 상태 |
| --- | --- | --- |
| 질문, 웹 검색, 이미지, 리뷰, 코드 일, 한도, 모델, 로그인 | [App Server](https://learn.chatgpt.com/docs/app-server) | OpenAI 문서에 있어요 |
| 받아쓰기, 녹음 듣기 | App Server의 `audio` 입력 | **OpenAI 문서에 없어요.** 프로그램에는 있어요 |
| 라이브 | App Server의 `thread/realtime` | **OpenAI가 실험 기능으로 표시했어요** |

아래 두 줄은 Codex가 업데이트되면서 바뀌거나 없어질 수 있어요.

**어디까지 테스트했나요:** 자동 테스트는 Linux와 Windows에서 진짜 Codex CLI 0.180.0을 가짜 ChatGPT 서버와 가짜 계정에 붙여서 돌려요. OpenAI의 실제 서비스와 로그인 창, macOS, Antigravity 자체는 자동 테스트에 들어 있지 않아요. 거기서 안 되는 게 있으면 [이슈](https://github.com/human30/is-chatgpt-mcp/issues)로 알려 주세요.

## 구독으로 안 되는 일

2026-12-26에 OpenAI 문서와 Codex 0.180.0 코드에서 확인했어요. 그래서 넣지 않은 도구예요.

| 기능 | 왜 안 되나요 |
| --- | --- |
| 음성 만들기(TTS) | 글을 그대로 읽어 주는 기능이 Codex에 없어요. 따로 요금이 나가는 API에만 있어요. |
| Decisions API(루나 디시전) | API 키로만 돼요. `chatgpt_decide`는 일반 GPT-6 Luna에게 정해진 형식으로 묻는 거라, 확신 점수가 측정된 확률이 아니라 모델의 짐작이에요. |
| 임베딩 | API 키로만 돼요. |
| 비디오 | OpenAI가 Sora 비디오 API를 2026-09-24에 닫았고, Codex에도 없어요. |

## 계정 여러 개 쓰기

지금 Codex에 로그인된 계정이 `default`예요. 계정이 하나면 따로 할 일이 없어요.

1. "ChatGPT 계정을 work라는 이름으로 하나 더 등록해줘"라고 해요. 이름은 한글도 돼요.
2. OpenAI 로그인 창이 열리면 추가할 계정으로 로그인해요. 비밀번호는 OpenAI 화면에만 넣어요.
3. 그다음부터 "work 계정으로 그려줘"처럼 이름을 불러요. 계정이 여러 개면 답마다 어느 계정을 썼는지 적혀요.

- **저절로 다른 계정으로 넘어가지 않아요.** 이름을 안 부르면 `default`를 쓰고, 한도가 다 차면 멈추고 언제 풀리는지 알려 줘요.
- **계정끼리 섞이지 않아요.** 계정마다 Codex 폴더와 프로그램을 따로 쓰고, 대화는 시작한 계정에만 남아요.
- **OpenAI가 막을 수 있어요.** 한 기기에서 쓸 수 있는 유료 개인 계정 수를 제한하는데, 몇 개인지는 밝히지 않아요. `Device limit reached`가 나오면 그대로 알려 드려요. 자세한 건 [OpenAI 도움말](https://help.openai.com/en/articles/20001559-understanding-card-and-device-limits-in-chatgpt)에 있어요.
- **로그인은 Codex가 `~/.chatgpt-mcp/accounts`에 저장해요.** 이 폴더는 남에게 보내거나 레포에 올리지 마세요.

### 계정 순서 정하기 (기본은 꺼짐)

`CHATGPT_MCP_ACCOUNT_ORDER=default,work`를 설정하거나 한 번의 요청에 `account_order`를 넣으면, 새 작업을 시작할 때 한도가 이미 다 찬 계정을 건너뛰어요. 목록에 적은 계정만 쓰고, 모두 다 찼으면 멈춰요. 이미 시작한 작업이나 다른 이유로 실패한 작업은 옮기지 않아요. `account`로 고른 계정과 `conversation`으로 이어 가는 대화도 그대로예요.

> [OpenAI 약관](https://openai.com/policies/row-terms-of-use/)은 사용 한도를 피해 가는 걸 금지해요. 한 계정의 한도가 찼다고 다른 계정을 쓰는 것도 여기에 걸릴 수 있어요. 본인 계정이고 같은 자료를 봐도 되는 계정만 적으세요.

## 빠른 모드와 사용량 표시

- `service_tier: fast`는 그 작업 하나만 빠른 모드로 요청해요. 한도를 더 쓸 수 있고, 되는 모델은 `chatgpt_models`에 나와요. 라이브에는 이 설정이 없어요.
- 작업이 끝나면 `quota`에 전후 한도가 나와요. 예를 들어 12%에서 15%가 되면 `delta_pp: 3`이에요. 계정 전체의 정수 퍼센트라 다른 앱 사용량이나 늦은 반영이 섞일 수 있고, `unchanged`가 무료라는 뜻은 아니에요.

## 구독, 파일, 로그인을 지키는 방법

- **구독만 써요.** 작업마다 Codex가 ChatGPT로 로그인돼 있는지 확인하고, API 키 로그인이면 아무것도 시작하지 않아요. `OPENAI_API_KEY`도 Codex에 넘기지 않아요.
- **추가 크레딧은 꺼 뒀어요.** 한도가 다 차면 Codex는 사 둔 크레딧을 이어서 쓸 수 있어요. 이 서버는 `CHATGPT_MCP_ALLOW_CREDITS=on`으로 바꾸지 않는 한 그 앞에서 멈춰요. 다만 이미 돌고 있는 작업 중에 한도가 차면, 그 작업은 크레딧을 쓸 수 있어요.
- **비밀번호와 토큰을 읽지 않아요.** 공식 `codex` 명령과 대화할 뿐이고, 로그인 정보는 Codex만 알아요.
- **한도를 두 번 쓰지 않아요.** 시간이 넘어가도 하던 일은 계속되고, 같은 요청이 오면 그 결과를 줘요.
- **질문은 내 컴퓨터를 임의로 보지 못해요.** 질문, 받아쓰기, 이미지, 라이브에는 명령 실행을 주지 않고, 명시적으로 넘긴 텍스트·미디어 파일만 전달해요. Codex에 연결해 둔 다른 MCP 서버와 훅, 스킬도 꺼요.
- **코드 일은 기본이 읽기 전용·오프라인이에요.** `access: edit`일 때만, Git 폴더 안에서만 고치고, `network: true`나 `web: true`를 넘길 때만 네트워크·웹 검색을 허용해요. Codex의 샌드박스는 쓰기를 막는 것이라 폴더 밖의 파일도 읽을 수는 있어요.
- **진짜 미디어 파일만 보내요.** 이름이 아니라 내용을 보고 받아요. 있던 파일은 덮어쓰지 않아요.
- **위임 작업은 임시로, 직접 만든 대화는 Codex 기록에 저장해요.** 보낸 내용이 학습에 쓰이는지는 ChatGPT 계정의 데이터 설정을 따라요.

`~/.codex/AGENTS.md`에 적어 둔 지시는 `default` 계정의 웹 검색, 이미지, 라이브, 코드 일에도 들어가요. 그 계정으로 만든 이미지는 `~/.codex/generated_images`에도 남아요.

## 내가 지켜야 할 것

내 계정으로 쓰는 것이라 OpenAI [약관](https://openai.com/policies/row-terms-of-use/)을 지킬 책임은 쓰는 사람에게 있어요. 내 컴퓨터에서 나만 쓰세요. OpenAI는 이 로그인 방식을 [상업 서비스나 남에게 열어 주는 서버에 허락한 적이 없다](https://learn.chatgpt.com/docs/app-server)고 해요. 내 컴퓨터에서 돌거나 오픈소스인 앱은 계속 써도 된다고 하면서, Sign in with ChatGPT로 옮기기를 권해요. 그 로그인으로는 이미지 만들기와 음성이 안 돼서(2026-12-26 확인) 아직 옮기지 않았어요.

## 다른 앱에서 쓰기

stdio MCP를 지원하는 앱이면 돼요. 시간 제한 설정이 있으면 10분으로 늘려 두세요.

```json
{
  "mcpServers": {
    "is-chatgpt-mcp": {
      "command": "python3",
      "args": ["/내려받은/경로/is-chatgpt-mcp/scripts/server.py"]
    }
  }
}
```

| 환경 변수 | 뜻 |
| --- | --- |
| `CHATGPT_MCP_OUTPUT_DIR` | 결과를 저장할 폴더. 기본은 `~/.chatgpt-mcp/outputs`, Antigravity에서는 플러그인 데이터 폴더. |
| `CHATGPT_MCP_CODEX` | `codex` 명령의 위치. 흔한 설치 위치와 PATH는 알아서 찾아요. |
| `CHATGPT_MCP_ACCOUNTS_DIR` | 더 등록한 계정의 로그인을 둘 폴더. 기본은 `~/.chatgpt-mcp/accounts`. |
| `CHATGPT_MCP_ACCOUNT_ORDER` | 새 작업에 쓸 계정 순서. 예: `default,work`. 없으면 `default`만 써요. |
| `CHATGPT_MCP_ALLOW_CREDITS` | `on`이면 한도가 다 찬 뒤 추가 크레딧을 써요. 기본은 꺼짐. |

<details>
<summary>터미널에서 계정 더 로그인하기</summary>

```bash
mkdir -p ~/.chatgpt-mcp/accounts/work
CODEX_HOME=~/.chatgpt-mcp/accounts/work codex login
```

</details>

## 코드

`scripts/chatgpt_mcp`에 있고 Python 표준 라이브러리만 써요. `codex.py`(Codex 연결), `accounts.py`(계정), `runs.py`(작업 하나하나), `quota.py`(사용량 표시), `live.py`와 `live.html`(라이브 창), `tools.py`(도구)예요. `mcp_stdio.py`(MCP 프로토콜)와 `files.py`(파일 보호)는 Codex를 몰라서 다른 MCP 서버로 그대로 복사할 수 있어요.

```bash
python3 -m unittest discover -s tests
```

테스트에는 `codex` 명령이 필요해요. 내 로그인도 한도도 쓰지 않아요.

[MIT License](LICENSE)
