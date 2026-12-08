"""The whole surface of retiring or deleting a credential after the copy-only move (design
credential-move-fix.md, "The whole surface", SMART-RULE-0021): every path in the skill that retires or
deletes a credential, frozen here by AST. A new caller or name fails this test and is answered by completing
the design's table (and SURFACE below), not by closing that path alone.

  1. move.STAGES is exactly copied, verified, switched, finished, and no name in move.py contains "retire"
     except handover_retire and its retire closure.
  2. In move.py, delete_ops.retire is called in drop (its run step _drop) and handover_retire only, and
     homes.admin("delete", ...) in _drop only.
  3. Across scripts/, the callers of delete_ops.retire, build_delete, build_signin_delete, build_retire,
     _tombstone_commit, _tombstone_commit_2 and of admin("delete", ...) are exactly SURFACE.
  4. resume and drop take one positional parameter annotated str before homes; no function in move.py calls
     check on one of its own parameters, and the steps under a run use only the lock-free methods of
     Operations (never read, write or set_request)."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import ast
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from secret_store import move  # noqa: E402

MOVE = SCRIPTS / "secret_store" / "move.py"
WATCHED = ("retire", "build_delete", "build_signin_delete", "build_retire", "_tombstone_commit", "_tombstone_commit_2")

# (file, enclosing function, what it calls): the rows of the design's table.
SURFACE = {
    # brain_secrets.py delete -> store.delete_entry -> build_delete
    ("secret_store/store.py", "SecretStore.delete_entry", "build_delete"),
    # replace_ops.delete_signin -> build_signin_delete
    ("secret_store/replace_ops.py", "_delete.build", "build_signin_delete"),  # delete_signin -> _delete
    # request.approve -> _team_files -> delete_ops._tombstone_commit_2
    ("secret_store/request.py", "_team_files", "_tombstone_commit_2"),
    # relay-delete (command line) and the page's relay-delete -> admin delete
    ("team_relay/commands.py", "relay_delete", "admin-delete"),
    ("admin_page/operations.py", "Operations.run", "admin-delete"),
    # move.drop -> delete_ops.retire or admin delete
    ("secret_store/move.py", "_drop", "retire"),
    ("secret_store/move.py", "_drop", "admin-delete"),
    # move.handover_retire -> delete_ops.retire
    ("secret_store/move.py", "handover_retire.retire", "retire"),
    # the agent's delete_entry for a team member (design credential-xero-relay-per-person.md, 4) -> delete_ops.retire
    ("secret_store/broker_backend.py", "StoreBackend._delete_request", "retire"),
    # delete_ops: the one tombstone writer under build_delete, build_signin_delete and build_retire
    ("secret_store/delete_ops.py", "_tombstone_commit", "_tombstone_commit_2"),
    ("secret_store/delete_ops.py", "build_delete", "_tombstone_commit"),
    ("secret_store/delete_ops.py", "build_signin_delete", "_tombstone_commit"),
    ("secret_store/delete_ops.py", "build_retire", "_tombstone_commit"),
    ("secret_store/delete_ops.py", "retire.build", "build_retire"),
}


def _called(node: ast.Call) -> str | None:
    func = node.func
    name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else None
    if name == "admin" and node.args and isinstance(node.args[0], ast.Constant) and node.args[0].value == "delete":
        return "admin-delete"
    if name == "retire" and not (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)
                                 and func.value.id == "delete_ops") and isinstance(func, ast.Attribute):
        return None  # another object's retire (none today); delete_ops.retire and a bare retire are watched
    return name if name in WATCHED else None


def callers(tree: ast.AST) -> set[tuple[str, str]]:
    """(enclosing qualified function, what it calls) for every watched call in tree."""
    found: set[tuple[str, str]] = set()

    def walk(node: ast.AST, scope: list[str]) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                walk(child, scope + [child.name])
                continue
            if isinstance(child, ast.Call):
                what = _called(child)
                if what is not None:
                    found.add((".".join(scope) or "<module>", what))
            walk(child, scope)
    walk(tree, [])
    return found


def _tree(path: Path) -> ast.AST:
    return ast.parse(path.read_text("utf-8"), str(path))


def _function(tree: ast.AST, name: str) -> ast.FunctionDef:
    return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)


class Surface(unittest.TestCase):
    def test_1_the_stages_and_no_retire_name_but_the_handovers(self):
        self.assertEqual(move.STAGES, ("copied", "verified", "switched", "finished"))
        tree = _tree(MOVE)
        bad = []

        def walk(node: ast.AST, inside_handover: bool) -> None:
            for child in ast.iter_child_nodes(node):
                names = []
                if isinstance(child, (ast.FunctionDef, ast.ClassDef)):
                    names.append(child.name)
                elif isinstance(child, ast.Name):
                    names.append(child.id)
                elif isinstance(child, ast.arg):
                    names.append(child.arg)
                elif isinstance(child, ast.Attribute) and not (
                        child.attr == "retire" and isinstance(child.value, ast.Name) and child.value.id == "delete_ops"):
                    names.append(child.attr)
                for name in names:
                    allowed = name == "handover_retire" or (inside_handover and name == "retire")
                    if "retire" in name and not allowed:
                        bad.append(name)
                walk(child, inside_handover or (isinstance(child, ast.FunctionDef) and child.name == "handover_retire"))
        walk(tree, False)
        self.assertEqual(bad, [])

    def test_2_move_removes_only_in_drop_and_the_handover(self):
        found = callers(_tree(MOVE))
        self.assertEqual({c for c in found if c[1] == "retire"}, {("_drop", "retire"), ("handover_retire.retire", "retire")})
        self.assertEqual({c for c in found if c[1] == "admin-delete"}, {("_drop", "admin-delete")})
        self.assertEqual({c for c in found if c[1] not in ("retire", "admin-delete")}, set())

    def test_3_every_caller_across_the_scripts_is_a_row_of_the_table(self):
        found = set()
        for path in sorted(SCRIPTS.rglob("*.py")):
            relative = path.relative_to(SCRIPTS).as_posix()
            found |= {(relative, scope, what) for scope, what in callers(_tree(path))}
        self.assertEqual(found, SURFACE)

    def test_4_ids_only_and_lock_free_steps(self):
        tree = _tree(MOVE)
        for name in ("resume", "drop"):
            args = _function(tree, name).args
            self.assertEqual([a.arg for a in args.args], ["operation", "homes"])
            self.assertEqual(ast.unparse(args.args[0].annotation), "str")
            self.assertEqual(args.defaults, [])
        for fn in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
            params = {a.arg for a in fn.args.args}
            for call in (n for n in ast.walk(fn) if isinstance(n, ast.Call)):
                if isinstance(call.func, ast.Name) and call.func.id == "check":
                    self.assertFalse(call.args and isinstance(call.args[0], ast.Name) and call.args[0].id in params,
                                     f"{fn.name} calls check on its parameter")
        # the functions a run's step can reach never call the locking methods of Operations
        top = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        reach, todo = set(), ["_resume", "_drop", "_continue"]
        while todo:
            name = todo.pop()
            if name in reach or name not in top:
                continue
            reach.add(name)
            todo += [n.func.id for n in ast.walk(top[name]) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
        self.assertTrue({"_copy", "_copy_relay", "_switch", "_finish", "_save", "_left"} <= reach)
        for name in sorted(reach):
            for call in (n for n in ast.walk(top[name]) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)):
                self.assertNotIn(call.func.attr, ("read", "write", "set_request", "lock", "run", "run_new"),
                                 f"{name} calls operations.{call.func.attr} inside a run")

    def test_the_test_fails_when_the_engine_gains_a_path(self):
        source = MOVE.read_text("utf-8") + "\n\ndef _sweep(homes, record):\n    delete_ops.retire(homes.store('personal'), record['source']['id'])\n"
        found = callers(ast.parse(source))
        self.assertIn(("_sweep", "retire"), found)


if __name__ == "__main__":
    unittest.main()
