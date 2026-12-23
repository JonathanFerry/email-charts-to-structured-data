# Security and responsible use

## What leaves your computer

Nothing, until you set `send_to_claude = true`. Then these go to Claude through Claude Code, under your own account and its terms:

- thumbnails of new images, without text about where they came from
- full-size views of likely charts, redrawn as plain pixels, so hidden data in the file such as a camera's location is gone
- the email's subject and up to 4,000 characters of its text, without web links and email addresses. `send_email_text = false` turns this off

Not sent: sender, recipients, dates, other attachments, sign-in files. A name written in the email's text is sent with it.

Only use this for email you are allowed to share with an AI service. Charts belong to whoever made them: keep the results to yourself unless you have permission.

## Gmail

The only permission requested is `gmail.readonly`, which can't send, change or delete. A saved sign-in with any other permission is refused. The code calls only `list`, `get` and `getProfile`, and a test keeps it that way.

## Hostile emails

An email can contain text or a picture that tells the AI to do something.

- Claude Code is started without tools, connected services, plugins, skills, settings, saved sessions or memory, so that a fooled model can give a wrong answer but has nothing to act with. What is checked, and what is taken on trust, is listed [below](#claude-code-what-is-checked-and-what-is-assumed).
- Answers are checked against a strict form. Anything else is refused.
- In the Markdown, text from emails can't become a link, picture or HTML. Addresses are written `https[:]//` and `example[.]com`. The tests check this with a real Markdown renderer. `charts.jsonl` holds the text as it was, so treat it as untrusted data.
- Only PNG, JPEG, GIF, WebP, BMP and TIFF are opened, whatever an attachment calls itself. Opening some other formats would start another program on the sender's code.
- Image files are named by their content, never by the name in the email. Linked web images are counted but not loaded, because loading them can tell the sender you opened the email.

This lowers the risk; it doesn't remove it. Text in a chart can still mislead both models in the same way.

## Claude Code: what is checked and what is assumed

Claude Code is a separate program that this tool can start but not look inside.

**Checked at every start.** Before any email content is sent, Claude Code is started once with its network address pointed at nothing. Its start-up report must list no tools (other than the answer form itself), no connected services (MCP), no plugins, skills, slash commands or memory files. A missing report, or one that shows anything else, stops the run. Every real request brings the same report. It is looked at when the answer arrives: if something was on, the answer is thrown away and the run stops, but that one request has been sent by then.

**Asked for, but not confirmed by any report.** That your Claude Code settings files are ignored and that no session is saved to disk. The options for this are passed on every start.

**Assumed.**

- The report is true and complete. A kind of feature that a future Claude Code adds and doesn't list there would not be noticed.
- An administrator's managed settings may still apply. They can't be switched off from here.
- The start-up check speaks for later starts with the same options, unless Claude Code is updated in between. That is why every answer is checked again.
- The model name on each answer is what Claude Code reports. The tool compares these names; it can't verify them in another way.
- What Anthropic keeps or logs is governed by your account's terms, not by this tool.

So this is a strong precaution, not a sandbox and not a guarantee.

## A known vulnerability that doesn't apply

CI checks all dependencies against the public vulnerability list, with one exception: CVE-2026-137940 in Pillow, the picture library. It is in `ImageMath`, a calculator for pictures that this tool never uses, and no fixed Pillow has been released (checked on 23 December 2026, Pillow 13.0.0). The exception ends by itself: CI fails if any file here mentions that module, or as soon as a fixed version exists.

## Files

On macOS and Linux the workspace and sign-in files are closed to other accounts on the computer. They are not encrypted: rely on disk encryption, and keep them out of shared folders. Messages on the screen name emails and images by ID only. Unexpected errors print a place in the code, not the content.

`scripts/leak_guard.py` refuses sign-ins, email addresses, pictures and workspace files in this repository. CI runs it over every version of every file, file names and tags.

## Not for

This is a personal research tool. It is not validated for regulated use (GxP, 21 CFR Part 11, clinical or diagnostic work), and its output is not financial advice. Check a number against the picture before relying on it.

## Reporting a problem

Please use [GitHub's private vulnerability report](https://github.com/JonathanFerry/email-charts-to-structured-data/security/advisories/new), and don't include real email content.
