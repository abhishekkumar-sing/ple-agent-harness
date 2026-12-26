"""Offline tests for E5: hard flags, required deliverables, audit timing, preview check, Phase 2, convergence."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

import harness as serve
from test_exit_check import reply
from test_verify import VerifySession

PROBE = os.path.join(os.path.dirname(__file__), "..", "task_scripts", "probe.py")
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures_e5")
IMAGE = "plebench-warm/data-hall-mep-routing:latest"


class E5Session(VerifySession):
  """Answers probe runs from a list (the last repeats), and records the other commands."""

  def __init__(self, probes, instruction="Design the thing.", hashes=None):
    super().__init__(probe_output=probes[0])
    self.probes, self.instruction, self.hashes = list(probes), instruction, list(hashes or ["h"])

  async def exec(self, command, timeout_sec=120):
    self.commands.append(command)
    if command.startswith("python3 - "):
      out = self.probes.pop(0) if len(self.probes) > 1 else self.probes[0]
      return {"exit_code": 0, "output": "probe_time=1700000100\n" + out}
    if command.startswith("rm -rf " + serve.BEST):
      return {"exit_code": 0, "output": "3\n"}
    if command.startswith("cd " + serve.BEST):
      return {"exit_code": 0, "output": "0\n3\n"}
    if command.startswith("find ") and "sha256sum" in command:
      return {"exit_code": 0, "output": (self.hashes.pop(0) if len(self.hashes) > 1 else self.hashes[0]) + "  -\n"}
    return await super().exec(command, timeout_sec)


def run(session, script, left_after=None, **patches):
  agent = serve.Agent(session)
  replies = iter(script)

  async def complete(**_):
    if left_after is not None:
      session.left = left_after
    return next(replies)

  async def no_mcp():
    return ""

  async def tool(name, args):
    return "ok"

  agent.complete, agent.connect_mcp, agent.run_tool = complete, no_mcp, tool
  settings = dict(VERIFY=True, RECON=False, EXIT_CHECKS=1, AUDITS=0)
  settings.update(patches)
  with mock.patch.multiple(serve, **settings):
    asyncio.run(agent.run())
  return agent


def users(agent):
  return [m["content"] for m in agent.messages[2:] if m["role"] == "user"]


CLEAN = "file_sanity_flags: 0\nhard_flags: 0"
HARD = ("REQUIRED DELIVERABLE MISSING: /app/files/output/submission.zip\n"
        "file_sanity_flags: 1 (required deliverables missing: 1)\nhard_flags: 1 (required deliverables missing: 1)")


class RequiredPathsTest(unittest.TestCase):

  def test_only_backticked_paths_under_an_output_folder(self):
    text = ("Write `output/submission.zip` holding `flush_plan.csv` and `MOP.md`; also"
            " `/filesystem/x/output/submission.zip`, read `docs/example.ifc` and `templates/T.xlsx`, and save"
            " `submission/model.ifc` and `output/reconciliation.json`; not `output/<name>.xlsx`.")
    self.assertEqual(serve.required_paths(text), ["output/submission.zip", "/filesystem/x/output/submission.zip",
                                                  "submission/model.ifc", "output/reconciliation.json"])

  def test_probe_gets_the_required_paths(self):
    session = E5Session([CLEAN], instruction="Save `output/submission.zip`.")
    run(session, [reply("done"), reply(tool="bash"), reply("Final summary.")])
    probe = next(c for c in session.commands if c.startswith("python3 - "))
    self.assertIn("--require '[\"output/submission.zip\"]'", probe)


class ProbeE5Test(unittest.TestCase):

  def test_missing_required_deliverable_is_a_hard_flag(self):
    with tempfile.TemporaryDirectory() as d:
      os.makedirs(os.path.join(d, "output"))
      with open(os.path.join(d, "output", "empty.zip"), "w"):
        pass
      out = subprocess.run([sys.executable, PROBE, "0", d, "--require",
                            json.dumps(["output/submission.zip", "output/empty.zip"])],
                           capture_output=True, text=True, check=True).stdout
    self.assertEqual(out.count("REQUIRED DELIVERABLE MISSING"), 2)
    self.assertIn("hard_flags: 3 (empty files: 1; required deliverables missing: 2)", out)

  def test_uncached_formulas_warn_and_get_the_recalc_recipe_only_with_soffice(self):
    with tempfile.TemporaryDirectory() as d:
      with zipfile.ZipFile(os.path.join(d, "book.xlsx"), "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<sheets><sheet name="A" sheetId="1"/><sheet name="B" sheetId="2"/></sheets></workbook>')
        for n in (1, 2):
          z.writestr(f"xl/worksheets/sheet{n}.xml",
                     '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                     '<row r="1"><c r="A1"><f>SUM(B1:B2)</f></c></row></sheetData></worksheet>')
      bare = {**os.environ, "PATH": os.path.dirname(sys.executable)}
      out = subprocess.run([sys.executable, PROBE, "0", d], capture_output=True, text=True, check=True, env=bare).stdout
      os.makedirs(os.path.join(d, "bin"))
      with open(os.path.join(d, "bin", "soffice"), "w") as fh:
        fh.write("#!/bin/sh\n")
      os.chmod(os.path.join(d, "bin", "soffice"), 0o755)
      tools = {**bare, "PATH": os.path.join(d, "bin") + os.pathsep + bare["PATH"]}
      recalc = subprocess.run([sys.executable, PROBE, "0", d], capture_output=True, text=True, check=True, env=tools).stdout
    # E5.2: a warning, never a flag; the recipe only where soffice exists (mv-conveyance has none)
    self.assertEqual(out.count("warning (does not block): formulas with no cached value"), 1)  # once per workbook
    self.assertNotIn("RECALC: ", out)
    self.assertIn("hard_flags: 0", out)
    self.assertIn("file_sanity_flags: 1 (missing checklist: 1)", out)
    self.assertEqual(recalc.count("RECALC: "), 1)
    self.assertIn("hard_flags: 0", recalc)

  @unittest.skipUnless(
      subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True).returncode == 0,
      "needs Docker and the cached MEP task image, which has ifcopenshell")
  def test_no_body_buildings_and_unassigned_shapes_are_hard_flags(self):
    def probe(sub):
      return subprocess.run(
          ["docker", "run", "--rm", "--network", "none", "--security-opt", "label=disable",
           "-v", f"{os.path.dirname(os.path.abspath(PROBE))}:/s:ro", "-v", f"{FIXTURES}/{sub}:/d:ro", IMAGE,
           "python3", "/s/probe.py", "0", "/d"], capture_output=True, text=True, check=True).stdout
    site = probe("site")  # a site model's building with no body and nothing inside, its shape never assigned
    self.assertIn("NO TESSELLATABLE BODY (Representation is NULL or does not mesh): 1: IfcBuilding 'DH_P1'", site)
    self.assertIn("IFC products with no tessellatable body: 1; IFC shapes assigned to no product: 1", site)
    mep = probe("mep")  # a building with no body that contains a bodied pipe is normal
    self.assertNotIn("NO TESSELLATABLE BODY", mep)
    self.assertIn("hard_flags: 0", mep)


def load_probe():
  import importlib.util
  spec = importlib.util.spec_from_file_location("probe_e51", PROBE)
  mod = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(mod)
  return mod


HEAD = ("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('ViewDefinition'),'2;1');\n"
        "FILE_NAME('m.ifc','2026-01-01',(''),(''),'','','');\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n")


class StepTextE51Test(unittest.TestCase):
  """E5.1: what broke the Dec 10 Kimi and Gemma site models, found with no ifcopenshell (as in that task's container)."""

  def test_kimi_dec10_model_missing_semicolons_integer_points_inline_direction(self):
    data = ("#14=IFCCARTESIANPOINTLIST2D(((180,50),(250,50),(250,110)))\n"
            "#16=IFCDIRECTION((0.,0.,1.))\n#20=IFCDIRECTION((0.,0.,1.))\n"
            "#21=IFCEXTRUDEDAREASOLID(#16,#20,(0.,0.,1.),9.0)\n")
    syntax, typing, _ = load_probe().step_statements(HEAD + data + "ENDSEC;\nEND-ISO-10303-21;\n")
    self.assertEqual(len(syntax), 1)
    self.assertIn("not ended with ';'", syntax[0])
    self.assertEqual([t.split(",")[0] for t in typing], ["integer coordinates", "inline extrusion direction"])

  def test_gemma_dec11_model_unclosed_header_and_named_ids(self):
    text = HEAD.replace("'','','');\nFILE_SCHEMA", "'',''),\nFILE_SCHEMA") + "#PC0=IFCCARTESIANPOINT((1.,2.));\nENDSEC;\n"
    syntax, typing, _ = load_probe().step_statements(text)
    self.assertTrue(any("header statement not closed" in s for s in syntax))
    self.assertTrue(any("#<number>=ENTITY" in s for s in syntax))
    self.assertEqual(typing, [])

  def test_well_formed_model_and_strings_with_semicolons_are_clean(self):
    data = ("#1=IFCCARTESIANPOINTLIST2D(((180.,50.),(2.5E2,-1.)),('a;b','c(d'));\n#2=IFCDIRECTION((0.,0.,1.));\n"
            "#3=IFCEXTRUDEDAREASOLID(#4,#5,#2,9.);\n#6=IFCLABEL('#7=X(;');\n#4=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,$,#8);\n"
            "#5=IFCAXIS2PLACEMENT3D(#9,$,$);\n#8=IFCPOLYLINE((#9));\n#9=IFCCARTESIANPOINT((0.,0.,1.5E-16));\n")
    self.assertEqual(load_probe().step_statements(HEAD + data + "ENDSEC;\n"), ([], [], []))

  def test_without_ifcopenshell_a_shape_in_the_placement_slot_is_unassigned(self):
    data = ("#21=IFCPRODUCTDEFINITIONSHAPE($,$,(#20));\n#22=IFCPRODUCTDEFINITIONSHAPE($,$,(#20));\n"
            "#20=IFCSHAPEREPRESENTATION(#19,'Body','SweptSolid',(#19));\n#19=IFCDIRECTION((0.,0.,1.));\n"
            "#14=IFCBUILDING('g',$,'DH_P1',$,$,#21,$,$,$,$,$,$,$,$);\n#15=IFCBUILDING('h',$,'GEN',$,$,$,#22,$,$,$,$,$);\n")
    with tempfile.TemporaryDirectory() as d:
      with open(os.path.join(d, "model.ifc"), "w") as fh:
        fh.write(HEAD + data + "ENDSEC;\nEND-ISO-10303-21;\n")
      out = subprocess.run([sys.executable, "-c", "import sys, runpy; sys.modules['ifcopenshell'] = None;"
                            f" sys.argv = ['probe', '0', {d!r}]; runpy.run_path({PROBE!r}, run_name='__main__')"],
                           capture_output=True, text=True, check=True).stdout
    self.assertIn("no ifcopenshell", out)
    # E5.3: the shape in the placement slot is also a placement that is not a placement
    self.assertIn("hard_flags: 2 (IFC entities that break the schema: 1; IFC shapes assigned to no product: 1)", out)


class HardCheckTest(unittest.TestCase):

  def test_hard_flags_hold_the_answer_after_the_exit_checks(self):
    session = E5Session([HARD])
    agent = run(session, [reply("done"), reply(tool="bash")] + [reply("done"), reply(tool="bash")] * 3
                + [reply("Final summary.")])
    sent = [u for u in users(agent) if serve.EXIT_CHECK in u]
    self.assertEqual(len(sent), 1 + serve.HARD_CHECKS)  # the exit check, then HARD_CHECKS more
    self.assertTrue(all(serve.HARD_CHECK in u for u in sent))
    self.assertIn("required deliverables missing: 1", sent[-1])

  def test_hard_flags_do_not_hold_an_answer_in_the_last_15_minutes(self):
    session = E5Session([HARD])
    agent = run(session, [reply("done"), reply(tool="bash"), reply("Final summary.")], left_after=840.0)
    self.assertEqual(len([u for u in users(agent) if serve.EXIT_CHECK in u]), 1)

  def test_a_clean_probe_accepts_the_answer(self):
    agent = run(E5Session([CLEAN]), [reply("done"), reply(tool="bash"), reply("Final summary.")])
    self.assertEqual(len([u for u in users(agent) if serve.EXIT_CHECK in u]), 1)

  def test_periodic_probe_shows_a_missing_deliverable_after_a_quarter_of_the_time(self):
    missing = "no deliverable-format files changed since the last probe\n" + HARD
    session = E5Session([missing])
    agent = run(session, [reply(tool="bash")] * 16 + [reply("Final summary.")], left_after=2000.0, EXIT_CHECKS=0)
    tools = [m["content"] for m in agent.messages if m["role"] == "tool"]
    self.assertIn("REQUIRED DELIVERABLE MISSING", tools[14])  # turn 15: 44% of the hour gone
    self.assertIn("missing deliverable warning turn=15", session.logs)

  def test_periodic_missing_warning_waits_for_a_quarter_of_the_time(self):
    missing = "no deliverable-format files changed since the last probe\n" + HARD
    agent = run(E5Session([missing]), [reply(tool="bash")] * 16 + [reply("Final summary.")], left_after=3500.0,
                EXIT_CHECKS=0)
    tools = [m["content"] for m in agent.messages if m["role"] == "tool"]
    self.assertNotIn("REQUIRED DELIVERABLE MISSING", tools[14])


class AuditTimingTest(unittest.TestCase):

  def test_floor_is_15_minutes(self):
    agent = serve.Agent(VerifySession())
    with mock.patch.multiple(serve, VERIFY=True, AUDITS=1):
      agent.session.left = 20 * 60
      self.assertTrue(agent.audit_due())
      agent.session.left = 14 * 60
      self.assertFalse(agent.audit_due())
    self.assertLess(serve.AUDIT_STOP_LEFT, serve.AUDIT_MIN_LEFT)

  def test_a_late_audit_gets_the_short_budget(self):
    session = VerifySession(probe_output="file_sanity_flags: 0")
    session.left = 20 * 60
    agent = serve.Agent(session)
    agent.messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
    streamed = []

    async def stream(messages, tool_choice, reserve, head=None):
      streamed.append(messages[0]["content"])
      return reply("x", tool="bash")

    async def report(r):
      return None

    async def tool(name, args):
      return "ok"

    agent.stream, agent.report, agent.run_tool = stream, report, tool
    with mock.patch.multiple(serve, VERIFY=True, AUDITS=1):
      asyncio.run(agent.audit())
    self.assertEqual(len(streamed), serve.AUDIT_FAST_TURNS)
    self.assertIn(f"turns 1-{serve.AUDIT_FAST_PHASE_A}", streamed[0])

  def test_phase_a_asks_for_code_compliance_of_installed_items(self):
    import auditor
    self.assertIn("code compliance of what is installed or specified", auditor.SYSTEM)
    self.assertIn("## Project records", serve.CHECKLIST_SEED)


class PreviewCheckTest(unittest.TestCase):

  MODEL = "/app/files/output/model.ifc (100 bytes)\n" + CLEAN

  def test_a_model_save_without_an_image_read_asks_for_a_preview_once(self):
    session = E5Session([self.MODEL])
    agent = run(session, [reply("done"), reply(tool="bash"), reply("done"), reply(tool="bash"),
                          reply("Final summary.")], VISION_READ_FILE=True, EXIT_CHECKS=2)
    checks = [u for u in users(agent) if serve.EXIT_CHECK in u]
    self.assertEqual(sum(serve.PREVIEW_CHECK in c for c in checks), 1)

  def test_no_preview_check_without_vision_or_after_an_image_read(self):
    agent = run(E5Session([self.MODEL]), [reply("done"), reply(tool="bash"), reply("Final summary.")])
    self.assertFalse(any(serve.PREVIEW_CHECK in u for u in users(agent)))
    session = E5Session([self.MODEL])
    agent = serve.Agent(session)
    agent.model_turn, agent.image_turn = 3, 5
    self.assertFalse(agent.model_turn > agent.image_turn)


class Phase2Test(unittest.TestCase):

  TASK = "Select the option with the lowest life-cycle cost and save `output/submission.zip`."

  def test_objective_task_gets_one_optimization_pass_after_a_passing_snapshot(self):
    session = E5Session([CLEAN], instruction=self.TASK)
    agent = run(session, [reply("done"), reply(tool="bash"), reply("Answer 1."), reply(tool="bash"),
                          reply("Answer 2."), reply("Answer 3.")])
    self.assertEqual(sum(u == serve.PHASE2 for u in users(agent)), 1)
    self.assertTrue(any(c.startswith("rm -rf " + serve.BEST) for c in session.commands))
    self.assertTrue(agent.best_saved and agent.phase2_done)
    self.assertTrue(any(l.startswith("phase2 sent") for l in session.logs))

  def test_a_regression_after_phase2_restores_the_passing_copy(self):
    # the exit check's probe, Phase 2's re-check, then (E5.5.1) the restored copy's own probe
    session = E5Session([CLEAN, HARD, CLEAN], instruction=self.TASK)
    agent = run(session, [reply("done"), reply(tool="bash"), reply("Answer 1."), reply(tool="bash"),
                          reply("Answer 2."), reply("Answer 3.")])
    self.assertIn(serve.PHASE2_REGRESSED, users(agent))
    self.assertTrue(any(c.startswith("cd " + serve.BEST) for c in session.commands))
    self.assertTrue(any(l.startswith("phase2 regressed: restored=3") for l in session.logs))
    self.assertIn("phase2 restored copy: defects=0 hard=0", session.logs)

  def test_no_phase2_without_an_objective(self):
    agent = run(E5Session([CLEAN]), [reply("done"), reply(tool="bash"), reply("Final summary.")])
    self.assertNotIn(serve.PHASE2, users(agent))

  def test_finish_restores_the_passing_copy_when_hard_flags_appeared(self):
    session = E5Session([CLEAN])
    agent = serve.Agent(session)
    agent.messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
    agent.best_saved, agent.hard = True, 2

    async def complete(**_):
      return reply("summary")

    agent.complete = complete
    with mock.patch.multiple(serve, VERIFY=True):
      asyncio.run(agent.finish("Time is almost up."))
    self.assertTrue(any(c.startswith("cd " + serve.BEST) for c in session.commands))
    self.assertIn("rollback restored=3 hard=2", session.logs)


class ShellCommandTest(unittest.TestCase):
  """Runs the snapshot, restore and hash commands in a real bash, as the task container does."""

  def test_snapshot_restore_and_hash(self):
    with tempfile.TemporaryDirectory() as d:
      wd = os.path.join(d, "wd")
      os.makedirs(os.path.join(wd, "output"))
      os.makedirs(os.path.join(wd, "work"))
      deliverable = os.path.join(wd, "output", "a b.xlsx")
      with open(deliverable, "w") as fh:
        fh.write("v1")
      with open(os.path.join(wd, "work", "scratch.xlsx"), "w") as fh:
        fh.write("not a deliverable")

      class Bash(VerifySession):
        async def exec(self, command, timeout_sec=120):
          r = subprocess.run(["bash", "-c", command], capture_output=True, text=True, cwd=wd)
          return {"exit_code": r.returncode, "output": r.stdout + r.stderr}

      session = Bash()
      session.workdir = wd
      agent = serve.Agent(session)
      agent.start_epoch = 1
      digest = lambda: asyncio.run(session.exec(
          f"{agent.deliverable_find()} | sort -z | xargs -0 -r sha256sum | sha256sum"))["output"]
      with mock.patch.object(serve, "BEST", os.path.join(d, "best")):
        asyncio.run(agent.snapshot())
        self.assertTrue(agent.best_saved)
        self.assertIn("snapshot files=1 turn=0", session.logs)  # work/ is not a deliverable folder
        before = digest()
        with open(deliverable, "w") as fh:
          fh.write("broken")
        self.assertNotEqual(digest(), before)
        self.assertEqual(asyncio.run(agent.restore()), 1)
      with open(deliverable) as fh:
        self.assertEqual(fh.read(), "v1")

  def test_recon_lists_drawings(self):
    self.assertIn("## Drawings and images", serve.RECON_COMMAND)
    self.assertIn("-iname '*.png'", serve.RECON_COMMAND)


class ConvergenceTest(unittest.TestCase):

  def test_finalize_is_sent_once_after_unchanged_hashes(self):
    session = E5Session([CLEAN], hashes=["a"])
    script = [reply("done"), reply(tool="bash"), reply("Answer.")]
    agent = serve.Agent(session)
    agent.best_saved, agent.phase2_done = True, True
    tools = [reply(tool="bash")] * (serve.CONVERGE_TURNS + 3) + [reply("Final summary.")]
    replies = iter(tools)

    async def complete(**_):
      return next(replies)

    async def none():
      return ""

    async def tool(name, args):
      return "ok"

    agent.complete, agent.connect_mcp, agent.run_tool = complete, none, tool
    with mock.patch.multiple(serve, VERIFY=True, RECON=False, EXIT_CHECKS=0, AUDITS=0, PROBE_EVERY=1000):
      asyncio.run(agent.run())
    finals = [m["content"] for m in agent.messages if m["role"] == "tool" and serve.FINALIZE in m["content"]]
    self.assertEqual(len(finals), 1)
    self.assertTrue(any(l.startswith(f"finalize sent turn={serve.CONVERGE_TURNS + 1}") for l in session.logs))

  def test_a_changed_hash_or_open_gate_resets_the_count(self):
    session = E5Session([CLEAN], hashes=["a", "b"] * 20)
    agent = serve.Agent(session)
    agent.best_saved = agent.phase2_done = True
    with mock.patch.multiple(serve, VERIFY=True, AUDITS=0):
      results = [asyncio.run(agent.converged()) for _ in range(15)]
      self.assertFalse(any(results))
      agent.hard = 1
      self.assertFalse(asyncio.run(agent.converged()))
      self.assertEqual(agent.converge, ("", 0))


if __name__ == "__main__":
  unittest.main()


class SpendCapTest(unittest.TestCase):
  """SPEND_CAP_USD moves the deadline in once, so the run wraps up and finishes gracefully."""

  def test_cap_moves_deadline_once(self):
    import time
    import types
    session = VerifySession()
    session.deadline = time.monotonic() + 3600
    session.log = mock.AsyncMock()
    session.usage = mock.AsyncMock()
    agent = serve.Agent(session)
    usage = types.SimpleNamespace(prompt_tokens=1_000_000, completion_tokens=100_000, prompt_tokens_details=None)
    with mock.patch.multiple(serve, SPEND_CAP_USD=1.5, SPEND_PRICES=[0.6, 0.6, 3.0]):
      asyncio.run(agent.report(types.SimpleNamespace(usage=usage)))
      self.assertAlmostEqual(agent.spent, 0.9)
      self.assertGreater(session.deadline - time.monotonic(), 3000)
      asyncio.run(agent.report(types.SimpleNamespace(usage=usage)))
      left = session.deadline - time.monotonic()
      self.assertLess(left, serve.FINISH_MARGIN_SEC + 61)
      self.assertGreater(left, serve.FINISH_MARGIN_SEC)
      first = session.deadline
      asyncio.run(agent.report(types.SimpleNamespace(usage=usage)))
      self.assertEqual(session.deadline, first)
    session.log.assert_called_once()


class SchemaTextE52Test(unittest.TestCase):
  """E5.2: generic STEP and IFC schema rules a geometry kernel needs, as text (Gemma and Kimi Dec 11 models)."""

  def test_depth_dangling_reference_bad_values_and_required_slots(self):
    data = ("#1=IFCCARTESIANPOINT((0.,0.,1.5E-16));\n#2=IFCDIRECTION((0.,0.,1.));\n#3=IFCAXIS2PLACEMENT3D(#1,#2,#2);\n"
            "#4=IFCEXTRUDEDAREASOLID(#5,#3,#2,0.);\n#5=IFCRECTANGLEPROFILEDEF(.AREA.,$,$,4.,-1.);\n"
            "#6=IFCAXIS2PLACEMENT3D(#19,#20,#19);\n#7=IFCBUILDINGSTOREY('s',$,'S1',$,$,$,$,$,$0.000000.$);\n"
            "#8=IFCAXIS2PLACEMENT3D($,$,$);\n#9=IFCBUILDINGSTOREY('t',$,'S2',$,$,$,$,$,$);\n")
    syntax, typing, schema = load_probe().step_statements(HEAD + data + "ENDSEC;\n")
    self.assertEqual([s.split(":")[0] for s in syntax], ["reference #19 to no instance", "attribute value '$0.000000.$' is not a STEP value"])
    self.assertEqual(typing, [])  # 1.5E-16 is a real, not an integer coordinate
    self.assertEqual([s.split(":")[0] for s in schema], ["attribute 4 must be a length above 0",
                                                          "attribute 5 must be a length above 0", "required attribute 1 is $"])
    # a storey with 9 of 10 attributes is not flagged: rooted entities are left out (1.0 site models had such slips)

  def test_rules_follow_file_schema(self):
    data = "#1=IFCDIRECTION((0.,0.,1.));\n#2=IFCEXTRUDEDAREASOLID(#3,$,#1,3.);\n#3=IFCCIRCLEPROFILEDEF(.AREA.,$,$,2.);\n"
    p = load_probe()
    self.assertEqual(p.step_statements(HEAD + data + "ENDSEC;\n")[2], [])  # IFC4: Position is optional
    ifc2x3 = p.step_statements(HEAD.replace("'IFC4'", "'IFC2X3'") + data + "ENDSEC;\n")[2]
    self.assertEqual([s.split(":")[0] for s in ifc2x3], ["required attribute 2 is $", "required attribute 3 is $"])
    self.assertEqual(p.step_statements(HEAD.replace("'IFC4'", "'IFC4X3_ADD2'") + data + "ENDSEC;\n")[2], [])
    tagged = "#1=IFCCARTESIANPOINTLIST2D(((1.,2.),(3.,4.)),('a','b'));\n"  # IFC4 ADD2 TC1 adds a TagList
    self.assertEqual(p.step_statements(HEAD + tagged + "ENDSEC;\n"), ([], [], []))


def workbook(path, cells):
  os.makedirs(os.path.dirname(path), exist_ok=True)
  with zipfile.ZipFile(path, "w") as z:
    z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
               '<sheets><sheet name="A" sheetId="1"/></sheets></workbook>')
    z.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
               f'<sheetData><row r="1">{cells}</row></sheetData></worksheet>')


class FormulaGuardE52Test(unittest.TestCase):

  def test_rollback_never_replaces_live_formulas_with_values(self):
    with tempfile.TemporaryDirectory() as d:
      work, best = os.path.join(d, "work"), os.path.join(d, "best")
      live, values = '<c r="A1"><f>B1*2</f></c><c r="A2"><f>B2*2</f></c>', '<c r="A1"><v>4</v></c><c r="A2"><v>6</v></c>'
      workbook(f"{work}/study.xlsx", live)  # current: formulas, copy: values only -> kept
      workbook(f"{best}{work}/study.xlsx", values)
      workbook(f"{work}/flat.xlsx", values)  # current lost its formulas, copy has them -> restored
      workbook(f"{best}{work}/flat.xlsx", live)
      for root, book in ((work, live), (best + work, values)):  # an archive holding the workbook -> kept
        workbook(f"{root}/inner.xlsx", book)
        with zipfile.ZipFile(f"{root}/submission.zip", "w") as z:
          z.write(f"{root}/inner.xlsx", "study.xlsx")
        os.remove(f"{root}/inner.xlsx")
      with open(f"{work}/notes.csv", "w") as fh:
        fh.write("broken")
      with open(f"{best}{work}/notes.csv", "w") as fh:
        fh.write("passing")
      out = subprocess.run([sys.executable, "-"], input=serve.RESTORE, cwd=best, capture_output=True, text=True,
                           check=True).stdout.split()
      self.assertEqual(out, ["2", "2"])  # kept study.xlsx and submission.zip; restored flat.xlsx and notes.csv
      with zipfile.ZipFile(f"{work}/study.xlsx") as z:
        self.assertIn(b"<f>B1*2</f>", z.read("xl/worksheets/sheet1.xml"))
      with zipfile.ZipFile(f"{work}/flat.xlsx") as z:
        self.assertIn(b"<f>B1*2</f>", z.read("xl/worksheets/sheet1.xml"))
      with open(f"{work}/notes.csv") as fh:
        self.assertEqual(fh.read(), "passing")


class ChangedHardE52Test(unittest.TestCase):

  def test_a_changed_file_hard_flag_blocks_until_a_full_probe_clears_it(self):
    step = ("/app/files/m.ifc (10 bytes)\nfile_sanity_flags: 1 (IFC STEP statements that do not parse: 1)\n"
            "hard_flags: 1 (IFC STEP statements that do not parse: 1)")
    session = E5Session([step, CLEAN])
    agent = run(session, [reply(tool="bash"), reply(tool="bash"), reply("done"), reply(tool="bash"),
                          reply("Final summary.")], PROBE_EVERY=1)
    probes = [i for i, c in enumerate(session.commands) if c.startswith("python3 - ")]
    snaps = [i for i, c in enumerate(session.commands) if c.startswith("rm -rf " + serve.BEST)]
    head = lambda i: session.commands[i].split("<<")[0]  # the command line, not the script
    self.assertIn(" --changed ", head(probes[0]))  # the short probe finds the hard flag
    self.assertNotIn(" --changed ", head(probes[1]))  # while it stands, every file is measured
    self.assertGreater(snaps[0], probes[1])  # no snapshot while the hard flag stood
    tools = [m["content"] for m in agent.messages if m["role"] == "tool"]
    self.assertIn(serve.HARD_CHECK, tools[0])
    self.assertNotIn(serve.HARD_CHECK, tools[1])  # repaired: cleared by the full probe
    self.assertEqual(agent.hard, 0)
    check = next(i for i, l in enumerate(session.logs) if l.startswith("exit_check sent=1"))
    full = [l for l in session.logs[:check] if l.startswith("probe chars=")]
    self.assertTrue(full)  # the exit check still runs its own full probe
    sent = next(i for i, c in enumerate(session.commands) if i > probes[1] and c.startswith("python3 - "))
    self.assertNotIn(" --changed ", head(sent))


class PlacementE53Test(unittest.TestCase):
  BASE = ("#1=IFCCARTESIANPOINT((0.,0.,0.));\n#2=IFCAXIS2PLACEMENT3D(#1,$,$);\n#3=IFCLOCALPLACEMENT($,#2);\n"
          "#8=IFCDIRECTION((0.,1.));\n#7=IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#2,#8);\n"
          "#4=IFCBUILDING('g',$,'A',$,$,#3,$,$,$,$,$,$);\n")

  def test_a_product_placed_on_a_non_placement_breaks_the_schema(self):
    bad = "#5=IFCBUILDING('h',$,'B',$,$,#2,$,$,$,$,$,$);\n#6=IFCWALL('w',$,'W',$,$,#1,$,$,$);\n"
    syntax, typing, schema = load_probe().step_statements(HEAD + self.BASE + bad + "ENDSEC;\n")
    self.assertEqual((syntax, typing), ([], []))
    self.assertEqual(len(schema), 2)
    self.assertIn("attribute 6 (ObjectPlacement) is #2=IFCAXIS2PLACEMENT3D", schema[0])
    self.assertIn("#1=IFCCARTESIANPOINT", schema[1])

  def test_local_placements_and_non_products_pass_in_any_schema(self):
    # IfcGeometricRepresentationContext's 6th attribute (TrueNorth) is no placement and need not be one
    for schema in ("IFC4", "IFC2X3", "IFC4X3_ADD2"):
      head = HEAD.replace("'IFC4'", f"'{schema}'")
      self.assertEqual(load_probe().step_statements(head + self.BASE + "ENDSEC;\n")[2], [], schema)

  def test_unknown_schemas_still_get_the_placement_check(self):
    head = HEAD.replace("'IFC4'", "'IFC4X3_ADD2'")
    bad = "#5=IFCBUILDING('h',$,'B',$,$,#2,$,$,$,$,$,$);\n"
    self.assertEqual(len(load_probe().step_statements(head + self.BASE + bad + "ENDSEC;\n")[2]), 1)


class GateE53Test(unittest.TestCase):

  @staticmethod
  def flags(n):
    return f"file_sanity_flags: {n} (unticked checklist items: {n})\nhard_flags: 0"

  def test_soft_checks_continue_while_the_defect_count_falls(self):
    session = E5Session([self.flags(5), self.flags(4), self.flags(3), self.flags(2)])
    agent = run(session, [reply("done"), reply(tool="bash"), reply("a2"), reply(tool="bash"), reply("a3"),
                          reply(tool="bash"), reply("a4"), reply(tool="bash"), reply("Final summary.")])
    checks = [u for u in users(agent) if serve.EXIT_CHECK in u]
    self.assertEqual(len(checks), 1 + serve.SOFT_CHECKS)
    self.assertTrue(all(c.startswith(serve.DEFECT_CHECK) for c in checks[1:]))
    self.assertEqual((agent.soft_checks, agent.soft_last), (3, 2))

  def test_a_stuck_defect_count_gets_one_soft_check(self):
    session = E5Session([self.flags(5)])
    agent = run(session, [reply("done"), reply(tool="bash"), reply("a2"), reply(tool="bash"),
                          reply("Final summary.")])
    self.assertEqual(len([u for u in users(agent) if serve.EXIT_CHECK in u]), 2)

  def test_no_soft_checks_without_exit_checks_or_with_hard_flags(self):
    agent = serve.Agent(VerifySession())
    agent.defects, agent.exit_checks = 4, 0
    with mock.patch.multiple(serve, VERIFY=True, EXIT_CHECKS=0):
      self.assertFalse(agent.soft_recheck_due())
    agent.exit_checks = 3
    with mock.patch.multiple(serve, VERIFY=True, EXIT_CHECKS=3):
      self.assertTrue(agent.soft_recheck_due())
      agent.hard = 1
      self.assertFalse(agent.soft_recheck_due())

  def test_the_audit_runs_with_soft_defects_open_but_not_with_hard_flags(self):
    agent = serve.Agent(VerifySession())
    with mock.patch.multiple(serve, VERIFY=True, AUDITS=1):
      agent.defects, agent.hard = 57, 0
      self.assertTrue(agent.audit_due())
      agent.hard = 1
      self.assertFalse(agent.audit_due())

  def test_a_changed_probe_logs_the_hard_flag_it_sets(self):
    step = ("/app/files/m.ifc (10 bytes)\nfile_sanity_flags: 46 (IFC geometry with wrong STEP types: 46)\n"
            "hard_flags: 46 (IFC geometry with wrong STEP types: 46)")
    session = E5Session([step, CLEAN])
    run(session, [reply(tool="bash"), reply(tool="bash"), reply("done"), reply(tool="bash"),
                  reply("Final summary.")], PROBE_EVERY=1)
    self.assertEqual(next(l for l in session.logs if l.startswith("probe chars=")).split()[-1], "hard=46")


class NudgeSession(VerifySession):
  def __init__(self, found=""):
    super().__init__()
    self.found = found

  async def exec(self, command, timeout_sec=120):
    if "-maxdepth 0 -type f -size +0" in command:
      self.commands.append(command)
      return {"exit_code": 0, "output": self.found}
    return await super().exec(command, timeout_sec)


class MissingNudgeE53Test(unittest.TestCase):

  def agent(self, found="", total=6 * 3600):
    agent = serve.Agent(NudgeSession(found))
    agent.required, agent.total_left = ["output/submission.zip"], total
    return agent

  def nudge(self, agent, minutes):
    with mock.patch.multiple(serve, VERIFY=True):
      return asyncio.run(agent.missing_nudge(minutes * 60))

  def test_once_at_180_and_once_at_60_minutes_left_while_nothing_exists(self):
    agent = self.agent()
    self.assertEqual(self.nudge(agent, 200), "")
    self.assertIn("179 minutes are left", self.nudge(agent, 179))
    self.assertEqual(self.nudge(agent, 170), "")
    self.assertIn("output/submission.zip", self.nudge(agent, 59))
    self.assertEqual(self.nudge(agent, 30), "")
    self.assertEqual(len(agent.session.commands), 2)  # one existence check per mark
    self.assertIn("missing deliverable nudge left=179m turn=0", agent.session.logs)

  def test_nothing_when_a_required_deliverable_exists(self):
    agent = self.agent(found="found\n")
    self.assertEqual(self.nudge(agent, 179), "")
    self.assertEqual(self.nudge(agent, 59), "")

  def test_a_short_run_skips_marks_it_started_below(self):
    agent = self.agent(total=2 * 3600)
    self.assertEqual(self.nudge(agent, 119), "")
    self.assertEqual(agent.session.commands, [])
    self.assertIn("59 minutes are left", self.nudge(agent, 59))

  def test_the_loop_appends_the_nudge_to_the_tool_result(self):
    session = E5Session([CLEAN], instruction="Save `/app/files/output/submission.zip`.")
    session.left = 6 * 3600  # the run starts with 6 h, then 170 minutes are left
    agent = run(session, [reply(tool="bash"), reply(tool="bash"), reply("Final summary.")], left_after=170 * 60,
                EXIT_CHECKS=0)
    tools = [m["content"] for m in agent.messages if m["role"] == "tool"]
    self.assertIn("None of the required deliverables exists yet", tools[0])
    self.assertNotIn("None of the required deliverables exists yet", tools[1])
