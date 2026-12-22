import os
import time
from pathlib import Path

import pytest
from kubernetes.client.exceptions import ApiException
from test_trainer import call_mcp, runner

from kube_trainer.catalog import CATALOG, IMAGE, Resource, obj
from kube_trainer.cli import app
from kube_trainer.cluster import TIMEOUT, Cluster
from kube_trainer.state import Store

pytestmark = pytest.mark.live


def command(*arguments):
    result = runner.invoke(app, arguments)
    assert result.exit_code == 0, result.output
    return result.output


@pytest.fixture
def live_store(monkeypatch, tmp_path):
    source = os.environ.get("KUBE_TRAINER_LIVE_CONFIG")
    if not source:
        pytest.skip("Set KUBE_TRAINER_LIVE_CONFIG to the dedicated cluster config")
    monkeypatch.setenv("KUBE_TRAINER_HOME", str(tmp_path))
    store = Store()
    store.admin.touch(mode=0o600)
    store.admin.write_bytes(Path(source).read_bytes())
    try:
        yield store
    finally:
        with store.access() as state:
            unfinished = state["session"] is not None
        if unfinished:
            command("finish")


def wait_graded(cluster, namespace, problem):
    deadline = time.monotonic() + 100
    while True:
        checks = cluster.grade(namespace, problem)
        if all(checks.values()):
            return
        assert time.monotonic() < deadline, checks
        time.sleep(2)


def test_live_practice_reset_and_rbac(live_store):
    command("practice", "scale-web")
    with live_store.access() as state:
        namespace = state["session"]["labs"]["scale-web"]
    status = command("status")
    assert f"-n {namespace} get deployments,pods" in status
    assert "kube-trainer grade" in status
    assert "힌트 2/3" in command("hint", "--level", "2")
    assert "FAIL" in command("grade")
    hint = call_mcp(live_store.root, "hint", {"level": 2})
    assert hint["available"] and hint["level"] == 2
    assert hint["observations"][0]["requested"] == 1
    with Cluster(live_store.reader) as reader:
        for request in [
            lambda: reader.core.list_namespaced_secret(namespace, _request_timeout=TIMEOUT),
            lambda: reader.apps.read_namespaced_deployment("another", namespace, _request_timeout=TIMEOUT),
            lambda: reader.apps.read_namespaced_deployment("coredns", "kube-system", _request_timeout=TIMEOUT),
            lambda: reader.apps.patch_namespaced_deployment(
                "shop", namespace, {"spec": {"replicas": 3}}, dry_run="All", _request_timeout=TIMEOUT,
            ),
        ]:
            with pytest.raises(ApiException) as refusal:
                request()
            assert refusal.value.status == 403

    with Cluster(live_store.admin) as cluster:
        cluster.apps.patch_namespaced_deployment(
            "shop", namespace, {"spec": {"replicas": 3}}, _request_timeout=TIMEOUT,
        )
        wait_graded(cluster, namespace, CATALOG["scale-web"])
        assert "3/3" in command("grade")
        old_uid = cluster.namespace(namespace).metadata.uid
        command("reset")
        assert old_uid != cluster.namespace(namespace).metadata.uid
        assert cluster.read(namespace, Resource("Deployment", "shop"))["spec"]["replicas"] == 1
        assert "최고 100%" in command("progress")
        command("finish")
        assert cluster.namespace(namespace) is None
    assert not live_store.reader.exists()


def test_live_mock_all_domains(live_store):
    command("exam", "start", "--minutes", "10")
    with live_store.access() as state:
        labs = state["session"]["labs"].copy()
    assert not live_store.reader.exists()
    assert not call_mcp(live_store.root, "hint", {"level": 1})["available"]

    with Cluster(live_store.admin) as cluster:
        cluster.create(labs["pod-reader"], obj("Role", "pod-reader", rules=[
            {"apiGroups": [""], "resources": ["pods"], "verbs": ["list", "get"]},
        ]))
        cluster.create(labs["pod-reader"], obj("RoleBinding", "bind-pod-reader",
            roleRef={"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": "pod-reader"},
            subjects=[{"kind": "ServiceAccount", "name": "audit-reader", "namespace": labs["pod-reader"]}],
        ))
        cluster.apps.patch_namespaced_deployment(
            "shop", labs["scale-web"], {"spec": {"replicas": 3}}, _request_timeout=TIMEOUT,
        )
        cluster.create(labs["expose-api"], obj("Service", "api", spec={
            "selector": {"app": "api"}, "ports": [{"port": 80, "targetPort": "http"}],
        }))
        cluster.create(labs["share-scratch"], obj("Pod", "shared-scratch", spec={
            "volumes": [{"name": "temporary", "emptyDir": {}}],
            "containers": [{
                "name": name, "image": IMAGE, "args": ["pause"],
                "volumeMounts": [{"name": "temporary", "mountPath": "/scratch"}],
            } for name in ("reader", "writer")],
        }))
        cluster.apps.patch_namespaced_deployment("reports", labs["repair-readiness"], {
            "spec": {"template": {"spec": {"containers": [{
                "name": "web", "readinessProbe": {"httpGet": {"port": 8080}},
            }]}}},
        }, _request_timeout=TIMEOUT)
        for problem_id, namespace in labs.items():
            wait_graded(cluster, namespace, CATALOG[problem_id])
        assert "100.00/100" in command("exam", "submit")
        command("finish")
        assert all(cluster.namespace(namespace) is None for namespace in labs.values())
