"""Guard the handoff to the blinded reviewer and the events it can return."""
from io import StringIO
import os
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from nextpaper.scripts import review


def events(*extra, omit=None, **changes):
    result = dict(depth=3, reach=2, information=4, leverage=1,
                  recognized=False, assessment="Consequence and limitation.", basis="inferred")
    result.update(changes)
    if omit:
        del result[omit]
    items = [
        {"type": "thread.started"}, {"type": "turn.started"}, *extra,
        {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(result)}},
        {"type": "turn.completed"}
    ]
    return "\n".join(map(json.dumps, items))


class ReviewTests(unittest.TestCase):
    @patch.object(review.subprocess, "run")
    def test_handoff(self, run):
        run.return_value = SimpleNamespace(returncode=0, stdout=events())
        result = review.review(dict(case_id="Q453", question="Can A differ from B?",
                                    scope="Consider case C.", source="private text"))
        self.assertEqual(result["information"], 4)
        self.assertEqual(result["basis"], "inferred")
        self.assertNotIn("recognized", result)
        call = run.call_args.kwargs
        self.assertNotIn("Q453", call["input"])
        self.assertNotIn("private text", call["input"])
        self.assertIn("Consider case C.", call["input"])
        self.assertFalse(Path(call["cwd"]).exists())

    @patch.object(review.subprocess, "run")
    def test_cli_writes_basis_and_rubric(self, run):
        run.return_value = SimpleNamespace(returncode=0, stdout=events())
        with TemporaryDirectory(dir=Path.cwd()) as folder:
            cards = Path(folder) / "cards.jsonl"
            card = dict(case_id="Q1", question="Can A differ from B?", scope="Consider case C.")
            cards.write_text(json.dumps(card) + "\n", encoding="utf-8")
            with (
                patch("sys.argv", ["review.py", str(cards), "--backend", "codex", "--model", "example"]),
                patch("sys.stderr", StringIO()),
                patch("sys.stdout", new_callable=StringIO) as output,
            ):
                review.main()
        self.assertEqual(run.call_args.args[0][-3:], ["--model", "example", "-"])
        self.assertEqual(output.getvalue().splitlines(), [
            "case_id,depth,reach,information,leverage,assessment,basis,rubric",
            "Q1,3,2,4,1,Consequence and limitation.,inferred,v2",
        ])

    def test_cli_has_no_rubric_option(self):
        with (
            patch("sys.argv", ["review.py", "--help"]),
            patch("sys.stdout", new_callable=StringIO) as output,
            self.assertRaises(SystemExit) as exit_status,
        ):
            review.main()
        self.assertEqual(exit_status.exception.code, 0)
        self.assertNotIn("--rubric", output.getvalue())

    def test_recall_excluded(self):
        self.assertIsNone(review.parse_turn(events(recognized=True)))

    def test_basis_is_separate_from_ratings(self):
        for basis in ("unclear", "explicit", "inferred"):
            result = review.parse_turn(events(basis=basis))
            self.assertEqual(result["basis"], basis)
            self.assertEqual([result[d] for d in review.DIMS], [3, 2, 4, 1])
        with self.assertRaises(ValueError):
            review.parse_turn(events(basis="possible"))

    def test_basis_is_required_and_reviewer_cannot_set_rubric(self):
        self.assertIn("basis", review.schema()["required"])
        with self.assertRaises(ValueError):
            review.parse_turn(events(omit="basis"))
        with self.assertRaises(ValueError):
            review.parse_turn(events(rubric="v2"))

    def test_tool_item_excluded_even_with_complete_answer(self):
        for kind in ("web_search", "command_execution", "mcp_tool_call", "tool_call", "file_change"):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                review.parse_turn(events({"type": "item.started", "item": {"type": kind}}))

    def test_incomplete_or_invalid_reviews(self):
        for text in (events().rsplit("\n", 1)[0], events() + "\n" + events(), events(depth=True),
                     events(leverage=5), events(assessment=" "), events(recognized="false")):
            with self.assertRaises(ValueError):
                review.parse_turn(text)


def opencode_events(**changes):
    reply = dict(depth=3, reach=2, information=4, leverage=1, recognized=False,
                 assessment="Consequence and limitation.", basis="inferred")
    reply.update(changes)
    rows = []
    for kind, fields in (("step_start", {}), ("text", {"text": json.dumps(reply)}),
                         ("step_finish", {"reason": "stop"})):
        part = dict(type=kind.replace("_", "-"), sessionID="s", messageID="m", **fields)
        rows.append(dict(type=kind, sessionID="s", part=part))
    return rows


def jsonl(items):
    return "\n".join(map(json.dumps, items))


class OpenCodeReviewTests(unittest.TestCase):
    def test_contradictory_recognition_fields_are_rejected(self):
        codex = [json.loads(line) for line in events().splitlines()]
        opencode = opencode_events()
        for parser, stream, frame in ((review.parse_turn, codex, codex[2]["item"]),
                                      (review.parse_opencode, opencode, opencode[1]["part"])):
            frame["text"] = '{"recognized":true,' + frame["text"][1:]
            with self.subTest(parser=parser.__name__), self.assertRaisesRegex(ValueError, "duplicate JSON"):
                parser(jsonl(stream))

    def test_same_rubric_for_both_clis(self):
        rows = opencode_events()
        text = rows[1]["part"]["text"]
        rows[1]["part"]["text"] = text[:10]
        rows.insert(2, dict(rows[1], part=dict(rows[1]["part"], text=text[10:])))
        self.assertEqual(review.parse_opencode(jsonl(rows)), review.parse_turn(events()))
        self.assertIsNone(review.parse_opencode(jsonl(opencode_events(recognized=True))))
        for changes in (dict(depth=True), dict(reach=-1), dict(leverage=5), dict(recognized=1),
                        dict(basis="likely"), dict(assessment=" "), dict(extra=1)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                review.parse_opencode(jsonl(opencode_events(**changes)))

    def test_no_tools_errors_or_incomplete_steps(self):
        rows = opencode_events()
        invalid = [rows[:-1], rows[1:], rows * 2, [*rows, rows[1]], [rows[0], rows[-1]]]
        for event in ("tool_use", "error", "retry", "background_wait", "unknown", "step_start"):
            invalid.append([rows[0], {"type": event}, *rows[1:]])
        for index, field, value in [(0, "sessionID", ""), (1, "sessionID", "different"),
                                    (2, "messageID", "other"), (1, "type", "tool"),
                                    (2, "reason", "length"), (2, "reason", "tool-calls"),
                                    (1, "text", "not JSON"), (1, "text", False)]:
            changed = opencode_events()
            changed[index]["part"][field] = value
            invalid.append(changed)
        for i, case in enumerate(invalid):
            with self.subTest(case=i), self.assertRaises(ValueError):
                review.parse_opencode(jsonl(case))

    @patch.dict(os.environ, {"OPENCODE_CONFIG": "private.json", "OPENCODE_DB": ":memory:",
                             "OPENCODE_CONFIG_CONTENT": '{"instructions":["key.csv"]}',
                             "OPENCODE_CONFIG_PROJECT_DISABLE": "0", "OPENCODE_API_KEY": "dummy"})
    @patch.object(review.subprocess, "run")
    def test_session_isolation_and_schema(self, run):
        run.return_value = SimpleNamespace(returncode=0, stdout=jsonl(opencode_events()))
        card = dict(case_id="case-private", question="Can A differ from B?", scope="Consider C.",
                    source="private title")
        for _ in range(2):
            review.review(card, "opencode", "demo/model")
        self.assertNotEqual(run.call_args_list[0].kwargs["cwd"], run.call_args_list[1].kwargs["cwd"])
        for call in run.call_args_list:
            cmd = call.args[0]
            self.assertEqual(cmd[:2], ["opencode", "run"])
            self.assertEqual(cmd[cmd.index("--model") + 1], "demo/model")
            self.assertIn("--standalone", cmd)
            self.assertIn("--archived", cmd)
            self.assertFalse(set(cmd).intersection({"--continue", "--session", "--auto", "--fork"}))
            request, env = call.kwargs["input"], call.kwargs["env"]
            self.assertIn(card["question"], request)
            self.assertIn(card["scope"], request)
            self.assertIn(json.dumps(review.schema()), request)
            self.assertNotIn(card["case_id"], request)
            self.assertNotIn(card["source"], request)
            self.assertNotIn("OPENCODE_CONFIG", env)
            self.assertNotIn("OPENCODE_CONFIG_PROJECT_DISABLE", env)
            self.assertEqual(env["OPENCODE_DISABLE_PROJECT_CONFIG"], "1")
            self.assertEqual(env["OPENCODE_API_KEY"], "dummy")
            self.assertEqual(env["OPENCODE_DB"], ":memory:")
            self.assertEqual(env["HOME"], call.kwargs["cwd"])
            self.assertFalse(Path(env["HOME"]).exists())
            self.assertTrue(Path(env["XDG_DATA_HOME"]).is_relative_to(env["HOME"]))
            config = json.loads(env["OPENCODE_CONFIG_CONTENT"])
            self.assertNotIn("instructions", config)
            self.assertIs(config["websearch"], False)
            self.assertEqual(config["share"], "disabled")
            agent = config["agents"][cmd[cmd.index("--agent") + 1]]
            self.assertEqual(agent["permissions"], [{"action": "*", "resource": "*", "effect": "deny"}])

    def invoke(self, *args, providers=None):
        with TemporaryDirectory(dir=Path.cwd()) as folder:
            cards = Path(folder) / "cards.jsonl"
            cards.write_text(jsonl([dict(case_id=k, question="Why?", scope="Within A.")
                                    for k in ("Q1", "Q2")]), encoding="utf-8")
            cmd = ["review.py", str(cards), "--only", "Q2", *args]
            if providers is not None:
                file = Path(folder) / "test.json"
                file.write_text(json.dumps(providers), encoding="utf-8")
                cmd.extend(["--providers", str(file)])
            with (patch("sys.argv", cmd), patch("sys.stderr", StringIO()) as errors,
                  patch("sys.stdout", StringIO()) as output):
                try:
                    review.main()
                except SystemExit as exc:
                    self.assertEqual(exc.code, 2)
                    return errors.getvalue()
                return output.getvalue()

    @patch.object(review.subprocess, "run")
    @patch.object(review.shutil, "which")
    def test_backend_selection_and_providers(self, which, run):
        which.side_effect = lambda name: name if name == "opencode" else None
        run.return_value = SimpleNamespace(returncode=0, stdout=jsonl(opencode_events()))
        providers = {"providers": {"local": {"env": ["EXAMPLE_KEY"]}}}
        csv = self.invoke(providers=providers)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0][0], "opencode")
        config = json.loads(run.call_args.kwargs["env"]["OPENCODE_CONFIG_CONTENT"])
        self.assertEqual(config["providers"], providers["providers"])
        self.assertEqual(csv.splitlines()[1], "Q2,3,2,4,1,Consequence and limitation.,inferred,v2")
        which.side_effect = lambda name: name
        run.return_value = SimpleNamespace(returncode=0, stdout=events())
        self.assertEqual(self.invoke(), csv)
        self.assertEqual(run.call_args.args[0][0], "codex")
        run.reset_mock()
        self.assertIn("requires OpenCode", self.invoke("--backend", "codex", providers=providers))
        self.assertIn("providers dictionary", self.invoke("--backend", "opencode",
                      providers={**providers, "instructions": ["leak.md"]}))
        which.side_effect = lambda name: None
        self.assertIn("no review CLI", self.invoke())
        run.assert_not_called()

    @patch.object(review.subprocess, "run")
    def test_provider_failure_never_falls_back(self, run):
        error = json.dumps({"type": "error", "error": {"message": "Unknown provider"}})
        run.return_value = SimpleNamespace(returncode=1, stdout=error, stderr="")
        self.assertIn("Unknown provider", self.invoke("--backend", "opencode"))
        self.assertEqual(run.call_count, 1)
