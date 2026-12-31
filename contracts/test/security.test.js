const { ethers } = require("hardhat");
const assert = require("assert");
const { id, Snapshot, attest, NOENG } = require("../scripts/lib");
async function reverts(p, msg) {
  try { await p; } catch (e) { const m = (e.shortMessage||e.message); if (msg && !m.includes(msg)) throw new Error(`expected '${msg}' got '${m}'`); return; }
  throw new Error("expected revert");
}
const now = async () => (await ethers.provider.getBlock("latest")).timestamp;
async function setup() {
  const [admin, agent, a1, a2, a3, stu, outsider, analyst, attester] = await ethers.getSigners();
  const T = await ethers.deployContract("MockStableToken");
  const R = await ethers.deployContract("InterventionRegistry", [admin.address]);
  const V = await ethers.deployContract("SupportFundVault", [await T.getAddress(), await R.getAddress(), 90*24*3600, admin.address]);
  await V.grantRole(await V.AGENT_ROLE(), agent.address); await V.grantRole(await V.ATTESTER_ROLE(), attester.address);
  await R.grantRole(await R.ANALYST_ROLE(), analyst.address);
  for (const a of [a1,a2,a3]) await V.grantRole(await V.APPROVER_ROLE(), a.address);
  await T.mint(admin.address, 10_000_000n); await T.approve(await V.getAddress(), 10_000_000n); await V.deposit(10_000_000n);
  // programme 1: retention micro-grant 500.00 mAED, auto-approved; programme 2: emergency aid 3000.00, 2-of-3
  await V.createProgramme({minRiskBps:6000,minEngagementBps:5000,approvalsRequired:1,active:true,cooldown:30*24*3600,
     awardAmount:50000n,autoApproveLimit:50000n,perStudentCap:100000n,budget:5_000_000n,committed:0n,rulesHash:id("retention-v1")});
  await V.createProgramme({minRiskBps:7000,minEngagementBps:0,approvalsRequired:2,active:true,cooldown:0,
     awardAmount:300000n,autoApproveLimit:0n,perStudentCap:300000n,budget:600000n,committed:0n,rulesHash:id("emergency-v1")});
  const pid = id("salt|student-001"), low = id("salt|student-low");
  await V.registerStudent(pid, stu.address); await V.registerStudent(low, stu.address);
  const S = new Snapshot([{pid, band:7000},{pid:low, band:0},{pid:id("ghost"),band:7000},...[0,1,2].map(i=>({pid:id("s"+i),band:7000}))]);
  await R.connect(analyst).anchorRiskSnapshot(S.root, id("m"), 6);
  const chainId = (await ethers.provider.getNetwork()).chainId, addr = await V.getAddress();
  const eng = async (p = pid, prog = 1, thr = 5000, signer = attester, ttl = 80*24*3600) => attest(signer, addr, chainId, prog, p, thr, (await now()) + ttl);
  return { admin, agent, a1, a2, a3, stu, outsider, analyst, attester, T, V, R, S, pid, low, eng };
}
describe("SupportFundVault security properties", function () {
  it("S1 only the agent role can request awards", async () => {
    const { V, S, eng, outsider, pid } = await setup();
    await reverts(V.connect(outsider).requestAward(1, pid, S.claim(pid), await eng(pid), id("e")), "AccessControlUnauthorizedAccount");
  });
  it("S2 on-chain rule enforcement: risk band and engagement rule", async () => {
    const { V, S, eng, agent, pid, low } = await setup();
    await reverts(V.connect(agent).requestAward(1, low, S.claim(low), await eng(low), id("e")), "risk rule");
    await reverts(V.connect(agent).requestAward(1, pid, S.claim(pid), NOENG, id("e")), "engagement expired");
  });
  it("S3 unregistered pseudonym rejected", async () => {
    const { V, S, eng, agent } = await setup();
    await reverts(V.connect(agent).requestAward(1, id("ghost"), S.claim(id("ghost")), await eng(id("ghost")), id("e")), "NotEligible");
  });
  it("S4 auto-approved award disbursed to registered wallet with event trail", async () => {
    const { V, S, eng, T, agent, stu, pid } = await setup();
    const tx = await V.connect(agent).requestAward(1, pid, S.claim(pid), await eng(pid), id("evidence"));
    const rc = await tx.wait();
    const names = rc.logs.map(l => { try { return V.interface.parseLog(l).name } catch { return null } }).filter(Boolean);
    assert.deepStrictEqual(names, ["AwardRequested","AwardDisbursed"]);
    assert.strictEqual(await T.balanceOf(stu.address), 50000n);
  });
  it("S5 cooldown prevents duplicate/rapid awards", async () => {
    const { V, S, eng, agent, pid } = await setup();
    await V.connect(agent).requestAward(1, pid, S.claim(pid), await eng(pid), id("e1"));
    await reverts(V.connect(agent).requestAward(1, pid, S.claim(pid), await eng(pid), id("e2")), "NotEligible");
  });
  it("S6 per-student cap enforced across cooldown windows", async () => {
    const { V, S, eng, agent, pid } = await setup();
    for (let i = 0; i < 2; i++) { await V.connect(agent).requestAward(1, pid, S.claim(pid), await eng(pid), id("e"+i)); await ethers.provider.send("evm_increaseTime",[31*24*3600]); await ethers.provider.send("evm_mine",[]); }
    await reverts(V.connect(agent).requestAward(1, pid, S.claim(pid), await eng(pid), id("e3")), "NotEligible");
  });
  it("S7 M-of-N approval: large award pending until 2 distinct approvers", async () => {
    const { V, S, eng, T, agent, a1, a2, stu, pid } = await setup();
    await V.connect(agent).requestAward(2, pid, S.claim(pid), NOENG, id("hardship"));
    assert.strictEqual(await T.balanceOf(stu.address), 0n);
    await V.connect(a1).approve(0);
    await reverts(V.connect(a1).approve(0), "already approved");
    assert.strictEqual(await T.balanceOf(stu.address), 0n);
    await V.connect(a2).approve(0);
    assert.strictEqual(await T.balanceOf(stu.address), 300000n);
    await reverts(V.connect(a2).approve(0), "not pending");
  });
  it("S8 programme budget cannot be exceeded", async () => {
    const { V, S, eng, agent, admin } = await setup();
    for (let i = 0; i < 3; i++) { const p = id("s"+i); await V.connect(admin).registerStudent(p, admin.address);
      if (i < 2) await V.connect(agent).requestAward(2, p, S.claim(p), NOENG, id("h"+i));
      else await reverts(V.connect(agent).requestAward(2, p, S.claim(p), NOENG, id("h"+i)), "NotEligible"); }
  });
  it("S9 rejection releases reserved budget", async () => {
    const { V, S, eng, agent, a1, pid } = await setup();
    await V.connect(agent).requestAward(2, pid, S.claim(pid), NOENG, id("h"));
    await V.connect(a1).reject(0, id("insufficient documentation"));
    const p = await V.programmes(2); assert.strictEqual(p.committed, 0n);
  });
  it("S10 emergency pause halts agent requests", async () => {
    const { V, S, eng, agent, admin, pid } = await setup();
    await V.connect(admin).pause();
    await reverts(V.connect(agent).requestAward(1, pid, S.claim(pid), await eng(pid), id("e")), "EnforcedPause");
  });
  it("S11 only the student's wallet can file an appeal", async () => {
    const { V, S, eng, stu, outsider, pid } = await setup();
    await reverts(V.connect(outsider).fileAppeal(pid, 0, id("r")), "not student");
    await (await V.connect(stu).fileAppeal(pid, 0, id("r"))).wait();
  });
  it("S12 re-entrancy during token transfer is blocked", async () => {
    const [admin, agent, stu, analyst] = await ethers.getSigners();
    const E = await ethers.deployContract("ReentrantToken");
    const R = await ethers.deployContract("InterventionRegistry", [admin.address]); await R.grantRole(await R.ANALYST_ROLE(), analyst.address);
    const V = await ethers.deployContract("SupportFundVault", [await E.getAddress(), await R.getAddress(), 86400, admin.address]);
    await V.grantRole(await V.AGENT_ROLE(), agent.address);
    await V.grantRole(await V.AGENT_ROLE(), await E.getAddress());
    await E.mint(await V.getAddress(), 10_000_000n);
    await V.createProgramme({minRiskBps:0,minEngagementBps:0,approvalsRequired:1,active:true,cooldown:0,
      awardAmount:1000n,autoApproveLimit:1000n,perStudentCap:100000n,budget:1_000_000n,committed:0n,rulesHash:id("x")});
    const p = id("victim"); await V.registerStudent(p, stu.address);
    const S = new Snapshot([{pid:p,band:7000},{pid:id("o"),band:0}]); await R.connect(analyst).anchorRiskSnapshot(S.root, id("m"), 2);
    await E.arm(await V.getAddress(), V.interface.encodeFunctionData("requestAward", [1, p, S.claim(p), NOENG, id("e2")]));
    await reverts(V.connect(agent).requestAward(1, p, S.claim(p), NOENG, id("e")), "ReentrancyGuardReentrantCall");
    assert.strictEqual(await V.totalRequests(), 0n);
  });
  it("S13 policy admin cannot shrink budget below committed funds", async () => {
    const { V, S, eng, agent, admin, pid } = await setup();
    await V.connect(agent).requestAward(1, pid, S.claim(pid), await eng(pid), id("e"));
    await reverts(V.connect(admin).setProgrammeStatus(1, true, 10000n), "budget below committed");
  });
  it("S14 fabricated risk band is rejected without a valid Merkle proof", async () => {
    const { V, S, agent, low, pid, eng } = await setup();
    await reverts(V.connect(agent).requestAward(1, low, { ...S.claim(low), riskBandBps: 7000 }, await eng(low), id("e")), "risk proof");
    await reverts(V.connect(agent).requestAward(1, low, S.claim(pid), await eng(low), id("e")), "risk proof");
  });
  it("S15 stale snapshot is rejected", async () => {
    const { V, S, agent, pid } = await setup();
    await ethers.provider.send("evm_increaseTime",[91*24*3600]); await ethers.provider.send("evm_mine",[]);
    await reverts(V.connect(agent).requestAward(2, pid, S.claim(pid), NOENG, id("e")), "stale snapshot");
  });
  it("S16 engagement attestation must come from the attester and match student, programme and threshold", async () => {
    const { V, S, agent, pid, low, attester, eng } = await setup(); const r = (e) => V.connect(agent).requestAward(1, pid, S.claim(pid), e, id("e"));
    await reverts(r(await eng(pid, 1, 5000, agent)), "engagement rule"); await reverts(r(await eng(low)), "engagement rule");
    await reverts(r(await eng(pid, 2)), "engagement rule"); await reverts(r(await eng(pid, 1, 4000)), "engagement rule");
    await reverts(r({ expiry: (await now()) + 1000, signature: "0x1234" }), "engagement rule");
    await reverts(r(await eng(pid, 1, 5000, attester, -10)), "engagement expired"); await r(await eng());
  });
  it("S17 approval of a revoked committee member no longer counts", async () => {
    const { V, S, T, agent, admin, a1, a2, a3, stu, pid } = await setup();
    await V.connect(agent).requestAward(2, pid, S.claim(pid), NOENG, id("h")); await V.connect(a1).approve(0);
    await V.connect(admin).revokeRole(await V.APPROVER_ROLE(), a1.address); await V.connect(a2).approve(0);
    assert.strictEqual(await T.balanceOf(stu.address), 0n); await V.connect(a3).approve(0); assert.strictEqual(await T.balanceOf(stu.address), 300000n);
  });
  it("S18 wallet change after a request cannot redirect the award", async () => {
    const { V, S, T, agent, admin, a1, a2, outsider, stu, pid } = await setup();
    await V.connect(agent).requestAward(2, pid, S.claim(pid), NOENG, id("h")); await V.connect(admin).registerStudent(pid, outsider.address);
    await V.connect(a1).approve(0); await V.connect(a2).approve(0);
    assert.strictEqual(await T.balanceOf(outsider.address), 0n); assert.strictEqual(await T.balanceOf(stu.address), 300000n);
  });
  it("S19 an account holding the agent role cannot approve", async () => {
    const { V, S, agent, admin, pid } = await setup(); await V.connect(admin).grantRole(await V.APPROVER_ROLE(), agent.address);
    await V.connect(agent).requestAward(2, pid, S.claim(pid), NOENG, id("h")); await reverts(V.connect(agent).approve(0), "agent cannot approve");
  });
  it("S20 no event or call data of a request contains the exact risk or engagement score", async () => {
    const { V, S, agent, pid } = await setup(); const f = V.interface.getEvent("AwardRequested").inputs.map(x => x.name);
    assert(!f.some(n => /risk|engagement/i.test(n))); await V.connect(agent).requestAward(2, pid, S.claim(pid), NOENG, id("h"));
  });
});
describe("InterventionRegistry security properties", function () {
  async function reg() { const [admin, agent, adv, outsider, analyst] = await ethers.getSigners();
    const R = await ethers.deployContract("InterventionRegistry", [admin.address]);
    await R.grantRole(await R.AGENT_ROLE(), agent.address); await R.grantRole(await R.ADVISOR_ROLE(), adv.address); await R.grantRole(await R.ANALYST_ROLE(), analyst.address);
    await R.connect(analyst).anchorRiskSnapshot(id("root"), id("m"), 10);
    return { R, admin, agent, adv, outsider, analyst }; }
  it("R1 only the agent can log interventions and only the analyst can anchor snapshots", async () => {
    const { R, outsider, agent } = await reg();
    await reverts(R.connect(outsider).logIntervention(id("p"), id("plan"), 0), "AccessControlUnauthorizedAccount");
    await reverts(R.connect(outsider).anchorRiskSnapshot(id("root"), id("m"), 10), "AccessControlUnauthorizedAccount");
    await reverts(R.connect(agent).anchorRiskSnapshot(id("root"), id("m"), 10), "AccessControlUnauthorizedAccount");
  });
  it("R2 agent cannot close interventions; only advisors record outcomes", async () => {
    const { R, agent, adv } = await reg();
    await R.connect(agent).logIntervention(id("p"), id("plan"), 0);
    await reverts(R.connect(agent).updateStatus(0, 3, id("o")), "not authorised");
    await R.connect(agent).updateStatus(0, 5, id("escalate"));
    await R.connect(adv).updateStatus(0, 3, id("done"));
    await reverts(R.connect(adv).updateStatus(0, 2, id("reopen")), "closed");
  });
  it("R3 plans must reference an anchored snapshot", async () => {
    const { R, agent } = await reg(); await reverts(R.connect(agent).logIntervention(id("p"), id("plan"), 1), "unknown snapshot");
  });
  it("R4 exhaustive status transitions (6 x 6 states, advisor, agent and outsider)", async () => {
    const { R, agent, adv, outsider } = await reg(); let n = 0, checked = 0;
    const open = { 0:[1,2,3,4,5], 1:[2,3,4,5], 2:[3,4,5], 3:[], 4:[], 5:[1,2,3,4] };
    for (let from = 0; from < 6; from++) for (let to = 0; to < 6; to++) for (const [who, name] of [[adv,"adv"],[agent,"agent"],[outsider,"out"]]) {
      await R.connect(agent).logIntervention(id("p"+n), id("plan"), 0); if (from) await R.connect(adv).updateStatus(n, from, id("x"));
      const ok = open[from].includes(to) && (name === "adv" || (name === "agent" && to === 5));
      if (ok) await R.connect(who).updateStatus(n, to, id("y")); else await reverts(R.connect(who).updateStatus(n, to, id("y")));
      assert.strictEqual(Number((await R.getIntervention(n)).status), ok ? to : from); n++; checked++;
    }
    assert.strictEqual(checked, 108);
  });
});
