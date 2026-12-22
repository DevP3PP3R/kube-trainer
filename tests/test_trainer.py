import asyncio
import os
import sys
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from typer.testing import CliRunner

from kube_trainer.catalog import (
    CATALOG,
    DOMAIN_WEIGHTS,
    available,
    obj,
    role_rules,
    shared_volume,
)
from kube_trainer.cli import app
from kube_trainer.state import Store

runner = CliRunner()


def test_catalog_and_cli(monkeypatch, tmp_path):
    monkeypatch.setenv("KUBE_TRAINER_HOME", str(tmp_path))
    assert {problem.domain for problem in CATALOG.values()} == DOMAIN_WEIGHTS.keys()
    assert sum(DOMAIN_WEIGHTS.values()) == 100
    listing = runner.invoke(app, ["list"])
    assert listing.exit_code == 0
    assert all(problem in listing.output for problem in CATALOG)
    assert "네임스페이스" in runner.invoke(app, ["learn", "pod-reader"]).output
    assert runner.invoke(app, ["practice", "unknown"]).exit_code == 1
    assert runner.invoke(app, ["practice", "scale-web"]).exit_code == 1


def test_lessons_and_hints_work_without_cluster(monkeypatch, tmp_path):
    monkeypatch.setenv("KUBE_TRAINER_HOME", str(tmp_path))
    for problem in CATALOG.values():
        lesson = runner.invoke(app, ["learn", problem.id])
        assert lesson.exit_code == 0, lesson.output
        for section in ("개념 및 학습 목표", "관련 리소스의 동작 원리", "예시 명령어와 옵션 설명",
                        "단계별 실습 안내", "자주 발생하는 오류", "핵심 내용 요약"):
            assert section in lesson.output
        for level in range(1, 4):
            result = runner.invoke(app, ["hint", problem.id, "--level", str(level)])
            assert result.exit_code == 0, result.output
            assert f"힌트 {level}/3" in result.output
    assert not Store().path.exists()


def test_rules_reject_broader_grants():
    get = {"apiGroups": [""], "resources": ["pods"], "verbs": ["get"]}
    list_ = {**get, "verbs": ["list"]}
    assert role_rules(obj("Role", "read", rules=[get, list_]))
    assert not role_rules(obj("Role", "read", rules=[get, {**list_, "resources": ["*"]}]))
    assert not role_rules(obj("Role", "read", rules=[get, {**list_, "resourceNames": ["one"]}]))


def test_old_deployment_status_does_not_pass():
    previous = {"metadata": {"generation": 2}, "status": {
        "observedGeneration": 1, "availableReplicas": 3, "replicas": 3,
    }}
    assert not available(previous, 3)
    previous["status"]["observedGeneration"] = 2
    assert available(previous, 3)


def test_volume_must_really_be_shared():
    mount = {"name": "scratch", "mountPath": "/scratch"}
    pod = obj("Pod", "shared-scratch", spec={
        "volumes": [{"name": "scratch", "emptyDir": {}}],
        "containers": [
            {"name": "reader", "volumeMounts": [mount]},
            {"name": "writer", "volumeMounts": [dict(mount)]},
        ],
    })
    assert shared_volume(pod)
    pod["spec"]["containers"][1]["volumeMounts"][0]["subPath"] = "private"
    assert not shared_volume(pod)


def fake_exam(store, deadline):
    with store.access(write=True) as state:
        state["session"] = {
            "mode": "exam", "phase": "active", "deadline": deadline, "id": "test",
            "labs": {"scale-web": "kt-test-1"},
        }
        store.save(state)


def call_mcp(root, tool, arguments=None):
    async def run():
        async with stdio_client(StdioServerParameters(
            command=sys.executable, args=["-m", "kube_trainer.mcp_server"],
            env={**os.environ, "KUBE_TRAINER_HOME": str(root)},
        )) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            assert {item.name for item in tools} == {"lab_status", "hint"}
            assert all(item.annotations.readOnlyHint for item in tools)
            result = await session.call_tool(tool, arguments or {})
            assert not result.isError, result
            return result.structuredContent
    return asyncio.run(run())


def test_exam_disables_mcp_even_with_leftover_reader(monkeypatch, tmp_path):
    monkeypatch.setenv("KUBE_TRAINER_HOME", str(tmp_path))
    store = Store()
    fake_exam(store, time.time() + 60)
    store.reader.write_text("invalid reader")
    assert not call_mcp(tmp_path, "hint", {"level": 3})["available"]
    assert not call_mcp(tmp_path, "lab_status")["available"]
    assert runner.invoke(app, ["learn", "scale-web"]).exit_code == 1
    assert runner.invoke(app, ["hint", "scale-web"]).exit_code == 1
    assert runner.invoke(app, ["coach"]).exit_code == 1


def test_exam_expiry_needs_no_cluster(monkeypatch, tmp_path):
    monkeypatch.setenv("KUBE_TRAINER_HOME", str(tmp_path))
    store = Store()
    fake_exam(store, time.time() - 1)
    submitted = runner.invoke(app, ["exam", "submit"])
    assert submitted.exit_code == 0, submitted.output
    assert "expired" in submitted.output
    assert runner.invoke(app, ["exam", "submit"]).exit_code == 1
    with store.access() as state:
        assert state["session"]["phase"] == "expired"
        assert state["history"][0]["problems"] == {}


def test_reader_file_is_private(tmp_path):
    from kube_trainer.state import atomic_json
    path = tmp_path / "private"
    atomic_json(path, {"test": True})
    assert path.stat().st_mode & 0o777 == 0o600
