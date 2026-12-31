"""Mutation check of the verification harness: seeded faults in the contracts must be detected by the test suites."""
import json, os, shutil, subprocess, sys
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); W="/tmp/strive_mut"
V,G="contracts/SupportFundVault.sol","contracts/InterventionRegistry.sol"
M=[("skip budget check",V,'if (p.committed + amt > p.budget) revert NotEligible("budget");',''),
("skip student cap",V,'if (receivedBy[programmeId][pseudoId] + amt > p.perStudentCap) revert NotEligible("student cap");',''),
("cool-down off",V,'if (last != 0 && block.timestamp < last + p.cooldown) revert NotEligible("cooldown");',''),
("risk threshold strict",V,'risk.riskBandBps < p.minRiskBps','risk.riskBandBps <= p.minRiskBps'),
("Merkle proof ignored",V,'if (!MerkleProof.verifyCalldata(c.proof, root, leaf)) revert NotEligible("risk proof");',''),
("snapshot age ignored",V,'if (block.timestamp > anchoredAt + maxSnapshotAge) revert NotEligible("stale snapshot");',''),
("attester role ignored",V,'|| !hasRole(ATTESTER_ROLE, signer)',''),
("duplicate vote allowed",V,'require(!approvedBy[requestId][msg.sender], "already approved");',''),
("revoked votes counted",V,'if (hasRole(APPROVER_ROLE, a[i])) ++n;','++n;'),
("one approval too few",V,'if (n >= programmes[r.programmeId].approvalsRequired)','if (n + 1 >= programmes[r.programmeId].approvalsRequired)'),
("reject keeps budget",V,'programmes[r.programmeId].committed -= r.amount;',''),
("reject keeps cap",V,'receivedBy[r.programmeId][r.pseudoId] -= r.amount;',''),
("reject keeps cool-down",V,'if (lastAwardAt[r.programmeId][r.pseudoId] == r.createdAt) lastAwardAt[r.programmeId][r.pseudoId] = r.previousAwardAt;',''),
("reject after payment",V,'''        Request storage r = requests[requestId];
        require(r.state == ReqState.Pending, "not pending");
        r.state = ReqState.Rejected;''','''        Request storage r = requests[requestId];
        r.state = ReqState.Rejected;'''),
("payee read at payment",V,'token.safeTransfer(r.wallet, r.amount);','token.safeTransfer(students[r.pseudoId].wallet, r.amount);'),
("agent may approve",V,'require(!hasRole(AGENT_ROLE, msg.sender), "agent cannot approve");',''),
("budget below committed",V,'require(budget >= s.committed, "budget below committed");',''),
("pause ignored by approve",V,'external onlyRole(APPROVER_ROLE) whenNotPaused nonReentrant','external onlyRole(APPROVER_ROLE) nonReentrant'),
("closed case reopened",G,'require(it.status != Status.Completed && it.status != Status.Declined, "closed");',''),
("backward transition",G,'require(status > it.status || (it.status == Status.Escalated && status != Status.Planned && status != Status.Escalated), "invalid transition");','require(status != Status.Planned, "invalid transition");')]
shutil.rmtree(W,ignore_errors=True); shutil.copytree(ROOT,W,ignore=shutil.ignore_patterns("node_modules","artifacts","cache")); os.symlink(ROOT+"/node_modules",W+"/node_modules")
orig={f:open(f"{W}/{f}").read() for f in (V,G)}; res=[]
def run(t):
    p=subprocess.run(["npx","hardhat","test",f"test/{t}"],cwd=W,capture_output=True,text=True,env={**os.environ,"SEQS":"10","OPS":"150","DEPTH":"2"}); assert "Compil" not in p.stderr or "Error HH600" not in p.stderr,p.stderr[:600]; return p.returncode!=0
for n,f,a,b in M:
    assert orig[f].count(a)==1,(n,orig[f].count(a)); open(f"{W}/{f}","w").write(orig[f].replace(a,b)); r={"mutant":n,"unit":run("security.test.js"),"model":run("stateful.test.js")}; open(f"{W}/{f}","w").write(orig[f]); res.append(r); print(r,flush=True)
json.dump({"n":len(res),"killed_unit":sum(r["unit"] for r in res),"killed_model":sum(r["model"] for r in res),"killed_any":sum(r["unit"] or r["model"] for r in res),"mutants":res},open(ROOT+"/../results/rev_mutants.json","w"),indent=1)
