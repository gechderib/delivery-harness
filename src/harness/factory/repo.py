"""A home per product: a git repository the harness makes and writes under its own identity.

Local git always (in the work folder); then it is pushed to whichever remote this run has:
  SIMHOURS_GIT_REMOTE   the sandbox's git remote
  a GitHub App          on our own machine: the App creates the repository in its organisation and opens the issues
Issues are also written into the repository (issues/NNNN.md), so they exist where there is no issue tracker.
The App's token is used on the command line of one push and never stored in the repository's config."""
import asyncio
import logging
import os
import pathlib
import re
import time

import httpx

log = logging.getLogger("harness.repo")
BOT_NAME = "delivery-harness-bot"


class RepoError(Exception):
    pass


async def _git(cwd, *args: str, secret: str = "") -> str:
    p = await asyncio.create_subprocess_exec("git", *args, cwd=str(cwd), stdout=asyncio.subprocess.PIPE,
                                             stderr=asyncio.subprocess.PIPE,
                                             env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    out, err = await p.communicate()
    if p.returncode != 0:
        text = (err.decode(errors="replace") or out.decode(errors="replace"))[:400]
        raise RepoError(f"git {args[0]} failed: " + (text.replace(secret, "<token>") if secret else text))
    return out.decode(errors="replace").strip()


class GitHubApp:
    def __init__(self, settings, transport=None):
        self.s = settings
        self._http = httpx.AsyncClient(base_url="https://api.github.com", transport=transport, timeout=30,
                                       headers={"Accept": "application/vnd.github+json"})
        self._token, self._until = "", 0.0

    @property
    def configured(self) -> bool:
        s = self.s
        return bool(s.github_app_id and s.github_installation_id and s.github_private_key_path
                    and s.github_org_or_user and pathlib.Path(s.github_private_key_path).exists())

    async def token(self) -> str:
        if self._token and time.time() < self._until - 120:
            return self._token
        import jwt  # pyjwt
        now = int(time.time())
        key = pathlib.Path(self.s.github_private_key_path).read_text()
        app_jwt = jwt.encode({"iat": now - 30, "exp": now + 540, "iss": str(self.s.github_app_id)}, key, "RS256")
        r = await self._http.post(f"/app/installations/{self.s.github_installation_id}/access_tokens",
                                  headers={"Authorization": f"Bearer {app_jwt}"})
        if r.status_code >= 300:
            raise RepoError(f"GitHub App token refused ({r.status_code}): {r.text[:200]}")
        self._token, self._until = r.json()["token"], time.time() + 3300
        return self._token

    async def _api(self, method: str, path: str, **kw) -> httpx.Response:
        return await self._http.request(method, path, headers={"Authorization": f"Bearer {await self.token()}"}, **kw)

    async def ensure_repo(self, name: str, description: str) -> str:
        org = self.s.github_org_or_user
        r = await self._api("GET", f"/repos/{org}/{name}")
        if r.status_code == 404:
            r = await self._api("POST", f"/orgs/{org}/repos", json={
                "name": name, "description": description[:300], "private": self.s.github_private,
                "has_issues": True, "auto_init": False})
        if r.status_code >= 300:
            raise RepoError(f"could not create {org}/{name} ({r.status_code}): {r.text[:200]}")
        if r.json().get("private") and not self.s.github_private:   # made before the setting changed
            p = await self._api("PATCH", f"/repos/{org}/{name}", json={"private": False})
            if p.status_code >= 300:
                log.warning("could not make %s/%s public (%s): %s", org, name, p.status_code, p.text[:160])
        return r.json()["html_url"]

    async def open_issue(self, name: str, title: str, body: str) -> int:
        r = await self._api("POST", f"/repos/{self.s.github_org_or_user}/{name}/issues",
                            json={"title": title[:250], "body": body[:60000]})
        if r.status_code >= 300:
            raise RepoError(f"could not open an issue ({r.status_code}): {r.text[:200]}")
        return r.json()["number"]

    async def close_issue(self, name: str, number: int, comment: str = "") -> None:
        base = f"/repos/{self.s.github_org_or_user}/{name}/issues/{number}"
        if comment:
            await self._api("POST", base + "/comments", json={"body": comment[:60000]})
        await self._api("PATCH", base, json={"state": "closed"})


class ProductRepo:
    def __init__(self, settings, product_id: str, github: GitHubApp | None = None, env=os.environ):
        self.s, self.pid, self.env = settings, product_id, env
        self.path = pathlib.Path(settings.workdir) / "products" / product_id
        self.github = github if github is not None else GitHubApp(settings)
        self.url: str | None = None
        self._issues = 0
        self.raw_remote = ""
        self._remote_issues: dict[int, int] = {}   # our number -> the tracker's number

    async def init(self, description: str = "") -> None:
        self.path.mkdir(parents=True, exist_ok=True)
        if not (self.path / ".git").exists():
            await _git(self.path, "init", "-q", "-b", "main")
        await _git(self.path, "config", "user.name", BOT_NAME)
        await _git(self.path, "config", "user.email", f"{BOT_NAME}@users.noreply.github.com")
        self._issues = len(list((self.path / "issues").glob("*.md"))) if (self.path / "issues").exists() else 0
        remote = self.env.get("SIMHOURS_GIT_REMOTE") or self.s.git_remote
        self.raw_remote = remote if remote and "{product}" not in remote else ""
        try:
            if remote:
                self.url = (remote.format(product=self.pid) if "{product}" in remote else
                            remote if remote.endswith(".git") else f"{remote.rstrip('/')}/{self.pid}.git")
            elif self.github.configured and self.s.app_env != "test":
                self.url = await self.github.ensure_repo(self.pid, description)
        except Exception as e:  # no remote is a gap in the record, never a reason to miss the shift
            log.warning("product repository has no remote: %s", e)

    def write(self, files: dict) -> None:
        for rel, text in files.items():
            f = self.path / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)

    def read(self, rel: str) -> str:
        return (self.path / rel).read_text()

    async def open_issue(self, title: str, body: str) -> int:
        """Returns the issue number commits refer to. With a tracker, that is the tracker's own number."""
        self._issues += 1
        n = self._issues
        if self.url and "github.com" in self.url and self.github.configured:
            try:
                n = await self.github.open_issue(self.pid, title, body)
                self._remote_issues[n] = n
            except Exception as e:
                log.warning("issue not opened on GitHub: %s", e)
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50]
        self.write({f"issues/{n:04d}-{slug}.md": f"# #{n} {title}\n\n{body}\n"})
        return n

    async def close_issue(self, n: int, comment: str) -> None:
        if n in self._remote_issues:
            try:
                await self.github.close_issue(self.pid, n, comment)
            except Exception as e:
                log.warning("issue %s not closed on GitHub: %s", n, e)

    async def commit(self, message: str) -> str:
        await _git(self.path, "add", "-A")
        if not await _git(self.path, "status", "--porcelain"):
            return await self.head()
        await _git(self.path, "commit", "-q", "-m", message)
        return await self.head()

    async def head(self) -> str:
        return await _git(self.path, "rev-parse", "HEAD")

    async def tag(self, name: str) -> None:
        try:
            await _git(self.path, "tag", "-f", name)
        except RepoError as e:
            log.warning("%s", e)

    async def push(self) -> bool:
        """True when the remote holds HEAD. A failed push is reported, not raised: the shift matters more."""
        if not self.url:
            return False
        target, secret = self.url, ""
        try:
            if "github.com" in self.url and self.github.configured:
                secret = await self.github.token()
                target = re.sub(r"^https://", f"https://x-access-token:{secret}@", self.url.removesuffix(".git") + ".git")
            await _git(self.path, "push", "-q", "--tags", target, "HEAD:refs/heads/main", secret=secret)
            return True
        except Exception as e:
            log.warning("push failed: %s", str(e).replace(secret, "<token>") if secret else e)
        # The sandbox gives one address and does not say whether it is a repository or a folder of them. We
        # tried "<address>/<product>.git" first; if that is not there, the address itself is the repository.
        if self.raw_remote and self.raw_remote != self.url:
            try:
                await _git(self.path, "push", "-q", "--tags", self.raw_remote, "HEAD:refs/heads/main")
                self.url = self.raw_remote
                return True
            except Exception as e:
                log.warning("push to the remote as given failed too: %s", e)
        return False
