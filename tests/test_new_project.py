"""Offline identity checks for a one-board, one-page new project."""
import sys
from pathlib import Path
import unittest
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from new_project import verify


def snapshot(**ctx):
    window = dict(windowId="w", context=dict(pageVisibility="visible", **ctx))
    raw = dict(windows=[window], autosave=[dict(context=dict(projectUuid="old"))])
    return dict(found=dict(raw=raw), versionGate=dict(verdict="ok"),
                hostCompatibility=dict(verdict="ok"))


def receipt(**result):
    return dict(windowId="w", ok=True, result=result, context=dict(projectUuid="p"))


def case():
    pair = dict(parentProjectUuid="p", pcbUuid="pcb", schematicUuid="s")
    return dict(name="demo", before=snapshot(),
                created=receipt(created=True, opened=True, uuid="p", friendlyName="demo"),
                after=snapshot(projectUuid="p", projectName="demo"),
                info=receipt(uuid="p", friendlyName="demo"), boards=receipt(count=1, boards=[pair]),
                docs=dict(documents=[dict(type="schematic", uuid="page", parent="s"),
                                     dict(type="pcb", uuid="pcb", parent="p")]))


class NewProject(unittest.TestCase):
    def test_home_with_old_autosave_and_default_board(self):
        data = case()
        self.assertEqual(verify(**data)["page"], "page")
        data["after"]["found"]["raw"]["windows"] = []
        with self.assertRaises(ValueError):
            verify(**data)

    def test_do_not_accept_old_project_stale_page_or_partial_creation(self):
        for path, value in (
            (("before",), snapshot(projectUuid="old")),
            (("after",), snapshot(projectUuid="old", projectName="demo")),
            (("created", "result", "opened"), False),
            (("created", "result", "partial"), True),
            (("info", "windowId"), "another"),
            (("info", "result", "uuid"), "old"),
            (("boards", "result", "boards", 0, "parentProjectUuid"), "old"),
            (("docs", "documents", 0, "parent"), "old"),
            (("docs", "documents", 1, "uuid"), "old"),
            (("docs", "documents", 0, "uuid"), "s"),
            (("after", "versionGate", "verdict"), "block"),
        ):
            with self.subTest(path=path):
                data = case()
                item = data
                for key in path[:-1]:
                    item = item[key]
                item[path[-1]] = value
                with self.assertRaises(ValueError):
                    verify(**data)

    def test_duplicate_target_is_not_unique(self):
        data = case()
        windows = data["after"]["found"]["raw"]["windows"]
        windows.append(dict(deepcopy(windows[0]), windowId="second"))
        with self.assertRaises(ValueError):
            verify(**data)
