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

등록한 뒤에는 "work 계정으로 그려줘"처럼 이름을 불러서 골라요. 이름을 안 부르면 `default`를 써요. "계정별 한도 보여줘"라고 하면 계정마다 남은 한도가 나오고, 답마다 어느 계정을 썼는지 적혀요.

- **한도가 차도 다른 계정으로 저절로 넘어가지 않아요.** 멈추고 언제 풀리는지만 알려 줘요. [OpenAI 약관](https://openai.com/policies/row-terms-of-use/)이 사용 한도를 피해 가는 걸 금지하기 때문이에요.
- **계정끼리 섞이지 않아요.** 계정마다 Codex 폴더와 프로그램을 따로 쓰고, 대화와 작업은 시작한 계정에만 남아요. 이미 등록한 계정으로 또 로그인하면 등록하지 않고 알려 줘요.
- **OpenAI가 막을 수 있어요.** OpenAI는 한 기기에서 쓸 수 있는 유료 개인 계정(Go, Plus, Pro) 수를 제한하는데, 몇 개인지는 밝히지 않아요. `Device limit reached`가 나오면 그 계정은 이 컴퓨터에서 못 쓰고, 다른 계정에서 로그아웃해도 풀린다는 보장이 없어요. 자세한 건 [OpenAI 도움말](https://help.openai.com/en/articles/20001559-understanding-card-and-device-limits-in-chatgpt)에 있어요.
- **로그인은 `~/.chatgpt-mcp/accounts` 안에 계정별로 저장돼요.** 로그인 정보가 든 폴더이니 남에게 보내거나 레포에 올리지 마세요. `~/.codex/AGENTS.md`의 지시는 `default`에만 들어가요.

로그인 창이 안 열리면 터미널에서 직접 해도 돼요.

```bash
mkdir -p ~/.chatgpt-mcp/accounts/work
CODEX_HOME=~/.chatgpt-mcp/accounts/work codex login
```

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
| `CHATGPT_MCP_ALLOW_CREDITS` | `on`이면 한도가 다 찬 뒤 추가 크레딧을 써요. 기본은 꺼짐. |

## 코드

`scripts/chatgpt_mcp`에 있어요. `codex.py`는 Codex와의 연결, `accounts.py`는 계정, `runs.py`는 작업 하나하나, `live.py`와 `live.html`은 라이브 창, `tools.py`는 도구예요. `mcp_stdio.py`(MCP 프로토콜)와 `files.py`(파일 보호)는 Codex를 몰라서 다른 MCP 서버로 그대로 복사할 수 있어요.

```bash
python3 -m unittest discover -s tests
```

테스트는 진짜 Codex 명령을 가짜 ChatGPT 서버에 붙여서 돌려요. 내 로그인도 한도도 쓰지 않아요.

MIT License.
