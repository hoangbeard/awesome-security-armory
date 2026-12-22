from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _job_block(text: str) -> str:
    return text.split("\njobs:", 1)[1]


def test_workflows_are_least_privilege_and_pinned():
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    daily = (ROOT / ".github/workflows/daily-collect.yml").read_text(encoding="utf-8")
    weekly = (ROOT / ".github/workflows/weekly-rescore.yml").read_text(encoding="utf-8")
    assert "contents: read" in ci
    assert "contents: write" not in ci
    for text in (ci, daily, weekly):
        head = text.split("\njobs:", 1)[0]
        assert "contents: read" in head
        assert "contents: write" not in head
        assert "actions: write" not in text
    assert "contents: write" in _job_block(daily)
    assert "contents: write" in _job_block(weekly)
    assert 'cron: "0 23 * * *"' in daily
    assert 'cron: "0 13 * * 0"' in weekly
    for text in (ci, daily, weekly):
        for line in text.splitlines():
            if "uses:" in line and "actions/" in line or "lychee" in line:
                if line.strip().startswith("uses:"):
                    assert "@" in line
                    assert line.split("@", 1)[1].split()[0].strip()[:7] != "v"
    for text in (daily, weekly):
        assert "push origin main" not in text
        assert "git push --force" not in text
        assert "HEAD:${branch}" in (ROOT / "scripts/push_weekly.sh").read_text(encoding="utf-8")
    script = (ROOT / "scripts/push_weekly.sh").read_text(encoding="utf-8")
    assert "refusing to push" in script
    assert "--force" not in script


def test_push_script_rejects_main():
    import subprocess

    result = subprocess.run(
        ["bash", str(ROOT / "scripts/push_weekly.sh"), "--dry-run", "main", "nope", "README.md"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    allowed = subprocess.run(
        ["bash", str(ROOT / "scripts/push_weekly.sh"), "--dry-run", "weekly/2026-W46", "Weekly rescore", "README.md"],
        capture_output=True,
        text=True,
    )
    assert allowed.returncode == 0
    assert "weekly/2026-W46" in allowed.stdout

def test_push_script_rebases_on_concurrent_push(tmp_path):
    import subprocess

    def run(cmd, cwd):
        res = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
        assert res.returncode == 0, f"{cmd} failed: {res.stdout}\n{res.stderr}"
        return res

    origin = tmp_path / "origin.git"
    run(["git", "init", "--bare", str(origin)], cwd=tmp_path)

    a = tmp_path / "clone_a"
    run(["git", "clone", str(origin), str(a)], cwd=tmp_path)
    run(["git", "checkout", "-b", "weekly/2026-W51"], cwd=a)
    (a / "daily-report.json").write_text("{}\n", encoding="utf-8")
    (a / "candidates.yml").write_text("candidates: []\n", encoding="utf-8")
    run(["git", "add", "."], cwd=a)
    run(["git", "-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "-m", "init"], cwd=a)
    run(["git", "push", "-u", "origin", "weekly/2026-W51"], cwd=a)

    b = tmp_path / "clone_b"
    run(["git", "clone", "-b", "weekly/2026-W51", str(origin), str(b)], cwd=tmp_path)

    # Simulate daily candidate bot pushing to weekly/2026-W51 while Daily collect runs.
    (b / "candidates.yml").write_text("candidates: [foo]\n", encoding="utf-8")
    run(["git", "add", "candidates.yml"], cwd=b)
    run(["git", "-c", "user.name=bot", "-c", "user.email=bot@example.com", "commit", "-m", "add candidate"], cwd=b)
    run(["git", "push", "origin", "weekly/2026-W51"], cwd=b)

    # Clone A now has a stale head and publishes daily-report.json via push_weekly.sh.
    (a / "daily-report.json").write_text('{"ok": true}\n', encoding="utf-8")
    run(["bash", str(ROOT / "scripts/push_weekly.sh"), "weekly/2026-W51", "Daily collect", "daily-report.json"], cwd=a)

    # Verify both commits are on origin/weekly/2026-W51.
    run(["git", "pull", "--ff-only", "origin", "weekly/2026-W51"], cwd=b)
    assert (b / "candidates.yml").read_text(encoding="utf-8") == "candidates: [foo]\n"
    assert (b / "daily-report.json").read_text(encoding="utf-8") == '{"ok": true}\n'
