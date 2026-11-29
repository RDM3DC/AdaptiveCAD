"""Portable integration fixture: a fake local archive CLI, real Git and Node."""
import hashlib
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "research_context", Path(__file__).resolve().parents[1] / "tools" / "research_context.py")
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)

# Deliberately tiny fixture backend, not a reimplementation or test of ranking.
BACKEND = r"""
const fs=require('node:fs'), crypto=require('node:crypto');
const {execFileSync}=require('node:child_process');
let args=process.argv.slice(2);
if(args[0]==='query') {args.shift();args.splice(2,1);}
const [revision,method,input,output]=args;
const questions=JSON.parse(fs.readFileSync(input,'utf8')).questions;
const raw=execFileSync('git',['show',revision+':fixture.md']);
const body=raw.toString('utf8');
const digest=crypto.createHash('sha256').update(raw).digest('hex');
const results=questions.map(q=>{
  const sources=q.query==='empty'?[]:[{path:'fixture.md',sha256:digest,
    startOffset:0,endOffset:body.length,body:q.query==='bad'?'wrong':body,
    observer:'baseline',observerRank:1,queryTermOverlap:1}];
  const packet={version:1,revision,offsetUnit:'UTF-16',sources};
  return {id:q.id,bytes:Buffer.byteLength(JSON.stringify(packet)),packet};
});
fs.writeFileSync(output,JSON.stringify({version:1,revision,method,limit:12,
  budgetBytes:16384,results,queryMilliseconds:0}),{flag:'wx',mode:0o600});
"""
HISTORY = r"""
const {execFileSync}=require('node:child_process');
exports.gitAt=repo=>args=>execFileSync('git',['-C',repo,...args],{encoding:'utf8'});
exports.history=(git,base,tip)=>{
  if(base!==tip) throw Error('fixture permits base only');
  if(git(['rev-parse','HEAD']).trim()!==tip) throw Error('wrong pin');
};
"""


class ResearchContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.cad, self.archive, self.private = [root / p for p in ("cad", "archive", "private")]
        for p in (self.cad, self.archive, self.private):
            p.mkdir()
        for repo in (self.cad, self.archive):
            self.git(repo, "init", "-q")
            self.git(repo, "config", "user.name", "Fixture")
            self.git(repo, "config", "user.email", "fixture@example.invalid")
            self.git(repo, "config", "core.autocrlf", "false")
        (self.cad / "cad.txt").write_bytes(b"cad fixture")
        self.cad_rev = self.commit(self.cad)
        modules = self.archive / "research_memory"
        modules.mkdir()
        for name in M.MODULES:
            text = BACKEND if name in ("agent_query.cjs", "agent_index.cjs") else (
                HISTORY if name == "team_sync.cjs" else "// fixture\n")
            (modules / name).write_bytes(text.encode())
        self.raw = "\ufefffixture: amber 🚀 turbine\r\n".encode()
        (self.archive / "fixture.md").write_bytes(self.raw)
        self.archive_rev = self.commit(self.archive)
        self.request = self.private / "request.json"
        self.output = self.private / "output.json"
        self.index = self.private / "fixture.idx"
        self.index.write_bytes(b"fake cache")
        self.write_request("find turbine", "empty")

    def git(self, repo, *args):
        return subprocess.check_output(
            ["git", "-C", str(repo), *args], stderr=subprocess.DEVNULL).decode().strip()

    def commit(self, repo):
        self.git(repo, "add", ".")
        self.git(repo, "commit", "-qm", "fixture")
        return self.git(repo, "rev-parse", "HEAD")

    def write_request(self, *queries):
        self.request.write_text(json.dumps({"version": 1, "questions": [
            {"id": "q" + str(i), "query": q} for i, q in enumerate(queries)]}), encoding="utf8")

    def run_adapter(self, **changes):
        args = dict(cad=self.cad, archive=self.archive,
                    cad_revision=self.cad_rev, archive_revision=self.archive_rev,
                    method="associative", request=self.request, output=self.output,
                    release=self.archive_rev)
        args.update(changes)
        return M.run_context(**args)

    def test_cold_verified_source_and_empty_result(self):
        result = self.run_adapter()
        self.assertEqual(result["queries"], 2)
        self.assertEqual(result["uniqueSources"], 1)
        self.assertEqual(result["cadRevision"], self.cad_rev)
        self.assertEqual(result["archiveRevision"], self.archive_rev)
        self.assertEqual(result["outputSHA256"], hashlib.sha256(self.output.read_bytes()).hexdigest())
        self.assertFalse(result["cached"])
        self.assertEqual(json.loads(self.output.read_bytes())["results"][0]["packet"]["sources"][0]["body"], self.raw.decode())

    def test_cached_explicit_method_and_no_overwrite(self):
        result = self.run_adapter(index=self.index, method="observer")
        self.assertTrue(result["cached"])
        self.assertEqual(result["method"], "observer")
        with self.assertRaises(M.MemoryError):
            self.run_adapter()

    def test_revision_and_dirty_module_rejection(self):
        with self.assertRaises(M.MemoryError):
            self.run_adapter(cad_revision="0" * 40)
        with self.assertRaises(M.MemoryError):
            self.run_adapter(archive_revision="0" * 40)
        (self.archive / "research_memory" / "agent_session.cjs").write_bytes(b"// dirty")
        with self.assertRaises(M.MemoryError):
            self.run_adapter()
        self.assertFalse(self.output.exists())

    def test_private_paths_and_invalid_request(self):
        with self.assertRaises(M.MemoryError):
            self.run_adapter(output=self.cad / "packet.json")
        self.request.write_text('{"version":1,"questions":[{"id":"x","query":"x","answer":"x"}]}')
        with self.assertRaises(M.MemoryError):
            self.run_adapter()
        self.assertFalse(self.output.exists())

    def test_exact_witness_rejection(self):
        self.write_request("bad")
        with self.assertRaisesRegex(M.MemoryError, "evidence hash or exact span"):
            self.run_adapter()

    def test_source_decoding(self):
        for enc in ("utf-16-le", "utf-16-be", "utf-8"):
            self.assertEqual(M.decode_source("\ufeffa🚀".encode(enc)), "\ufeffa🚀")
        with self.assertRaises(M.MemoryError):
            M.decode_source(b"\xff\xfe\x00\x00")


if __name__ == "__main__":
    unittest.main()
