---
name: chatgpt
description: How to use the ChatGPT tools well. Use when the user asks ChatGPT, GPT or Codex (지피티, 챗지피티, 코덱스) for an answer, a web search, a picture (이미지, 그림), a transcript (받아쓰기, STT), a decision (판단, 디시전), a code review or code change, a live voice chat (라이브, 음성 대화), how much of the ChatGPT plan's limit is left (한도, 쿼터, 사용량), to sign in to ChatGPT with or without Codex (로그인), or to register or pick one of several ChatGPT accounts (계정 등록, 계정 추가, 다른 계정으로).
---

# ChatGPT

The tools of this plugin's MCP server run on the user's own ChatGPT sign-in. They use the limits
of the ChatGPT plan, not money and never an API key.

## Signing in

- **With the Codex CLI** everything below works. The user installs it and runs `codex login`.
- **Without Codex**, `chatgpt_add_account` signs in through the browser. That covers everything but
  `chatgpt_review_code` and `chatgpt_code_task`, which need Codex and say so.
- If nothing is set up yet, tell the user about both in a sentence or two and let them choose. To
  sign in without Codex, call `chatgpt_add_account` (no name needed for the first account) and tell
  them to sign in on OpenAI's page and allow the use of their plan. They type the password there,
  never in the chat. If the answer says it is still waiting, call it again.
- Two pages can follow each other, so say so beforehand: the first is for questions, and the
  second, which calls itself Codex, is for images, transcription and live voice. The user may close
  the second one; then only questions and decisions work. `not_yet` in the answer says what is
  missing and why, and the same call with the same name opens only the missing page.
- Afterwards, pass on what `next` says: this now uses their plan, and ChatGPT's settings page shows
  how much.

## Which tool

| The user wants | Tool | Uses the limit |
| --- | --- | --- |
| An answer, also about local text/code files, pictures or recordings, or as JSON | `chatgpt_ask` | yes |
| An answer with current facts from the web | `chatgpt_ask` with `web: true` | yes |
| What is said in a recording, as text | `chatgpt_transcribe` | yes |
| Yes/no, a choice or a score for a text | `chatgpt_decide` | yes, little |
| A new picture, or a changed one | `chatgpt_generate_image` | yes, a lot |
| A second opinion on code changes (standard or adversarial) | `chatgpt_review_code` | yes |
| Codex to look at or change a project (optional isolated worktree) | `chatgpt_code_task` | yes, a lot |
| To talk with ChatGPT by voice | `chatgpt_start_live`, then `chatgpt_live_status` | yes, by the minute |
| A running job: live phase, steer mid-turn, stop, or fetch result | `chatgpt_job_status` | no (steer uses active turn) |
| How much of the limit is left | `chatgpt_usage` | no |
| Which models there are | `chatgpt_models` | no |
| To register a further ChatGPT account of their own | `chatgpt_add_account` | no |
| To sign a registered account out here | `chatgpt_remove_account` | no |

## Limit

- Read-only queries, reviews, and inspections (`chatgpt_ask`, `chatgpt_review_code`, `chatgpt_code_task` with `access: read`) are pre-authorized when this plugin is enabled — use them directly whenever a second opinion, parallel review, or ChatGPT/Codex capability helps, without pausing to ask permission first.
- If `chatgpt_usage` has no numbers for an account, https://chatgpt.com/settings/usage shows them to
  the user. Give them that link, and don't guess a reset time.
- Before more than about five pictures, a large batch, or when remaining quota may be low, call `chatgpt_usage`, tell the user what is left and wait for their yes.
- Stick to the default model (`gpt-6.3-astra` — omit `model`) rather than switching to smaller or
  older models; it gives the best quality per plan quota. Tune `reasoning_effort` to the task
  instead: `low` for quick/simple questions, `medium` for everyday work, `high`/`xhigh` for deep
  reasoning or code reviews (reserve `max`/`ultra`/`persistent` for genuinely hard problems).
- When a call times out, the job goes on. Repeat the *same* call or use `chatgpt_job_status` to
  get its result; neither uses the limit twice.

## Speed and measurements

- For one job other than live voice, `service_tier: fast` requests `priority` and can use more
  quota. `default` requests normal speed; omit to inherit Codex settings. Check `service_tiers`
  in `chatgpt_models`. Do not claim that a requested tier proves actual speed.
- Read `quota.primary` and `quota.secondary` on completion (for live voice, after it ends).
  Report `delta_pp` in percentage points alongside `minutes`. These are account-wide readings:
  rounding, delayed updates or another client may affect them. `unchanged` is not proof of zero
  consumption. Never estimate missing, overlapping or reset-crossing deltas from token counts.

## Accounts

The account `default` is the Codex sign-in the computer already has. Others have the name the user
gave them, or `main` for a first one without Codex; `chatgpt_usage` lists all of them. When none is
named, `default` is used, or the first account without Codex where Codex is missing or signed out.

- To add one, ask for a short name if the user gave none, call `chatgpt_add_account`, and tell them
  to pick the *other* account on OpenAI's page. They type the password there, never in the chat.
  If the answer says it is still waiting, call it again with the same name. It goes through Codex
  if that is installed; pass `without_codex: true` only if the user wants it that way.
- Pass `account` only when the user names an account, and keep to it for that piece of work. A
  conversation stays with the account it started on.
- When there are several, say which account an answer came from.
- A configured `CHATGPT_MCP_ACCOUNT_ORDER` applies to new jobs and takes only Codex sign-ins. For an explicitly requested
  order, pass `account_order` (e.g. `["default", "work"]`) instead of `account`, never with a
  conversation. Only use accounts authorized for this material. Do not invent a pool, pool
  unrelated workspaces, or bypass restrictions. The server skips exhausted accounts before
  dispatch only. If it stops, report the problem and any reset times; never replay a refusal.
- `chatgpt_usage` shows the configured order and quota-based next account when available.
- `Device limit reached` comes from OpenAI: that paid account can't be used on this computer. Pass
  it on, and don't try the sign-in again.

## Files

- Give inputs as absolute local paths. Web addresses are refused, so download the file first.
- For `chatgpt_ask`, pass local UTF-8 text or code file paths in `files` (up to 10 files, 256 KB
  total) so the server reads them directly without pasting large blobs into the prompt.
- Pass `save_to` with an absolute folder in the workspace when the result belongs to the project.
- Show the user the saved file, not a description of it.

## Recordings

One file can have 20 minutes and 50 MB, as wav, mp3, m4a, webm or ogg. Split or convert longer
ones with `ffmpeg` first. The text has no timestamps, and names and numbers need a look, so
tell the user that. Without Codex, `language`, `speakers` and `model` hand the recording to a model
that listens; leave them out when plain text is enough.

## Decisions

`chatgpt_decide` asks an ordinary model, not OpenAI's Decisions API. Its confidence is the
model's own guess: never call it a measured probability.

## Code

- `chatgpt_review_code` and `chatgpt_code_task` (`access: read`) are read-only and safe to call
  directly whenever a Codex second opinion, review, or codebase analysis helps.
- For design challenges or targeted risk audits on `chatgpt_review_code`, pass
  `mode: adversarial` and/or `focus`. It takes `reasoning_effort` too.
- Pass `network: true` (for sandboxed CLI lookups such as `gh`, `curl`, docs) or `web: true` (for
  Codex web search) on `chatgpt_code_task` when live network or web information is needed. Both
  default to `false`.
- Use `access: edit` only when the user wants Codex to change files. Pass `worktree: true` to
  isolate parallel edits in a detached Git worktree without touching the live working tree, and
  review `diff_stat` / Git diff afterwards. A worktree without changes is removed by itself.
- While an `ask` or `code` job is running, `chatgpt_job_status` reports its sanitized `phase` and
  `steps`, and accepts `steer` to redirect the active turn without starting over.

## Live voice

1. Call `chatgpt_start_live` only when the user asks to talk. Put what the talk is about into
   `instructions`, because the voice doesn't know this conversation.
2. Tell the user to press Start on the page that opened and to allow the microphone. If it did not
   open, give them its address. It works only on the computer this server runs on.
3. When they are done, read the words with `chatgpt_live_status` and carry on from there.

Live voice is experimental, and the words can have gaps.

## Not possible

The ChatGPT plan gives other programs no text to speech, no embeddings, no video and no
Decisions API. Say so instead of trying to work around it.
