from tools import scan_node_conflicts as scanner


def test_scan_ignores_our_research_copies_but_detects_release_conflicts(tmp_path, monkeypatch):
    own = tmp_path / scanner.OUR_PACK
    gate = own / "common" / "release_gate.py"
    gate.parent.mkdir(parents=True)
    gate.write_text("RELEASE_NODES = {'FiLExample'}\ndef release_all_enabled(): return False\n", encoding="utf-8")
    research = own / "research" / "draft.py"
    research.parent.mkdir()
    research.write_text("NODE_CLASS_MAPPINGS = {'PixaromaText': Text}\n", encoding="utf-8")
    foreign_pack = tmp_path / "OtherPack"
    foreign_pack.mkdir()
    (foreign_pack / "node.py").write_text(
        "NODE_CLASS_MAPPINGS = {'PixaromaText': Text, 'FiLExample': Example}\n", encoding="utf-8",
    )
    monkeypatch.setattr(scanner, "PACKAGE_ROOT", own)
    monkeypatch.setattr(scanner, "CUSTOM_NODES_ROOT", tmp_path)

    assert scanner.scan() == {
        "FiLExample": {scanner.OUR_PACK, foreign_pack.name},
        "PixaromaText": {foreign_pack.name},
    }
