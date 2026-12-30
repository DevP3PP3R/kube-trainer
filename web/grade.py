"""Evaluate observations, not the spelling of a solution."""
import json
from .lab import IMAGE, LabError, run, save

QUIZ = {
    '1': ('pwd가 알려준 홈 폴더는?', ['/home/student', 'pwd', '$'], 0),
    '2': ('kind 노드 하나에서 웹 Pod 세 개를 실행할 수 있을까요?', ['노드가 세 대 필요해요', '자원이 충분하면 가능해요'], 1),
    '7': ('어떤 작업이 파일의 목표를 클러스터에 반영할까요?', ['저장', '서버 미리 검사', 'kubectl apply -f'], 2),
    '7A': ('Deployment 복제본 수를 정수로 지정한 것은?', ['replicas: "3"', 'replicas: 3', 'replicaas: 3'], 1)
}


def uid(item):
    return item.get('metadata', {}).get('uid')


def parent(item):
    return next((r['uid'] for r in item['metadata'].get('ownerReferences', []) if r.get('controller')), None)


def ready(item):
    return not item['metadata'].get('deletionTimestamp') and any(
        c['type']=='Ready' and c['status']=='True' for c in item.get('status',{}).get('conditions',[]))


def image(item):
    return any(c.get('image')==IMAGE for c in item.get('spec',{}).get('containers',[]))


def objects(lab, kind, ns, *opts):
    return json.loads(lab.k('get',kind,'-n',ns,*opts,'-o','json'))['items']


def ready_targets(slices):
    # EndpointSlice may contain "endpoints": null while there is no match.
    return {(endpoint.get('targetRef') or {}).get('uid')
            for group in slices for endpoint in (group.get('endpoints') or [])
            if (endpoint.get('conditions') or {}).get('ready') is True}


def inspect(lab, ns):
    return {'nodes':[n['metadata']['name'] for n in objects(lab,'nodes',ns)],
            'pods':[dict(name=p['metadata']['name'],node=p['spec'].get('nodeName','배치 대기'),
                         ready=ready(p),containers=len(p['spec']['containers'])) for p in objects(lab,'pods',ns)],
            'deployments':[dict(name=d['metadata']['name'],goal=d['spec']['replicas'],
                                available=d.get('status',{}).get('availableReplicas',0)) for d in objects(lab,'deployments',ns)],
            'services':[dict(name=s['metadata']['name'],ports=[f"{p['port']} → {p.get('targetPort',p['port'])}"
                         for p in s['spec'].get('ports',[])]) for s in objects(lab,'services',ns)]}


def grade(lab,step,answer=None):
    checks=[]
    def check(ok,label):
        checks.append({'ok':bool(ok),'label':label})
    def result(note=''):
        return dict(passed=bool(checks) and all(c['ok'] for c in checks) and not note,checks=checks,note=note)
    def mark(key,value):
        lab.state[key]=value
        save(lab.record,lab.state)
    if step in QUIZ:
        q,_,correct=QUIZ[step]
        check(answer==correct,q)
        return result()
    lab.guard()
    if step=='3':
        pod=lab.read('pod','solo','practice')
        if not lab.state.get('solo'):
            ok=pod and ready(pod) and image(pod) and not parent(pod)
            check(ok,'practice · 단독 Pod solo / nginx:1.28 / Ready')
            if ok:
                mark('solo',uid(pod))
                return result('solo를 기록했어요. 이제 삭제하고 다시 확인하세요.')
        else:
            check(not pod,'기록한 solo가 사라지고 같은 이름의 Pod가 없음')
        return result()

    def manifest(path,kind,name,ns,count=None,port=None):
        # Parse and validate with the student identity. Never pass learner YAML to host kubectl.
        try:
            doc=json.loads(run(lab.term('kubectl','apply','--dry-run=server','--validate=strict',
                                         '-n',ns,'-f',path,'-o','json'),data=''))
            ok=(doc.get('kind')==kind and doc['metadata']['name']==name and doc['metadata']['namespace']==ns)
            if ok and count:
                ok=doc['spec']['replicas']==count and image(doc['spec']['template'])
            if ok and port:
                service=lab.read('service',name,ns).get('spec',{})
                ok=(doc['spec'].get('type')=='ClusterIP'
                    and doc['spec'].get('selector')==service.get('selector')
                    and any(p['port']==port and p.get('targetPort')==80 for p in doc['spec']['ports']))
        except (LabError,ValueError,KeyError,TypeError):
            ok=False
        check(ok,f'{path} · {kind} {name} 서버 미리 검사와 목표 값 확인')
    if step=='7E':
        manifest('check.yaml','Deployment','exam-web','paper',2)
        return result()
    if step in ('7B','7C'):
        for name in (['first-web','draft-pod'] if step=='7B' else ['solo']):
            pod=lab.read('pod',name,'paper')
            check(pod and ready(pod) and image(pod),f'paper · {name} / nginx:1.28 / Ready')
    def deployment(ns,app,count):
        d=lab.read('deployment',app,ns)
        spec,status=d.get('spec',{}),d.get('status',{})
        check(spec.get('replicas')==count and image(spec.get('template',{})),
              f'{ns} · {app} / nginx:1.28 / 목표 {count}개')
        check(status.get('availableReplicas',0)==count and status.get('updatedReplicas',0)==count
              and status.get('observedGeneration',0)>=d.get('metadata',{}).get('generation',1),
              f"{app} · 가용 {status.get('availableReplicas',0)} / {count}개")
        return d
    def owned(ns,d):
        if not uid(d):
            return []
        rs={uid(r) for r in objects(lab,'replicasets',ns) if parent(r)==uid(d)}
        return [p for p in objects(lab,'pods',ns) if parent(p) in rs and ready(p) and image(p)]
    if step in ('4','5'):
        d=deployment('practice','exam-web',1 if step=='4' else 3)
        if step=='4' and result()['passed']:
            pods=owned('practice',d)
            check(len(pods)==1,'exam-web이 관리하는 준비된 Pod 한 개')
            if len(pods)==1:
                if not lab.state.get('original'):
                    mark('original',[uid(d),uid(pods[0])])
                    return result('기록 완료 · '+pods[0]['metadata']['name']+' 삭제 후 다시 확인하세요.')
                original,old=lab.state['original']
                check(original==uid(d) and old!=uid(pods[0]),'같은 Deployment에서 새 Pod로 교체됨')
        return result()

    def route(ns,app,count,svc,port):
        d=deployment(ns,app,count)
        if ns=='harbor':
            check(uid(d) and uid(d)==lab.state.get('dock'),'처음 제공된 dock 유지')
        s=lab.read('service',svc,ns).get('spec',{})
        correct=s.get('type')=='ClusterIP' and s.get('clusterIP') not in ('None',None) and any(
            p.get('port')==port and p.get('targetPort')==80 and p.get('protocol')=='TCP' for p in s.get('ports',[]))
        check(correct,f'{svc} · ClusterIP / TCP {port} → 80')
        if not correct:
            return
        pods=owned(ns,d)
        links=objects(lab,'endpointslices',ns,'-l','kubernetes.io/service-name='+svc)
        targets=ready_targets(links)
        valid=(len(pods)==count and {uid(p) for p in pods}==targets and s.get('selector')
               and all(s['selector'].items()<=p['metadata'].get('labels',{}).items() for p in pods))
        check(valid,f'{svc} · 준비된 {app} Pod {count}개와 연결')
        if valid:
            client=lab.read('pod','client',ns)
            if not client or not ready(client):
                raise LabError(ns+'의 client가 준비되지 않았어요. 잠시 후 다시 확인하거나 초기화하세요.')
            try:
                code=lab.k('exec','-n',ns,'client','--','curl','-sS','-o','/dev/null','-w','%{http_code}',
                           '--max-time','5',f'http://{svc}:{port}/').strip()
            except LabError:
                code='연결 실패'
            check(code=='200',f'client → {svc}:{port} · HTTP {code}')
    if step=='6':
        route('practice','exam-web',3,'exam-svc',80)
        route('studio','player',1,'music',8080)
    elif step=='7B':
        route('paper','draft-web',2,'draft-svc',8080)
    elif step in ('7C','7D','7F'):
        ns,app,svc,port,start,end=('ink','poster','poster-svc',8081,2,3) if step=='7F' else (
            'paper','exam-web','exam-svc',8080,3,2)
        first=step!='7C' and not lab.state.get(step)
        count=start if first else end
        manifest('poster.yaml' if step=='7F' else 'deployment.yaml','Deployment',app,ns,count)
        manifest('poster-svc.yaml' if step=='7F' else 'service.yaml','Service',svc,ns,port=port)
        route(ns,app,count,svc,port)
        if first and result()['passed']:
            mark(step,True)
            return result(f'{start}개를 기록했어요. 파일과 실제 목표를 {end}개로 바꾼 뒤 다시 확인하세요.')
    elif step=='8':
        route('harbor','dock',2,'dock-internal',8080)
    return result()
