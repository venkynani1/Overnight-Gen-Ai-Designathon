// node --experimental-strip-types tests/web/headpose.check.ts
import { poseFromMatrix, Baseline } from "../../apps/web/src/lib/headpose.ts";
const rad = Math.PI / 180;
function mat(yaw: number, pitch: number, roll: number, s = 1.7) {   // R = Rz(roll) Ry(yaw) Rx(pitch), column-major with scale
  const [cy, sy, cp, sp, cr, sr] = [Math.cos(yaw*rad), Math.sin(yaw*rad), Math.cos(pitch*rad), Math.sin(pitch*rad), Math.cos(roll*rad), Math.sin(roll*rad)];
  const Rx = [[1,0,0],[0,cp,-sp],[0,sp,cp]], Ry = [[cy,0,sy],[0,1,0],[-sy,0,cy]], Rz = [[cr,-sr,0],[sr,cr,0],[0,0,1]];
  const mul = (A: number[][], B: number[][]) => A.map((r, i) => B[0].map((_, j) => r.reduce((t, _v, k) => t + A[i][k] * B[k][j], 0)));
  const R = mul(Rz, mul(Ry, Rx)); const m = new Array(16).fill(0);
  for (let c = 0; c < 3; c++) for (let r = 0; r < 3; r++) m[c*4+r] = R[r][c] * s;
  m[15] = 1; m[14] = -40; return m;
}
let ok = true;
for (const [y,p,r] of [[0,0,0],[30,0,0],[-30,0,0],[0,25,0],[0,-20,0],[10,-15,5],[-40,30,-8]]) {
  const e = poseFromMatrix(mat(y,p,r))!; const bad = Math.abs(e.yaw-y)>0.01||Math.abs(e.pitch-p)>0.01||Math.abs(e.roll-r)>0.01;
  if (bad) ok = false; console.log(y,p,r,"->",e.yaw.toFixed(2),e.pitch.toFixed(2),e.roll.toFixed(2), bad?"FAIL":"ok");
}
// camera below eye level: neutral pitch -12 (looking slightly down into a laptop camera is the norm)
const b = new Baseline(8);
for (let i = 0; i < 8; i++) b.add({ yaw: 3 + (i%2), pitch: 12 + (i%3), roll: 1 });
b.add({ yaw: 60, pitch: 0, roll: 0 });
const cases: [string, any, string|null][] = [["neutral", {yaw:4,pitch:13,roll:1}, null], ["typing glance down 30deg", {yaw:4,pitch:40,roll:0}, null],
  ["turned left", {yaw:36,pitch:13,roll:0}, "left"], ["turned right", {yaw:-28,pitch:13,roll:0}, "right"], ["up", {yaw:4,pitch:-12,roll:0}, "up"], ["far down", {yaw:4,pitch:55,roll:0}, "down"]];
for (const [n, p, want] of cases) { const got = b.direction(p); if (got !== want) ok = false; console.log(n, got, got===want?"ok":"FAIL"); }
console.log(ok ? "ALL OK" : "FAILED"); if (!ok) process.exit(1);
