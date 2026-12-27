# ChatGPT MCP

내 컴퓨터에 설치된 공식 Codex를 불러서, **ChatGPT 구독 한도로** 질문, 웹 검색, 이미지, 받아쓰기, 판단, 코드 리뷰, 라이브 음성 대화를 하는 MCP 서버예요. Antigravity 플러그인으로 바로 설치되고, stdio MCP를 쓰는 다른 앱에서도 돼요.

- 내 컴퓨터에서만 돌아요. 따로 띄워 두거나 올려 둘 서버가 없어요.
- Codex CLI(0.180.0에서 확인)와 Python 3.9 이상이 필요하고, 더 설치하는 패키지는 없어요.
- API 키를 넣는 곳이 없어요. 토큰당 요금이 나가는 길은 쓰지 않아요.

## Antigravity에 설치하기

1. Codex를 최신으로 올리고 로그인을 확인해요. `Logged in using ChatGPT`라고 나오면 된 거예요. 아니면 `codex login`을 하고 ChatGPT를 골라요.

   ```bash
   codex update
   codex login status
   ```

2. 내려받아 설치해요.

   ```bash
   git clone https://github.com/human30/chatgpt-mcp ~/chatgpt-mcp
   agy plugin install ~/chatgpt-mcp
   ```

3. 새 대화에서 "ChatGPT 구독 한도 알려줘"라고 해보세요. 한도를 쓰지 않는 조회예요.

Codex가 없으면 [설치 안내](https://learn.chatgpt.com/docs/codex/cli)를 보거나 `npm install -g @openai/codex`로 설치해요. `agy` 명령이 없으면 2번 대신 폴더를 바로 넣어도 돼요.

```bash
git clone https://github.com/human30/chatgpt-mcp ~/.gemini/config/plugins/chatgpt
```

업데이트할 때는 `git -C ~/chatgpt-mcp pull`을 하고 설치 명령을 다시 실행해요. Windows에서 `python3` 명령이 없으면 `mcp_config.json`의 `python3`를 `python`으로 바꿔요.

## 할 수 있는 일

| 하고 싶은 일 | 도구 | 구독 한도 |
| --- | --- | --- |
| ChatGPT 모델에게 묻기 (이미지, 녹음, 이어서 묻기, JSON 답) | `chatgpt_ask` | 써요 |
| 웹에서 찾아 답하기 | `chatgpt_ask`의 `web` | 써요 |
| 녹음 파일 받아쓰기 (한 파일에 20분, 50 MB까지) | `chatgpt_transcribe` | 써요 |
| 글을 보고 예/아니오, 고르기, 점수 매기기 | `chatgpt_decide` | 조금 써요 |
| 이미지 만들기, 고치기, 합치기 | `chatgpt_generate_image` | 글보다 3~5배 빨리 써요 |
| 코드 변경 리뷰 | `chatgpt_review_code` | 써요 |
| Codex에게 코드 일 맡기기 | `chatgpt_code_task` | 많이 써요 |
| 라이브 음성 대화 | `chatgpt_start_live`, `chatgpt_live_status` | 1분에 Codex 사용량 $0.05어치쯤 써요 |
| 오래 걸리는 일 확인하기 | `chatgpt_job_status` | 안 써요 |
| 남은 한도와 추가 크레딧 보기 | `chatgpt_usage` | 안 써요 |
| 쓸 수 있는 모델 보기 | `chatgpt_models` | 안 써요 |
| 다른 ChatGPT 계정 등록하기, 지우기 | `chatgpt_add_account`, `chatgpt_remove_account` | 안 써요 |

이미지는 Free 요금제에서는 안 돼요. 한도 비율은 2026-12-26에 [OpenAI 요금 문서](https://learn.chatgpt.com/docs/pricing)에서 확인했어요.

### 라이브는 이렇게 돼요

MCP는 소리를 실어 나를 수 없어요. 그래서 부르면 내 컴퓨터에서만 열리는 작은 창이 브라우저에 떠요. **시작**을 누르고 마이크를 허용하면 ChatGPT와 바로 말해요. 끝나면 Antigravity가 오간 말을 글로 읽고 이어서 일해요. 기본 10분이 지나거나 창을 닫으면 저절로 끝나요.

## 계정 여러 개 쓰기

지금 Codex에 로그인된 계정이 `default`예요. 계정이 하나면 아무것도 안 해도 되고, 달라지는 것도 없어요.

1. Antigravity에게 "ChatGPT 계정을 work라는 이름으로 하나 더 등록해줘"라고 해요.
2. OpenAI 로그인 창이 열리면 **추가할 계정**을 골라 로그인해요. 비밀번호는 OpenAI 화면에만 넣어요.
3. 셋째 계정도 이름만 바꿔서 똑같이 해요. 이름은 한글도 돼요.

등록한 뒤에는 "work 계정으로 그려줘"처럼 이름을 불러서 골라요. 계정 순서를 따로 설정하지 않으면 `default`를 써요. "계정별 한도 보여줘"라고 하면 계정마다 남은 한도가 나오고, 답마다 어느 계정을 썼는지 적혀요.

- **새 작업에 쓸 계정 순서를 정할 수 있어요.** 예를 들어 “이번엔 default, work 순서로 써 줘”라고 하세요. 등록만 한 계정에 요청을 보내지는 않아요. 아래에 설정 방법이 있어요.
- **계정끼리 섞이지 않아요.** 계정마다 Codex 폴더와 프로그램을 따로 쓰고, 대화와 작업은 시작한 계정에만 남아요. 이미 등록한 계정으로 또 로그인하면 등록하지 않고 알려 줘요.
- **OpenAI가 막을 수 있어요.** OpenAI는 한 기기에서 쓸 수 있는 유료 개인 계정(Go, Plus, Pro) 수를 제한하는데, 몇 개인지는 밝히지 않아요. `Device limit reached`가 나오면 그 계정은 이 컴퓨터에서 못 쓰고, 다른 계정에서 로그아웃해도 풀린다는 보장이 없어요. 자세한 건 [OpenAI 도움말](https://help.openai.com/en/articles/20001559-understanding-card-and-device-limits-in-chatgpt)에 있어요.
- **로그인은 `~/.chatgpt-mcp/accounts` 안에 계정별로 저장돼요.** 로그인 정보가 든 폴더이니 남에게 보내거나 레포에 올리지 마세요. `~/.codex/AGENTS.md`의 지시는 `default`에만 들어가요.

로그인 창이 안 열리면 터미널에서 직접 해도 돼요.

```bash
mkdir -p ~/.chatgpt-mcp/accounts/work
CODEX_HOME=~/.chatgpt-mcp/accounts/work codex login
```

### 한도가 찼을 때 다음 계정 쓰기

매번 같은 순서로 쓰려면 MCP 서버 환경 변수에 `CHATGPT_MCP_ACCOUNT_ORDER=default,work`를 설정하고 서버를 다시 시작해요. `chatgpt_usage`에서 설정한 순서(`account_order`)와 지금 한도 기준으로 쓸 계정(`next_account`)을 볼 수 있어요. 한 번만 지정하려면 이렇게 `chatgpt_ask`를 불러요.

```json
{
  "prompt": "이 문장을 다듬어 줘: 내일 중으로 답장을 드리겠습니다.",
  "account_order": ["default", "work"],
  "service_tier": "fast"
}
```

- 새 작업마다 앞에서부터 구독 한도를 확인해요. 이미 소진된 계정만 건너뛰고, 결과에 사용한 `account`와 건너뛴 `skipped_accounts`를 알려 줘요. 모두 소진됐으면 멈추고 Codex가 알려 준 초기화 시각을 표시해요. 순서로 선택할 때는 추가 크레딧을 켰어도 잔액을 이유로 소진된 계정을 선택하지 않아요.
- 한 계정을 지정한 `account`나 이어서 묻는 `conversation`은 항상 그 계정에 고정돼요. 둘 중 하나와 `account_order`를 함께 쓰지 마세요. 라이브도 창을 열 때 계정이 정해져요.
- **본인에게 사용 권한이 있고 같은 자료를 보내도 되는 계정만** 순서에 넣으세요. 개인·회사 계정 사이에 파일이나 코드를 잘못 보내지 않도록 주의하세요. [서비스 약관](https://openai.com/policies/terms-of-use/)과 조직 정책을 지켜야 해요. 로그인 오류, 지출 제한, 한도 조회 실패, 모델 미지원은 다른 계정으로 재시도하지 않아요. 이미 보낸 작업도 429나 시간 초과가 나더라도 옮기지 않아요.

### Fast 모드와 호출별 사용량

라이브를 제외한 여섯 가지 작업은 `service_tier`를 받아요. `fast`와 `priority`는 같은 빠른 모드이고, `default`는 일반 속도예요. 생략하면 Codex 설정을 따라요. 한 번만 적용되므로 다음 질문까지 Fast로 바뀌지는 않아요. **Fast는 한도를 더 쓸 수 있어요.** `chatgpt_models`의 `service_tiers`와 `default_service_tier`에서 모델별 지원 여부와 카탈로그 기본값을 확인하세요. 결과의 `requested_service_tier`는 요청한 값이지 속도 보장은 아니에요.

작업이 끝나면 결과의 `quota.primary`와 `quota.secondary`에 구독 한도의 전후 사용률과 차이를 담아요. 예를 들어 다음은 5시간 한도 사용률이 12%에서 15%로 **3%p** 늘었다는 뜻이에요.

```json
{"minutes": 300, "before_percent": 12, "after_percent": 15, "delta_pp": 3, "status": "observed"}
```

- `minutes`는 한도 구간 길이, `resets_at`은 초기화 시각(Unix 초)이에요. 두 구간의 길이는 요금제마다 다를 수 있어요.
- Codex가 알려 주는 **계정 전체의 정수 퍼센트**를 비교해요. 반영 지연이나 다른 앱 사용량이 섞일 수 있어요. `unchanged`(0%p)는 표시가 그대로라는 뜻이지 무료라는 뜻이 아니에요.
- 같은 서버에서 같은 계정 작업이 겹치면 `overlap`, 구간이 바뀌거나 사용률이 줄면 `window_changed`로 표시하고 차이는 `null`로 둬요. 비교할 자료가 아예 없으면 `quota.status`가 `unavailable`이에요. 조회가 실패해도 작업 결과는 남아요.
- 진행 중에는 `pending`이에요. 나중에 `chatgpt_job_status`로 찾아도 완료 직후에 측정한 값이 나와요. 라이브는 시작 버튼을 누른 뒤부터 종료까지를 한 번으로 보고 `chatgpt_live_status`에 돌려줘요.

## OpenAI 문서에 있는 길과 아직 아닌 길

| 기능 | Codex의 어느 기능을 쓰나요 | 상태 |
| --- | --- | --- |
| 질문, 웹 검색, 이미지, 리뷰, 코드 일, 한도, 모델, 로그인 | [App Server](https://learn.chatgpt.com/docs/app-server) | 문서에 있어요 |
| 받아쓰기, 녹음 듣기 | App Server의 `audio` 입력 | 프로그램에는 있는데 문서에는 아직 없어요 |
| 라이브 | App Server의 `thread/realtime` | OpenAI가 실험 기능으로 표시했어요 |

아래 두 줄은 Codex가 업데이트되면서 바뀌거나 없어질 수 있어요.

## 구독으로 안 되는 일

2026-12-26에 OpenAI 문서와 Codex 0.180.0 코드에서 확인했어요. 넣지 않은 도구예요.

| 기능 | 왜 안 되나요 |
| --- | --- |
| 음성 만들기(TTS) | 글을 그대로 읽어 주는 기능이 Codex에 없어요. 따로 요금이 나가는 API에만 있어요. |
| Decisions API(루나 디시전) | API 키로만 돼요. `chatgpt_decide`는 구독에 있는 일반 GPT-6 Luna에게 정해진 형식으로 묻는 거라, 확신 점수가 측정된 확률이 아니라 모델의 짐작이에요. |
| 임베딩 | API 키로만 돼요. |
| 비디오 | OpenAI가 Sora 비디오 API를 2026-09-24에 닫았고, Codex에도 없어요. |

## 한도와 계정을 지키는 방법

- **구독만 써요.** 시작하기 전에 Codex가 ChatGPT로 로그인돼 있는지 확인하고, API 키 로그인이면 아무것도 시작하지 않아요. 환경 변수의 `OPENAI_API_KEY`도 Codex에 넘기지 않아요.
- **추가 크레딧은 모든 계정에서 꺼 뒀어요.** 구독 한도가 다 차면 Codex는 돈 주고 산 크레딧을 이어서 쓸 수 있어요. 이 서버는 그 앞에서 멈춰요. 쓰고 싶으면 `CHATGPT_MCP_ALLOW_CREDITS=on`으로 바꿔요. 이미 시작한 일이 도는 중에 한도가 차면, 그 일은 크레딧을 쓸 수 있어요.
- **로그인 정보를 읽지 않아요.** 공식 `codex` 명령과 대화할 뿐이고, 토큰은 Codex만 알아요.
- **같은 일을 두 번 시키지 않아요.** 시간이 넘어가도 하던 일은 계속되고, 같은 요청이 오면 그 결과를 줘요. Antigravity를 끄면 하던 일도 멈춰요.
- **질문은 내 컴퓨터를 못 봐요.** 질문, 받아쓰기, 이미지, 라이브에는 파일도 명령도 주지 않아요. Codex에 연결해 둔 다른 MCP 서버와 훅, 스킬도 꺼요.
- **코드 일은 기본이 읽기만이에요.** `access: edit`일 때만, Git 폴더 안에서만 고쳐요. 인터넷은 막아 둬요. 다만 Codex의 샌드박스는 쓰기를 막는 것이라, 폴더 밖의 파일도 읽을 수는 있어요.
- **진짜 미디어 파일만 보내요.** 이름이 아니라 내용을 보고 받아요. 있던 파일은 덮어쓰지 않아요.
- **Codex 기록에 남기지 않아요.** 대화를 저장하지 않는 방식으로 열어요. 보낸 내용이 학습에 쓰이는지는 ChatGPT 계정의 데이터 설정을 따르고, 이 서버가 바꾸지 않아요.

`~/.codex/AGENTS.md`에 적어 둔 지시는 웹 검색, 이미지, 라이브, 코드 일에도 들어가요. Codex가 만든 이미지는 `~/.codex/generated_images`에도 한 장씩 남아요.

## 알아둘 점

OpenAI가 만든 것이 아니고 OpenAI와 관계도 없어요. OpenAI는 [App Server 문서](https://learn.chatgpt.com/docs/app-server)에서 내 컴퓨터에서 돌거나 오픈소스인 앱이 Codex 로그인을 계속 써도 된다고 하면서, 새로 나온 Sign in with ChatGPT로 옮기기를 권해요. 이 로그인으로는 아직 이미지 만들기와 음성이 안 돼서 옮기지 않았어요. 상업 서비스나 남에게 열어 주는 서버로 쓰는 건 허락한 적이 없다고 하니, 내 컴퓨터에서 나만 쓰세요.

## 다른 앱에서 쓰기

stdio MCP를 지원하는 앱이면 이렇게 넣어요. 시간 제한 설정이 있으면 10분으로 늘려 두는 게 좋아요.

```json
{
  "mcpServers": {
    "chatgpt": {
      "command": "python3",
      "args": ["/내려받은/경로/chatgpt-mcp/scripts/server.py"]
    }
  }
}
```

| 환경 변수 | 뜻 |
| --- | --- |
| `CHATGPT_MCP_OUTPUT_DIR` | 결과를 저장할 폴더. 기본은 `~/.chatgpt-mcp/outputs`, 플러그인에서는 플러그인 데이터 폴더. |
| `CHATGPT_MCP_CODEX` | `codex` 명령의 위치. 흔한 설치 위치와 PATH는 알아서 찾아요. |
| `CHATGPT_MCP_ACCOUNTS_DIR` | 더 등록한 계정의 로그인을 둘 폴더. 기본은 `~/.chatgpt-mcp/accounts`. |
| `CHATGPT_MCP_ACCOUNT_ORDER` | 새 작업에 사용할 계정 순서. 예: `default,work`. 생략하면 `default` 한 계정만 써요. |
| `CHATGPT_MCP_ALLOW_CREDITS` | `on`이면 한도가 다 찬 뒤 추가 크레딧을 써요. 기본은 꺼짐. |

## 코드

`scripts/chatgpt_mcp`에 있어요. `codex.py`는 Codex와의 연결, `accounts.py`는 계정, `runs.py`는 작업 하나하나, `live.py`와 `live.html`은 라이브 창, `tools.py`는 도구예요. `mcp_stdio.py`(MCP 프로토콜)와 `files.py`(파일 보호)는 Codex를 몰라서 다른 MCP 서버로 그대로 복사할 수 있어요.

```bash
python3 -m unittest discover -s tests
```

테스트는 진짜 Codex 명령을 가짜 ChatGPT 서버에 붙여서 돌려요. 내 로그인도 한도도 쓰지 않아요.

MIT License.
