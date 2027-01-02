# is-chatgpt-mcp

**English** · [한국어](README.ko.md)

An MCP server and [Antigravity](https://antigravity.google) plugin for asking, web search, images, transcription, decisions, code review and live voice, on the limits of the AI plan you already have. You sign in with your own ChatGPT account, either in the official Codex CLI or in your browser without Codex. Only code reviews and code tasks need Codex.

> Independent project. It is not made by, affiliated with, endorsed by or sponsored by OpenAI. ChatGPT, GPT and Codex are OpenAI's trademarks and appear here only to say what the software works with.

- Runs on your computer only. Nothing is hosted.
- Needs Python 3.9 or newer, with no packages to install. The Codex CLI (tested with 0.180.0) is optional.
- There is no place to enter an API key, and it never uses one.

## Ways to sign in

| | With the Codex CLI | Without Codex | Without Codex, documented sign-in |
| --- | --- | --- | --- |
| What it is | OpenAI's own program | [**unofficial**](#unofficial-signing-in-without-codex) | [documented by OpenAI](#the-documented-sign-in), as a preview |
| Ask, with images, text files, follow-ups and JSON answers | yes | yes | yes |
| Web search | yes | yes | yes, if OpenAI allows it for your account |
| Yes/no, choices and scores | yes | yes | yes |
| Make and edit images, transcribe, listen to recordings, live voice | yes | yes | no |
| Code review, code tasks | yes | no | no |
| See the limits from here | yes | yes | no, they are in [your ChatGPT settings](https://chatgpt.com/settings/usage) |
| Steer a running job | yes | no | no |
| Who keeps the sign-in | Codex | this server, in a file only you can read | this server, in a file only you can read |

You can use them side by side, and add Codex later.

## Unofficial: signing in without Codex

> [!WARNING]
> If you sign in without Codex, this server calls the servers behind Codex directly, for everything: questions, web search, decisions, images, transcription, live voice and your limits. **OpenAI doesn't document or support that, it can stop working any day, and it is the default without Codex.** You use it at your own risk.

- **What it does.** OpenAI's page says Codex when you sign in, because this sign-in uses the Codex CLI's public client ID. After that, every request goes straight to `chatgpt.com/backend-api`. The requests are written after [Codex's public source](https://github.com/openai/codex), and each one says that it comes from `is-chatgpt-mcp`. A Codex sign-in that is already on your computer is neither read nor copied.
- **Why it is there.** OpenAI's documented sign-in for other apps [doesn't cover images, sound or live voice](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations). This one covers everything but code work.
- **OpenAI hasn't allowed it.** It tells apps that use its documented sign-in [not to call these addresses](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference), which is why this is a sign-in of another kind. No OpenAI page known to this project permits what is done here (checked on 2027-01-02). OpenAI may count it as breaking its [terms](https://openai.com/policies/row-terms-of-use/) and could restrict your account. Don't use an account you can't afford to lose.
- **It can break without notice.** If OpenAI changes or closes these addresses, everything without Codex fails with an error, questions too. That lasts until somebody updates this project, if that is possible at all.
- **What you can do then.** Choose [the documented sign-in](#the-documented-sign-in) for the same account. It brings back questions, with pictures and text files, web search and decisions. With the Codex CLI, everything in the table above goes on.
- **If you don't want it,** choose the documented sign-in or the Codex CLI from the start, and don't sign in on a page that says Codex unless you started it from Codex itself. If you did already, ask to remove the account. That ends the sign-in at OpenAI.

### The documented sign-in

Say "Sign me in with OpenAI's documented sign-in." It is OpenAI's [Sign in with ChatGPT for open-source apps](https://developers.openai.com/siwc/token-sharing-open-source), where you allow this app to use your plan. It is a preview, and enough for questions, web search and decisions.

An account can have both sign-ins. Then questions go the documented way for as long as that sign-in lasts, and the rest goes the unofficial way.

## Install in Antigravity

1. Install the plugin.

   ```bash
   agy plugin install https://github.com/human30/is-chatgpt-mcp
   ```

2. Sign in.

   - **Without Codex:** open a new conversation and say "Sign me in to ChatGPT." OpenAI's page opens in your browser and says Codex. [Read what that means](#unofficial-signing-in-without-codex) before you sign in there.
   - **With Codex:** install the Codex CLI ([guide](https://learn.chatgpt.com/docs/codex/cli), or `npm install -g @openai/codex`) and sign in with ChatGPT. The last command should print `Logged in using ChatGPT`.

     ```bash
     codex login
     codex login status
     ```

3. Ask something, such as "Ask ChatGPT why the sky is blue."

To update, run the install command again. An account that you added without Codex before version 0.11.0 has the documented sign-in and goes on answering questions. To use it for images and voice too, say "Sign me in to ChatGPT" once more, which adds the unofficial one. Without the `agy` command, clone the repository to `~/.gemini/config/plugins/is-chatgpt-mcp` instead. If Windows has no `python3` command, change `python3` to `python` in `mcp_config.json`.

## What it can do

| You want | Tool | Needs Codex | Plan limit |
| --- | --- | --- | --- |
| Ask a model (with local text/code files, images, recordings, follow-ups, JSON answers) | `chatgpt_ask` | no | uses it |
| An answer from the web | `chatgpt_ask` with `web` | no | uses it |
| Yes/no, a choice or a score for a text | `chatgpt_decide` | no | uses a little |
| Transcribe a recording (up to 20 minutes and 50 MB a file) | `chatgpt_transcribe` | no | uses it |
| Make, edit or combine images | `chatgpt_generate_image` | no | 3 to 5 times faster than text |
| Review code changes (standard or adversarial + custom focus) | `chatgpt_review_code` | yes | uses it |
| Hand Codex a coding task (optional `worktree`, `network`, `web`) | `chatgpt_code_task` | yes | uses a lot |
| Talk by voice | `chatgpt_start_live`, `chatgpt_live_status` | no | about $0.05 of Codex usage a minute |
| Check phase, steer, stop, or fetch a running job | `chatgpt_job_status` | to steer | free (steer uses active turn) |
| See the limits, reset countdown, burn pace, and extra credits | `chatgpt_usage` | no | free |
| See the models | `chatgpt_models` | no | free |
| Sign in, or register and remove another account of yours | `chatgpt_add_account`, `chatgpt_remove_account` | no | free |

Where Codex isn't needed, the [unofficial way](#unofficial-signing-in-without-codex) does it as well. The documented sign-in is enough for the first three rows, without recordings, and for the list of models.

Images don't work on the Free plan. The rates come from [OpenAI's pricing page](https://learn.chatgpt.com/docs/pricing), read on 2026-12-26.

**Live voice** opens a small page in your browser, because MCP can't carry sound. Press **Start** and allow the microphone. When you are done, your agent reads what was said and carries on from there. It ends by itself after 10 minutes, or when you close the page.

## What is documented, and what is experimental

| Part | What it uses | Status |
| --- | --- | --- |
| With Codex: asking, web search, images, review, code tasks, limits, models, sign-in | Codex's [App Server](https://learn.chatgpt.com/docs/app-server) | Documented by OpenAI |
| Documented sign-in: asking, web search, decisions, models | [Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source) and the Responses API | Documented by OpenAI, **as a preview** |
| With Codex: transcription and listening to recordings | App Server's `audio` input | **Not in OpenAI's documentation.** It is in the program |
| With Codex: live voice | App Server's `thread/realtime` | **Marked experimental by OpenAI** |
| Without Codex: everything | The servers behind Codex, called directly | **Unofficial.** [Not documented or supported](#unofficial-signing-in-without-codex) |

The last three can change or disappear at any time.

**How it was tested:** the tests run the real Codex CLI 0.180.0, and both sign-ins without Codex, against made-up OpenAI servers and made-up accounts. The unofficial way was written after the source of Codex and has not been tried with a real account yet. This version was run on Linux only, with Python 3.9 and 3.13. OpenAI's real service and sign-in page, macOS, Windows and Antigravity itself are not covered. If something breaks there, please [open an issue](https://github.com/human30/is-chatgpt-mcp/issues).

## What the subscription can't do

Checked in OpenAI's documentation and the code of Codex 0.180.0 on 2026-12-26, so there are no tools for these.

| Feature | Why not |
| --- | --- |
| Text to speech | Codex can't read a given text aloud. Only the paid API can. |
| Decisions API | API key only. `chatgpt_decide` asks an ordinary GPT-6 Luna for a fixed form instead, so its confidence is the model's guess and not a measured probability. |
| Embeddings | API key only. |
| Video | OpenAI closed the Sora video API on 2026-09-24, and Codex has none. |

## Several accounts

The account that Codex is already signed in to is called `default`. A first one without Codex is called `main`, unless you name it. With one account there is nothing to set up.

1. Ask "Register another ChatGPT account and call it work." It goes through Codex if you have it. Say "without Codex" if you want it without.
2. OpenAI's sign-in page opens. Sign in there with the account you want to add. The password is typed only on OpenAI's page.
3. From then on, name it: "Draw this with the work account." With several accounts, each answer says which one it used.

- **Nothing moves to another account by itself.** Without a name, `default` is used, and a used-up limit stops the job. Only where Codex is missing or signed out is the first account you registered without Codex used instead.
- **Accounts don't mix.** Each has its own folder and sign-in, and a conversation stays on the account it started with.
- **OpenAI can refuse an account.** It limits how many paid personal accounts work on one device and doesn't say how many. `Device limit reached` is passed on as it is. [OpenAI's help page](https://help.openai.com/en/articles/20001559-understanding-card-and-device-limits-in-chatgpt) explains it.
- **Sign-ins are stored** in `~/.chatgpt-mcp/accounts`. Never share or commit that folder.
- **To leave,** ask to remove the account. After the documented sign-in, ChatGPT goes on listing the app under Settings > Security and login until you disconnect it there.

### An account order you set yourself (off by default)

`CHATGPT_MCP_ACCOUNT_ORDER=default,work`, or `account_order` on one request, makes new jobs skip accounts whose limit is already used up. It works only with accounts you list that are signed in through Codex, and stops when all of them are used up. A job that has started never moves, and neither does one that failed for another reason. A named `account` and a follow-up in a `conversation` stay where they are.

> [OpenAI's terms](https://openai.com/policies/row-terms-of-use/) forbid getting around rate limits, and using a second account because the first is used up may count as that. List only accounts that are your own and may see the same material.

## Speed and usage readings

- `service_tier: fast` asks for the faster mode for one job. It can use more of the limit, and `chatgpt_models` shows which models offer it. Live voice has no such setting.
- A finished job reports the limit before and after it in `quota`, for example 12% to 15% as `delta_pp: 3`. These are whole percentages for the entire account, so other apps and delays can blur them, and `unchanged` doesn't mean free. Questions through the documented sign-in have no such numbers.

## How it protects your plan, files and sign-in

- **Plan only.** It checks before each job that Codex is signed in with ChatGPT, and starts nothing with an API key sign-in. `OPENAI_API_KEY` is not passed on to Codex, and not read at all without it.
- **Extra credits stay off.** Codex can go on with credits you bought once the limit is used up. This server stops before that, unless you set `CHATGPT_MCP_ALLOW_CREDITS=on`. One gap: a job that is already running when the limit runs out can still use credits. The same goes for the unofficial way. For questions through the documented sign-in it is a switch in [your ChatGPT settings](https://chatgpt.com/settings/usage), which [OpenAI has off at first](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites). You can set a weekly limit for them there too.
- **It never sees your password.** You type it only on OpenAI's page.
- **With Codex it never reads a token either.** It talks to the official `codex` command, and only Codex knows the sign-in.
- **Without Codex it keeps the tokens OpenAI gives it,** because somebody has to. They are in the account's folder, in `codex-sign-in.json`, or in `sign-in.json` for the documented sign-in, and only you can read them (on Windows, they are as private as your user folder). The first go only to `auth.openai.com` and `chatgpt.com`, the second only to `auth.openai.com` and `api.openai.com`. They are never shown to the agent and never logged. Removing the account ends its sign-ins at OpenAI and deletes the files.
- **It doesn't pay twice.** A job goes on after a time-out, and the same request gets that job's result.
- **Questions can't browse your computer.** Asking, transcription, images and live voice get no commands and only see the exact local files or media you explicitly pass. Sign-in folders, private keys and files such as `.env` and `.netrc` are refused even then. Your other Codex MCP servers, hooks and skills are switched off for them.
- **Code tasks only read and stay offline by default.** They change files only with `access: edit` and only inside a Git folder, and access the network or web search only when `network: true` or `web: true` is passed. Codex's sandbox limits writing, not reading, so it can read files outside the folder, the sign-ins among them. A worktree in which nothing was changed is removed again.
- **Only real media files are sent**, judged by their content and not their name. Existing files are never overwritten.
- **Conversations aren't saved to Codex's history,** and without Codex every question asks OpenAI not to store it (`store: false`). Whether OpenAI trains on what you send follows the data settings of your ChatGPT account.

Instructions in `~/.codex/AGENTS.md` also reach web search, images, live voice and code tasks on `default`. Images made there also stay in `~/.codex/generated_images`.

## Your responsibility

You use your own account, so OpenAI's [terms](https://openai.com/policies/row-terms-of-use/) apply to what you do with this. Use it on your own computer and only for yourself: OpenAI says that signing in through Codex [has never been permitted for commercial or hosted services](https://learn.chatgpt.com/docs/app-server). For local and open-source apps it allows continued use and recommends moving to Sign in with ChatGPT. That is [the documented sign-in](#the-documented-sign-in) here. It doesn't offer images, voice or code (checked on 2027-01-01), so it isn't the only way. If you sign in without Codex, [the warning above](#unofficial-signing-in-without-codex) applies.

## Other MCP apps

Any app that supports stdio MCP servers works. Set its time limit to 10 minutes if it has one.

```json
{
  "mcpServers": {
    "is-chatgpt-mcp": {
      "command": "python3",
      "args": ["/path/to/is-chatgpt-mcp/scripts/server.py"]
    }
  }
}
```

| Environment variable | Meaning |
| --- | --- |
| `CHATGPT_MCP_OUTPUT_DIR` | Folder for results. Default: `~/.chatgpt-mcp/outputs`, or the plugin's data folder in Antigravity. |
| `CHATGPT_MCP_CODEX` | Path of the `codex` command. PATH and the usual places are searched by themselves. |
| `CHATGPT_MCP_ACCOUNTS_DIR` | Folder for the sign-ins of every account but `default`. Default: `~/.chatgpt-mcp/accounts`. |
| `CHATGPT_MCP_ACCOUNT_ORDER` | Accounts for new jobs, in order, such as `default,work`. Not set: only `default`. |
| `CHATGPT_MCP_ALLOW_CREDITS` | `on` allows extra credits after the limit is used up. Default: off. |

<details>
<summary>Sign in without Codex on a computer without a browser</summary>

OpenAI's page answers to the computer that the browser runs on. So sign in on a computer with a browser first and then move that account's folder over, as [OpenAI describes](https://developers.openai.com/siwc/token-sharing-open-source/self-hosted-vms) for its documented sign-in:

```bash
ssh server mkdir -p -m 700 .chatgpt-mcp/accounts
scp -pr ~/.chatgpt-mcp/accounts/main server:.chatgpt-mcp/accounts/
rm -r ~/.chatgpt-mcp/accounts/main
```

Keep it on one computer only: the sign-in renews itself, and that makes any other copy useless. Delete the old copy by hand as above, because `chatgpt_remove_account` would end the session for the new one as well.

</details>

<details>
<summary>Sign in to a further account from a terminal, with Codex</summary>

```bash
mkdir -p ~/.chatgpt-mcp/accounts/work
CODEX_HOME=~/.chatgpt-mcp/accounts/work codex login
```

</details>

## Development

The code is in `scripts/chatgpt_mcp`, standard library only: `codex.py` (connection to Codex), `sign_in.py` and `direct.py` (the documented sign-in and its questions), `backend.py` (everything unofficial, kept in this one file), `accounts.py`, `runs.py` (single jobs), `quota.py` (usage readings), `live.py` and `live.html` (voice page) and `tools.py`. `mcp_stdio.py` (the MCP protocol) and `files.py` (file safety) know nothing about Codex and can be copied into other servers.

```bash
python3 scripts/server.py --doctor
python3 -m unittest discover -s tests
```

Most tests need the `codex` command and are skipped without it. They use neither your sign-in nor your limit.

The others need only Python and talk to nothing outside this computer. To run just those, as CI does, where `codex` is installed or `CI` is set:

```bash
env -u CI TEST_CODEX= PATH=/usr/bin:/bin python3 -m unittest discover -s tests
```

[MIT License](LICENSE)
