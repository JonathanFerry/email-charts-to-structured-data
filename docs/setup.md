# Setup

You need Python 3.11 or newer, a Gmail account, and [Claude Code](https://claude.com/claude-code), signed in.

```bash
git clone https://github.com/JonathanFerry/email-charts-to-structured-data.git
cd email-charts-to-structured-data
python3 -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -e .
cp config.example.toml config.toml                    # then list your senders
```

## Set up Gmail

The tool uses your own Google project, so no one else is involved.

1. In [Google Cloud Console](https://console.cloud.google.com/), create a project and turn on the Gmail API.
2. Create an OAuth client of type "Desktop app" and download its JSON file.
3. Save it as `~/.config/email-charts/client.json`.

The first `email-charts fetch` opens a Google page asking for read-only access. While your Google project is in testing mode, Google ends that access after 7 days and the page opens again. Without a terminal, for example under cron, the tool stops with exit code 3 instead of opening a browser.

To withdraw access, remove the project under [Google account permissions](https://myaccount.google.com/permissions) and delete `~/.config/email-charts/token.json`.

## Allow sending to Claude

Nothing is sent until you set `send_to_claude = true` in `config.toml`. See first what would be sent:

```bash
email-charts fetch
email-charts plan
```

## Platforms

CI runs the tests on Linux (Python 3.11 to 3.14), macOS (3.13) and Windows (3.12). Real use with Gmail and Claude Code has only been tried on macOS. File permissions that close the workspace to other accounts work on macOS and Linux only.
