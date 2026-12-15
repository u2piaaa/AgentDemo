from uuid import uuid4

import pytest

pytestmark = pytest.mark.integration


async def upload(c, path, text="相同内容", **kwargs):
    return await c.post(
        "upload",
        files={"file": ("纪要.txt", text.encode())},
        data={"relative_path": path, **kwargs},
    )


async def test_folder_subtree_and_conflict_resolution(ws):
    c = ws.client
    path = "本地%_/设计/纪要.txt"
    first = (await upload(c, path)).json()
    assert first["source_uri"] == "upload:" + path
    key = first["id"]
    assert (await upload(c, path)).json()["id"] == key
    assert (await upload(c, "本地%_/项目/纪要.txt")).json()["id"] != key
    await upload(c, "本地12/纪要.txt")
    project = (await c.post("spaces", json={"name": "发布", "keywords": ["新正文"]})).json()
    await c.put("items/" + key, json={"title": "项目纪要", "tags": ["定稿"]})
    assert (await upload(c, path)).json()["id"] == key
    listing = (await c.get("items?facets=true&limit=1")).json()
    assert listing["folders"] == {"本地%_": 2, "本地12": 1}
    assert listing["tags"] == {"定稿": 1}
    nested = (await c.get("items?facets=true", params={"facets": True, "folder": "本地%_"})).json()
    assert nested["folders"] == {"设计": 1, "项目": 1} and nested["total"] == 2
    response = await upload(c, path, "新正文")
    assert response.status_code == 409
    info = response.json()["detail"]
    assert info == {"code": "revision_required", "title": "项目纪要", "item_id": key, "version": 1}
    assert (await c.get("items/" + key)).json()["content"] == "相同内容"
    assert (
        await upload(c, path, "新正文", expected_item=str(uuid4()), expected_version=1)
    ).status_code == 409
    confirm = {"expected_item": key, "expected_version": 1}
    updated = (await upload(c, path, "新正文", **confirm)).json()
    assert updated["id"] == key and updated["title"] == "项目纪要" and updated["version"] == 2
    assert updated["automatic_ids"] == [project["id"]]
    assert (await c.get("items/" + key + "?version=1")).json()["content"] == "相同内容"
    assert (await upload(c, path, "其他更新", **confirm)).status_code == 409
    assert (await upload(c, path, "新正文", **confirm)).json()["version"] == 2
    scoped = (await c.get("items", params={"facets": True, "space_id": project["id"]})).json()
    assert scoped["folders"] == {"本地%_": 1}
    ws.uid = ws.other
    assert (await c.get("items?facets=true")).json()["folders"] == {}
    assert (await upload(c, path, "其他更新", **confirm)).status_code == 409
    assert (await upload(c, path)).json()["id"] != key


async def test_paths_are_display_only_and_relative(ws):
    for p in [
        "/纪要.txt",
        r"C:\纪要.txt",
        "C:/纪要.txt",
        "../纪要.txt",
        "x/./纪要.txt",
        "x//纪要.txt",
        "x/.git/纪要.txt",
        "x/dist/纪要.txt",
        "x/other.txt",
        "纪要.txt",
    ]:
        assert (await upload(ws.client, p)).status_code == 422
    assert (await ws.client.get("items", params={"folder": "../"})).status_code == 422
    assert (await ws.client.get("items")).json()["total"] == 0


async def test_bulk_tagging_rematches_and_bulk_delete_is_atomic(ws):
    c = ws.client
    sid = (await c.post("spaces", json={"name": "设计", "keywords": ["草图"]})).json()["id"]
    ids = [(await upload(c, x + "/纪要.txt")).json()["id"] for x in "甲乙"]
    payload = {"item_ids": ids, "action": "add_tags", "tags": ["草图", "草图", "通用"]}
    assert (await c.post("batch", json=payload)).status_code == 204
    tagged = (await c.get("items", params={"facets": True, "tag": "草图", "space_id": sid})).json()
    assert tagged["total"] == 2 and tagged["tags"] == {"草图": 2, "通用": 2}
    assert (await c.get("items", params={"tag": "草"})).json()["total"] == 0
    assert (
        await c.post("batch", json={**payload, "tags": [str(i) for i in range(20)]})
    ).status_code == 422
    assert (await c.get("items/" + ids[0])).json()["item"]["tags"] == ["草图", "通用"]
    assert (await c.post("batch", json={**payload, "action": "remove_tags"})).status_code == 204
    assert (await c.get("items", params={"space_id": sid})).json()["total"] == 0
    ws.uid = ws.other
    other = (await upload(c, "丙/纪要.txt")).json()["id"]
    ws.uid = ws.owner
    assert (
        await c.post("batch", json={"action": "delete", "item_ids": [*ids, other]})
    ).status_code == 404
    assert (await c.get("items")).json()["total"] == 2
    assert (await c.post("batch", json={"action": "delete", "item_ids": ids})).status_code == 204
    assert (await c.get("items")).json()["total"] == 0
    ws.uid = ws.other
    assert (await c.get("items")).json()["total"] == 1
