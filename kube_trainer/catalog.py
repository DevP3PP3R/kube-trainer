from collections.abc import Callable
from dataclasses import dataclass

DOMAIN_WEIGHTS = {
    "architecture": 25,
    "workloads": 15,
    "networking": 20,
    "storage": 10,
    "troubleshooting": 30,
}

IMAGE = "registry.k8s.io/e2e-test-images/agnhost:2.53"


@dataclass(frozen=True)
class Resource:
    kind: str
    name: str


@dataclass(frozen=True)
class Check:
    label: str
    test: Callable[[dict], bool]


@dataclass(frozen=True)
class Problem:
    id: str
    domain: str
    prompt: str
    concept: str
    hints: tuple[str, str, str]
    seeds: tuple[dict, ...]
    resources: tuple[Resource, ...]
    checks: tuple[Check, ...]


def obj(kind, name, **fields):
    version = {
        "Deployment": "apps/v1",
        "Role": "rbac.authorization.k8s.io/v1",
        "RoleBinding": "rbac.authorization.k8s.io/v1",
    }.get(kind, "v1")
    return {"apiVersion": version, "kind": kind, "metadata": {"name": name}, **fields}


def deployment(name, replicas=1, probe_port=8080):
    labels = {"app": name}
    return obj("Deployment", name, spec={
        "replicas": replicas,
        "selector": {"matchLabels": labels},
        "template": {
            "metadata": {"labels": labels},
            "spec": {
                "automountServiceAccountToken": False,
                "containers": [{
                    "name": "web",
                    "image": IMAGE,
                    "args": ["netexec", "--http-port=8080"],
                    "ports": [{"name": "http", "containerPort": 8080}],
                    "readinessProbe": {
                        "httpGet": {"path": "/healthz", "port": probe_port},
                        "periodSeconds": 3,
                    },
                }],
            },
        },
    })


def field(item, *keys, default=None):
    for key in keys:
        if not isinstance(item, dict) or key not in item:
            return default
        item = item[key]
    return item


def available(item, replicas):
    return (field(item, "metadata", "generation") is not None
            and field(item, "status", "observedGeneration", default=0) >= item["metadata"]["generation"]
            and field(item, "status", "availableReplicas", default=0) == replicas
            and field(item, "status", "replicas", default=0) == replicas)


def web_container(item):
    containers = field(item, "spec", "template", "spec", "containers", default=[])
    return next((container for container in containers if container.get("name") == "web"), {})


def role_rules(item):
    rules = item.get("rules", [])
    return bool(rules) and all(
        rule.get("apiGroups") == [""] and rule.get("resources") == ["pods"]
        and not rule.get("resourceNames") and not rule.get("nonResourceURLs")
        for rule in rules
    ) and {verb for rule in rules for verb in rule.get("verbs", [])} == {"get", "list"}


def reader_binding(item):
    subjects = item.get("subjects", [])
    return (item.get("roleRef") == {
        "apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": "pod-reader"
    } and len(subjects) == 1 and subjects[0].get("kind") == "ServiceAccount"
        and subjects[0].get("name") == "audit-reader"
        and subjects[0].get("namespace", item["metadata"]["namespace"]) == item["metadata"]["namespace"])


def service_ports(item):
    ports = field(item, "spec", "ports", default=[])
    return (len(ports) == 1 and ports[0].get("port") == 80
            and ports[0].get("protocol", "TCP") == "TCP"
            and ports[0].get("targetPort") in (8080, "http"))


def ready_endpoint(service, slices):
    uid = field(service, "metadata", "uid")
    if not uid:
        return False
    return any(
        field(endpoint_slice, "metadata", "labels", "endpointslice.kubernetes.io/managed-by")
        == "endpointslice-controller.k8s.io"
        and any(owner.get("kind") == "Service" and owner.get("uid") == uid
                for owner in field(endpoint_slice, "metadata", "ownerReferences", default=[]))
        and any(port.get("port") == 8080 and port.get("protocol", "TCP") == "TCP"
            for port in endpoint_slice.get("ports", []))
        and any(endpoint.get("conditions", {}).get("ready") is True
                for endpoint in endpoint_slice.get("endpoints", []))
        for endpoint_slice in slices.get("items", [])
    )


def shared_volume(item):
    spec = field(item, "spec", default={})
    containers = {container["name"]: container for container in spec.get("containers", [])}
    if not {"writer", "reader"} <= containers.keys():
        return False
    for volume in spec.get("volumes", []):
        empty_dir = volume.get("emptyDir")
        if empty_dir is None or empty_dir.get("medium", "") != "":
            continue
        if all(any(
            mount.get("name") == volume["name"] and mount.get("mountPath") == "/scratch"
            and not mount.get("readOnly") and not mount.get("subPath") and not mount.get("subPathExpr")
            for mount in containers[name].get("volumeMounts", [])
        ) for name in ("writer", "reader")):
            return True
    return False


def correct_probe(item):
    probe = field(web_container(item), "readinessProbe", "httpGet", default={})
    return probe.get("path") == "/healthz" and probe.get("port") in (8080, "http")


CATALOG = {
    problem.id: problem for problem in (
        Problem(
            "pod-reader", "architecture",
            "Create a Role named pod-reader that grants only get and list on all core Pods. "
            "Create a RoleBinding named bind-pod-reader that grants this Role only to the existing "
            "audit-reader ServiceAccount in this namespace.",
            "Role은 네임스페이스의 리소스 권한을 정하고 RoleBinding은 그 권한을 주체에게 부여합니다.",
            ("권한 범위와 주체 범위를 각각 확인하세요.", "Pods가 속한 API 그룹과 필요한 동작을 확인하세요.",
             "RoleBinding의 roleRef와 subjects를 따로 검사하세요."),
            (obj("ServiceAccount", "audit-reader", automountServiceAccountToken=False),),
            (Resource("Role", "pod-reader"), Resource("RoleBinding", "bind-pod-reader")),
            (Check("Role grants exactly pod get/list", lambda d: role_rules(d["Role"])),
             Check("Binding targets only the requested ServiceAccount", lambda d: reader_binding(d["RoleBinding"]))),
        ),
        Problem(
            "scale-web", "workloads",
            "Scale the existing shop Deployment to exactly three replicas and wait until all three "
            "are available. Keep the existing web container image.",
            "Deployment의 spec.replicas는 원하는 상태입니다. 컨트롤러가 상태를 적용했는지는 status에서 확인합니다.",
            ("원하는 복제본 수와 실제 사용 가능한 수를 비교하세요.", "Deployment가 변경 세대를 관찰했는지 확인하세요.",
             "가용 복제본이 부족하면 이벤트와 readiness 상태를 살펴보세요."),
            (deployment("shop"),), (Resource("Deployment", "shop"),),
            (Check("Exactly three requested replicas", lambda d: field(d["Deployment"], "spec", "replicas") == 3),
             Check("All three replicas available", lambda d: available(d["Deployment"], 3)),
             Check("Original web image retained", lambda d: web_container(d["Deployment"]).get("image") == IMAGE)),
        ),
        Problem(
            "expose-api", "networking",
            "Expose the existing api Deployment with an internal ClusterIP Service named api. "
            "Select exactly app=api and route TCP port 80 to the HTTP container port 8080. "
            "Ensure Kubernetes reports at least one ready endpoint on port 8080.",
            "Service는 선택자에 맞는 Pod를 찾고, EndpointSlice는 연결 대상의 주소와 준비 상태를 기록합니다.",
            ("Service의 클라이언트 포트와 백엔드 포트를 구분하세요.", "Service 선택자와 Pod 라벨을 비교하세요.",
             "EndpointSlice의 포트와 ready 조건을 확인하세요."),
            (deployment("api"),), (Resource("Service", "api"), Resource("EndpointSlice", "api")),
            (Check("Internal Service selects the API Pods",
                   lambda d: field(d["Service"], "spec", "type") == "ClusterIP"
                   and field(d["Service"], "spec", "clusterIP") not in (None, "", "None")
                   and field(d["Service"], "spec", "selector") == {"app": "api"}),
             Check("TCP 80 forwards to HTTP container port", lambda d: service_ports(d["Service"])),
             Check("Ready endpoint on port 8080", lambda d: ready_endpoint(d["Service"], d["EndpointSlice"]))),
        ),
        Problem(
            "share-scratch", "storage",
            f"Create a Pod named shared-scratch with two containers named writer and reader. "
            f"Use image {IMAGE} and args [pause] for both containers. "
            "Mount the same disk-backed emptyDir volume at /scratch in both containers as writable. "
            "Do not mount subpaths. Ensure the Pod is Ready.",
            "emptyDir는 Pod 수명에 따라 관리되며 같은 Pod에 속한 컨테이너들이 데이터를 공유할 수 있습니다.",
            ("공유할 볼륨을 Pod에 정의하고 마운트는 각 컨테이너에 지정하세요.",
             "두 컨테이너가 참조하는 볼륨 이름과 경로를 비교하세요.",
             "볼륨 매체와 읽기 전용 설정, Pod의 Ready 조건을 확인하세요."),
            (), (Resource("Pod", "shared-scratch"),),
            (Check("Two containers share the writable disk-backed volume",
                   lambda d: shared_volume(d["Pod"])),
             Check("Both containers use the requested image and arguments",
                   lambda d: {c["name"] for c in field(d["Pod"], "spec", "containers", default=[])}
                   == {"writer", "reader"}
                   and all(c.get("image") == IMAGE and c.get("args") == ["pause"]
                           for c in field(d["Pod"], "spec", "containers", default=[]))),
             Check("Pod is Ready", lambda d: any(
                 c.get("type") == "Ready" and c.get("status") == "True"
                 for c in field(d["Pod"], "status", "conditions", default=[])))),
        ),
        Problem(
            "repair-readiness", "troubleshooting",
            "The reports Deployment is running but unavailable. Repair its existing web HTTP "
            "readiness probe so it checks /healthz on the actual application port. Keep the image, "
            "application arguments and single replica. Wait until the Deployment is available.",
            "readiness probe가 실패하면 실행 중인 컨테이너도 Service 연결 대상에서 빠지고 Deployment 가용 수에 반영되지 않습니다.",
            ("실행 상태와 준비 상태를 구분하고 Pod 이벤트를 확인하세요.",
             "readiness probe와 애플리케이션 인수에 서로 다른 포트가 설정됐는지 살펴보세요.",
             "프로브의 HTTP 경로와 수정 이후 가용 복제본 상태를 확인하세요."),
            (deployment("reports", probe_port=8081),), (Resource("Deployment", "reports"),),
            (Check("HTTP probe checks the running application", lambda d: correct_probe(d["Deployment"])),
             Check("Original image, arguments and one replica retained",
                   lambda d: field(d["Deployment"], "spec", "replicas") == 1
                   and web_container(d["Deployment"]).get("image") == IMAGE
                   and web_container(d["Deployment"]).get("args") == ["netexec", "--http-port=8080"]),
             Check("Deployment available", lambda d: available(d["Deployment"], 1))),
        ),
    )
}
