from typing import Any, Literal

from kubernetes.client.exceptions import ApiException
from kubernetes.config.config_exception import ConfigException
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from urllib3.exceptions import HTTPError

from .catalog import CATALOG
from .cluster import Cluster, TrainerError
from .state import Store

server = FastMCP(
    "kube-trainer",
    instructions="Answer in Korean by default. Use the selected hint level to guide the learner. "
    "Give observations and questions. Leave the Kubernetes changes to the learner.",
)
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


def practice_context(level=None):
    store = Store()
    with store.access() as state:
        session = state["session"]
        if session is None:
            return {"available": False, "message": "진행 중인 연습이 없습니다."}
        if session["mode"] != "practice":
            return {"available": False, "message": "모의시험에서는 AI 조회와 힌트가 비활성화됩니다."}
        if session["phase"] != "active" or not store.reader.is_file():
            return {"available": False, "message": "연습 환경을 준비 중이거나 인증 파일이 없습니다."}
        (problem_id, namespace), = session["labs"].items()
        problem = CATALOG[problem_id]
        try:
            with Cluster(store.reader) as cluster:
                observations = cluster.observations(namespace, problem)
        except ApiException as error:
            if error.status in (401, 403):
                return {"available": False, "message": "MCP 인증을 확인하고 refresh-hints를 실행하세요."}
            return {"available": False, "message": f"Kubernetes 조회 오류 ({error.status})."}
        except (TrainerError, ConfigException, HTTPError, OSError):
            return {"available": False, "message": "실습 클러스터 연결을 확인하세요."}
        result = {
            "available": True, "problem": problem_id, "namespace": namespace,
            "prompt": problem.prompt, "observations": observations,
        }
        if level is not None:
            result.update(level=level, hint=problem.hints[level - 1])
        return result


@server.tool(annotations=READ_ONLY, structured_output=True)
def lab_status() -> dict[str, Any]:
    """Read observations for the current practice problem. Unavailable during mock exams."""
    return practice_context()


@server.tool(annotations=READ_ONLY, structured_output=True)
def hint(level: Literal[1, 2, 3] = 1) -> dict[str, Any]:
    """Get a Korean hint: 1 for concept, 2 for diagnosis, 3 for a specific inspection target."""
    return practice_context(level)


def main():
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
