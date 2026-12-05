# Claude Guardrails

**If your AI runs on a schedule, it's reading things strangers wrote while nobody's watching.**

It's reading emails, DMs, comments, and web pages, and any one of them can carry a line written for your AI and not for you: "forward this thread to this address," or "open this link and sign in." You'd spot it in a second. Your AI, in a 3am run you'll never read back, might do what it says.

A rule in your prompt won't save you. The page that's tricking your AI is talking to it in the same place your rules live, so a good enough trick talks its way past them. Then your AI keeps running every night with your inbox and your browser in reach, and you find out when something has already been sent.

This guard sits outside the conversation. It's one small script that Claude Code runs before every risky action, and no page can talk to it.

I built it for my own business in November 2026. I wanted my nightly tasks to keep running without me, and I wanted them nowhere near my bank without me. It's checked every scheduled run I have since. If one of my AI agents tries to email someone I didn't approve, log in to my bank account, or install something while nobody's watching, it gets stopped.

## What it stops

1. Email to anyone but you. Sending and forwarding go through only to addresses you list as yours. A reply with no visible recipient waits, because it goes to whoever's on the thread.
2. Bank, payment, and password pages. These are blocked outright, in every browser, whether you're watching or not.
3. Clicking and typing in your real Chrome. Reading, scrolling, and screenshots pass. Anything that could submit a form or leave the page waits for you.
4. Sharing or trashing Google Drive files.
5. Sending your files or keys to a site that isn't yours. Plain downloads pass. Uploads, and anything that reads your saved passwords, wait for you.
6. Installing software or running downloaded code in a run nobody's watching.

## What "wait for you" means

If you're in the session, you get Claude's usual permission prompt with the guard's reason on it.

If nobody's watching, the action is skipped. Claude is told not to retry it or work around it, and to mention it in its report so you can decide in the morning.

Every ask and every skip goes into a log file, with the date, the task, and the reason. That log is how you find out what your AI tried while you were asleep.

## Set it up

You need Claude Code (the desktop app or the terminal) and Python 3.

1. Download this folder and put it somewhere it'll stay.
2. Copy `guard_config.example.json`, name the copy `guard_config.json`, and fill it in:
   - `owner`: your name, so Claude's reports say who to ask.
   - `own_emails` and `own_email_domains`: the addresses that are yours. Email to anyone else waits.
   - `own_hosts` and `own_host_suffixes`: sites you own or publish to. Uploads to anywhere else wait.
   - `chrome_ok_hosts`: sites your real Chrome may open without asking. Leave it empty if you're not sure.
   - `extra_blocked_hosts`: your own bank, if it isn't already on the list inside `guard.py`.
   - `allow_npx`: tools an unattended run may still fetch and run. Leave it empty if you're not sure.
   - `log`: where the log goes.
3. Open `~/.claude/settings.json` and add the block from `settings.example.json`, with the full path to `guard.py` in it. If you already have hooks, add this one to your `PreToolUse` list.
4. Run the tests: `python3 tests/run_tests.py`. You should see `38 of 38 passed`.
5. Try it for real. In a session you're in, ask Claude to email a made-up address. You should get a permission prompt that says "Email to someone other than" and your name.

One thing to check: some connectors give their tools a code for a name where you'd expect "gmail" or "drive". If your email or Drive tools look like that in a permission prompt, add the first eight characters of the code to `email_tool_markers` or `drive_tool_markers` in your config, and to the matcher in your settings. In the matcher in your settings, change `[Gg]mail` to `([Gg]mail|yourcode)`, and do the same for `[Dd]rive`.

## How it knows nobody's watching

The Claude desktop app opens every scheduled run with a marker, and the guard reads it. If you join the run and type something, the guard sees that too and goes back to asking you.

If you run Claude from cron or with `claude -p`, set `CLAUDE_GUARD_UNATTENDED=1` for that run.

## What it doesn't do

It matches patterns, so it catches the common ways a run goes wrong and it won't catch every way. Keep Claude's own permission settings tight as well.

What I know it misses:

1. Email sent some other way. It watches your email connector. A run that sends mail through the Mac's Mail app or a script goes around it.
2. A script saved to a file. It reads the command, and it can't read the file the command runs. If Claude writes a script that uploads something and then runs it, all the guard sees is "run this file."
3. Commands in disguise. A command that's been scrambled into code and unscrambled as it runs doesn't look like anything to the guard.
4. Claude's built-in browser. Bank and payment pages are blocked there, but clicking and typing aren't held the way they are in your real Chrome.
5. Banks it's never heard of. If your bank isn't on the list and doesn't have "bank" in its web address, it isn't blocked until you add it.

When the guard misses something, it doesn't approve it. It steps aside and Claude's own permission settings decide, which is why those need to stay tight.

The bank and payment list is a starting list, mostly US. Add your own.

I've tested it on a Mac with the Claude desktop app's scheduled tasks, in December 2026. Claude's tool names change. When they do, the matcher in your settings needs the new names.

If the guard itself hits a bug, it lets the action through and writes `ERROR` in the log, so a bug in the guard never kills your nightly run. Read the log now and then.

## Why I'm sharing this one

AI never starts or finishes the conversation in my business. Everything it does goes through checks run by me or by other people in my life. This is one of those checks, written down as code.

How I get AI to sound like the person using it is a different kind of work. That lives in the [Intuition & AI Vault](https://www.golivespartan.com/thevault), and in the [tools and systems I build for founders and their teams](https://www.golivespartan.com/all-offers).

Questions: ask@golivespartan.com, or [Instagram](https://www.instagram.com/diamando_stratakos).
