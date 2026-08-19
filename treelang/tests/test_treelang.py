#!/usr/bin/env python3
"""Test suite for treelang. Stdlib only:  python3 -m unittest discover tests"""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import edit                                             # noqa: E402
import run                                              # noqa: E402
import show                                             # noqa: E402

EXAMPLES = os.path.join(ROOT, "examples")

EXPECTED = {
    "fizzbuzz.json": "1 2 Fizz 4 Buzz Fizz 7 8 Fizz Buzz 11 Fizz 13 14 "
                     "FizzBuzz".split(),
    "total.json": ["64.8"],
    "wordcount.json": ["dog 1", "lazy 1", "quick 1", "the 3"],
}


def execute(prog):
    """Run a program, return its stdout."""
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        run.run_program(prog)
    return buffer.getvalue()


def load(name):
    with open(os.path.join(EXAMPLES, name), encoding="utf-8") as handle:
        return json.load(handle)


class TestExamples(unittest.TestCase):
    def test_output(self):
        for name, expected in EXPECTED.items():
            with self.subTest(name):
                self.assertEqual(execute(load(name)).split("\n")[:-1], expected)

    def test_printed_source_is_real_python(self):
        """show.py output must run under CPython with identical results."""
        for name, expected in EXPECTED.items():
            with self.subTest(name):
                source = show.to_source(load(name))
                buffer = io.StringIO()
                with contextlib.redirect_stdout(buffer):
                    exec(compile(source, name, "exec"), {})
                self.assertEqual(buffer.getvalue().split("\n")[:-1], expected)

    def test_ids_annotation(self):
        source = show.to_source(load("fizzbuzz.json"), ids=True)
        self.assertIn("# id=loop", source)


class TestLanguage(unittest.TestCase):
    def test_expressions(self):
        cases = [
            ({"op": "binop", "fn": "+", "left": {"op": "literal", "value": 2},
              "right": {"op": "literal", "value": 3}}, 5),
            ({"op": "binop", "fn": "not", "left": {"op": "literal", "value": 0}},
             True),
            ({"op": "compare", "fn": "<=", "left": {"op": "literal", "value": 2},
              "right": {"op": "literal", "value": 2}}, True),
            ({"op": "list", "items": [{"op": "literal", "value": 1}]}, [1]),
            ({"op": "dict", "pairs": [[{"op": "literal", "value": "a"},
                                       {"op": "literal", "value": 1}]]}, {"a": 1}),
        ]
        for node, expected in cases:
            with self.subTest(node["op"]):
                self.assertEqual(run.ev(node, run.Env()), expected)

    def test_and_or_short_circuit(self):
        """The right operand must not be evaluated when the left decides."""
        node = {"op": "binop", "fn": "and",
                "left": {"op": "literal", "value": False},
                "right": {"op": "var", "name": "undefined_name"}}
        self.assertIs(run.ev(node, run.Env()), False)

    def test_while_and_closure(self):
        prog = json.loads("""[
          {"op":"func_def","name":"countdown","params":["n"],"body":[
            {"op":"while","test":{"op":"compare","fn":">",
               "left":{"op":"var","name":"n"},"right":{"op":"literal","value":0}},
             "body":[
               {"op":"call","fn":"print","args":[{"op":"var","name":"n"}]},
               {"op":"assign","target":{"op":"var","name":"n"},
                "value":{"op":"binop","fn":"-","left":{"op":"var","name":"n"},
                         "right":{"op":"literal","value":1}}}]},
            {"op":"return","value":{"op":"literal","value":"done"}}]},
          {"op":"call","fn":"print","args":[
            {"op":"call","fn":"countdown","args":[{"op":"literal","value":2}]}]}]""")
        self.assertEqual(execute(prog), "2\n1\ndone\n")

    def test_assign_to_index_and_attr_targets(self):
        prog = json.loads("""[
          {"op":"assign","target":{"op":"var","name":"d"},
           "value":{"op":"dict","pairs":[]}},
          {"op":"assign","target":{"op":"index","obj":{"op":"var","name":"d"},
             "key":{"op":"literal","value":"k"}},
           "value":{"op":"literal","value":7}},
          {"op":"call","fn":"print","args":[
            {"op":"index","obj":{"op":"var","name":"d"},
             "key":{"op":"literal","value":"k"}}]}]""")
        self.assertEqual(execute(prog), "7\n")

    def test_dunder_attributes_are_blocked(self):
        node = {"op": "attr", "id": "a1", "name": "__class__",
                "obj": {"op": "literal", "value": 1}}
        with self.assertRaises(run.TreeError) as caught:
            run.ev(node, run.Env())
        self.assertIn("not accessible", str(caught.exception))


class TestValidation(unittest.TestCase):
    def bad(self, prog, fragment):
        with self.assertRaises(run.TreeError) as caught:
            run.validate_program(prog)
        self.assertIn(fragment, str(caught.exception))

    def test_unknown_op(self):
        self.bad([{"op": "whilw", "test": {}, "body": []}], "unknown op")

    def test_missing_field(self):
        self.bad([{"op": "var"}], "missing required field 'name'")

    def test_unknown_field(self):
        self.bad([{"op": "var", "name": "x", "nmae": "x"}], "unknown field")

    def test_duplicate_id(self):
        self.bad([{"op": "var", "id": "a", "name": "x"},
                  {"op": "var", "id": "a", "name": "y"}], "duplicate id")

    def test_body_must_be_a_list(self):
        self.bad([{"op": "while", "test": {"op": "literal", "value": False},
                   "body": {"op": "literal", "value": 1}}], "expected a list")

    def test_valid_program_counts_nodes(self):
        self.assertEqual(run.validate_program(load("total.json")), 24)


class TestErrorMessages(unittest.TestCase):
    def message(self, prog):
        with self.assertRaises(run.TreeError) as caught:
            run.run_program(prog)
        return str(caught.exception)

    def test_undefined_name_names_the_node(self):
        text = self.message([{"op": "call", "id": "c", "fn": "print", "args": [
            {"op": "var", "id": "v9", "name": "nope"}]}])
        self.assertIn("var#v9", text)
        self.assertIn("not defined", text)

    def test_python_error_is_attributed_to_a_node(self):
        text = self.message([{"op": "binop", "id": "b1", "fn": "/",
                              "left": {"op": "literal", "value": 1},
                              "right": {"op": "literal", "value": 0}}])
        self.assertIn("binop#b1", text)
        self.assertIn("ZeroDivisionError", text)

    def test_trace_lists_enclosing_nodes(self):
        text = self.message([{"op": "call", "id": "outer", "fn": "print",
                              "args": [{"op": "var", "id": "inner",
                                        "name": "nope"}]}])
        self.assertIn("at: call#outer > var#inner", text)

    def test_return_outside_function(self):
        self.assertIn("outside of a function",
                      self.message([{"op": "return"}]))


class TestEditor(unittest.TestCase):
    def setUp(self):
        handle, self.path = tempfile.mkstemp(suffix=".json")
        os.close(handle)
        with open(self.path, "w", encoding="utf-8") as out:
            json.dump(load("fizzbuzz.json"), out)

    def tearDown(self):
        os.unlink(self.path)

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, os.path.join(ROOT, "edit.py"), self.path, *args],
            capture_output=True, text=True, cwd=ROOT)

    def current(self):
        with open(self.path, encoding="utf-8") as handle:
            return json.load(handle)

    def test_replace_keeps_the_id(self):
        result = self.cli("replace", "p15", json.dumps(
            {"op": "call", "fn": "print",
             "args": [{"op": "literal", "value": "BOOM"}]}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("BOOM", execute(self.current()))
        node, _, _, _ = edit.find(self.current(), "p15")
        self.assertEqual(node["id"], "p15")

    def test_insert_before_and_after(self):
        self.cli("insert", "p15", json.dumps(
            {"op": "call", "id": "x", "fn": "print",
             "args": [{"op": "literal", "value": "after"}]}))
        self.cli("insert", "p15", "--before", json.dumps(
            {"op": "call", "id": "y", "fn": "print",
             "args": [{"op": "literal", "value": "before"}]}))
        self.assertIn("before\nFizzBuzz\nafter\n", execute(self.current()))

    def test_delete(self):
        self.assertEqual(self.cli("delete", "pn").returncode, 0)
        self.assertNotIn("13", execute(self.current()))

    def test_append_to_a_body_list(self):
        self.assertEqual(self.cli("append", "loop", "body", json.dumps(
            {"op": "call", "fn": "print",
             "args": [{"op": "literal", "value": "-"}]})).returncode, 0)
        self.assertEqual(execute(self.current()).count("-"), 15)

    def test_invalid_edit_is_refused_and_file_is_untouched(self):
        before = self.current()
        result = self.cli("replace", "p15", '{"op":"call","args":[]}')
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing required field", result.stderr)
        self.assertEqual(self.current(), before)

    def test_unknown_id_lists_the_known_ones(self):
        result = self.cli("get", "nope")
        self.assertEqual(result.returncode, 1)
        self.assertIn("known ids", result.stderr)

    def test_delete_of_a_field_node_is_refused(self):
        result = self.cli("delete", "c15")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not a list member", result.stderr)

    def test_autoid_fills_every_gap(self):
        with open(self.path, "w", encoding="utf-8") as out:
            json.dump(load("total.json"), out)
        self.assertEqual(self.cli("autoid").returncode, 0)
        ids = [node.get("id") for node, _, _, _ in edit.walk_program(self.current())]
        self.assertTrue(all(ids), "every node should carry an id")
        self.assertEqual(len(ids), len(set(ids)), "ids must stay unique")

    def test_ids_listing(self):
        result = self.cli("ids")
        self.assertEqual(result.returncode, 0)
        self.assertIn("loop", result.stdout)
        self.assertIn("call print", result.stdout)


if __name__ == "__main__":
    unittest.main()
