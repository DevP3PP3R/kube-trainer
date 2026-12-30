"""Optional Codex tutoring. The only input is a server-generated check summary."""
import os
import subprocess
import tempfile
from pathlib import Path
from .lab import LabError

TOPICS={
    '3':'단독 Pod 생성과 삭제', '4':'Deployment가 관리하는 Pod의 교체',
    '5':'기존 Deployment의 복제본 수 조정', '6':'기존 앱 두 개에 각각 Service 연결',
    '7B':'YAML을 직접 쓰고 초안으로도 만들기', '7C':'YAML 적용과 Service 연결 복구',
    '7D':'파일 수정과 현재 리소스 수정 비교', '7E':'Deployment 파일 오류 고치기',
    '7F':'YAML로 독립 배포와 연결 후 확장', '8':'기존 앱의 이미지를 보존하며 확장하고 연결하기',
}


def summary(step,result):
    if step not in TOPICS or result['passed'] or result['note']:
        return ''
    lines=[TOPICS[step]]
    for item in result['checks']:
        # Labels come only from grade.py. Do not forward arbitrary curl output.
        label=item['label'].split(' · HTTP ')[0]
        lines.append(('충족 ' if item['ok'] else '미충족 ')+label)
    return '\n'.join(lines)


def coach(snapshot):
    if not snapshot:
        raise LabError('먼저 실습 결과를 확인하세요.')
    env={k:os.environ[k] for k in ('PATH','HOME','CODEX_HOME','LANG','TMPDIR') if k in os.environ}
    prompt=('초보자를 위한 한국어 Kubernetes 튜터입니다. 다음 검사 시점의 근거만 사용하세요. '
            '첫 미충족 항목에 대해 관찰 사실 한 문장과 다음에 확인할 질문 하나만 180자 이내로 답하세요. '
            '원인을 단정하거나 명령어, 정답, 코드, 링크를 주지 마세요. 도구를 사용하지 마세요.\n'+snapshot)
    with tempfile.TemporaryDirectory() as tmp:
        target=Path(tmp)/'response.txt'
        args=['codex','exec','--ephemeral','--ignore-user-config','--skip-git-repo-check',
              '--sandbox','read-only','-c','approval_policy="never"','-c','web_search="disabled"']
        for feature in ('shell_tool','unified_exec','multi_agent','apps','hooks','memories'):
            args.extend(['--disable',feature])
        try:
            subprocess.run([*args,'-o',str(target),'-'],input=prompt,text=True,cwd=tmp,env=env,
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=65,check=True)
            response=target.read_text().strip()
            if response:
                return response[:500]
        except (OSError,subprocess.SubprocessError):
            pass
    raise LabError('Codex CLI 설치와 ChatGPT 로그인을 확인하세요. 기본 힌트는 계속 쓸 수 있어요.')
