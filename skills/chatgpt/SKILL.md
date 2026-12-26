---
name: chatgpt
description: How to use the ChatGPT tools well. Use when the user asks ChatGPT, GPT or Codex (지피티, 챗지피티, 코덱스) for an answer, a web search, a picture (이미지, 그림), a transcript (받아쓰기, STT), a decision (판단, 디시전), a code review or code change, a live voice chat (라이브, 음성 대화), or how much of the ChatGPT plan's limit is left (한도, 쿼터, 사용량).
---

# ChatGPT

The tools of this plugin's MCP server run the user's own signed-in Codex client. They use the
limits of the ChatGPT plan, not money and never an API key.

## Which tool

| The user wants | Tool | Uses the limit |
| --- | --- | --- |
| An answer, also about pictures or recordings, or as JSON | `chatgpt_ask` | yes |
| An answer with current facts from the web | `chatgpt_ask` with `web: true` | yes |
| What is said in a recording, as text | `chatgpt_transcribe` | yes |
| Yes/no, a choice or a score for a text | `chatgpt_decide` | yes, little |
| A new picture, or a changed one | `chatgpt_generate_image` | yes, a lot |
| A second opinion on code changes | `chatgpt_review_code` | yes |
| Codex to look at or change a project | `chatgpt_code_task` | yes, a lot |
| To talk with ChatGPT by voice | `chatgpt_start_live`, then `chatgpt_live_status` | yes, by the minute |
| A job that took too long for one call | `chatgpt_job_status` | no |
| How much of the limit is left | `chatgpt_usage` | no |
| Which models there are | `chatgpt_models` | no |

## Limit

- Before more than about five pictures or a large batch, call `chatgpt_usage`, tell the user what
  is left and wait for their yes.
- For small questions, pass a small model such as `gpt-6-luna` and a low `reasoning_effort`. The
  default is the plan's strongest model.
- When a call times out, the job goes on. Repeat the *same* call or use `chatgpt_job_status` to
  get its result; neither uses the limit twice.

## Files

- Give inputs as absolute local paths. Web addresses are refused, so download the file first.
- Pass `save_to` with an absolute folder in the workspace when the result belongs to the project.
- Show the user the saved file, not a description of it.

## Recordings

One file can have 20 minutes and 50 MB, as wav, mp3, m4a, webm or ogg. Split or convert longer
ones with `ffmpeg` first. The text has no timestamps. A model listens instead of a transcription
service, so tell the user that names and numbers need a look.

## Decisions

`chatgpt_decide` asks an ordinary model, not OpenAI's Decisions API. Its confidence is the
model's own guess: never call it a measured probability.

## Code

- `chatgpt_review_code` and `chatgpt_code_task` send the code they read to OpenAI. Ask first when
  the user hasn't said that this is fine for the project.
- Use `access: edit` only when the user wants Codex to change the files. Never let it work on
  files that you are changing at the same time, and show the Git diff afterwards.

## Live voice

1. Call `chatgpt_start_live` only when the user asks to talk. Put what the talk is about into
   `instructions`, because the voice doesn't know this conversation.
2. Tell the user to press Start on the page that opened and to allow the microphone. If it did not
   open, give them its address. It works only on the computer this server runs on.
3. When they are done, read the words with `chatgpt_live_status` and carry on from there.

This part of Codex is experimental, and the words can have gaps.

## Not possible

The ChatGPT plan gives other programs no text to speech, no embeddings, no video and no
Decisions API. Say so instead of trying to work around it.
