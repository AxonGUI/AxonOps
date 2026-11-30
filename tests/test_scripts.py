

def test_runs_are_serialized(tmp_path, monkeypatch) -> None:
    """两条脚本同时提交：第二条必须排队，不能两个子进程同时占设备。"""
    import time

    from axonops.testing.runner import ScriptRunner, scripts_dir

    monkeypatch.setenv("AXONOPS_HOME", str(tmp_path))
    folder = scripts_dir()
    (folder / "slow.py").write_text(
        "import time, json\nfrom axonops.testkit import params\n"
        "def test_slow():\n    time.sleep(0.35)\n    assert params().get('i') is not None\n",
        encoding="utf-8",
    )
    runner = ScriptRunner()
    first = runner.run("slow", {"i": 1})
    second = runner.run("slow", {"i": 2})
    assert first["ok"] and second["ok"]
    assert second["position"] == 2, second

    seen_queued = False
    for _ in range(120):
        snapshot = runner.queue()
        if any(item["state"] == "queued" for item in snapshot):
            seen_queued = True
        if runner.status(first["run_id"])["state"] in ("done", "failed") and runner.status(second["run_id"])["state"] in (
            "done",
            "failed",
        ):
            break
        time.sleep(0.05)
    assert seen_queued is True
    assert runner.status(first["run_id"])["state"] == "done"
    assert runner.status(second["run_id"])["state"] == "done"
