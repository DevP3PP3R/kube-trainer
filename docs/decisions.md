# 개발 기록

## 환경 조사 및 순서

1. 초기 저장소에는 `scripts/prepare-node.sh`가 있었습니다. 세 Ubuntu 24.04.5 VM은 Multipass 1.17.2의 applevz/zone1에서 실행 중이었습니다. 각 VM의 cloud-init은 완료됐고 `kubeadm`과 `containerd`는 설치되어 있지 않았습니다.
2. VM에서 DNS 조회와 Mac 브리지 통신은 성공했지만 Ubuntu·Kubernetes·GitHub 등의 외부 HTTPS가 시간 초과됐습니다. Mac에서 Ubuntu와 Kubernetes에 연결할 수 있어, 외부 연결 문제를 우회할 수 있도록 지정된 VM과 공식 배포 서버만 허용하는 호스트 프록시를 사용했습니다. Ubuntu 미러 연결은 Mac 시스템 CA를 지정해 복구했고, 이후 이미지 pull의 403 응답은 공식 레지스트리의 CDN 리디렉션을 허용해 해결했습니다. macOS NAT 장애의 근본 원인은 확인하지 못했습니다.
3. 부트스트랩은 `cka-control`과 `cka-worker`에 Kubernetes 1.37.4를 설치하고, cgroup을 systemd로 구성하며, kubeadm과 Flannel로 두 노드를 연결합니다. 패키지와 CNI 버전을 고정했고, 워커 조인에는 종료 후 폐기하는 단기 토큰을 사용합니다. Mac에 별도 kubeconfig를 저장하므로 기존 컨텍스트를 전환할 필요가 없습니다. `cka-base`는 클러스터에 참여시키지 않았습니다. [kubeadm 설치](https://v1-37.docs.kubernetes.io/docs/setup/production-environment/tools/kubeadm/install-kubeadm/) · [Flannel 릴리스](https://github.com/flannel-io/flannel/releases/tag/v0.29.0)
4. 공식 커리큘럼 PDF와 시험 FAQ에서 v1.37과 다섯 영역을 확인했습니다. 제한된 VM 자원에 맞춰 첫 배포는 가벼운 Flannel과 네임스페이스 범위 문제로 구성했습니다. NetworkPolicy를 포함한 네트워크 정책 실습에는 해당 정책을 집행하는 CNI가 필요합니다. [CNCF 커리큘럼](https://github.com/cncf/curriculum/blob/main/CKA_Curriculum.pdf) · [Linux Foundation FAQ](https://docs.linuxfoundation.org/tc-docs/certification/faq-cka-ckad-cks)

## 기술적 결정

- 설치와 채점은 명시적인 실습 kubeconfig를 사용합니다. 채점과 삭제 전에 전용 클러스터 표식을 읽고, 실행 중인 세션과 클러스터 UID가 일치하는지 확인합니다. 삭제할 때는 세션 소유 라벨과 네임스페이스 UID를 확인합니다.
- 문제마다 새 네임스페이스를 할당합니다. 준비와 삭제 단계는 로컬에 저장하며, 중간에 실패한 경우 동일 세션에서 복구할 수 있습니다. 파일 잠금과 원자적 교체로 CLI와 MCP가 동시에 상태를 읽거나 갱신할 때 부분 기록을 피합니다.
- 채점은 Kubernetes 오브젝트 필드와 컨트롤러 상태의 조합입니다. 예를 들어 Deployment는 최신 세대와 실제 가용 복제본을 확인합니다. 모의시험의 부분 점수는 영역 비중에 검사를 통과한 비율을 곱합니다.
- MCP는 짧은 수명의 ServiceAccount 인증과 문제별 RBAC를 사용합니다. 상태와 힌트 도구는 호출할 때마다 현재 모드를 확인합니다. 응답에는 미리 정의된 필드만 포함하고, 클러스터에서 가져온 로그·이벤트 메시지나 Secret을 모델에 전달하지 않습니다.
- 세션, 결과, 자격 증명은 로컬 런타임 디렉터리에 저장합니다. 기본 런타임 디렉터리는 Git에서 무시합니다.

## AI 활용

Codex로 Multipass와 패키지 로그를 조사하고 공식 문서를 교차 확인했습니다. 설치 스크립트, 문제 초안, 검증 조건, 문서와 테스트를 작성하고 결과를 실제 API 응답과 비교했습니다. 학습 중에도 Codex는 문제별 읽기 전용 MCP 도구의 관찰값을 한국어 안내로 설명합니다. 실클러스터 자동 테스트에는 채점 기준을 만족하는 테스트용 풀이만 적용하며, 일반 학습 세션에서는 사용자가 직접 풉니다. [Codex MCP 설정](https://developers.openai.com/codex/mcp)

## 검증 결과

- 로컬 환경에서 `cka-control`과 `cka-worker`가 v1.37.4 Ready, CoreDNS 두 복제본과 Flannel 두 Pod가 Running인 것을 확인했습니다.
- pytest 9개가 통과했습니다. 실제 클러스터에서 복제본 문제의 미완료·완료 채점, 네임스페이스 재생성, 다섯 영역 모의시험 100점 제출, 모의시험 MCP 차단, 실습 리소스 정리를 검증했습니다.
- MCP 자격 증명으로 지정된 Deployment를 조회했고, 쓰기 요청과 Secret·다른 이름·다른 네임스페이스 조회가 403으로 거부되는 것을 확인했습니다. ChatGPT로 로그인된 Codex CLI 0.179.0은 `repair-readiness`에서 요청 복제본 1개와 가용 복제본 0개를 관찰한 뒤 한국어 2단계 힌트를 반환했습니다.
- 패키지 프록시는 검증 후 종료했습니다. 기본 문제의 워크로드 이미지가 워커 캐시에 있는 것을 확인했습니다.
