"""Tests for stage_artifacts() — selective staging of test plan artifacts."""

import subprocess

import pytest

from scripts.repo import stage_artifacts
from tests.helpers import add_feature


def _staged_files(repo_path):
    """Return list of staged file paths relative to repo root."""
    result = subprocess.run(
        ["git", "diff", "--cached", "--name-only"],
        cwd=repo_path,
        capture_output=True,
        text=True,
        check=True,
    )
    return [f for f in result.stdout.strip().split("\n") if f]


def test_stages_required_and_skips_optional(git_repo):
    """Required files are staged; absent optional files appear in skipped_files."""
    add_feature(git_repo, "feat", ["TestPlan.md", "README.md"])

    exit_code, result = stage_artifacts(str(git_repo), "feat")

    assert exit_code == 0
    assert "feat/TestPlan.md" in result["staged_files"]
    assert "feat/README.md" in result["staged_files"]
    assert "feat/TestPlanGaps.md" in result["skipped_files"]
    assert "feat/TestPlanReview.md" in result["skipped_files"]
    staged = _staged_files(git_repo)
    assert "feat/TestPlan.md" in staged
    assert "feat/README.md" in staged


def test_stages_optional_files_when_exist(git_repo):
    """TestPlanGaps.md, TestPlanReview.md, and .source-design-spec.md are staged when present."""
    add_feature(
        git_repo,
        "feat",
        ["TestPlan.md", "README.md", "TestPlanGaps.md", "TestPlanReview.md", ".source-design-spec.md"],
    )

    exit_code, result = stage_artifacts(str(git_repo), "feat")

    assert exit_code == 0
    assert "feat/TestPlanGaps.md" in result["staged_files"]
    assert "feat/TestPlanReview.md" in result["staged_files"]
    assert "feat/.source-design-spec.md" in result["staged_files"]
    staged = _staged_files(git_repo)
    assert "feat/TestPlanGaps.md" in staged
    assert "feat/TestPlanReview.md" in staged
    assert "feat/.source-design-spec.md" in staged


def test_stages_test_cases_when_dir_exists(git_repo):
    """test_cases/*.md files are staged when directory exists."""
    add_feature(
        git_repo,
        "feat",
        ["TestPlan.md", "README.md", "test_cases/INDEX.md", "test_cases/TC-E2E-001.md"],
    )

    exit_code, _ = stage_artifacts(str(git_repo), "feat")

    assert exit_code == 0
    staged = _staged_files(git_repo)
    assert "feat/test_cases/INDEX.md" in staged
    assert "feat/test_cases/TC-E2E-001.md" in staged


@pytest.mark.parametrize(
    "missing,present",
    [
        ("TestPlan.md", ["README.md"]),
        ("README.md", ["TestPlan.md"]),
    ],
)
def test_fails_when_required_file_missing(git_repo, missing, present):
    """Returns exit 1 with error naming the missing required file."""
    add_feature(git_repo, "feat", present)

    exit_code, result = stage_artifacts(str(git_repo), "feat")

    assert exit_code == 1
    assert missing in result["error"]


def test_nested_feature_dir_with_full_path(git_repo):
    """A feature under plans/ is staged when the full path is passed, not the basename."""
    add_feature(git_repo, "plans/feat", ["TestPlan.md", "README.md"])

    exit_code, result = stage_artifacts(str(git_repo), "feat")
    assert exit_code == 1
    assert "TestPlan.md" in result["error"]

    exit_code, result = stage_artifacts(str(git_repo), str(git_repo / "plans" / "feat"))
    assert exit_code == 0
    assert "plans/feat/TestPlan.md" in result["staged_files"]
    assert "plans/feat/README.md" in result["staged_files"]
    staged = _staged_files(git_repo)
    assert "plans/feat/TestPlan.md" in staged


def test_nested_feature_dir_with_relative_path(git_repo):
    """A repo-relative feature path (plans/feat) stages files under that prefix."""
    add_feature(git_repo, "plans/feat", ["TestPlan.md", "README.md"])

    exit_code, result = stage_artifacts(str(git_repo), "plans/feat")

    assert exit_code == 0
    assert "plans/feat/TestPlan.md" in result["staged_files"]
    staged = _staged_files(git_repo)
    assert "plans/feat/TestPlan.md" in staged


def test_rejects_feature_path_outside_repo(git_repo, tmp_path):
    """A feature directory outside the git root is rejected."""
    outside = tmp_path.parent / "outside-feature"
    outside.mkdir()
    (outside / "TestPlan.md").write_text("# TestPlan.md\n")
    (outside / "README.md").write_text("# README.md\n")

    exit_code, result = stage_artifacts(str(git_repo), str(outside))

    assert exit_code == 1
    assert "outside" in result["error"]


def test_deleted_test_case_is_staged(git_repo):
    """Removing a tracked TC stages the deletion so the working tree is clean after commit."""
    add_feature(
        git_repo,
        "feat",
        ["TestPlan.md", "README.md", "test_cases/TC-E2E-001.md", "test_cases/TC-E2E-002.md"],
    )
    exit_code, _ = stage_artifacts(str(git_repo), "feat")
    assert exit_code == 0
    subprocess.run(["git", "commit", "-m", "add tcs"], cwd=git_repo, capture_output=True, check=True)

    (git_repo / "feat" / "test_cases" / "TC-E2E-002.md").unlink()
    exit_code, result = stage_artifacts(str(git_repo), "feat")

    assert exit_code == 0
    status = subprocess.run(
        ["git", "diff", "--cached", "--name-status"],
        cwd=git_repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "D\tfeat/test_cases/TC-E2E-002.md" in status
    assert "feat/test_cases/TC-E2E-002.md" in result["staged_files"]


def test_non_markdown_and_nested_test_case_files_not_staged(git_repo):
    """Only direct-child test_cases/*.md is staged; other files and subdirectories stay unstaged."""
    add_feature(
        git_repo,
        "feat",
        ["TestPlan.md", "README.md", "test_cases/TC-E2E-001.md", "test_cases/TC-E2E-002.md"],
    )
    exit_code, _ = stage_artifacts(str(git_repo), "feat")
    assert exit_code == 0
    subprocess.run(["git", "commit", "-m", "add tcs"], cwd=git_repo, capture_output=True, check=True)

    tc_dir = git_repo / "feat" / "test_cases"
    (tc_dir / "TC-E2E-002.md").unlink()
    (tc_dir / "debug.json").write_text("{}\n")
    (tc_dir / "draft").mkdir()
    (tc_dir / "draft" / "secret.env").write_text("TOKEN=x\n")
    (tc_dir / "draft" / "notes.md").write_text("# notes\n")

    exit_code, result = stage_artifacts(str(git_repo), "feat")

    assert exit_code == 0
    assert "feat/test_cases/TC-E2E-002.md" in result["staged_files"]
    assert "feat/test_cases/TC-E2E-001.md" in result["staged_files"]
    staged = _staged_files(git_repo)
    assert "feat/test_cases/TC-E2E-002.md" in staged
    assert not any(path.endswith(("debug.json", "secret.env", "notes.md")) for path in staged)
    assert not any("debug.json" in p or "draft" in p for p in result["staged_files"])


def test_feature_path_wildcards_are_literal(git_repo):
    """A wildcard-named feature dir does not stage a modified sibling that the glob would match."""
    add_feature(git_repo, "feat1", ["TestPlan.md", "README.md"])
    add_feature(git_repo, "feat[1]", ["TestPlan.md", "README.md"])

    exit_code, _ = stage_artifacts(str(git_repo), "feat[1]")

    assert exit_code == 0
    staged = _staged_files(git_repo)
    assert sorted(staged) == ["feat[1]/README.md", "feat[1]/TestPlan.md"]


def test_test_case_wildcards_are_literal(git_repo):
    """A tracked TC named with a wildcard stages only itself, not siblings or nested files."""
    add_feature(
        git_repo,
        "feat",
        ["TestPlan.md", "README.md", "test_cases/TC-1?.md", "test_cases/TC-10.md"],
    )
    subprocess.run(["git", "add", "--", "feat/test_cases/TC-1?.md"], cwd=git_repo, capture_output=True, check=True)
    subprocess.run(["git", "add", "--", "feat/TestPlan.md", "feat/README.md"], cwd=git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "base"], cwd=git_repo, capture_output=True, check=True)
    (git_repo / "feat" / "test_cases" / "TC-1?.md").unlink()
    (git_repo / "feat" / "test_cases" / "TC-10.md").write_text("# untracked sibling\n")

    exit_code, result = stage_artifacts(str(git_repo), "feat")

    assert exit_code == 0
    assert "feat/test_cases/TC-1?.md" in result["staged_files"]
    # TC-10.md is a direct-child *.md so it is staged on its own, but only once, via its literal name.
    assert result["staged_files"].count("feat/test_cases/TC-10.md") == 1


def test_discovery_failure_returns_json_error_without_staging(git_repo, monkeypatch):
    """A git ls-files failure returns a JSON error and leaves the index untouched."""
    add_feature(git_repo, "feat", ["TestPlan.md", "README.md"])
    real_run = subprocess.run

    def fake_run(cmd, *args, **kwargs):
        if cmd[:2] == ["git", "ls-files"]:
            raise subprocess.CalledProcessError(128, cmd)
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr("scripts.repo.subprocess.run", fake_run)

    exit_code, result = stage_artifacts(str(git_repo), "feat")

    assert exit_code == 1
    assert "git ls-files failed" in result["error"]
    assert _staged_files(git_repo) == []
