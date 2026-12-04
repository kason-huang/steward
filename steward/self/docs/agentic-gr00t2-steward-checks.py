"""Read-only, bounded checks for the Agentic GR00T 2 comparison report."""
import ast
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from steward.authoring.service import toy_assembly_goal
from steward.world.goals import evaluate
from steward.ego.hole_registration import register_hole_template
from steward.scene.fasteners import FastenConfig

root = Path(__file__).resolve().parents[2]
runtime = root / 'steward/src/steward/ego/runtime.py'
tree = ast.parse(runtime.read_text())
owner = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'EgoRuntime')
methods = [n for n in owner.body if isinstance(n, ast.FunctionDef)
           and n.name in ('receipt', 'run', '_consume_receipt')]
module = ast.Module(body=[ast.ClassDef(name='ReceiptProbe', bases=[], keywords=[],
                                    body=methods, decorator_list=[])], type_ignores=[])
ast.fix_missing_locations(module)
namespace = {}
exec(compile(module, str(runtime), 'exec'), namespace)
probe = namespace['ReceiptProbe']()
probe.receipts = {'r': dict(id='r', skill='navigate', params={}, plan={}, expiresAt=100,
                           feasible=True, risk=.02, maxRisk=.35)}
probe._generation = 1
probe._receipt_generation = {'r': 1}
probe.estimator = SimpleNamespace(stamp=1)
probe.config = SimpleNamespace(max_risk=.35)
calls = []
def start(skill, receipt):
    calls.append(receipt['id'])
    return SimpleNamespace(to_dict=lambda: dict(id=f'job-{len(calls)}'))
probe.executor = SimpleNamespace(start=start)
probe._check_control = lambda owner: None
probe._log = lambda *args: None
probe.run('r')
try:
    probe.run('r')
    repeat_accepted = True
except PermissionError:
    repeat_accepted = False
probe._receipt_generation['r'] = 0
try:
    probe.run('r')
    cross_session_rejected = False
except PermissionError:
    cross_session_rejected = True

goal = toy_assembly_goal()
positions = {
    'w:plane-fuselage': [0.,0.,1.], 'w:plane-wing': [.02,0.,1.],
    'w:plane-gear': [0.,0.,1.], 'w:car-body': [1.,0.,1.],
    'w:car-wheel-fl': [1.05,.06,1.], 'w:car-wheel-fr': [1.05,-.06,1.],
    'w:car-wheel-rl': [.95,.06,1.], 'w:car-wheel-rr': [.95,-.06,1.],
}
arrangement = evaluate(goal, lambda eid: dict(p=positions[eid], q=[1.,0.,0.,0.]))
holes = [dict(id='h', p=[.02,.03,.01])]
registered, info = register_hole_template(holes, dict(sizeXYM=[.1,.2], centerXYM=[0.,0.]), [.1,.2,.03])
files = [
    'steward/src/steward/ego/runtime.py', 'steward/src/steward/ego/esim.py',
    'steward/src/steward/ego/assemble.py', 'steward/src/steward/ego/fasten.py',
    'steward/src/steward/ego/hole_registration.py',
    'steward/src/steward/authoring/service.py', 'steward/src/steward/world/goals.py',
    'steward/src/steward/world/fastening.py',
    'steward/dsh/packages/dsh-tool-ego/src/index.ts',
    'steward/dsh/packages/dsh-ego-reflection/src/index.ts',
    'steward/dsh/packages/dsh-tool-ego-capabilities/src/index.ts',
    'steward/dsh/packages/dsh-bundle-ego/cordis.patch.yml',
]
result = {
    'checked_on': '2026-11-15', 'scope': 'Read-only source/method checks; no real robot or live LLM',
    'receipt_method_probe': dict(repeat_accepted=repeat_accepted,
        stored_used=probe.receipts['r'].get('used', False), executor_calls=len(calls),
        cross_session_rejected=cross_session_rejected,
        limitation='Actual methods extracted by AST; actuation, control ownership and logging stubbed'),
    'assembly_goal_probe': {k: arrangement[k] for k in ('satisfied','total','largestGroup','entities','complete')},
    'assembly_goal_screws': [eid for eid in goal['entities'] if 'screw' in eid],
    'registration_probe': dict(status=info['status'], directed_yaw_observed=info['directedYawObserved'],
        alternative_frames=len(registered[0]['positionsByRegistration'])),
    'world_fasten_default_empty_env': FastenConfig.from_env({}).mode,
    'source_sha256': {name: hashlib.sha256((root/name).read_bytes()).hexdigest() for name in files},
}
output = root/'self/docs/agentic-gr00t2-steward-evidence.json'
output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
print(json.dumps({k:v for k,v in result.items() if k != 'source_sha256'}, ensure_ascii=False, indent=2))
