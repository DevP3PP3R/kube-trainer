"""Remove exactly the recorded lab after an explicit name check."""
from .lab import Lab, LabError, run

def main():
    lab=Lab()
    lab.guard()
    print('터미널의 모든 파일과 실습 리소스가 삭제됩니다.')
    if input(f'계속하려면 {lab.name} 입력 > ').strip()!=lab.name:
        print('취소했습니다.')
        return
    lab.guard()
    run(['kind','delete','cluster','--name',lab.name,'--kubeconfig',str(lab.config)],timeout=180)
    lab.config.unlink(missing_ok=True)
    lab.record.unlink()
    try:
        run(['docker','image','rm',lab.name+'-shell:v1'])
    except LabError:
        print('터미널 이미지가 남아 있을 수 있습니다.')
    print('실습 클러스터가 삭제됐습니다.')

if __name__=='__main__':
    main()
