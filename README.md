# kube-trainer

## 웹 실습실 · 입문 과정

macOS에서 브라우저로 한국어 수업을 보고, 같은 창에서 실제 Linux 셸과 YAML 편집기를 사용합니다. Docker 안에 별도의 단일 노드 kind 클러스터를 만듭니다. 아래 기존 CLI의 Multipass 설정은 건너뛰세요.

1. Docker Desktop을 열고 실행이 끝날 때까지 기다립니다. Python 3.11 이상, Node.js와 npm, kind, kubectl, Git이 필요합니다. Homebrew를 쓴다면 없는 도구만 설치하세요. 예를 들어 Node.js와 npm은 `brew install node`로 설치할 수 있습니다.
2. 새 폴더에서 다음을 실행합니다. 첫 실행은 Python과 xterm.js 의존성을 내려받습니다. 다음부터는 같은 폴더에서 `bash Start.command`만 실행하면 됩니다.

```bash
git clone --branch feat/web-classroom https://github.com/DevP3PP3R/kube-trainer.git kube-trainer-web
cd kube-trainer-web
bash Start.command
```

3. 자동으로 열리는 브라우저에서 **실습 환경 준비**를 누릅니다. 브라우저가 열리지 않으면 실행기에 표시된 주소 전체를 사용하세요. 주소에는 실행할 때마다 바뀌는 접속 키가 포함되어 있으니 공유하지 마세요. 자동 열기를 끄려면 `KT_NO_BROWSER=1 bash Start.command`로 실행하세요.
4. 터미널에서 `pwd`를 입력하고 Enter를 누릅니다. 왼쪽 수업을 따라가세요. **☰**에서 다른 수업으로 이동할 수 있습니다. 5·6·7D·7E부터 시작한다면 먼저 **실습 초기화**로 선행 상태를 만드세요. 이미 작성한 파일과 실습이 있다면 삭제 범위를 확인하세요.

### 수업과 채점

| 수업 | 연습 | 확인 방식 |
| --- | --- | --- |
| 1·2 | 셸 입력과 Ctrl+C, Docker·kind·Node·클러스터 | 개념 질문 |
| 3·4 | 단독 Pod와 Deployment의 복구 차이 | 삭제 전후 두 번 검사, 관리 주체와 UID 비교 |
| 5·6 | 복제본, Service, 다른 이름과 포트로 전환 | 가용 수, EndpointSlice, 실제 client의 HTTP 200 |
| 7·7A | YAML 구조, 자료형과 적용 순서 | 개념 질문 |
| 7B·7C | 직접 생성, 초안, 편집, 적용, 연결 복구 | 실제 리소스와 접속, 7C는 파일도 검사 |
| 7D·7E | diff, edit, 오류 복구 | 3개와 2개 상태를 순서대로 기록, 복구한 파일 서버 검사 |
| 7F·8 | YAML 독립 실습과 영어 과제 | 파일과 상태, 기존 Deployment 보존과 HTTP 응답 |

- 터미널의 홈 폴더와 편집기가 같은 파일을 봅니다. 홈과 `yaml-lab/`의 64KB 이하 YAML만 편집할 수 있습니다. 셸에서 수정했다면 **다시 열기**를 누르세요. 저장과 클러스터 적용은 별도입니다.
- **클러스터** 탭은 선택한 공간의 최근 조회 결과입니다. 셸에서 변경한 후 새로고침하세요. 브라우저는 마지막 수업, 완료 시점, 확인 횟수와 힌트 사용을 이 브라우저에만 저장합니다. 채점기는 명령 입력 기록을 수집하지 않습니다.
- 웹 과정에는 단계별 고정 힌트가 있습니다. AI 계정이나 API 키는 필요 없습니다. 미충족 조건이 있을 때만 **AI 힌트**를 선택할 수 있습니다. 로컬 Codex CLI 설치와 ChatGPT 로그인이 필요합니다. 전송 전에 표시한 검사 요약만 과제 데이터로 넘기며, 계정 사용량이 차감될 수 있습니다. 답변은 자동 실행하거나 채점에 사용하지 않습니다. 입문 과정만 제공하며 CKA 전 범위나 합격 예측은 포함하지 않습니다.

### 종료와 복구

- 실행기를 띄운 Mac 터미널에서 Ctrl+C로 웹 서버를 닫습니다. 다음에 같은 폴더에서 실행하고 환경을 준비하면 기존 전용 클러스터와 작업 파일을 다시 사용합니다. 새 셸에는 기존 실행 중인 프로그램이나 현재 디렉터리가 이어지지 않습니다.
- 웹 서버를 닫아도 Docker의 전용 클러스터는 남습니다. **실습 초기화**는 표시된 네임스페이스의 리소스를 삭제하고 재생성합니다. paper 초기화는 기본 YAML 세 개도 복구합니다. 진도는 지우지 않습니다.
- 완전히 지우려면 필요한 YAML을 복사한 뒤 웹 서버를 종료하고, 프로젝트 폴더에서 `web/.venv/bin/python -m web.cleanup`을 실행해 표시된 클러스터 이름을 입력하세요. Pod에 저장한 파일도 사라집니다. Docker 이미지 캐시와 브라우저 진도는 일부 남을 수 있습니다.
- 준비에 실패하면 Docker Desktop, 인터넷 및 디스크 여유 공간을 확인하고 다시 준비하세요. 소유 기록과 설정이 맞지 않으면 자동 삭제를 중단합니다. `kind get clusters`로 목록을 확인하고 원래 프로젝트의 `.trainer/web/` 기록과 대조하세요. 기록이 유실된 경우에는 기존 환경을 삭제하지 말고 별도 폴더에 다시 설치하세요.
- 수업용 단일 사용자 도구입니다. 127.0.0.1:8765만 사용하고 포트 공개나 터널링을 하지 마세요. 호스트의 Docker 소켓과 관리자 설정을 학습 셸에 마운트하지 않습니다. 셸은 네트워크 사용과 실습 Pod 생성이 가능하므로 신뢰할 수 없는 이미지나 명령을 실행하지 마세요.

### 웹 개발 검증

```bash
web/.venv/bin/python -m pip install httpx
web/.venv/bin/python -m unittest discover tests_web
node --check web/static/app.js
# 아래 검증은 별도 임시 kind 클러스터를 생성하고 정리합니다.
web/.venv/bin/python -m tests_web.live
```

## 기존 CLI · kubeadm 실습

전용 kubeadm 클러스터에서 CKA 유형의 문제를 영어로 풀고, 한국어로 개념과 힌트를 학습하는 로컬 도구입니다. 채점은 Kubernetes API의 상태를 검사합니다. Codex는 연습 힌트에만 사용합니다.

## 환경 준비

Mac에 Git, Multipass, Python 3.12 이상, Kubernetes 1.37과 호환되는 `kubectl`을 준비합니다. 스크립트는 Ubuntu 24.04 기반의 `cka-control`과 `cka-worker`를 재사용하며, 없는 VM은 각각 2 vCPU, 3 GiB RAM, 25 GiB 디스크로 생성합니다. 두 이름을 전용 실습 VM에 사용하세요. 클러스터의 Kubernetes 버전은 1.37.4, CNI는 Flannel 0.29.0입니다.

```bash
git clone https://github.com/DevP3PP3R/kube-trainer.git
cd kube-trainer
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -c constraints.txt -e '.[test]'
bash scripts/bootstrap-cluster.sh
kubectl --kubeconfig "$PWD/.trainer/admin.kubeconfig" get nodes
```

부트스트랩은 두 노드의 `Ready` 상태와 CoreDNS 가용 상태를 기다립니다. 관리자 kubeconfig는 기본적으로 Git에서 제외된 `.trainer/admin.kubeconfig`에 기록합니다. 별도 실행 디렉터리를 사용하려면 Git 작업 트리 외부의 비공개 경로를 `KUBE_TRAINER_HOME`에 절대 경로로 지정하고 부트스트랩과 실습에 같은 경로를 사용하세요. 아래 예제는 기본 경로를 사용합니다.

### VM에서 패키지 서버 연결이 시간 초과되는 경우

Multipass VM이 Mac 브리지에는 연결되지만 외부 HTTPS에 연결되지 않는 경우, 해당 VM의 IP만 허용하는 패키지 프록시를 별도 터미널에서 실행할 수 있습니다. 아래 값은 검증에 사용한 환경의 예시입니다. `multipass list`와 VM의 `ip -4 route`로 현재 주소를 확인하세요. Mac이 저장소 및 이미지 레지스트리에 연결할 수 있어야 합니다.

```bash
python3 scripts/vm-package-proxy.py --bind 192.168.252.1 \
  --guest 192.168.252.3 --guest 192.168.252.4 --ca-file /etc/ssl/cert.pem
```

```bash
KUBE_TRAINER_PROXY=http://192.168.252.1:18767 bash scripts/bootstrap-cluster.sh
```

프로비저닝 시 지정한 프록시는 VM의 containerd 이미지 다운로드에도 사용됩니다. 캐시에 없는 이미지가 필요하거나 프록시를 사용해 부트스트랩을 재실행할 때는 그 주소에서 프록시를 실행하세요. 해당 프록시는 Ubuntu·Kubernetes 패키지, Flannel, 공식 Kubernetes 이미지 배포 서버를 지원합니다. 다른 레지스트리가 필요한 문제를 추가할 경우 VM에 정상적인 외부 연결을 제공하거나 해당 환경에서 사용하는 프록시를 지정하세요.

## 학습과 문제 풀이

```bash
kube-trainer list
kube-trainer learn scale-web
```

`learn`은 한국어로 개념과 학습 목표, 리소스 동작 원리, 예시 명령과 옵션, 단계별 실습, 자주 발생하는 오류, 핵심 요약을 보여 줍니다. 예시는 별도 이름과 네임스페이스를 사용합니다. 예시 속 `kubectl` 명령은 학습용 클러스터에서 실행하고, 실제 문제에서는 아래에서 안내하는 kubeconfig와 네임스페이스를 사용하세요.

```bash
kube-trainer practice scale-web
kube-trainer status
```

`practice`와 `status`는 영어 문제, 작업 네임스페이스, 바로 복사할 수 있는 읽기 전용 `kubectl` 조회 명령, 채점 방법을 표시합니다. 문제에 적힌 조건을 만족하도록 같은 kubeconfig와 네임스페이스에서 직접 풉니다. 풀이 후에는 `grade`의 PASS/FAIL 표로 결과를 확인합니다.

```bash
kube-trainer grade
kube-trainer progress
kube-trainer history
kube-trainer finish
```

`reset`은 풀이 리소스를 지우고 동일한 문제의 초기 환경을 다시 만듭니다. `finish`는 세션의 네임스페이스를 삭제합니다. 두 명령 모두 채점 이력을 보존합니다. 부분 실패로 세션이 남으면 `status`로 상태를 확인한 뒤 연습 환경에서는 `reset`, 세션을 종료할 때는 `finish`를 다시 실행할 수 있습니다.

## 정적 힌트와 선택형 Codex 코치

`hint`는 로컬의 한국어 힌트를 표시하므로 AI 사용량이나 클러스터 조회가 필요하지 않습니다. 문제 ID를 생략하면 진행 중인 연습 문제를 사용합니다. ID를 지정하면 연습을 시작하기 전에도 읽을 수 있습니다. 1단계는 개념, 2단계는 진단 방향, 3단계는 구체적인 점검 대상입니다.

```bash
kube-trainer hint scale-web --level 1
kube-trainer hint --level 2
kube-trainer hint --level 3
```

실제 클러스터 상태를 반영한 안내가 필요하면 Codex CLI에 ChatGPT 계정으로 로그인한 뒤, 연습 세션에서 코치를 요청합니다.

```bash
codex login status
kube-trainer coach --level 2
```

`coach`는 별도의 API 키 없이 Codex를 일회성으로 실행하고 stdio MCP를 연결합니다. 읽기 전용 샌드박스에서 쉘·앱·웹 검색을 끕니다. 일반 Codex 세션에서도 MCP 도구를 사용하려면 선택적으로 등록할 수 있습니다.

```bash
codex mcp add kube-trainer --env KUBE_TRAINER_HOME="$PWD/.trainer" -- "$PWD/.venv/bin/kube-trainer-mcp"
```

MCP 도구는 `lab_status`와 `hint`입니다. 실습별 ServiceAccount에 이름이 지정된 리소스의 `get` 권한만 부여합니다. 힌트 토큰은 한 시간 동안 유효하며 `kube-trainer refresh-hints`로 갱신할 수 있습니다. Codex에는 문제 문장과 제한된 상태 요약만 전달됩니다.

## 모의시험

```bash
kube-trainer exam start
kube-trainer status
kube-trainer exam submit
kube-trainer finish
```

기본 시간은 문제 리소스 생성 후 120분이며 `--minutes`로 줄일 수 있습니다. 채점 완료 시각이 마감 전에 들어오도록 여유를 두고 제출하세요. 기한이 지나면 미제출로 처리하고 늦은 클러스터 상태는 채점하지 않습니다. 점수는 영역 비중에 따라 총 100점이며 합격 기준은 66점입니다. 모의시험 세션 전체에서 정적 힌트(`hint`), `coach`, MCP 조회·힌트 및 개념 학습 명령을 차단합니다. [Linux Foundation CKA FAQ](https://docs.linuxfoundation.org/tc-docs/certification/faq-cka-ckad-cks)

## 커리큘럼과 구현 범위

2026-12-22 기준 CNCF CKA 커리큘럼과 Linux Foundation 시험 환경은 Kubernetes v1.37입니다. 아래 문제는 공개 역량 목록을 바탕으로 작성한 연습 문제입니다. [CNCF 커리큘럼](https://github.com/cncf/curriculum/blob/main/CKA_Curriculum.pdf) · [CNCF 영역별 비중](https://www.cncf.io/training/certification/cka/) · [시험 환경 FAQ](https://docs.linuxfoundation.org/tc-docs/certification/faq-cka-ckad-cks)

| 영역 | 비중 | 구현 문제 | 점검 기준 |
| --- | ---: | --- | --- |
| 클러스터 아키텍처·설치·구성 | 25% | `pod-reader` | 정확한 RBAC 권한 및 ServiceAccount 바인딩 |
| 워크로드·스케줄링 | 15% | `scale-web` | 원하는 복제본과 가용 복제본, 기존 이미지 |
| 서비스·네트워킹 | 20% | `expose-api` | Service의 선택자·포트, 준비된 EndpointSlice |
| 스토리지 | 10% | `share-scratch` | 두 컨테이너의 공유 emptyDir, Pod Ready |
| 문제 해결 | 30% | `repair-readiness` | 실제 포트의 HTTP 프로브와 Deployment 가용 상태 |

현재는 단일 사용자와 한 번에 한 세션을 지원합니다. 모의시험은 위 다섯 문제로 구성됩니다. PVC·StorageClass, NetworkPolicy, Gateway API·Ingress, 업그레이드·고가용성, Helm·Kustomize, 노드 장애 문제와 문제 은행은 미구현입니다. 로컬 타이머는 자기 점검용이며 외부 도구 사용이나 로컬 관리자에 의한 변경을 감독하지 않습니다.

## 테스트

```bash
python -m pytest -m 'not live'
KUBE_TRAINER_LIVE_CONFIG="$PWD/.trainer/admin.kubeconfig" python -m pytest -m live
```

GitHub Actions는 클러스터 없이 단위 및 stdio MCP 테스트를 실행합니다. 실클러스터 테스트는 지정된 전용 클러스터에서 네임스페이스를 만들고 정리합니다. 테스트용 풀이와 이력은 일반 학습 세션과 별도로 관리됩니다.

[개발 기록 및 의사결정](docs/decisions.md) · [MIT 라이선스](LICENSE)
