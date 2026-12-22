import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from fractions import Fraction
from functools import wraps
from shlex import quote
from time import time
from uuid import uuid4

import typer
from kubernetes.client.exceptions import ApiException
from kubernetes.config.config_exception import ConfigException
from rich import box
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from urllib3.exceptions import HTTPError

from .catalog import CATALOG, DOMAIN_WEIGHTS
from .cluster import Cluster, TrainerError
from .lessons import LESSONS
from .state import Store, atomic_json

app = typer.Typer(no_args_is_help=True)
exam = typer.Typer(no_args_is_help=True, help="시간 제한이 있는 CKA 모의시험")
app.add_typer(exam, name="exam")
console = Console()
errors = Console(stderr=True)
INSPECTION = {
    "pod-reader": "get serviceaccounts,roles,rolebindings",
    "scale-web": "get deployments,pods",
    "expose-api": "get services,endpointslices,pods",
    "share-scratch": "get pods",
    "repair-readiness": "get deployments,pods",
}


def report_errors(command):
    @wraps(command)
    def wrapped(*args, **kwargs):
        try:
            return command(*args, **kwargs)
        except (TrainerError, ConfigException, HTTPError, OSError, ValueError) as error:
            errors.print(Text(str(error), style="bold red"))
        except ApiException as error:
            errors.print(Text(f"Kubernetes API 오류 ({error.status}): {error.reason}", style="bold red"))
        raise typer.Exit(1)
    return wrapped


def problem_for(problem_id):
    try:
        return CATALOG[problem_id]
    except KeyError:
        raise TrainerError(f"등록된 문제가 아닙니다: {problem_id}") from None


def session_for(state, *, mode=None, active=False):
    session = state["session"]
    if session is None:
        raise TrainerError("진행 중인 실습 또는 모의시험이 없습니다.")
    if mode is not None and session["mode"] != mode:
        raise TrainerError("현재 세션에서 사용할 수 없는 명령입니다.")
    if active and session["phase"] != "active":
        raise TrainerError("세션이 활성 상태가 아닙니다. status로 상태를 확인하세요.")
    return session


def prepare(store, cluster, state, session):
    for problem_id, namespace in session["labs"].items():
        problem = CATALOG[problem_id]
        cluster.create_lab(namespace, session["id"], problem)
        if session["mode"] == "practice":
            atomic_json(store.reader, cluster.hint_reader(namespace, problem, store.admin, create=True))
    session["phase"] = "active"
    if session["mode"] == "exam":
        session["deadline"] = time() + 60 * session["minutes"]
    store.save(state)


def start_session(problem_ids, mode, minutes=None):
    store = Store()
    with store.access(write=True) as state:
        if state["session"]:
            raise TrainerError("진행 중인 세션을 finish로 정리하세요.")
        with Cluster(store.admin) as cluster:
            cluster_uid = cluster.guard()
            session_id = uuid4().hex[:12]
            session = {
                "id": session_id, "cluster": cluster_uid, "mode": mode, "phase": "preparing",
                "minutes": minutes, "deadline": None,
                "labs": {problem_id: f"kt-{session_id}-{i}" for i, problem_id in enumerate(problem_ids, 1)},
            }
            store.reader.unlink(missing_ok=True)
            state["session"] = session
            store.save(state)
            prepare(store, cluster, state, session)
    show_session(store, session)


def show_session(store, session):
    practice_mode = session["mode"] == "practice"
    mode = "연습" if practice_mode else "모의시험"
    console.rule(Text(f"{mode} · {session['phase']}", style="bold cyan"))
    if session["deadline"] is not None and session["phase"] == "active":
        seconds = max(0, int(session["deadline"] - time()))
        console.print(Text(f"남은 시간 {seconds // 60:02d}:{seconds % 60:02d}", style="bold yellow"))
    console.print(Text(f"실습 kubeconfig  {store.admin}"), soft_wrap=True)
    if session["phase"] != "active":
        if practice_mode:
            console.print("환경을 다시 만들려면 [bold]kube-trainer reset[/bold]을 실행하세요.")
        console.print("세션을 정리하려면 [bold]kube-trainer finish[/bold]를 실행하세요.")
        return
    for problem_id, namespace in session["labs"].items():
        body = Text()
        body.append(f"작업 네임스페이스  {namespace}\n\n", style="bold cyan")
        body.append(CATALOG[problem_id].prompt)
        console.print(Panel(body, title=problem_id, title_align="left", border_style="cyan"))
        inspection = INSPECTION[problem_id] if practice_mode else "get all"
        console.print(Text(
            f"kubectl --kubeconfig {quote(str(store.admin))} -n {quote(namespace)} {inspection}",
            style="cyan",
        ), soft_wrap=True)
    grade_command = "grade" if practice_mode else "exam submit"
    console.print(Markdown(
        f"1. 위 네임스페이스에서 영어 문제에 적힌 작업을 수행하세요.\n"
        f"2. 위 `kubectl` 명령으로 리소스를 확인하세요. 문제를 다시 보려면 `kube-trainer status`를 실행하세요.\n"
        f"3. 작업이 끝나면 `kube-trainer {grade_command}`로 채점하세요."
    ))
    if practice_mode:
        console.print(Markdown(
            "도움이 필요하면 `kube-trainer hint --level 1`부터 확인하세요. "
            "정리하려면 `kube-trainer finish`를 실행하세요."
        ))


def cleanup(store, cluster, state, session):
    cluster.guard(session["cluster"])
    session["phase"] = "cleaning"
    store.save(state)
    store.reader.unlink(missing_ok=True)
    names = session["labs"].values()
    for name in names:
        cluster.delete_lab(name, session["id"])
    cluster.wait_deleted(names)


def record(state, session, outcome, results):
    attempt = {
        "session": session["id"], "mode": session["mode"], "outcome": outcome,
        "time": datetime.now(UTC).isoformat(), "problems": results,
    }
    state["history"].append(attempt)
    return attempt


def show_attempt(attempt):
    total = Fraction()
    for problem_id, results in attempt["problems"].items():
        earned = sum(results.values())
        table = Table(title=f"{problem_id} · {earned}/{len(results)}", title_justify="left", box=box.SIMPLE)
        table.add_column("결과", no_wrap=True)
        table.add_column("채점 기준")
        for label, passed in results.items():
            table.add_row(Text("PASS" if passed else "FAIL", style="green" if passed else "yellow"), label)
        console.print(table)
        total += Fraction(earned, len(results)) * DOMAIN_WEIGHTS[CATALOG[problem_id].domain]
    if attempt["mode"] == "exam":
        if attempt["outcome"] == "submitted":
            typer.echo(f"모의시험 {float(total):.2f}/100")
            typer.echo("합격 기준 충족" if total >= 66 else "합격 기준 미달")
        else:
            typer.echo(f"모의시험 미채점 · {attempt['outcome']}")


@app.command("list")
def list_problems():
    """영어 실습 문제의 ID와 CKA 영역을 표시합니다."""
    table = Table(title="CKA 실습", title_justify="left", box=box.SIMPLE)
    table.add_column("문제 ID", style="bold cyan", no_wrap=True)
    table.add_column("영역")
    for problem in CATALOG.values():
        table.add_row(problem.id, problem.domain)
    console.print(table)
    console.print(Markdown("학습 자료는 `kube-trainer learn 문제-ID`로 열 수 있습니다."))


@app.command()
@report_errors
def learn(problem_id: str):
    """문제와 관련된 한국어 개념 설명을 읽습니다."""
    with Store().access() as state:
        if state["session"] and state["session"]["mode"] == "exam":
            raise TrainerError("모의시험 세션을 종료한 후 학습 모드를 사용할 수 있습니다.")
    problem = problem_for(problem_id)
    console.rule(Text(problem.id, style="bold cyan"))
    console.print(Text(problem.concept))
    console.print(Markdown(LESSONS[problem.id]))
    console.print(Markdown(f"실습 시작은 `kube-trainer practice {problem.id}`"))


@app.command()
@report_errors
def hint(problem_id: str | None = typer.Argument(None), level: int = typer.Option(1, min=1, max=3)):
    """AI 연결 없이 정적 힌트를 읽습니다. 문제 ID를 생략하면 현재 연습을 사용합니다."""
    with Store().access() as state:
        if state["session"] and state["session"]["mode"] == "exam":
            raise TrainerError("모의시험 세션을 종료한 후 힌트를 사용할 수 있습니다.")
        if problem_id is None:
            session = session_for(state, mode="practice", active=True)
            problem_id = next(iter(session["labs"]))
    problem = problem_for(problem_id)
    stage = ("개념 확인", "진단 방향", "점검 대상")[level - 1]
    console.print(Panel(Text(problem.hints[level - 1]), title=f"{problem.id} · 힌트 {level}/3 · {stage}",
                        title_align="left", border_style="yellow"))
    if level < 3:
        console.print(f"다음 단계  kube-trainer hint {problem.id} --level {level + 1}", soft_wrap=True)


@app.command()
@report_errors
def practice(problem_id: str):
    """문제 하나를 전용 네임스페이스에 준비합니다."""
    problem_for(problem_id)
    start_session([problem_id], "practice")


@app.command()
@report_errors
def status():
    """진행 중인 세션의 문제와 남은 시간을 표시합니다."""
    store = Store()
    with store.access() as state:
        show_session(store, session_for(state))


@app.command()
@report_errors
def grade():
    """연습 문제를 채점하고 결과를 기록합니다."""
    store = Store()
    with store.access(write=True) as state:
        session = session_for(state, mode="practice", active=True)
        with Cluster(store.admin) as cluster:
            cluster.guard(session["cluster"])
            results = {pid: cluster.grade(ns, CATALOG[pid]) for pid, ns in session["labs"].items()}
        attempt = record(state, session, "graded", results)
        store.save(state)
    show_attempt(attempt)


@app.command()
@report_errors
def reset():
    """연습 네임스페이스를 삭제하고 원래 문제 상태로 재생성합니다."""
    store = Store()
    with store.access(write=True) as state:
        session = session_for(state, mode="practice")
        with Cluster(store.admin) as cluster:
            cleanup(store, cluster, state, session)
            session["phase"] = "preparing"
            store.save(state)
            prepare(store, cluster, state, session)
    show_session(store, session)


@app.command()
@report_errors
def finish():
    """전용 네임스페이스를 정리하고 세션을 종료합니다."""
    store = Store()
    with store.access(write=True) as state:
        session = session_for(state)
        with Cluster(store.admin) as cluster:
            cleanup(store, cluster, state, session)
        if session["mode"] == "exam" and not any(
            item["session"] == session["id"] for item in state["history"]
        ):
            outcome = "expired" if session["deadline"] and time() >= session["deadline"] else "abandoned"
            record(state, session, outcome, {})
        state["session"] = None
        store.save(state)
    typer.echo("실습 환경을 정리했습니다.")


@app.command()
@report_errors
def refresh_hints():
    """현재 연습 세션의 읽기 전용 MCP 인증을 갱신합니다."""
    store = Store()
    with store.access(write=True) as state:
        session = session_for(state, mode="practice", active=True)
        (pid, namespace), = session["labs"].items()
        with Cluster(store.admin) as cluster:
            cluster.guard(session["cluster"])
            atomic_json(store.reader, cluster.hint_reader(namespace, CATALOG[pid], store.admin, create=False))
    typer.echo("MCP 인증을 갱신했습니다.")


@app.command()
@report_errors
def coach(level: int = typer.Option(1, min=1, max=3)):
    """ChatGPT에 로그인된 Codex에서 현재 연습 문제의 힌트를 요청합니다."""
    store = Store()
    with store.access() as state:
        session_for(state, mode="practice", active=True)
    env = {
        key: value for key, value in os.environ.items()
        if key not in {"OPENAI_API_KEY", "CODEX_API_KEY"}
    }
    try:
        result = subprocess.run([
            "codex", "exec", "--ephemeral", "--ignore-user-config", "--no-subagents",
            "--sandbox", "read-only", "--disable", "shell_tool", "--disable", "unified_exec",
            "--disable", "apps", "--disable", "hooks", "--disable", "memories",
            "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
            "-c", f"mcp_servers.kube_trainer.command={json.dumps(sys.executable, ensure_ascii=False)}",
            "-c", 'mcp_servers.kube_trainer.args=["-m","kube_trainer.mcp_server"]',
            "-c", f"mcp_servers.kube_trainer.env.KUBE_TRAINER_HOME={json.dumps(str(store.root), ensure_ascii=False)}",
            "-c", "mcp_servers.kube_trainer.required=true",
            (
                f"Call the kube_trainer hint tool with level {level}. Use its observations and hint "
                "to give one short Korean hint and a diagnostic question. Leave changes to the "
                "learner. If the tool reports that help is unavailable, return only that status."
            ),
        ], stdin=subprocess.DEVNULL, env=env, check=False)
    except FileNotFoundError:
        raise TrainerError("Codex CLI를 설치하고 ChatGPT 계정으로 로그인하세요.") from None
    if result.returncode:
        raise TrainerError(f"Codex 힌트 요청 실패 (종료 코드 {result.returncode}).")


@exam.command("start")
@report_errors
def exam_start(minutes: int = typer.Option(120, min=1, max=120)):
    """다섯 영역에서 문제 하나씩을 준비합니다."""
    start_session(CATALOG.keys(), "exam", minutes)


@exam.command("submit")
@report_errors
def exam_submit():
    """제한 시간 내에 현재 상태를 채점하고 모의시험 결과를 확정합니다."""
    store = Store()
    with store.access(write=True) as state:
        session = session_for(state, mode="exam", active=True)
        results = {}
        if time() < session["deadline"]:
            with Cluster(store.admin) as cluster:
                cluster.guard(session["cluster"])
                results = {pid: cluster.grade(ns, CATALOG[pid]) for pid, ns in session["labs"].items()}
        outcome = "submitted" if time() < session["deadline"] else "expired"
        attempt = record(state, session, outcome, results if outcome == "submitted" else {})
        session["phase"] = outcome
        store.save(state)
    show_attempt(attempt)


@app.command()
@report_errors
def progress():
    """CKA 영역별 채점 횟수와 가장 높은 문제 점수를 표시합니다."""
    with Store().access() as state:
        history = state["history"]
    table = Table(title="영역별 학습 진도", title_justify="left", box=box.SIMPLE)
    table.add_column("영역")
    table.add_column("CKA 비중", justify="right")
    table.add_column("채점 횟수", justify="right")
    table.add_column("최고 점수")
    for domain, weight in DOMAIN_WEIGHTS.items():
        scores = [
            Fraction(sum(checks.values()), len(checks))
            for attempt in history for pid, checks in attempt["problems"].items()
            if CATALOG[pid].domain == domain
        ]
        best = f"{float(max(scores)):.0%}" if scores else "미채점"
        table.add_row(domain, f"{weight}%", f"{len(scores)}회", f"최고 {best}" if scores else best)
    console.print(table)


@app.command()
@report_errors
def history():
    """저장된 제출 결과와 세부 채점 항목을 표시합니다."""
    with Store().access() as state:
        attempts = state["history"]
    for attempt in attempts:
        typer.echo(f"\n{attempt['time']} · {attempt['mode']} · {attempt['outcome']}")
        show_attempt(attempt)


def main():
    app()


if __name__ == "__main__":
    main()
