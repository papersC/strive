// Model-based verification: every call is predicted by an independent reference model and followed by invariant checks.
// SEQS (random sequences), OPS (calls per sequence), DEPTH (exhaustive small-scope exploration depth), OUTFILE (json summary)
const { ethers } = require("hardhat"); const assert = require("assert"); const fs = require("fs");
const { id, Snapshot, attest, NOENG } = require("../scripts/lib");
const SEQS = +(process.env.SEQS || 20), OPS = +(process.env.OPS || 100), DEPTH = +(process.env.DEPTH || 3), DAY = 86400;
const sum = { sequences: SEQS, ops_per_sequence: OPS, calls: 0, succeeded: 0, reverted: 0, by_op: {} };
function rngOf(s) { return () => { s |= 0; s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
async function world() {
  const s = await ethers.getSigners(); const [admin, agent, a1, a2, a3, analyst, attester] = s; const wallets = s.slice(8, 16);
  const T = await ethers.deployContract("MockStableToken"), R = await ethers.deployContract("InterventionRegistry", [admin.address]);
  const V = await ethers.deployContract("SupportFundVault", [await T.getAddress(), await R.getAddress(), 3650 * DAY, admin.address]);
  const AP = await V.APPROVER_ROLE(); await V.grantRole(await V.AGENT_ROLE(), agent.address); await V.grantRole(await V.ATTESTER_ROLE(), attester.address); await R.grantRole(await R.ANALYST_ROLE(), analyst.address);
  for (const a of [a1, a2, a3]) await V.grantRole(AP, a.address);
  const DEP = 3000000n; await T.mint(admin.address, DEP); await T.approve(await V.getAddress(), DEP); await V.deposit(DEP);
  const P = { 1: { min: 6000, eng: true, need: 1, active: true, cd: 30 * DAY, amt: 50000n, auto: true, cap: 100000n, budget: 300000n, committed: 0n }, 2: { min: 7000, eng: false, need: 2, active: true, cd: 7 * DAY, amt: 300000n, auto: false, cap: 600000n, budget: 900000n, committed: 0n } };
  for (const k of [1, 2]) await V.createProgramme({ minRiskBps: P[k].min, minEngagementBps: P[k].eng ? 5000 : 0, approvalsRequired: P[k].need, active: true, cooldown: P[k].cd, awardAmount: P[k].amt, autoApproveLimit: P[k].auto ? P[k].amt : 0n, perStudentCap: P[k].cap, budget: P[k].budget, committed: 0n, rulesHash: id("r" + k) });
  const st = [7000, 7000, 7000, 6000, 6000, 0].map((b, i) => ({ pid: id("st" + i), band: b, w: wallets[i].address })); for (const x of st) await V.registerStudent(x.pid, x.w);
  const S = new Snapshot(st); await R.connect(analyst).anchorRiskSnapshot(S.root, id("m"), st.length);
  const cid = (await ethers.provider.getNetwork()).chainId, addr = await V.getAddress(); const far = (await ethers.provider.getBlock("latest")).timestamp + 3650 * DAY; const E = {};
  for (const x of st) E[x.pid] = await attest(attester, addr, cid, 1, x.pid, 5000, far);
  const m = { P, req: [], got: {}, last: {}, paused: false, ap: { [a1.address]: true, [a2.address]: true, [a3.address]: true }, bal: DEP, paid: {}, DEP };
  return { admin, agent, ap: [a1, a2, a3], wallets, T, V, AP, st, S, E, m };
}
const clone = (m) => ({ ...m, P: { 1: { ...m.P[1] }, 2: { ...m.P[2] } }, req: m.req.map(r => ({ ...r, by: [...r.by] })), got: { ...m.got }, last: { ...m.last }, ap: { ...m.ap }, paid: { ...m.paid } });
const T0 = async () => (await ethers.provider.getBlock("latest")).timestamp;
// executes one operation on model and contract; the model decides beforehand whether the call must succeed
async function step(w, op) {
  const { V, m, agent, admin, ap, st, S, E, AP } = w; let ok, f, eff = () => {}; const [k, a, b, c] = op;
  if (k === "time") { await ethers.provider.send("evm_increaseTime", [a * DAY]); await ethers.provider.send("evm_mine", []); return; }
  const next = (await T0()) + 1; await ethers.provider.send("evm_setNextBlockTimestamp", [next]);
  const pay = (r) => { r.state = 2; m.bal -= r.amt; m.paid[r.w] = (m.paid[r.w] || 0n) + r.amt; };
  if (k === "request") { const p = m.P[a], x = st[b], key = a + x.pid; const claim = c === "forged" ? { ...S.claim(x.pid), riskBandBps: 9000 } : S.claim(x.pid); const e = c === "noeng" ? NOENG : E[x.pid];
    ok = !m.paused && p.active && x.band >= p.min && c !== "forged" && (!p.eng || c !== "noeng") && !(m.last[key] && next < m.last[key] + p.cd) && (m.got[key] || 0n) + p.amt <= p.cap && p.committed + p.amt <= p.budget && (!p.auto || m.bal >= p.amt);
    f = () => V.connect(agent).requestAward(a, x.pid, claim, p.eng ? e : NOENG, id("ev"), { gasLimit: 1e6 });
    eff = () => { p.committed += p.amt; m.got[key] = (m.got[key] || 0n) + p.amt; const r = { prog: a, key, amt: p.amt, state: 1, by: [], at: next, prev: m.last[key] || 0, w: x.w }; m.last[key] = next; m.req.push(r); if (p.auto) pay(r); }; }
  else if (k === "approve") { const r = m.req[a], u = ap[b].address; const votes = r ? [...new Set([...r.by, u])].filter(v => m.ap[v]).length : 0; const fin = r && votes >= m.P[r.prog].need;
    ok = !!r && !m.paused && m.ap[u] && r.state === 1 && !r.by.includes(u) && (!fin || m.bal >= r.amt); f = () => V.connect(ap[b]).approve(a, { gasLimit: 1e6 }); eff = () => { r.by.push(u); if (fin) pay(r); }; }
  else if (k === "reject") { const r = m.req[a], u = ap[b].address; ok = !!r && m.ap[u] && r.state === 1; f = () => V.connect(ap[b]).reject(a, id("no"), { gasLimit: 1e6 });
    eff = () => { r.state = 3; m.P[r.prog].committed -= r.amt; m.got[r.key] -= r.amt; if (m.last[r.key] === r.at) m.last[r.key] = r.prev; }; }
  else if (k === "role") { const u = ap[a].address; ok = true; f = () => m.ap[u] ? V.connect(admin).revokeRole(AP, u) : V.connect(admin).grantRole(AP, u); eff = () => { m.ap[u] = !m.ap[u]; }; }
  else if (k === "budget") { const p = m.P[a]; ok = b >= p.committed; f = () => V.connect(admin).setProgrammeStatus(a, c, b, { gasLimit: 1e6 }); eff = () => { p.budget = b; p.active = c; }; }
  else if (k === "pause") { ok = true; f = () => m.paused ? V.connect(admin).unpause() : V.connect(admin).pause(); eff = () => { m.paused = !m.paused; }; }
  else if (k === "wallet") { ok = true; f = () => V.connect(admin).registerStudent(st[a].pid, w.wallets[b].address); eff = () => { st[a] = { ...st[a], w: w.wallets[b].address }; }; }
  let done = true; try { await (await f()).wait(); } catch (e) { done = false; }
  sum.calls++; sum[done ? "succeeded" : "reverted"]++; const o = (sum.by_op[k] ||= [0, 0]); o[done ? 0 : 1]++;
  assert.strictEqual(done, !!ok, `model mismatch on ${JSON.stringify(op, (_, x) => typeof x === "bigint" ? "" + x : x)}: model ${!!ok}, contract ${done}`); if (ok) eff();
}
async function invariants(w) {
  const { V, T, m, st } = w; const n = Number(await V.totalRequests()); assert.strictEqual(n, m.req.length); const open = { 1: 0n, 2: 0n }; let out = 0n;
  for (let i = 0; i < n; i++) { const r = await V.requests(i); assert.strictEqual(Number(r.state), m.req[i].state, "state"); if (r.state !== 3n) open[Number(r.programmeId)] += r.amount; if (r.state === 2n) out += r.amount; }
  for (const k of [1, 2]) { const p = await V.programmes(k); assert.strictEqual(p.committed, open[k], "I1 committed = pending + disbursed"); assert(p.committed <= p.budget, "I2 budget"); }
  assert.strictEqual(await T.balanceOf(await V.getAddress()), m.DEP - out, "I3 token conservation");
  for (const x of st) for (const k of [1, 2]) { const g = await V.receivedBy(k, x.pid); assert.strictEqual(g, m.got[k + x.pid] || 0n); assert(g <= m.P[k].cap, "I4 cap"); assert.strictEqual(Number(await V.lastAwardAt(k, x.pid)), m.last[k + x.pid] || 0, "I5 cool-down clock"); }
  for (const a in m.paid) assert.strictEqual(await T.balanceOf(a), m.paid[a], "I6 payee");
}
describe("Model-based verification", function () {
  this.timeout(0);
  after(() => { if (process.env.OUTFILE) fs.writeFileSync(process.env.OUTFILE, JSON.stringify(sum, null, 1)); });
  it("M1 random stateful sequences agree with the reference model and keep all invariants", async () => {
    for (let s = 0; s < SEQS; s++) { const r = rngOf(1000 + s), w = await world(), I = (n) => Math.floor(r() * n), pick = () => Math.max(0, w.m.req.length - 1 - I(5));
      for (let i = 0; i < OPS; i++) { const x = r(); let op;
        if (x < .40) op = ["request", 1 + I(2), I(6), r() < .1 ? "forged" : r() < .1 ? "noeng" : ""]; else if (x < .65) op = ["approve", pick(), I(3)]; else if (x < .73) op = ["reject", pick(), I(3)];
        else if (x < .80) op = ["role", I(3)]; else if (x < .85) op = ["budget", 1 + I(2), BigInt(I(14)) * 100000n, r() < .85]; else if (x < .88) op = ["pause"]; else if (x < .91) op = ["wallet", I(6), I(8)]; else op = ["time", 1 + I(20)];
        await step(w, op); if (i % 5 === 4) await invariants(w); } await invariants(w); }
  });
  it("M2 exhaustive exploration of all short call sequences", async () => {
    const A = [["request", 2, 0, ""], ["request", 2, 1, ""], ["request", 1, 3, ""], ["approve", 0, 0], ["approve", 0, 1], ["approve", 1, 0], ["reject", 0, 2], ["role", 0], ["budget", 2, 300000n, true]]; const w = await world(); let paths = 0;
    async function dfs(d) { if (d === 0) { paths++; return; } for (const op of A) { const snap = await ethers.provider.send("evm_snapshot", []), m = clone(w.m); await step(w, op); await invariants(w); await dfs(d - 1); await ethers.provider.send("evm_revert", [snap]); w.m = m; } }
    await dfs(DEPTH); sum.exhaustive = { depth: DEPTH, alphabet: A.length, paths }; assert.strictEqual(paths, A.length ** DEPTH);
  });
  it("M3 concurrent requests in one block cannot overspend a budget or double-pay", async () => {
    let blocks = 0; for (let s = 0; s < 20; s++) { const w = await world(), r = rngOf(s); await w.V.connect(w.admin).setProgrammeStatus(2, true, 300000n * BigInt(1 + Math.floor(r() * 2)));
      await ethers.provider.send("evm_setAutomine", [false]); let nonce = await w.agent.getNonce(); const tx = [];
      for (let i = 0; i < 9; i++) { const j = i % 3; tx.push(await w.V.connect(w.agent).requestAward(2, w.st[j].pid, w.S.claim(w.st[j].pid), NOENG, id("c" + i), { nonce: nonce++, gasLimit: 700000 })); }
      await ethers.provider.send("evm_mine", []); await ethers.provider.send("evm_setAutomine", [true]); const rc = await Promise.all(tx.map(t => ethers.provider.getTransactionReceipt(t.hash)));
      assert.strictEqual(new Set(rc.map(x => x.blockNumber)).size, 1); const p = await w.V.programmes(2); assert.strictEqual(p.committed, p.budget); assert.strictEqual(BigInt(rc.filter(x => x.status === 1).length) * 300000n, p.committed); blocks++;
      // both approvers and a rejecter race on the same request
      await ethers.provider.send("evm_setAutomine", [false]); const o = [w.V.connect(w.ap[0]).approve(0, { gasLimit: 5e5 }), w.V.connect(w.ap[1]).approve(0, { gasLimit: 5e5 }), w.V.connect(w.ap[2]).reject(0, id("x"), { gasLimit: 5e5 })]; await Promise.all(o);
      await ethers.provider.send("evm_mine", []); await ethers.provider.send("evm_setAutomine", [true]); const q = await w.V.requests(0), bal = await w.T.balanceOf(q.wallet); assert.strictEqual(bal, q.state === 2n ? 300000n : 0n); blocks++; }
    sum.concurrent_blocks = blocks;
  });
});
