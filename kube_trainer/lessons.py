"""Korean self-study guides for the existing practice problems."""

LESSONS = {
    "pod-reader": """
## 개념 및 학습 목표
API 요청을 **어떤 주체가, 어느 네임스페이스에서, 어떤 리소스에, 무슨 동작을 하는지**로 나눠 봅니다. 필요한 권한만 부여하고 허용과 거부를 각각 확인하는 것이 목표입니다.

## 관련 리소스의 동작 원리
Role의 `rules`에는 API 그룹, 리소스의 복수 이름, 동작을 기록합니다. 핵심 API 그룹은 빈 문자열입니다. RoleBinding의 `roleRef`는 부여할 권한을 가리키고, `subjects`는 권한을 받을 사용자·그룹·ServiceAccount를 지정합니다. 여러 바인딩을 통해 받은 권한은 합쳐집니다.

## 예시 명령어와 옵션 설명
아래는 별도 팀의 ConfigMap 접근을 조사하는 예입니다. `kubectl`은 학습용 컨텍스트에서 실행하세요.

```bash
kubectl api-resources --api-group=''
kubectl explain role.rules
kubectl -n sample-team auth can-i get configmaps --as=system:serviceaccount:sample-team:inventory
```

`--api-group=''`는 핵심 API 리소스를 표시합니다. `-n`은 요청 범위, `--as`는 검사할 주체입니다. 이 옵션을 쓰는 호출자에게는 해당 주체로 요청할 권한(`impersonate`)이 필요합니다. `can-i`는 권한을 바꾸지 않고 요청 가능 여부를 확인합니다.

## 단계별 실습 안내
1. 문제 문장에서 주체, 리소스 및 허용할 동작을 추려 적습니다.
2. 시작 화면의 네임스페이스에서 주체가 이미 있는지 조회합니다.
3. 필요한 권한만 정의한 뒤 올바른 주체에 연결합니다.
4. 허용해야 할 요청과 거부해야 할 요청을 각각 생각해 검사하고 `kube-trainer grade`를 실행합니다.

## 자주 발생하는 오류
- `Forbidden`이 나오면 문제 대상의 권한과 `--as`를 사용하는 현재 호출자의 권한을 각각 확인하세요.
- Role이 존재해도 바인딩이 다른 이름이나 네임스페이스의 주체를 가리키면 권한을 받지 못합니다.
- 읽기 권한을 검사할 때 단일 리소스 조회와 목록 조회는 서로 다른 동작입니다.

## 핵심 내용 요약
Role에서 허용할 동작을 정하고 RoleBinding에서 대상을 정합니다. 정확한 범위와 최소 권한이 중요합니다.
""",
    "scale-web": """
## 개념 및 학습 목표
선언형 설정을 변경한 뒤 실제 Pod가 목표 수에 도달했는지 확인합니다. 원하는 복제본 수와 현재 가용 복제본 수를 구분하는 것이 목표입니다.

## 관련 리소스의 동작 원리
Deployment가 ReplicaSet을 관리하고 ReplicaSet이 필요한 수의 Pod를 유지합니다. `spec.replicas`는 목표치입니다. `status.observedGeneration`은 컨트롤러가 반영한 변경 세대이며, `status.availableReplicas`에는 가용 조건을 만족한 복제본이 집계됩니다. API가 변경을 받아들인 직후에는 두 수가 다를 수 있습니다.

## 예시 명령어와 옵션 설명
아래는 별도 네임스페이스의 다른 Deployment를 조회하는 예입니다. `kubectl`은 학습용 컨텍스트에서 실행하세요.

```bash
kubectl -n workshop get deployment demo-web -o wide
kubectl -n workshop get pods -l app=demo-web
kubectl explain deployment.spec.replicas
```

`-o wide`는 컨테이너 이미지 등 추가 열을 출력합니다. `-l`은 라벨에 맞는 Pod만 표시합니다. `explain`은 필드의 의미를 확인하는 데 쓰입니다.

## 단계별 실습 안내
1. 대상 Deployment와 현재 이미지, 원하는 복제본 수를 확인합니다.
2. 문제에서 요구하는 크기만 변경하는 방법을 선택합니다.
3. Deployment와 Pod를 다시 조회해 컨트롤러 반영과 가용 상태를 구분합니다.
4. 가용 복제본이 안정되면 이미지가 유지됐는지 확인하고 채점합니다.

## 자주 발생하는 오류
- Deployment가 바뀌었는데 Pod가 Pending이면 Pod의 이벤트에서 리소스 부족이나 스케줄링 원인을 찾으세요.
- Pod가 Running이어도 readiness 조건을 통과하지 못하면 가용 수는 늘지 않습니다.
- 복제본 수를 바꿀 때 컨테이너 이미지나 Pod 템플릿까지 수정하면 다른 조건을 놓칠 수 있습니다.

## 핵심 내용 요약
Deployment의 목표치와 현재 가용 수를 함께 확인합니다. 변경은 요구된 필드에 한정합니다.
""",
    "expose-api": """
## 개념 및 학습 목표
Pod를 내부에서 안정적으로 찾을 수 있게 하고, Service가 실제 백엔드까지 연결되는지 확인합니다. 클라이언트 포트와 백엔드 포트를 구분하는 것이 목표입니다.

## 관련 리소스의 동작 원리
ClusterIP Service는 클러스터 내부 주소를 제공합니다. Service의 선택자는 같은 네임스페이스의 Pod 라벨과 비교됩니다. EndpointSlice에 백엔드 주소, 포트, 준비 상태가 기록됩니다. `port`는 클라이언트가 접속하는 포트이고 `targetPort`는 백엔드가 수신하는 포트입니다.

## 예시 명령어와 옵션 설명
아래는 별도 네임스페이스의 캐시 Service를 진단하는 예입니다. `kubectl`은 학습용 컨텍스트에서 실행하세요.

```bash
kubectl -n workshop get pods --show-labels
kubectl -n workshop get service demo-cache -o yaml
kubectl -n workshop get endpointslices -l kubernetes.io/service-name=demo-cache
```

`--show-labels`는 선택자에 사용할 라벨을 보여 줍니다. `-o yaml`은 객체 필드를 출력하고, `-l`은 해당 Service의 EndpointSlice를 고릅니다.

## 단계별 실습 안내
1. 제공된 Pod의 라벨과 애플리케이션 수신 포트를 확인합니다.
2. 영어 문제의 조건을 기준으로 연결 범위, 선택자, 두 포트와 프로토콜을 결정합니다.
3. Service를 만든 뒤 선택된 Pod가 EndpointSlice에 나타나는지 확인합니다.
4. 준비 상태와 포트까지 확인하고 채점합니다.

## 자주 발생하는 오류
- EndpointSlice에 백엔드가 없으면 Service 선택자와 Pod 라벨을 비교하세요.
- 백엔드 주소가 있지만 준비되지 않았다면 Pod의 readiness 상태를 확인하세요.
- 이름으로 포트를 참조할 경우 Pod 컨테이너에 같은 포트 이름이 정의돼 있어야 합니다.

## 핵심 내용 요약
Service 존재 여부, 라벨 매칭, 대상 포트, 준비된 EndpointSlice를 차례대로 살핍니다.
""",
    "share-scratch": """
## 개념 및 학습 목표
한 Pod 안의 여러 컨테이너가 임시 파일을 공유하도록 구성합니다. 볼륨 정의와 컨테이너별 마운트의 역할을 구분하는 것이 목표입니다.

## 관련 리소스의 동작 원리
`emptyDir`는 Pod가 노드에 배정되면 준비되고, 컨테이너만 재시작하면 유지되며, Pod가 제거되면 사라집니다. 단일 Pod의 `spec.volumes`에 볼륨을 정의하고, 각 컨테이너의 `volumeMounts`에서 이름으로 참조합니다. `mountPath`는 컨테이너 내부 경로입니다. `medium: Memory`를 사용하면 저장 매체가 메모리로 바뀝니다.

## 예시 명령어와 옵션 설명
아래는 다른 Pod의 볼륨을 확인하는 예입니다. `kubectl`은 학습용 컨텍스트에서 실행하세요.

```bash
kubectl explain pod.spec.volumes.emptyDir
kubectl explain pod.spec.containers.volumeMounts
kubectl -n workshop describe pod demo-tools
```

`explain`으로 API의 두 위치를 따로 확인할 수 있습니다. `describe`는 컨테이너별 마운트와 Pod 이벤트를 사람이 읽기 쉽게 보여 줍니다.

## 단계별 실습 안내
1. 문제에서 요구하는 컨테이너, 실행 인수, 볼륨 매체와 마운트 조건을 목록으로 작성합니다.
2. Pod 정의에 볼륨을 추가하고 각 컨테이너가 같은 볼륨을 참조하는지 대조합니다.
3. 생성 후 Pod 상태와 컨테이너별 마운트를 조회합니다.
4. Pod가 Ready가 되면 채점해 선언과 실행 상태를 함께 확인합니다.

## 자주 발생하는 오류
- Mount 이름이 Pod 볼륨 이름과 다르면 Kubernetes가 정의를 거부합니다.
- 같은 경로를 사용하더라도 컨테이너마다 다른 볼륨을 참조하면 데이터는 공유되지 않습니다.
- 읽기 전용이나 하위 경로 설정 때문에 각 컨테이너에서 볼륨 내용이 다르게 보일 수 있습니다.

## 핵심 내용 요약
볼륨은 Pod에 정의하고 마운트는 컨테이너마다 지정합니다. 임시 데이터의 수명은 Pod에 묶입니다.
""",
    "repair-readiness": """
## 개념 및 학습 목표
실행 중인 애플리케이션이 트래픽을 받을 준비가 되지 않은 이유를 조사합니다. Pod 상태, 이벤트, 애플리케이션과 프로브 설정을 대조하는 것이 목표입니다.

## 관련 리소스의 동작 원리
readiness probe는 트래픽을 받을 수 있는지 주기적으로 확인합니다. HTTP 프로브는 지정한 경로와 포트에서 성공 응답이 오는지 검사합니다. readiness가 실패하면 Pod가 실행 중이더라도 Service 연결 대상으로 준비되지 않습니다. liveness는 실패한 컨테이너의 재시작 판단에 사용됩니다.

## 예시 명령어와 옵션 설명
아래는 별도 작업 네임스페이스의 다른 앱을 진단하는 예입니다. `kubectl`은 학습용 컨텍스트에서 실행하세요.

```bash
kubectl -n workshop describe pod demo-web-abc
kubectl -n workshop logs demo-web-abc -c frontend --tail=20
kubectl -n workshop get deployment demo-web -o yaml
```

`describe`에서는 Events와 Ready 조건을 확인합니다. `logs`의 `-c`는 컨테이너를 선택하고 `--tail`은 출력할 최근 줄 수를 제한합니다. YAML에서는 프로브 정의와 실행 인수를 함께 비교할 수 있습니다.

## 단계별 실습 안내
1. Deployment가 관리하는 Pod를 찾고 실행 상태와 Ready 상태를 비교합니다.
2. 이벤트에서 시간 초과, 연결 실패, HTTP 응답 오류 등을 구분합니다.
3. 컨테이너의 실제 동작과 readiness 설정을 대조한 후 불일치하는 설정을 수정합니다.
4. 새 Pod가 Ready가 되고 Deployment의 가용 수가 올라가면 채점합니다.

## 자주 발생하는 오류
- `connection refused`라면 앱이 요청을 받는 주소와 포트, 앱 시작 여부를 살펴보세요.
- HTTP 404라면 연결 자체가 된 상태이므로 프로브 경로부터 확인하세요.
- 프로브를 제거하면 원인을 고치지 못한 채 장애를 숨길 수 있습니다. 수정 후에도 지정된 프로브가 남아 있는지 확인하세요.

## 핵심 내용 요약
Running은 실행 여부이고 Ready는 트래픽 수신 가능 여부입니다. 증상부터 확인하고 프로브와 애플리케이션을 대조합니다.
""",
}
