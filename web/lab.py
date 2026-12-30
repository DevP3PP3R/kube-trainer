"""Manage one app-owned kind lab. No ambient kubectl context or local interactive shell."""
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
from pathlib import Path



ROOT = Path(__file__).resolve().parent
HOME = Path(os.environ.get("KT_WEB_HOME", ROOT.parent / ".trainer" / "web")).resolve()
NS = ("practice", "studio", "paper", "ink", "harbor")
SHELL = "kt-console"
IMAGE = "nginx:1.28"
FILES = ("pod.yaml", "deployment.yaml", "service.yaml")
LABS = {"1": [], "2": [], "3": ["practice"], "4": ["practice"], "5": ["practice"],
        "6": ["practice", "studio"], "7": ["paper"], "7A": ["paper"], "7B": ["paper"],
        "7C": ["paper"], "7D": ["paper"], "7E": ["paper"], "7F": ["ink"], "8": ["harbor"]}


class LabError(RuntimeError):
    pass


def run(args, data=None, timeout=25):
    try:
        env = dict(os.environ, KIND_EXPERIMENTAL_PROVIDER='docker') if args[0]=='kind' else None
        p = subprocess.run(args, input=data, capture_output=True, text=True, timeout=timeout, env=env)
    except FileNotFoundError as err:
        raise LabError(f"{args[0]} 설치를 확인하세요.") from err
    except subprocess.TimeoutExpired as err:
        raise LabError(f"{args[0]} 응답이 늦습니다. Docker와 네트워크를 확인하세요.") from err
    if p.returncode:
        # Do not return arbitrary terminal output, a kubeconfig or local paths to the browser.
        msg = p.stderr.lower()
        if os.getenv("KT_TEST_TRACE")=="1":
            print("Lab command:",args[0],p.stderr[-1200:],flush=True)
        for text, hint in [('cannot connect to the docker','Docker Desktop을 실행하세요.'),
                           ('already exists','같은 이름의 환경이 있어 중단했습니다.'),
                           ('connection refused','클러스터 연결을 확인하세요.'),
                           ('forbidden','실습 권한을 확인하세요.'),
                           ('timed out','준비 시간이 초과됐어요. Pod 상태를 확인하세요.'),
                           ('no such file','파일이 없습니다.')]:
            if text in msg:
                raise LabError(hint)
        raise LabError(f"{args[0]} 작업 실패 (코드 {p.returncode}). 네트워크와 설치 상태를 확인하세요.")
    return p.stdout


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as f:
        json.dump(obj, f, ensure_ascii=False)
    Path(f.name).replace(path)


def obj(kind, name, ns=None, **kwargs):
    version = {'Role':'rbac.authorization.k8s.io/v1','RoleBinding':'rbac.authorization.k8s.io/v1',
               'ClusterRole':'rbac.authorization.k8s.io/v1','ClusterRoleBinding':'rbac.authorization.k8s.io/v1',
               'Deployment':'apps/v1'}.get(kind, 'v1')
    meta = dict(name=name)
    if ns:
        meta['namespace'] = ns
    return dict(apiVersion=version, kind=kind, metadata=meta, **kwargs)


def prerequisite():
    missing = [p for p in ('docker','kubectl','kind') if not shutil.which(p)]
    if missing:
        return '설치 필요 · ' + ', '.join(missing)
    return ''


class Lab:
    def __init__(self, home=HOME):
        self.home = home
        self.config = home/'kind.kubeconfig'
        self.record = home/'owner.json'
        self.state = json.loads(self.record.read_text()) if self.record.exists() else {}
        self.name = self.state.get('name')
        if self.name and not re.fullmatch(r'kt-web-[0-9a-f]{10}',self.name):
            raise LabError('클러스터 소유 기록을 확인하세요.')

    def cmd(self, *args):
        return ['kubectl','--kubeconfig',str(self.config),'--context','kind-'+self.name,*args]

    def k(self,*args,**kw):
        return run(self.cmd(*args),**kw)

    def read(self, resource, name, ns=None):
        out = self.k('get',resource,name,*(['-n',ns] if ns else []),'--ignore-not-found','-o','json')
        return json.loads(out) if out.strip() else {}

    def guard(self):
        if not self.state.get('uid') or not self.config.exists():
            raise LabError('먼저 전용 실습 환경을 준비하세요.')
        current = self.read('namespace','kube-system').get('metadata',{}).get('uid')
        if current != self.state['uid']:
            raise LabError('전용 클러스터 식별자가 다릅니다. 작업을 중단했어요.')

    def install(self, *items):
        self.k('apply','-f','-',data=json.dumps({'apiVersion':'v1','kind':'List','items':items}),timeout=70)

    def setup(self, report):
        if missing := prerequisite():
            raise LabError(missing)
        run(['docker','info','--format','{{.ServerVersion}}'])
        self.home.mkdir(mode=0o700,parents=True,exist_ok=True)
        if self.name:
            self.guard()
        else:
            if self.config.exists():
                raise LabError('별도 설정 파일이 남아 있습니다. README 복구 방법을 확인하세요.')
            self.name = 'kt-web-'+secrets.token_hex(5)
            report('전용 kind 클러스터 생성 중')
            run(['kind','create','cluster','--name',self.name,'--kubeconfig',str(self.config),
                 '--wait','150s'],timeout=480)
            self.state={'name':self.name,'uid':self.read('namespace','kube-system')['metadata']['uid']}
            save(self.record,self.state)
        self.guard()
        if self.read('pod','terminal',SHELL).get('status',{}).get('phase')!='Running':
            report('Linux 터미널 이미지 준비 중')
            node=self.name+'-control-plane'
            tag=self.name+'-shell:v1'
            with tempfile.TemporaryDirectory() as tmp:
                shutil.copy(ROOT/'shell'/'Dockerfile',tmp)
                run(['docker','cp',node+':/usr/bin/kubectl',tmp+'/kubectl'])
                run(['docker','build','-t',tag,tmp],timeout=420)
            run(['kind','load','docker-image',tag,'--name',self.name],timeout=180)
            self.console(tag)
        report('터미널과 실습 네임스페이스 확인 중')
        self.k('wait','--for=condition=Ready','pod/terminal','-n',SHELL,'--timeout=100s',timeout=120)
        for ns in NS:
            existing=self.read('namespace',ns)
            if not existing:
                self.seed(ns)
            elif existing['metadata'].get('labels',{}).get('kt-web-owner')!=self.name:
                raise LabError(ns+'의 소유 기록이 달라 실습 준비를 멈췄어요.')
        for f in FILES:
            self.file(f, (ROOT/'materials'/f).read_text(), exclusive=True)
        self.state['ready']=True
        save(self.record,self.state)

    def console(self,tag):
        self.install(obj('Namespace',SHELL))
        self.install(obj('ServiceAccount','student',SHELL),
            obj('ClusterRole','kt-observe',rules=[
                dict(apiGroups=[''],resources=['nodes','namespaces'],verbs=['get','list']),
                dict(apiGroups=[''],resources=['nodes'],verbs=['watch'])]),
            self.binding('ClusterRoleBinding','kt-observe',None))
        # The API token is projected into the console Pod only.
        config={'apiVersion':'v1','kind':'Config','current-context':'training',
          'contexts':[{'name':'training','context':{'cluster':'lab','user':'student','namespace':'practice'}}],
          'clusters':[{'name':'lab','cluster':{'server':'https://kubernetes.default.svc',
            'certificate-authority':'/var/run/secrets/kubernetes.io/serviceaccount/ca.crt'}}],
          'users':[{'name':'student','user':{'tokenFile':'/var/run/secrets/kubernetes.io/serviceaccount/token'}}]}
        self.install(obj('ConfigMap','connection',SHELL,data={'config':json.dumps(config)}))
        self.install(obj('Pod','terminal',SHELL,spec={
            'serviceAccountName':'student','securityContext':{'fsGroup':10001,'seccompProfile':{'type':'RuntimeDefault'}},
            'volumes':[{'name':'config','configMap':{'name':'connection'}},{'name':'home','emptyDir':{'sizeLimit':'128Mi'}}],
            'containers':[{'name':'terminal','image':tag,'imagePullPolicy':'Never',
              'env':[{'name':'KUBECONFIG','value':'/etc/trainer/config'}],
              'resources':{'limits':{'cpu':'1','memory':'512Mi'}},
              'volumeMounts':[{'name':'config','mountPath':'/etc/trainer','readOnly':True},
                              {'name':'home','mountPath':'/home/student'}],
              'securityContext':{'runAsUser':10001,'runAsNonRoot':True,'allowPrivilegeEscalation':False,
                                 'capabilities':{'drop':['ALL']}}}]}))

    def binding(self,kind,name,ns):
        return obj(kind,name,ns,roleRef={'apiGroup':'rbac.authorization.k8s.io',
            'kind':'Role' if ns else 'ClusterRole','name':name},
            subjects=[{'kind':'ServiceAccount','name':'student','namespace':SHELL}])

    def seed(self, ns, step=''):
        assert ns in NS
        n = obj('Namespace',ns)
        n['metadata']['labels']={'kt-web-owner':self.name,'pod-security.kubernetes.io/enforce':'baseline'}
        self.k('create','-f','-',data=json.dumps(n))
        edit=['get','list','watch','create','update','patch','delete']
        rules=[dict(apiGroups=[''],resources=['pods','services'],verbs=edit),
               dict(apiGroups=[''],resources=['events','pods/log'],verbs=edit[:3]),
               dict(apiGroups=[''],resources=['pods/exec'],resourceNames=['client'],verbs=['create','get']),
               dict(apiGroups=['apps'],resources=['deployments','deployments/scale'],verbs=edit),
               dict(apiGroups=['apps'],resources=['replicasets'],verbs=edit[:3]),
               dict(apiGroups=['discovery.k8s.io'],resources=['endpointslices'],verbs=edit[:3])]
        self.install(obj('Role','learner',ns,rules=rules),self.binding('RoleBinding','learner',ns),
          obj('ResourceQuota','capacity',ns,spec={'hard':{'pods':'20','services':'10','services.nodeports':'0',
              'services.loadbalancers':'0','count/deployments.apps':'8'}}),
          obj('Pod','client',ns,spec={'automountServiceAccountToken':False,'containers':[
              {'name':'client','image':self.name+'-shell:v1','imagePullPolicy':'Never',
               'securityContext':{'allowPrivilegeEscalation':False,'capabilities':{'drop':['ALL']}}}]}))
        defaults={'harbor':('dock',1),'studio':('player',1)}
        if ns=='practice' and step in ('5','6'):
            defaults[ns]=('exam-web',1 if step=='5' else 3)
        if ns=='paper' and step in ('7D','7E'):
            defaults[ns]=('exam-web',2)
        if ns in defaults:
            app,count=defaults[ns]
            self.k('create','deployment',app,'--image='+IMAGE,'--replicas='+str(count),'-n',ns)
            if ns=='harbor':
                self.state['dock']=self.read('deployment',app,ns)['metadata']['uid']
                save(self.record,self.state)
            if ns=='paper':
                self.k('expose','deployment',app,'--name=exam-svc','--port=8080','--target-port=80','-n',ns)

    def reset(self,step):
        self.guard()
        for ns in LABS[step]:
            n=self.read('namespace',ns)
            if n:
                if n['metadata'].get('labels',{}).get('kt-web-owner')!=self.name:
                    raise LabError('네임스페이스 소유권이 일치하지 않습니다.')
                self.k('delete','namespace',ns,'--timeout=110s',timeout=125)
            self.seed(ns,step)
        if step in ('7','7A','7B','7C','7D','7E'):
            for f in FILES:
                data=(ROOT/'materials'/f).read_text()
                if f=='deployment.yaml' and step in ('7D','7E'):
                    data=data.replace('replicas: 3','replicas: 2')
                self.file(f,data)
        if step.startswith("7"):
            self.state.pop("7F" if step=="7F" else "7D",None)
        for key in ('solo','original'):
            if step in ('3','4','5','6'):
                self.state.pop(key,None)
        save(self.record,self.state)

    def term(self,*args,interactive=False):
        return self.cmd('exec','-it' if interactive else '-i','-n',SHELL,'terminal','--',*args)

    def file(self,path,body=None,exclusive=False):
        if not re.fullmatch(r'(?:yaml-lab/)?[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,60}\.ya?ml',path):
            raise LabError('작업 폴더 또는 yaml-lab 안의 YAML 파일만 열 수 있어요.')
        if body is None:
            return run(self.term('head','-c','65537',path),data='')
        # The path is always a positional argument inside the learner container.
        script='set -eu; test ! -L "$1"; '
        if path.startswith("yaml-lab/"):
            script+="mkdir -p yaml-lab; "
        if exclusive:
            script+='if test -e "$1"; then exit 0; fi; '
        script+='tmp=$(mktemp); cat > "$tmp"; mv -f "$tmp" "$1"'
        return run(self.term('sh','-c',script,'save',path),data=body)

    def files(self):
        names=run(self.term('find','.','-maxdepth','2','-type','f'),data='')
        return sorted(x[2:] for x in names.splitlines() if re.fullmatch(
            r'\./(?:yaml-lab/)?[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,60}\.ya?ml',x))
