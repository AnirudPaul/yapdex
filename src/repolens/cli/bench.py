"""`repolens bench` — run the token-efficiency benchmark."""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

import click

from repolens.bench.loader import load_questions_from_dir
from repolens.bench.orchestrator import run_benchmark
from repolens.bench.reporter import render_markdown_table, results_to_json
from repolens.bench.runners.aider_runner import AiderRunner
from repolens.bench.runners.claude_code_runner import ClaudeCodeRunner
from repolens.bench.runners.grep_runner import GrepRunner
from repolens.bench.runners.repolens_runner import RepolensRunner
from repolens.constants import DEFAULT_OLLAMA_MODEL, DEFAULT_OLLAMA_URL
from repolens.semantic.ollama import OllamaClient

_DEFAULT_RUNNERS = "grep,repolens,aider"


def register(group: click.Group) -> None:
    @group.command()
    @click.option(
        "--runners",
        default=_DEFAULT_RUNNERS,
        show_default=True,
        help="Comma-separated list: grep,repolens,aider,claude_code.",
    )
    @click.option(
        "--out-dir",
        type=click.Path(file_okay=False),
        default="benchmarks/results",
        show_default=True,
        help="Where to write the {date}-{sha}.{md,json} report.",
    )
    @click.option(
        "--questions-dir",
        type=click.Path(exists=True, file_okay=False),
        default="benchmarks/questions",
        show_default=True,
    )
    @click.option(
        "--bench-repos-dir",
        type=click.Path(file_okay=False),
        default="benchmarks/repos",
        show_default=True,
        help="Where the cloned external repos live.",
    )
    @click.option(
        "--repolens-self",
        type=click.Path(exists=True, file_okay=False),
        default=".",
        show_default=True,
        help="Path to the repolens repo to use as the 'repolens_self' bench target.",
    )
    @click.option("--max-turns", type=int, default=8, show_default=True)
    def bench(
        runners: str,
        out_dir: str,
        questions_dir: str,
        bench_repos_dir: str,
        repolens_self: str,
        max_turns: int,
    ) -> None:
        """Run the token-efficiency benchmark against the configured runners."""
        names = [n.strip() for n in runners.split(",") if n.strip()]
        if not names:
            raise click.ClickException("at least one runner required")

        # Build runner instances.
        client = OllamaClient(base_url=DEFAULT_OLLAMA_URL, model=DEFAULT_OLLAMA_MODEL)
        if not client.is_available():
            click.echo(
                f"warning: Ollama not reachable at {DEFAULT_OLLAMA_URL} "
                f"or model {DEFAULT_OLLAMA_MODEL} not pulled. "
                f"grep/repolens runners will all fail.",
                err=True,
            )
        runner_map = {
            "grep": lambda: GrepRunner(client=client, model=DEFAULT_OLLAMA_MODEL, max_turns=max_turns),
            "repolens": lambda: RepolensRunner(client=client, model=DEFAULT_OLLAMA_MODEL, max_turns=max_turns),
            "aider": lambda: AiderRunner(model=DEFAULT_OLLAMA_MODEL),
            "claude_code": lambda: ClaudeCodeRunner(),
        }
        runner_instances = []
        for name in names:
            factory = runner_map.get(name)
            if factory is None:
                raise click.ClickException(f"unknown runner: {name}")
            runner_instances.append(factory())

        questions = load_questions_from_dir(Path(questions_dir))
        if not questions:
            raise click.ClickException(f"no questions found in {questions_dir}")

        bench_repos_path = Path(bench_repos_dir)
        repos = {
            "click": bench_repos_path / "click",
            "repolens_self": Path(repolens_self).resolve(),
        }
        # Drop repos that don't exist on disk — orchestrator skips their questions.
        repos = {k: v for k, v in repos.items() if v.exists()}

        click.echo(
            f"running {len(questions)} questions x {len(runner_instances)} runners "
            f"({', '.join(r.name for r in runner_instances)}) "
            f"on repos: {sorted(repos)}"
        )
        results = run_benchmark(
            questions=questions, runners=runner_instances, repos=repos,
        )

        categories = {q.id: q.category for q in questions}
        md = render_markdown_table(results, categories=categories)
        click.echo("\n" + md + "\n")

        out_dir_path = Path(out_dir)
        out_dir_path.mkdir(parents=True, exist_ok=True)

        # Stamp the report with date + repolens git SHA for reproducibility.
        try:
            sha = subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=Path(repolens_self).resolve(),
                check=True, capture_output=True, text=True,
            ).stdout.strip()
        except Exception:
            sha = "unknown"
        stamp = time.strftime("%Y-%m-%d") + f"-{sha}"
        (out_dir_path / f"{stamp}.md").write_text(md, encoding="utf-8")
        (out_dir_path / f"{stamp}.json").write_text(
            results_to_json(results), encoding="utf-8",
        )
        click.echo(f"wrote {out_dir_path / f'{stamp}.md'} and .json")
