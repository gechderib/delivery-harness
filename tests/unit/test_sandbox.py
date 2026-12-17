"""The sandbox run: settings from SIMHOURS_* variables, and routes fitted to a model service we did not choose."""
import httpx

from harness.config import Settings
from harness.factory.llm import Models, Provider, parse_routes, provider_from, rank_models


def test_sandbox_settings_use_the_workdir_and_no_servers(monkeypatch, tmp_path):
    monkeypatch.setenv("SIMHOURS_WORKDIR", str(tmp_path))
    monkeypatch.setenv("PORT", "9123")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    s = Settings(_env_file=None)
    assert s.sandbox and s.workdir == str(tmp_path) and s.port == 9123
    assert s.database_url == f"sqlite+aiosqlite:///{tmp_path}/harness.db" and s.redis_url == ""
    assert s.open_door                                   # no secret was given, and the network is closed
    monkeypatch.setenv("SIMHOURS_SIGNING_SECRET", "whsec_abc")
    assert not Settings(_env_file=None).open_door        # a secret was given: it is checked


def test_outside_the_sandbox_the_door_stays_closed(monkeypatch):
    monkeypatch.delenv("SIMHOURS_WORKDIR", raising=False)
    s = Settings(_env_file=None)
    assert not s.sandbox and not s.open_door


def test_sandbox_model_service_is_used_with_its_budget():
    env = {"SIMHOURS_MODEL_OPENAI_BASE_URL": "http://models/v1/", "SIMHOURS_MODEL_API_KEY": "k", "SIMHOURS_BUDGET_USD": "2.5"}
    p = provider_from(Settings(_env_file=None), None, env)
    assert (p.name, p.base_url, p.budget_usd) == ("simhours-sandbox", "http://models/v1", 2.5)


def test_rank_models():
    offered = ["text-embedding-3", "gpt-5-mini", "claude-haiku-5", "claude-sonnet-5", "claude-opus-5"]
    assert rank_models(offered, "strong")[:2] == ["claude-opus-5", "claude-sonnet-5"]
    assert rank_models(offered, "cheap")[0] == "claude-haiku-5"
    assert "text-embedding-3" not in rank_models(offered, "strong")


async def test_routes_are_fitted_to_what_the_service_offers():
    asked = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "claude-haiku-5"}, {"id": "claude-sonnet-5"}, {"id": "claude-opus-5"}]})
        import json
        asked.append(json.loads(req.content)["model"])
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}], "usage": {"prompt_tokens": 3, "completion_tokens": 1}})
    m = Models(Provider("simhours-sandbox", "http://models/v1", "k", 2.0),
               parse_routes("strong=gemini-x;examiner=gemini-y;cheap=gemini-z"), transport=httpx.MockTransport(handler))
    await m.chat([{"role": "user", "content": "x"}], tier="strong")
    await m.chat([{"role": "user", "content": "x"}], tier="examiner")
    await m.chat([{"role": "user", "content": "x"}], tier="cheap")
    assert asked == ["claude-opus-5", "claude-sonnet-5", "claude-haiku-5"]     # builder and examiner differ
    assert m.budget_usd == 2.0 and len([e for e in m.routing_events if e["stage"] == "routing"]) == 3


async def _bare(path):
    import asyncio
    p = await asyncio.create_subprocess_exec("git", "init", "-q", "--bare", "-b", "main", str(path))
    await p.wait()


async def _remote_head(path) -> str:
    import asyncio
    p = await asyncio.create_subprocess_exec("git", "--git-dir", str(path), "rev-parse", "refs/heads/main",
                                             stdout=asyncio.subprocess.PIPE)
    return (await p.communicate())[0].decode().strip()


async def test_release_commits_reach_the_sandbox_git_remote(tmp_path):
    """SIMHOURS_GIT_REMOTE may be the repository itself or a folder of repositories: both must receive HEAD."""
    from harness.factory.repo import ProductRepo
    s = Settings(_env_file=None, app_env="test", workdir=str(tmp_path / "work"))
    await _bare(tmp_path / "single")                      # the address is the repository
    await _bare(tmp_path / "many" / "pantry-1.git")       # the address is a folder: <address>/<product>.git
    for remote, where in ((tmp_path / "single", tmp_path / "single"), (tmp_path / "many", tmp_path / "many" / "pantry-1.git")):
        repo = ProductRepo(s, "pantry-1", env={"SIMHOURS_GIT_REMOTE": str(remote)})
        await repo.init()
        repo.write({"app.py": f"# {remote.name}\n"})
        sha = await repo.commit(f"1.0.0: build ({remote.name})")
        assert await repo.push() and await _remote_head(where) == sha


def test_another_openai_style_service_can_replace_the_gemini_key():
    s = Settings(_env_file=None, gemini_api_key="g", model_base_url="https://models.example/v1/", model_api_key="k")
    p = provider_from(s, None, {})
    assert (p.name, p.base_url, p.api_key) == ("own-key", "https://models.example/v1", "k")
    assert provider_from(Settings(_env_file=None, gemini_api_key="g"), None, {}).name == "gemini"
