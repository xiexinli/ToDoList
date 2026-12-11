#!/usr/bin/env python3
"""Python 3.9 标准库：确定性职责子进程，不调用 LLM。"""
import copy
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def worker(root, task):
    # 每个角色只写自己的固定路径；不接收任意输出文件名。
    owner = task["owner"]
    check(owner in ("contract", "security"), "未知职责")
    spec = json.loads((root / "spec.json").read_text(encoding="utf-8"))
    check(spec == task["input"], "来源内容已变更")
    if owner == "contract":
        result = {"endpoint": spec["endpoint"], "request_fields": spec["request_fields"]}
        status, pending = "DONE", []
    else:
        result = {"auth_required": spec["auth_required"]}
        status = "DONE" if spec["auth_required"] else "BLOCKED"
        pending = [] if status == "DONE" else ["业务方须确认鉴权要求，不能发布公开接口"]
    artifact = owner + ".json"
    evidence = owner + ".evidence.json"
    save(root / artifact, result)
    save(root / evidence, {"task_id": task["task_id"], "version": task["version"],
                           "artifact": artifact, "observed": result})
    envelope = {k: task[k] for k in ("task_id", "version", "owner", "goal", "constraints",
                                    "sources", "acceptance")}
    envelope.update(status=status, artifacts=[artifact], evidence=[evidence], pending=pending)
    return envelope


def accept(root, task, envelope):
    # 父进程重新读取产物，不以子进程自称 DONE 作为通过依据。
    for key in ("task_id", "version", "owner", "goal", "constraints", "sources", "acceptance"):
        check(envelope.get(key) == task[key], "契约字段不匹配：" + key)
    check(json.loads((root / "spec.json").read_text(encoding="utf-8")) == task["input"],
          "来源内容已变化")
    status = envelope.get("status")
    check(status in ("DONE", "PARTIAL", "BLOCKED"), "非法状态")
    pending = envelope.get("pending")
    check(isinstance(pending, list), "缺少未决项列表")
    if status != "DONE":
        check(bool(pending), "非完成状态须说明未决项")
        return False
    check(not pending, "DONE 不能有未决项")
    owner = task["owner"]
    check(envelope.get("artifacts") == [owner + ".json"], "产物缺失或越权路径")
    check(envelope.get("evidence") == [owner + ".evidence.json"], "DONE 无证据")
    paths = [root / name for name in envelope["artifacts"] + envelope["evidence"]]
    check(all(p.is_file() and not p.is_symlink() for p in paths), "产物或证据文件不存在")
    artifact, proof = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
    check(proof.get("task_id") == task["task_id"] and proof.get("version") == task["version"],
          "证据版本不匹配")
    check(proof.get("artifact") == owner + ".json" and proof.get("observed") == artifact,
          "证据与产物不一致")
    spec = task["input"]
    expected = ({"endpoint": spec["endpoint"], "request_fields": spec["request_fields"]}
                if owner == "contract" else {"auth_required": True})
    if owner == "security":
        check(artifact.get("auth_required") is True, "鉴权要求必须严格为 true")
    check(artifact == expected, "产物不满足验收条件")
    return True


class Orchestrator:
    def __init__(self, root):
        self.root, self.cache = root, {}  # 仅此父进程内；重启清空，不是跨系统 exactly-once。

    def dispatch(self, task):
        key, stamp = task["task_id"], canonical(task)
        if key in self.cache:
            old_stamp, envelope = self.cache[key]
            check(stamp == old_stamp, "重复 task_id 的输入不同")
            accept(self.root, task, envelope)  # 缓存命中仍检查文件是否有效。
            return copy.deepcopy(envelope), True
        run = subprocess.run([sys.executable, str(Path(__file__).resolve()),
                              "--worker", str(self.root)], input=json.dumps(task),
                             capture_output=True, text=True, timeout=10)
        check(run.returncode == 0, "子进程失败：" + run.stderr)
        envelope = json.loads(run.stdout)
        accept(self.root, task, envelope)
        self.cache[key] = (stamp, copy.deepcopy(envelope))
        return envelope, False


def make_task(owner, spec):
    return {"task_id": "poc-" + owner, "version": "v1", "owner": owner,
            "goal": "提取接口契约" if owner == "contract" else "检查鉴权要求",
            "constraints": ["仅使用合成规格", "每文件单写入者", "禁止外网及模型调用"],
            "sources": [{"locator": "spec.json", "version": "v1"}],
            "acceptance": "字段与规格完全一致" if owner == "contract" else "必须要求鉴权",
            "input": copy.deepcopy(spec)}


def rejection(label, action):
    try:
        action()
    except ValueError as exc:
        print("拒绝 " + label + "：" + str(exc))
    else:
        raise AssertionError("应当拒绝：" + label)


def main(root):
    root.mkdir(parents=True, exist_ok=True)
    # 真实 POC 场景的合成输入：接口规划和安全评审并行，汇总有依赖。
    spec = {"endpoint": "/v1/poc/tasks", "request_fields": ["tenant_id", "question"],
            "auth_required": True}
    save(root / "spec.json", spec)
    tasks = [make_task(owner, spec) for owner in ("contract", "security")]
    orch = Orchestrator(root)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(orch.dispatch, tasks))
    envelopes = [item[0] for item in responses]
    check(all(accept(root, task, env) for task, env in zip(tasks, envelopes)), "依赖未通过")
    report = {"status": "DONE", "inputs_version": "v1", "accepted": [e["task_id"] for e in envelopes],
              "artifacts": [p for e in envelopes for p in e["artifacts"]], "pending": []}
    save(root / "report.json", report)  # 只有父 Orchestrator 写最终汇总。
    save(root / "envelopes.json", envelopes)
    print("独立 contract/security 子进程并行完成；父验收后 report=DONE")
    _, reused = orch.dispatch(tasks[0])
    check(reused, "同输入未复用")
    print("同 task_id 同输入：复用父进程内结果，重新核验文件")
    changed = copy.deepcopy(tasks[0]); changed["goal"] = "另一个需求"
    rejection("重复任务不同输入", lambda: orch.dispatch(changed))
    bad = copy.deepcopy(envelopes[0]); bad["evidence"] = []
    rejection("DONE 无证据", lambda: accept(root, tasks[0], bad))
    bad_version = copy.deepcopy(envelopes[0]); bad_version["version"] = "v0"
    rejection("交接版本错误", lambda: accept(root, tasks[0], bad_version))
    artifact_path = root / "contract.json"
    original = artifact_path.read_text(encoding="utf-8")
    save(artifact_path, {"endpoint": "/wrong"})
    rejection("产物被篡改", lambda: accept(root, tasks[0], envelopes[0]))
    artifact_path.write_text(original, encoding="utf-8")
    save(root / "spec.json", dict(spec, endpoint="/changed"))
    rejection("来源内容已变化", lambda: accept(root, tasks[0], envelopes[0]))
    save(root / "spec.json", spec)
    # 非完成的上游阻塞只影响依赖汇总；已通过的 contract 仍保留。
    blocked_root = root / "blocked-case"; blocked_root.mkdir(exist_ok=True)
    blocked_spec = dict(spec, auth_required=False); save(blocked_root / "spec.json", blocked_spec)
    blocked_tasks = [make_task(owner, blocked_spec) for owner in ("contract", "security")]
    blocked_orch = Orchestrator(blocked_root)
    with ThreadPoolExecutor(max_workers=2) as pool:
        blocked_responses = list(pool.map(blocked_orch.dispatch, blocked_tasks))
    good_contract, blocked = [item[0] for item in blocked_responses]
    check(accept(blocked_root, blocked_tasks[0], good_contract), "接口成果未通过")
    check(not accept(blocked_root, blocked_tasks[1], blocked), "BLOCKED 不应放行")
    # 两角色都绑定此案例同一份来源；产物路径相对本报告目录，不混旧案例。
    partial = dict(report, status="PARTIAL", accepted=[good_contract["task_id"]],
                   artifacts=good_contract["artifacts"], pending=blocked["pending"])
    save(blocked_root / "partial_report.json", partial)
    print("security=BLOCKED：保留 contract 已完成结果，整体 PARTIAL，不生成 DONE 汇总")
    print("验收通过：并行产物、进程内复用、5 项拒绝、依赖阻塞；模型 usage 不适用")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        print(json.dumps(worker(Path(sys.argv[2]), json.load(sys.stdin)), ensure_ascii=False))
    else:
        check(len(sys.argv) == 2, "用法：python3 handoff_demo.py /tmp/独立演示目录")
        main(Path(sys.argv[1]).resolve())
