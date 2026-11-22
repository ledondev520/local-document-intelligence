import subprocess

from scripts.export_public import candidates, scan, secret_values


def test_scan_masks_secrets_and_rejects_links(tmp_path):
    (tmp_path / "safe.md").write_text("Synthetischer Text")
    (tmp_path / "leak.md").write_text("not-a-real-secret-12345")
    (tmp_path / "linked.md").symlink_to(tmp_path / "safe.md")
    findings = scan(tmp_path, ["safe.md", "leak.md", "linked.md"], ["not-a-real-secret-12345"])
    assert len(findings) == 2
    assert "not-a-real-secret-12345" not in str(findings)


def test_export_inventory_omits_private_and_history(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for name in ["README.md", "server.yaml", ".env", "docs/probes/private.md", "src/ldi/test.py"]:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("synthetic")
    names = candidates(tmp_path)
    assert names == ["README.md", "src/ldi/test.py"]
    assert not any(".git" in name for name in names)


def test_private_config_values_are_not_exposed(tmp_path):
    path = tmp_path / "private.yaml"
    path.write_text("principals:\n- token: synthetic-private-token-123\n  actor: test\n")
    assert secret_values([path]) == {"synthetic-private-token-123"}
