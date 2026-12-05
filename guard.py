#!/usr/bin/env python3
"""A PreToolUse guard for Claude Code runs that nobody is watching.

Scheduled runs read emails, DMs, and web pages written by strangers. This guard
checks risky actions before they run, so a booby-trapped page can't talk Claude
into them.

  1. Email: sending or forwarding goes through only to your own addresses.
  2. Browsers: bank, payment, and password pages are blocked outright. In your
     real Chrome, clicking and typing wait for you; reading, scrolling, and
     screenshots pass. Sites you list in "chrome_ok_hosts" open without a prompt.
  3. Drive: sharing and trashing always wait for you.
  4. Shell: commands that upload or send data to a site that isn't yours, or
     that read saved passwords and keys, wait for you. Plain downloads pass.
  5. Unattended runs never install software or run downloaded code.

"Wait for you" means: in a session you're in, you get the usual permission
prompt. In a run nobody is watching, the action is skipped (never left hanging)
and Claude is told to mention it in its report.

Every ask and deny is written to a log, so you can read what was stopped.

Settings live in guard_config.json beside this file (or wherever the
CLAUDE_GUARD_CONFIG environment variable points). With no config, the guard
treats no address and no site as yours, which is the safe default.
"""
import json, os, re, sys, time
from urllib.parse import urlparse

# ---- settings ---------------------------------------------------------------
DEFAULTS = {
    "owner": "the owner",            # name used in messages to Claude
    "own_emails": [],                # full addresses that are yours
    "own_email_domains": [],         # domains where every address is yours
    "own_hosts": [],                 # sites you own or publish to
    "own_host_suffixes": [],         # e.g. ".yourname.vercel.app"
    "chrome_ok_hosts": [],           # sites Chrome may open without asking
    "extra_blocked_hosts": [],       # more sites Claude must never open
    "allow_npx": [],                 # npx tools unattended runs may still use
    "email_tool_markers": ["gmail"], # text that marks an email tool's name
    "drive_tool_markers": ["drive"], # text that marks a Drive tool's name
    "log": "~/.claude/guard.log",
}

def load_config():
    cfg = dict(DEFAULTS)
    path = os.environ.get("CLAUDE_GUARD_CONFIG") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "guard_config.json")
    try:
        with open(os.path.expanduser(path)) as f:
            for k, v in json.load(f).items():
                if k in cfg:
                    cfg[k] = v
    except Exception:
        pass                         # no config, or a broken one: safe defaults
    return cfg

CFG = load_config()
OWNER = str(CFG["owner"])
OWN_EMAILS = {str(a).lower() for a in CFG["own_emails"]}
OWN_EMAIL_DOMAINS = {str(d).lower() for d in CFG["own_email_domains"]}
OWN_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"} | {str(h).lower() for h in CFG["own_hosts"]}
OWN_HOST_SUFFIXES = tuple(str(s).lower() for s in CFG["own_host_suffixes"])
CHROME_OK_HOSTS = tuple(str(h).lower() for h in CFG["chrome_ok_hosts"])
EMAIL_MARKERS = tuple(str(m).lower() for m in CFG["email_tool_markers"])
DRIVE_MARKERS = tuple(str(m).lower() for m in CFG["drive_tool_markers"])
LOG = os.path.expanduser(str(CFG["log"]))

# ---- pages Claude never opens: banks, payments, passwords -------------------
BLOCKED_HOST_WORDS = ("bank", "creditunion", "federalcu")
BLOCKED_HOSTS = {
    # banks and cards
    "chase.com", "wellsfargo.com", "citi.com", "capitalone.com", "americanexpress.com",
    "discover.com", "usaa.com", "pnc.com", "td.com", "truist.com", "regions.com",
    "ally.com", "sofi.com", "chime.com", "marcus.com", "synchrony.com", "navyfederal.org",
    "mercury.com", "relayfi.com", "novo.co", "bluevine.com", "found.com",
    # investing and crypto
    "schwab.com", "fidelity.com", "vanguard.com", "etrade.com", "robinhood.com",
    "wealthfront.com", "betterment.com", "interactivebrokers.com", "coinbase.com",
    "kraken.com", "binance.com", "binance.us", "gemini.com", "crypto.com",
    # payments
    "paypal.com", "venmo.com", "cash.app", "squareup.com", "zellepay.com", "wise.com",
    "revolut.com", "payoneer.com", "dashboard.stripe.com", "connect.stripe.com",
    # passwords and account security
    "passwords.google.com", "myaccount.google.com", "appleid.apple.com", "account.apple.com",
    "iforgot.apple.com", "1password.com", "bitwarden.com", "lastpass.com", "dashlane.com",
} | {str(h).lower() for h in CFG["extra_blocked_hosts"]}

# ---------------------------------------------------------------------------
data = {}

def log(decision, reason):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {decision:5}  {data.get('tool_name','?')}  "
                    f"{('scheduled:' + _task) if unattended() else 'session'}  {reason}\n")
    except Exception:
        pass

def decide(decision, reason):
    if decision != "allow":
        log(decision, reason)
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": reason}}))
    sys.exit(0)

_unattended = None
_task = "unknown-task"      # scheduled task name, for the log
def unattended():
    """True in a run nobody has typed into.

    Two ways to know. Set CLAUDE_GUARD_UNATTENDED=1 yourself (for cron jobs and
    `claude -p`). Or let the guard read the transcript: the Claude desktop app
    opens a scheduled run with a <scheduled-task ...> message, and marks
    anything a person types later as human.
    """
    global _unattended, _task
    if _unattended is not None:
        return _unattended
    if os.environ.get("CLAUDE_GUARD_UNATTENDED", "").strip().lower() in ("1", "true", "yes"):
        _task = os.environ.get("CLAUDE_GUARD_TASK", "unattended")
        _unattended = True
        return True
    path = str(data.get("transcript_path") or "")
    if "/subagents/" in path:
        path = path.split("/subagents/")[0] + ".jsonl"
    result = False
    try:
        with open(path) as f:
            first = True
            for line in f:
                try:
                    d = json.loads(line, strict=False)
                except Exception:
                    continue
                if d.get("type") != "user":
                    continue
                if first:
                    c = d.get("message", {}).get("content")
                    c = c if isinstance(c, str) else json.dumps(c)
                    if not c.lstrip().startswith("<scheduled-task"):
                        break
                    m = re.match(r'\s*<scheduled-task[^>]*?\bname="([^"]+)"', c)
                    if m:
                        _task = m.group(1)
                    first, result = False, True
                    continue
                if (d.get("origin") or {}).get("kind") == "human":
                    result = False      # a person is in the session now
                    break
    except Exception:
        result = False
    _unattended = result
    return result

def hold(reason):
    """Wait for the owner: prompt in a live session, skip in an unattended run."""
    if unattended():
        decide("deny", reason + " Nobody is watching this run, so it was skipped. "
               f"Don't retry or work around it; mention it in your report so {OWNER} can decide.")
    decide("ask", reason)

def host_of(url):
    url = str(url or "").strip()
    if not url or url in ("back", "forward"):
        return ""
    if "://" not in url:
        url = "https://" + url
    try:
        return (urlparse(url).hostname or "").lower().rstrip(".")
    except Exception:
        return ""

def matches(host, names):
    return any(host == n or host.endswith("." + n) for n in names)

def is_blocked(host):
    return bool(host) and (matches(host, BLOCKED_HOSTS) or any(w in host for w in BLOCKED_HOST_WORDS))

def is_own(host):
    return host in OWN_HOSTS or (bool(OWN_HOST_SUFFIXES) and host.endswith(OWN_HOST_SUFFIXES))

def check_blocked_urls(urls):
    for u in urls:
        h = host_of(u)
        if is_blocked(h):
            decide("deny", f"{h} is a bank, payment, or password page. Claude never opens these; "
                   f"leave this one for {OWNER}.")

URL_RE = re.compile(r"https?://[^\s'\"`)<>\\]+")

# ---- 1. email ---------------------------------------------------------------
SEND_TOOLS = ("send_message", "send_email", "send_draft", "forward", "forward_message",
              "reply", "reply_message", "reply_all")

def addresses(v):
    if not v:
        return []
    if isinstance(v, str):
        v = re.split(r"[,;]", v)
    out = []
    for a in v:
        a = str(a)
        m = re.search(r"<([^>]+)>", a)
        a = (m.group(1) if m else a).strip().lower()
        if a:
            out.append(a)
    return out

def is_own_email(a):
    return a in OWN_EMAILS or a.partition("@")[2] in OWN_EMAIL_DOMAINS

def guard_email(short, args):
    rcpts = []
    for k in ("to", "cc", "bcc", "recipients", "recipient"):
        rcpts += addresses(args.get(k))
    if short.startswith("reply") and not rcpts:
        hold("An email reply goes to whoever is on the thread, which can't be checked.")
    if not rcpts:
        hold("Email send with no recipient the guard can read.")
    outside = [a for a in rcpts if not is_own_email(a)]
    if outside:
        hold(f"Email to someone other than {OWNER} ({', '.join(outside)}).")
    sys.exit(0)   # every recipient is the owner

# ---- 2. browsers ------------------------------------------------------------
JS_LEAVES = re.compile(r"location\s*(\.\s*(href|assign|replace)|=)|window\.open|\.submit\s*\(")
JS_CLICK = re.compile(r"\.click\s*\(")
READ_ONLY_COMPUTER = {"screenshot", "wait", "scroll", "scroll_to", "zoom", "hover"}
READ_ONLY_CHROME = {"get_page_text", "read_page", "find", "tabs_context_mcp", "tabs_create_mcp",
                    "tabs_close_mcp", "tabs_close_tabs_mcp", "read_console_messages",
                    "read_network_requests", "list_connected_browsers", "resize_window"}

def chrome_js_ok(code):
    """A script passes only if it can't click, submit, leave the page, or reach another site."""
    code = str(code or "")
    if JS_LEAVES.search(code) or JS_CLICK.search(code):
        return False
    return all(matches(host_of(u), CHROME_OK_HOSTS) for u in URL_RE.findall(code))

def guard_chrome_step(name, inp):
    """Your real Chrome. Returns a reason to hold, or None if the step is fine."""
    name = name.split("__")[-1]
    if name == "navigate":
        u = inp.get("url", "")
        if u in ("back", "forward") or matches(host_of(u), CHROME_OK_HOSTS):
            return None
        return f"Chrome page outside your allowed sites: {host_of(u) or u}"
    if name == "javascript_tool":
        return None if chrome_js_ok(inp.get("text")) else "Chrome script that could click, submit, or leave the page"
    if name == "computer":
        act = str(inp.get("action", ""))
        return None if act in READ_ONLY_COMPUTER else f"Clicking or typing in Chrome ({act})"
    if name in READ_ONLY_CHROME:
        return None
    return f"Chrome action {name}"

def guard_browser(server, short, args):
    # hard block, in every browser
    urls = [args.get("url", "")]
    for a in args.get("actions") or []:
        inp = a.get("input") or {}
        urls.append(inp.get("url", ""))
        urls += URL_RE.findall(str(inp.get("text", "")))
    urls += URL_RE.findall(str(args.get("text", "")))
    check_blocked_urls(urls)

    if server != "claude-in-chrome":
        sys.exit(0)                     # built-in browser: only the hard block
    if short == "browser_batch":
        for a in args.get("actions") or []:
            why = guard_chrome_step(str(a.get("name", "")), a.get("input") or {})
            if why:
                hold(f"Chrome batch step: {why}.")
        sys.exit(0)
    why = guard_chrome_step(short, args)
    if why:
        hold(why + ".")
    if short == "navigate" and matches(host_of(args.get("url", "")), CHROME_OK_HOSTS):
        decide("allow", "A site on your allowed list.")
    sys.exit(0)

# ---- 3. Drive ---------------------------------------------------------------
def guard_drive(short, args):
    if short == "share_file":
        hold("Sharing a Google Drive file.")
    if short == "trash_file":
        hold("Moving a Google Drive file to the trash.")
    sys.exit(0)

# ---- 4. shell ---------------------------------------------------------------
NET_TOOL = re.compile(r"(^|[\s;&|(`$])(curl|wget|nc|ncat|netcat|socat|telnet|scp|sftp|rsync|ftp|ssh)(?=\s|$)")
INLINE_NET = re.compile(r"(python3?|node|ruby|perl)\b[^\n]*(\s-c\s|\s-e\s|<<)[\s\S]*(requests\.|urllib|http\.client|fetch\(|axios|socket\.|Net::HTTP|LWP)")
SENDS = re.compile(
    r"\bcurl\b[^|;&]*?(\s(-d|--data|--data-\w+|-F|--form|--form-string|-T|--upload-file|--json)(\s|=|@)"
    r"|\s-X\s*['\"]?(POST|PUT|PATCH|DELETE)"
    r"|\s--request\s*['\"]?(POST|PUT|PATCH|DELETE))"
    r"|\bwget\b[^|;&]*\s--(post-data|post-file|body-data|body-file|method)"
    r"|(^|[\s;&|])(nc|ncat|netcat|socat|telnet|ssh)\s"
    r"|(^|[\s;&|])(scp|sftp|rsync)\s[^|;&]*\S+:\S*")
CURL_GET = re.compile(r"\bcurl\b[^|;&]*\s(-G|--get|-\w*G\w*)(\s|$)")
FILE_INTO_REQUEST = re.compile(r"(-d|--data[\w-]*|-F|--form[\w-]*|--json)\s*['\"]?[^'\"\s]*@|\s-T\s|--upload-file|\|\s*(curl|wget|nc|ncat)\b|<\s*\S+\s*\|?\s*(curl|nc)")
SUBST = re.compile(r"\$\(|`")
SECRETS = re.compile(r"\.env\b|\.ssh/|id_rsa|id_ed25519|\.netrc|\.git-credentials|"
                     r"credentials\.json|security\s+(find-|dump-|export)|keychain", re.I)
SECRET_VAR = re.compile(r"\$\{?[A-Z0-9_]*(KEY|TOKEN|SECRET|PASSWORD|PASS)[A-Z0-9_]*\}?")
KEYCHAIN = re.compile(r"\bsecurity\s+(find-generic-password|find-internet-password|dump-keychain|export)\b")
GH_PUBLISH = re.compile(r"\bgh\s+(gist\s+create|repo\s+create|release\s+create)\b")
REMOTE_HOST = re.compile(r"(?:[\w.-]+@)?([A-Za-z0-9.-]+\.[A-Za-z]{2,}):")

# Rule 5: unattended runs never install software or run downloaded code.
RUN_DOWNLOAD = re.compile(
    r"\b(curl|wget)\b[^\n;&]*\|\s*(sudo\s+)?(sh|bash|zsh|dash|ksh|fish)\b"               # curl ... | sh
    r"|\b(curl|wget)\b[^\n;&]*\|\s*(sudo\s+)?(python3?|perl|ruby|node)\s*(-\s|-$|$|[;&|)])"  # program read from the download
    r"|(^|[\s;&|(])(sh|bash|zsh|source|\.)\s+<\(\s*(curl|wget)\b"                          # bash <(curl ...)
    r"|\beval\s+[\"']?\$\(\s*(curl|wget)\b"                                                 # eval "$(curl ...)"
    r"|\b(curl|wget)\b[\s\S]*\bchmod\s+[^;&|\n]*\+x"                                        # download, then make it runnable
    r"|\bchmod\s+[^;&|\n]*\+x[^;&|\n]*Downloads")
_NPX_OK = "|".join(re.escape(str(t)) for t in CFG["allow_npx"])
_NPX = (r"npx\s+(?!(-y\s+|--yes\s+)?(" + _NPX_OK + r")\b)") if _NPX_OK else r"npx\s"
INSTALL = re.compile(
    r"(^|[\s;&|(`])(sudo\s+)?("
    r"(pip3?|pipx|python3?\s+-m\s+pip)\s+install\b"
    r"|brew\s+(install|reinstall|tap)\b"
    r"|npm\s+(install|i|add)\b|yarn\s+(add|global)\b|pnpm\s+(add|install|i)\b|bunx\s|bun\s+(add|install)\b"
    r"|" + _NPX +
    r"|uvx\s|uv\s+(pip\s+install|tool\s+install|add)\b"
    r"|gem\s+install\b|cargo\s+install\b|go\s+install\b"
    r"|installer\s+-pkg\b|hdiutil\s+attach\b|softwareupdate\s+-i\b"
    r"|xattr\s+-[a-z]*d[a-z]*\s+com\.apple\.quarantine"
    r"|open\s+[^;&|\n]*\.(dmg|pkg|mpkg|app|command)\b"
    r")")

def guard_shell(cmd):
    if KEYCHAIN.search(cmd):
        hold("Shell command that reads saved passwords or keys from Keychain.")
    if GH_PUBLISH.search(cmd):
        hold("Shell command that publishes to GitHub.")
    if (RUN_DOWNLOAD.search(cmd) or INSTALL.search(cmd)) and unattended():
        hold("Shell command that installs software or runs downloaded code.")
    if not (NET_TOOL.search(cmd) or INLINE_NET.search(cmd)):
        sys.exit(0)
    hosts = {host_of(u) for u in URL_RE.findall(cmd)}
    if re.search(r"(^|[\s;&|])(scp|sftp|rsync|ssh|nc|ncat|telnet)\s", cmd):
        hosts |= {h.lower() for h in REMOTE_HOST.findall(cmd)}
    hosts.discard("")
    check_blocked_urls("https://" + h for h in hosts)
    sends = bool(SENDS.search(cmd)) and not (CURL_GET.search(cmd) and not FILE_INTO_REQUEST.search(cmd)
                                             and not re.search(r"-X\s*['\"]?(POST|PUT|PATCH|DELETE)", cmd))
    leaks = bool(FILE_INTO_REQUEST.search(cmd) or SECRETS.search(cmd) or SECRET_VAR.search(cmd)
                 or (SUBST.search(cmd) and sends))
    if not (sends or leaks):
        sys.exit(0)                     # plain download
    outside = sorted(h for h in hosts if not is_own(h))
    if hosts and not outside:
        sys.exit(0)                     # only the owner's own sites
    where = ", ".join(outside) if outside else "a site the guard can't read"
    hold(f"Shell command that sends data or files to {where}.")

# ---------------------------------------------------------------------------
def main():
    global data
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)
    tool = str(data.get("tool_name", ""))
    args = data.get("tool_input") or {}
    parts = tool.split("__")
    server = parts[1] if len(parts) >= 3 else ""
    short = parts[-1]
    low = tool.lower()

    if tool == "Bash":
        guard_shell(str(args.get("command", "")))
    if server in ("claude-in-chrome", "Claude_Browser"):
        guard_browser(server, short, args)
    if any(m in low for m in EMAIL_MARKERS):
        if short in SEND_TOOLS:
            guard_email(short, args)
        sys.exit(0)
    if any(m in low for m in DRIVE_MARKERS):
        guard_drive(short, args)
    sys.exit(0)

if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:      # a bug in the guard never breaks a run; it leaves a trace
        try:
            os.makedirs(os.path.dirname(LOG), exist_ok=True)
            with open(LOG, "a") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  ERROR  {type(e).__name__}: {e}\n")
        except Exception:
            pass
        sys.exit(0)
