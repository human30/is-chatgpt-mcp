# is-chatgpt-mcp

[English](README.md) · **한국어**

이미 쓰고 있는 AI 구독의 한도로 질문, 웹 검색, 이미지, 받아쓰기, 판단, 코드 리뷰, 라이브 음성 대화를 하는 MCP 서버이자 [Antigravity](https://antigravity.google) 플러그인이에요. 로그인은 내 ChatGPT 계정으로 하고, 방법은 두 가지예요. 공식 Codex CLI로 해도 되고, Codex 없이 브라우저에서 해도 돼요. Codex가 꼭 있어야 하는 건 코드 리뷰와 코드 일뿐이에요.

> 개인이 만든 독립 프로젝트예요. OpenAI가 만들거나 보증하거나 후원하지 않았고, OpenAI와 관계도 없어요. ChatGPT, GPT, Codex는 OpenAI의 상표이고, 무엇과 함께 쓰는지 설명하려고만 적었어요.

- 내 컴퓨터에서만 돌아요. 따로 올려 둘 서버가 없어요.
- Python 3.9 이상이 필요하고, 더 설치하는 패키지는 없어요. Codex CLI(0.180.0에서 확인)는 없어도 돼요.
- API 키를 넣는 곳이 없고, 쓰지도 않아요.

## 로그인 방법

| | Codex CLI로 | Codex 없이 | Codex 없이, 공식 로그인으로 |
| --- | --- | --- | --- |
| 어떤 방법인가요 | OpenAI가 만든 프로그램 | [**비공식**](#비공식-codex-없이-하는-로그인) | [OpenAI가 안내하는 방법](#openai-공식-로그인), 아직 미리보기 |
| 질문 (이미지, 텍스트 파일, 이어서 묻기, JSON 답) | 돼요 | 돼요 | 돼요 |
| 웹 검색 | 돼요 | 돼요 | OpenAI가 내 계정에 허락하면 돼요 |
| 예/아니오, 고르기, 점수 | 돼요 | 돼요 | 돼요 |
| 이미지 만들고 고치기, 받아쓰기, 녹음 듣기, 라이브 | 돼요 | 돼요 | 안 돼요 |
| 코드 리뷰, 코드 일 | 돼요 | 안 돼요 | 안 돼요 |
| 남은 한도 보기 | 돼요 | 돼요 | 안 돼요. [ChatGPT 설정](https://chatgpt.com/settings/usage)에서 봐요 |
| 하던 일에 중간 지시 | 돼요 | 안 돼요 | 안 돼요 |
| 로그인 보관 | Codex가 해요 | 이 서버가 나만 읽을 수 있는 파일에 해요 | 이 서버가 나만 읽을 수 있는 파일에 해요 |

여러 방법을 같이 써도 되고, Codex를 나중에 더해도 돼요.

## 비공식: Codex 없이 하는 로그인

> [!WARNING]
> Codex 없이 로그인하면 이 서버는 질문, 웹 검색, 판단, 이미지, 받아쓰기, 라이브, 한도 보기까지 전부 Codex가 쓰는 OpenAI 서버를 직접 불러서 해요. **OpenAI가 안내하거나 지원하는 방법이 아니고, 언제든 막힐 수 있어요. 그런데 Codex가 없으면 이 방법이 기본이에요.** 위험은 쓰는 사람이 져요.

- **무엇을 하나요.** 로그인할 때 OpenAI 화면에 Codex라고 나와요. 이 로그인이 Codex CLI의 공개된 앱 ID를 쓰기 때문이에요. 그 뒤로 모든 요청은 `chatgpt.com/backend-api`로 바로 가요. [Codex의 공개 코드](https://github.com/openai/codex)를 보고 만들었고, 요청마다 `is-chatgpt-mcp`에서 왔다고 밝혀요. 내 컴퓨터의 Codex에 이미 있는 로그인은 읽지도 복사하지도 않아요.
- **왜 있나요.** OpenAI가 다른 앱에 열어 준 공식 로그인으로는 [이미지, 소리, 라이브가 안 돼요](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations). 이 로그인은 코드 일만 빼고 하나로 다 돼요.
- **OpenAI가 허락한 방법이 아니에요.** OpenAI는 공식 로그인을 쓰는 앱에 [이 주소를 부르지 말라고](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference) 해요. 그래서 종류가 다른 로그인을 써요. 여기서 하는 방식을 허락하는 OpenAI 문서는 찾지 못했어요(2027-01-02 확인). OpenAI가 [약관](https://openai.com/policies/row-terms-of-use/)을 어긴 것으로 보고 계정을 제한할 수도 있어요. 잃으면 곤란한 계정으로는 쓰지 마세요.
- **예고 없이 멈출 수 있어요.** OpenAI가 이 주소를 바꾸거나 막으면 질문까지 포함해서 Codex 없이 하는 일은 모두 오류가 나요. 누군가 이 프로젝트를 고칠 때까지 그렇고, 아예 못 고칠 수도 있어요.
- **막히면 이렇게 하세요.** 같은 계정으로 [OpenAI 공식 로그인](#openai-공식-로그인)을 하면 질문(사진과 텍스트 파일 포함), 웹 검색, 판단이 다시 돼요. Codex CLI로 로그인했다면 위 표의 모든 일이 그대로 돼요.
- **쓰고 싶지 않으면** 처음부터 공식 로그인이나 Codex CLI를 쓰세요. Codex에서 직접 연 게 아닌데 Codex라고 적힌 화면이 나오면 로그인하지 않으면 돼요. 이미 했다면 계정을 지워 달라고 하세요. OpenAI 쪽 로그인까지 끝나요.

### OpenAI 공식 로그인

"ChatGPT 공식 로그인으로 등록해줘"라고 해요. OpenAI가 오픈소스 앱에 열어 준 [Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source)이고, 화면에서 이 앱이 내 구독을 써도 된다고 허락해요. 아직 미리보기 단계이고, 질문, 웹 검색, 판단에만 쓸 수 있어요.

한 계정에 두 로그인을 다 해 둬도 돼요. 그러면 질문은 공식 로그인이 살아 있는 동안 그쪽으로 가고, 나머지는 비공식 방법으로 가요.

## Antigravity에 설치하기

1. 플러그인을 설치해요.

   ```bash
   agy plugin install https://github.com/human30/is-chatgpt-mcp
   ```

2. 로그인해요.

   - **Codex 없이:** 새 대화에서 "ChatGPT 로그인 등록해줘"라고 해요. 브라우저에 Codex라고 적힌 OpenAI 화면이 열려요. 로그인하기 전에 [무슨 뜻인지](#비공식-codex-없이-하는-로그인) 읽어 보세요.
   - **Codex로:** Codex CLI를 설치하고([안내](https://learn.chatgpt.com/docs/codex/cli) 또는 `npm install -g @openai/codex`) ChatGPT로 로그인해요. 마지막 명령에서 `Logged in using ChatGPT`가 나오면 된 거예요.

     ```bash
     codex login
     codex login status
     ```

3. "ChatGPT한테 하늘이 왜 파란지 물어봐줘"처럼 아무거나 물어보세요.

업데이트할 때는 설치 명령을 다시 실행해요. 0.11.0 전에 Codex 없이 등록한 계정은 공식 로그인이라 질문이 그대로 돼요. "ChatGPT 로그인 등록해줘"라고 한 번 더 하면 비공식 로그인이 더해져서 이미지와 라이브도 돼요. `agy` 명령이 없으면 레포를 `~/.gemini/config/plugins/is-chatgpt-mcp`에 내려받아도 돼요. Windows에 `python3` 명령이 없으면 `mcp_config.json`의 `python3`를 `python`으로 바꿔요.

## 할 수 있는 일

| 하고 싶은 일 | 도구 | Codex 필요 | 구독 한도 |
| --- | --- | --- | --- |
| 모델에게 묻기 (텍스트·코드 파일, 이미지, 녹음, 이어서 묻기, JSON 답) | `chatgpt_ask` | 아니요 | 써요 |
| 웹에서 찾아 답하기 | `chatgpt_ask`의 `web` | 아니요 | 써요 |
| 글을 보고 예/아니오, 고르기, 점수 매기기 | `chatgpt_decide` | 아니요 | 조금 써요 |
| 녹음 파일 받아쓰기 (한 파일에 20분, 50 MB까지) | `chatgpt_transcribe` | 아니요 | 써요 |
| 이미지 만들기, 고치기, 합치기 | `chatgpt_generate_image` | 아니요 | 글보다 3~5배 빨리 써요 |
| 코드 변경 리뷰 (일반 / 공격적 `adversarial` + `focus`) | `chatgpt_review_code` | 네 | 써요 |
| Codex에게 코드 일 맡기기 (`worktree`, `network`, `web` 선택) | `chatgpt_code_task` | 네 | 많이 써요 |
| 라이브 음성 대화 | `chatgpt_start_live`, `chatgpt_live_status` | 아니요 | 1분에 Codex 사용량 $0.05어치쯤 써요 |
| 진행 단계 확인 · 중간 지시(`steer`) · 중단 · 결과 받기 | `chatgpt_job_status` | `steer`만 | 안 써요 (`steer`는 진행 턴 한도 사용) |
| 남은 한도 · 초기화 카운트다운 · 소진 속도 · 추가 크레딧 보기 | `chatgpt_usage` | 아니요 | 안 써요 |
| 쓸 수 있는 모델 보기 | `chatgpt_models` | 아니요 | 안 써요 |
| 로그인하기, 내 다른 계정 등록하고 지우기 | `chatgpt_add_account`, `chatgpt_remove_account` | 아니요 | 안 써요 |

Codex가 필요 없다고 한 일은 [비공식 방법](#비공식-codex-없이-하는-로그인)으로도 돼요. 공식 로그인으로는 녹음을 뺀 위의 세 줄과 모델 보기만 돼요.

이미지는 Free 요금제에서는 안 돼요. 한도 비율은 2026-12-26에 [OpenAI 요금 문서](https://learn.chatgpt.com/docs/pricing)에서 확인했어요.

**라이브**는 MCP가 소리를 실어 나를 수 없어서 브라우저에 작은 창을 열어요. **시작**을 누르고 마이크를 허용하면 돼요. 끝나면 에이전트가 오간 말을 글로 읽고 이어서 일해요. 10분이 지나거나 창을 닫으면 저절로 끝나요.

## 문서에 있는 기능과 실험 기능

| 기능 | 무엇을 쓰나요 | 상태 |
| --- | --- | --- |
| Codex로 하는 질문, 웹 검색, 이미지, 리뷰, 코드 일, 한도, 모델, 로그인 | Codex의 [App Server](https://learn.chatgpt.com/docs/app-server) | OpenAI 문서에 있어요 |
| 공식 로그인으로 하는 질문, 웹 검색, 판단, 모델 | [Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source)와 Responses API | OpenAI 문서에 있어요. **아직 미리보기예요** |
| Codex로 하는 받아쓰기, 녹음 듣기 | App Server의 `audio` 입력 | **OpenAI 문서에 없어요.** 프로그램에는 있어요 |
| Codex로 하는 라이브 | App Server의 `thread/realtime` | **OpenAI가 실험 기능으로 표시했어요** |
| Codex 없이 하는 모든 일 | Codex가 쓰는 OpenAI 서버를 직접 불러요 | **비공식이에요.** [OpenAI가 안내하지도 지원하지도 않아요](#비공식-codex-없이-하는-로그인) |

아래 세 줄은 언제든 바뀌거나 없어질 수 있어요.

**어디까지 테스트했나요:** 테스트는 진짜 Codex CLI 0.180.0과 Codex 없는 로그인 두 가지를 가짜 OpenAI 서버와 가짜 계정에 붙여서 돌려요. 비공식 방법은 Codex 코드를 보고 만들었고, 진짜 계정으로는 아직 해 보지 않았어요. 이번 버전은 Linux에서만, Python 3.9와 3.13으로 돌렸어요. OpenAI의 실제 서비스와 로그인 창, macOS, Windows, Antigravity 자체는 테스트에 들어 있지 않아요. 거기서 안 되는 게 있으면 [이슈](https://github.com/human30/is-chatgpt-mcp/issues)로 알려 주세요.

## 구독으로 안 되는 일

2026-12-26에 OpenAI 문서와 Codex 0.180.0 코드에서 확인했어요. 그래서 넣지 않은 도구예요.

| 기능 | 왜 안 되나요 |
| --- | --- |
| 음성 만들기(TTS) | 글을 그대로 읽어 주는 기능이 Codex에 없어요. 따로 요금이 나가는 API에만 있어요. |
| Decisions API(루나 디시전) | API 키로만 돼요. `chatgpt_decide`는 일반 GPT-6 Luna에게 정해진 형식으로 묻는 거라, 확신 점수가 측정된 확률이 아니라 모델의 짐작이에요. |
| 임베딩 | API 키로만 돼요. |
| 비디오 | OpenAI가 Sora 비디오 API를 2026-09-24에 닫았고, Codex에도 없어요. |

## 계정 여러 개 쓰기

지금 Codex에 로그인된 계정이 `default`예요. Codex 없이 처음 등록한 계정은 이름을 따로 안 정하면 `main`이 돼요. 계정이 하나면 따로 할 일이 없어요.

1. "ChatGPT 계정을 work라는 이름으로 하나 더 등록해줘"라고 해요. 이름은 한글도 돼요. Codex가 있으면 Codex로 등록하고, "Codex 없이"라고 하면 Codex 없이 해요.
2. OpenAI 로그인 창이 열리면 추가할 계정으로 로그인해요. 비밀번호는 OpenAI 화면에만 넣어요.
3. 그다음부터 "work 계정으로 그려줘"처럼 이름을 불러요. 계정이 여러 개면 답마다 어느 계정을 썼는지 적혀요.

- **저절로 다른 계정으로 넘어가지 않아요.** 이름을 안 부르면 `default`를 쓰고, 한도가 다 차면 멈춰요. Codex가 없거나 로그아웃돼 있을 때만 Codex 없이 처음 등록한 계정을 대신 써요.
- **계정끼리 섞이지 않아요.** 계정마다 폴더와 로그인을 따로 쓰고, 대화는 시작한 계정에만 남아요.
- **OpenAI가 막을 수 있어요.** 한 기기에서 쓸 수 있는 유료 개인 계정 수를 제한하는데, 몇 개인지는 밝히지 않아요. `Device limit reached`가 나오면 그대로 알려 드려요. 자세한 건 [OpenAI 도움말](https://help.openai.com/en/articles/20001559-understanding-card-and-device-limits-in-chatgpt)에 있어요.
- **로그인은 `~/.chatgpt-mcp/accounts`에 저장돼요.** 이 폴더는 남에게 보내거나 레포에 올리지 마세요.
- **그만 쓰려면** 계정을 지워 달라고 하세요. 공식 로그인을 했던 계정은 ChatGPT 설정의 Security and login에서 연결을 끊을 때까지 목록에 앱 이름이 남아요.

### 계정 순서 정하기 (기본은 꺼짐)

`CHATGPT_MCP_ACCOUNT_ORDER=default,work`를 설정하거나 한 번의 요청에 `account_order`를 넣으면, 새 작업을 시작할 때 한도가 이미 다 찬 계정을 건너뛰어요. 목록에 적은 계정 중 Codex로 로그인한 것만 쓰고, 모두 다 찼으면 멈춰요. 이미 시작한 작업이나 다른 이유로 실패한 작업은 옮기지 않아요. `account`로 고른 계정과 `conversation`으로 이어 가는 대화도 그대로예요.

> [OpenAI 약관](https://openai.com/policies/row-terms-of-use/)은 사용 한도를 피해 가는 걸 금지해요. 한 계정의 한도가 찼다고 다른 계정을 쓰는 것도 여기에 걸릴 수 있어요. 본인 계정이고 같은 자료를 봐도 되는 계정만 적으세요.

## 빠른 모드와 사용량 표시

- `service_tier: fast`는 그 작업 하나만 빠른 모드로 요청해요. 한도를 더 쓸 수 있고, 되는 모델은 `chatgpt_models`에 나와요. 라이브에는 이 설정이 없어요.
- 작업이 끝나면 `quota`에 전후 한도가 나와요. 예를 들어 12%에서 15%가 되면 `delta_pp: 3`이에요. 계정 전체의 정수 퍼센트라 다른 앱 사용량이나 늦은 반영이 섞일 수 있고, `unchanged`가 무료라는 뜻은 아니에요. 공식 로그인으로 한 질문에는 이 숫자가 없어요.

## 구독, 파일, 로그인을 지키는 방법

- **구독만 써요.** 작업마다 Codex가 ChatGPT로 로그인돼 있는지 확인하고, API 키 로그인이면 아무것도 시작하지 않아요. `OPENAI_API_KEY`는 Codex에 넘기지 않고, Codex 없이 쓰면 아예 읽지 않아요.
- **추가 크레딧은 꺼 뒀어요.** 한도가 다 차면 Codex는 사 둔 크레딧을 이어서 쓸 수 있어요. 이 서버는 `CHATGPT_MCP_ALLOW_CREDITS=on`으로 바꾸지 않는 한 그 앞에서 멈춰요. 다만 이미 돌고 있는 작업 중에 한도가 차면, 그 작업은 크레딧을 쓸 수 있어요. 비공식 방법도 똑같아요. 공식 로그인으로 하는 질문은 [ChatGPT 설정](https://chatgpt.com/settings/usage)에 있는 스위치로 정하고, [OpenAI가 처음에는 꺼 둬요](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites). 거기서 질문에 쓸 일주일 한도도 정할 수 있어요.
- **비밀번호를 보지 않아요.** OpenAI 화면에만 넣어요.
- **Codex로 쓰면 토큰도 읽지 않아요.** 공식 `codex` 명령과 대화할 뿐이고, 로그인 정보는 Codex만 알아요.
- **Codex 없이 쓰면 OpenAI가 준 토큰을 이 서버가 보관해요.** 대신 맡아 줄 프로그램이 없어서예요. 계정 폴더의 `codex-sign-in.json`에 두고, 공식 로그인은 `sign-in.json`에 둬요. 나만 읽을 수 있어요(Windows에서는 내 사용자 폴더만큼 보호돼요). 앞의 것은 `auth.openai.com`과 `chatgpt.com`에만, 뒤의 것은 `auth.openai.com`과 `api.openai.com`에만 보내요. 에이전트에게 보여 주거나 기록에 남기지 않아요. 계정을 지우면 OpenAI 쪽 로그인을 끝내고 파일도 지워요.
- **한도를 두 번 쓰지 않아요.** 시간이 넘어가도 하던 일은 계속되고, 같은 요청이 오면 그 결과를 줘요.
- **질문은 내 컴퓨터를 임의로 보지 못해요.** 질문, 받아쓰기, 이미지, 라이브에는 명령 실행을 주지 않고, 명시적으로 넘긴 텍스트·미디어 파일만 전달해요. 로그인 폴더, 개인 키, `.env`나 `.netrc` 같은 파일은 넘겨도 보내지 않아요. Codex에 연결해 둔 다른 MCP 서버와 훅, 스킬도 꺼요.
- **코드 일은 기본이 읽기 전용·오프라인이에요.** `access: edit`일 때만, Git 폴더 안에서만 고치고, `network: true`나 `web: true`를 넘길 때만 네트워크·웹 검색을 허용해요. Codex의 샌드박스는 쓰기를 막는 것이라 로그인 파일을 포함해 폴더 밖의 파일도 읽을 수는 있어요. 바뀐 게 없는 worktree는 다시 지워요.
- **진짜 미디어 파일만 보내요.** 이름이 아니라 내용을 보고 받아요. 있던 파일은 덮어쓰지 않아요.
- **대화를 Codex 기록에 남기지 않아요.** Codex 없이 하는 질문에는 매번 OpenAI에 저장하지 말라고 해요(`store: false`). 보낸 내용이 학습에 쓰이는지는 ChatGPT 계정의 데이터 설정을 따라요.

`~/.codex/AGENTS.md`에 적어 둔 지시는 `default` 계정의 웹 검색, 이미지, 라이브, 코드 일에도 들어가요. 그 계정으로 만든 이미지는 `~/.codex/generated_images`에도 남아요.

## 내가 지켜야 할 것

내 계정으로 쓰는 것이라 OpenAI [약관](https://openai.com/policies/row-terms-of-use/)을 지킬 책임은 쓰는 사람에게 있어요. 내 컴퓨터에서 나만 쓰세요. OpenAI는 Codex로 로그인하는 방식을 [상업 서비스나 남에게 열어 주는 서버에 허락한 적이 없다](https://learn.chatgpt.com/docs/app-server)고 해요. 내 컴퓨터에서 돌거나 오픈소스인 앱은 계속 써도 된다고 하면서, Sign in with ChatGPT로 옮기기를 권해요. 여기서는 [공식 로그인](#openai-공식-로그인)이 그거예요. 이미지, 음성, 코드 일은 그 로그인으로 안 돼서(2027-01-01 확인) 다른 방법도 있어요. Codex 없이 로그인하면 [위의 경고](#비공식-codex-없이-하는-로그인)가 그대로 적용돼요.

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
| `CHATGPT_MCP_ACCOUNTS_DIR` | `default`가 아닌 계정들의 로그인을 둘 폴더. 기본은 `~/.chatgpt-mcp/accounts`. |
| `CHATGPT_MCP_ACCOUNT_ORDER` | 새 작업에 쓸 계정 순서. 예: `default,work`. 없으면 `default`만 써요. |
| `CHATGPT_MCP_ALLOW_CREDITS` | `on`이면 한도가 다 찬 뒤 추가 크레딧을 써요. 기본은 꺼짐. |

<details>
<summary>브라우저가 없는 컴퓨터에서 Codex 없이 로그인하기</summary>

OpenAI 화면은 브라우저가 도는 컴퓨터로 답을 보내요. 그래서 브라우저가 있는 컴퓨터에서 먼저 로그인하고, 그 계정 폴더를 옮겨요. OpenAI가 공식 로그인에 [안내하는 방법](https://developers.openai.com/siwc/token-sharing-open-source/self-hosted-vms)이에요.

```bash
ssh server mkdir -p -m 700 .chatgpt-mcp/accounts
scp -pr ~/.chatgpt-mcp/accounts/main server:.chatgpt-mcp/accounts/
rm -r ~/.chatgpt-mcp/accounts/main
```

한 컴퓨터에만 두세요. 로그인은 스스로 새로 바뀌어서, 다른 곳의 복사본은 쓸 수 없게 돼요. 옛 복사본은 위처럼 직접 지우세요. `chatgpt_remove_account`로 지우면 옮긴 쪽의 로그인까지 끝나요.

</details>

<details>
<summary>터미널에서 Codex로 계정 더 로그인하기</summary>

```bash
mkdir -p ~/.chatgpt-mcp/accounts/work
CODEX_HOME=~/.chatgpt-mcp/accounts/work codex login
```

</details>

## 코드

`scripts/chatgpt_mcp`에 있고 Python 표준 라이브러리만 써요. `codex.py`(Codex 연결), `sign_in.py`와 `direct.py`(공식 로그인과 그 질문), `backend.py`(비공식 방법은 모두 이 파일 하나에), `accounts.py`(계정), `runs.py`(작업 하나하나), `quota.py`(사용량 표시), `live.py`와 `live.html`(라이브 창), `tools.py`(도구)예요. `mcp_stdio.py`(MCP 프로토콜)와 `files.py`(파일 보호)는 Codex를 몰라서 다른 MCP 서버로 그대로 복사할 수 있어요.

```bash
python3 scripts/server.py --doctor
python3 -m unittest discover -s tests
```

테스트 대부분은 `codex` 명령이 필요하고, 없으면 건너뛰어요. 내 로그인도 한도도 쓰지 않아요.

나머지는 Python만 있으면 되고 컴퓨터 밖으로 아무것도 보내지 않아요. `codex`가 설치돼 있거나 `CI`가 설정된 곳에서 CI처럼 이것만 돌리려면 이렇게 해요.

```bash
env -u CI TEST_CODEX= PATH=/usr/bin:/bin python3 -m unittest discover -s tests
```

[MIT License](LICENSE)
