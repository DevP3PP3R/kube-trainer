import time

import yaml
from kubernetes import client, config
from kubernetes.client.exceptions import ApiException

from .catalog import Problem, Resource, field, obj

OWNER_LABEL = "kube-trainer.local/session"
TIMEOUT = (5, 12)
OBSERVABLE = {
    "Deployment": ("apps", "deployments"),
    "Pod": ("", "pods"),
    "Service": ("", "services"),
    "Role": ("rbac.authorization.k8s.io", "roles"),
    "RoleBinding": ("rbac.authorization.k8s.io", "rolebindings"),
}


class TrainerError(Exception):
    pass


class Cluster:
    def __init__(self, path):
        if not path.is_file():
            raise TrainerError("클러스터 설정이 없습니다. scripts/bootstrap-cluster.sh를 실행하세요.")
        self.api = config.new_client_from_config(config_file=str(path), persist_config=False)
        self.core = client.CoreV1Api(self.api)
        self.rbac = client.RbacAuthorizationV1Api(self.api)
        self.apps = client.AppsV1Api(self.api)
        self.discovery = client.DiscoveryV1Api(self.api)
        self.readers = {
            "Deployment": self.apps.read_namespaced_deployment,
            "Pod": self.core.read_namespaced_pod,
            "Service": self.core.read_namespaced_service,
            "Role": self.rbac.read_namespaced_role,
            "RoleBinding": self.rbac.read_namespaced_role_binding,
        }
        self.creators = {
            "Deployment": (self.apps.create_namespaced_deployment, client.V1Deployment),
            "Pod": (self.core.create_namespaced_pod, client.V1Pod),
            "Service": (self.core.create_namespaced_service, client.V1Service),
            "Role": (self.rbac.create_namespaced_role, client.V1Role),
            "RoleBinding": (self.rbac.create_namespaced_role_binding, client.V1RoleBinding),
            "ServiceAccount": (self.core.create_namespaced_service_account, client.V1ServiceAccount),
        }

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.api.close()

    def guard(self, expected=None):
        marker = self.core.read_namespaced_config_map(
            "kube-trainer-cluster", "kube-system", _request_timeout=TIMEOUT,
        )
        if (marker.data or {}).get("owner") != "kube-trainer":
            raise TrainerError("전용 kube-trainer 클러스터를 확인할 수 없습니다.")
        uid = self.core.read_namespace("kube-system", _request_timeout=TIMEOUT).metadata.uid
        if expected is not None and uid != expected:
            raise TrainerError("현재 실습을 생성한 클러스터와 일치하지 않습니다.")
        return uid

    def namespace(self, name):
        try:
            return self.core.read_namespace(name, _request_timeout=TIMEOUT)
        except ApiException as error:
            if error.status == 404:
                return None
            raise

    def create_lab(self, name, session_id, problem: Problem):
        self.core.create_namespace(client.V1Namespace(
            metadata=client.V1ObjectMeta(name=name, labels={
                OWNER_LABEL: session_id,
                "pod-security.kubernetes.io/enforce": "baseline",
            }),
        ), _request_timeout=TIMEOUT)
        for resource in problem.seeds:
            self.create(name, resource)

    def create(self, namespace, resource):
        create, model = self.creators[resource["kind"]]
        return create(namespace, model.from_dict(resource), _request_timeout=TIMEOUT)

    def delete_lab(self, name, session_id):
        namespace = self.namespace(name)
        if namespace is None:
            return
        if (namespace.metadata.labels or {}).get(OWNER_LABEL) != session_id:
            raise TrainerError(f"실습 소유권을 확인할 수 없어 삭제를 중단했습니다: {name}")
        try:
            self.core.delete_namespace(
                name, body=client.V1DeleteOptions(
                    preconditions=client.V1Preconditions(uid=namespace.metadata.uid),
                ),
                _request_timeout=TIMEOUT,
            )
        except ApiException as error:
            if error.status != 404:
                raise

    def wait_deleted(self, names):
        deadline = time.monotonic() + 90
        while remaining := [name for name in names if self.namespace(name) is not None]:
            if time.monotonic() >= deadline:
                raise TrainerError(f"네임스페이스 삭제 대기 시간 초과: {', '.join(remaining)}")
            time.sleep(1)

    def read(self, namespace, resource: Resource):
        try:
            if resource.kind == "EndpointSlice":
                result = self.discovery.list_namespaced_endpoint_slice(
                    namespace, label_selector=f"kubernetes.io/service-name={resource.name}",
                    _request_timeout=TIMEOUT,
                )
            else:
                result = self.readers[resource.kind](resource.name, namespace, _request_timeout=TIMEOUT)
        except ApiException as error:
            if error.status == 404:
                return {}
            raise
        return self.api.sanitize_for_serialization(result)

    def grade(self, namespace, problem):
        data = {resource.kind: self.read(namespace, resource) for resource in problem.resources}
        return {check.label: check.test(data) for check in problem.checks}

    def observations(self, namespace, problem):
        result = []
        for resource in problem.resources:
            if resource.kind not in OBSERVABLE:
                continue
            data = self.read(namespace, resource)
            summary = {"kind": resource.kind, "name": resource.name, "exists": bool(data)}
            if resource.kind == "Deployment" and data:
                summary.update(requested=field(data, "spec", "replicas", default=0),
                               available=field(data, "status", "availableReplicas", default=0))
            if resource.kind == "Pod" and data:
                # Report only a known Kubernetes phase. Omit learner-provided messages and logs.
                phase = field(data, "status", "phase")
                if phase in ("Pending", "Running", "Succeeded", "Failed", "Unknown"):
                    summary["phase"] = phase
            result.append(summary)
        return result

    def hint_reader(self, namespace, problem, admin_path, *, create):
        name = "trainer-hints"
        if create:
            self.create(namespace, obj("ServiceAccount", name, automountServiceAccountToken=False))
            rules = []
            for resource in problem.resources:
                if resource.kind in OBSERVABLE:
                    group, kind = OBSERVABLE[resource.kind]
                    rules.append({"apiGroups": [group], "resources": [kind],
                                  "resourceNames": [resource.name], "verbs": ["get"]})
            self.create(namespace, obj("Role", name, rules=rules))
            self.create(namespace, obj("RoleBinding", name,
                roleRef={"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": name},
                subjects=[{"kind": "ServiceAccount", "name": name, "namespace": namespace}],
            ))
        token = self.core.create_namespaced_service_account_token(
            name, namespace, client.AuthenticationV1TokenRequest(
                spec=client.V1TokenRequestSpec(expiration_seconds=3600),
            ), _request_timeout=TIMEOUT,
        )
        cluster = yaml.safe_load(admin_path.read_text(encoding="utf-8"))["clusters"][0]["cluster"]
        return {
            "apiVersion": "v1",
            "kind": "Config",
            "clusters": [{"name": "trainer", "cluster": {
                "server": cluster["server"],
                "certificate-authority-data": cluster["certificate-authority-data"],
            }}],
            "users": [{"name": name, "user": {"token": token.status.token}}],
            "contexts": [{"name": "practice", "context": {
                "cluster": "trainer", "user": name, "namespace": namespace,
            }}],
            "current-context": "practice",
        }
