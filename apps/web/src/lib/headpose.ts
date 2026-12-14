/* Head pose from MediaPipe's facial transformation matrix (3D rotation of the canonical face model in camera space),
   plus a per-candidate neutral baseline. Angles are degrees and independent of how far the candidate sits from the
   camera. Thresholds apply to the difference from that candidate's own neutral pose, which compensates for a laptop
   camera below eye level or an external camera off to one side. */

export type Pose = { yaw: number; pitch: number; roll: number };   // yaw +: face turned towards image right; pitch +: chin down
export type Direction = "left" | "right" | "up" | "down";

const DEG = 180 / Math.PI;

/** `m` is the 4x4 column-major matrix MediaPipe returns (16 numbers). */
export function poseFromMatrix(m: ArrayLike<number>): Pose | null {
  if (!m || m.length < 16) return null;
  // rotation part, R[row][col] = m[col * 4 + row]
  const r00 = m[0], r10 = m[1], r20 = m[2], r21 = m[6], r22 = m[10];
  const sy = Math.hypot(r00, r10);   // scale-free: MediaPipe's matrix can carry uniform scale
  const scale = Math.hypot(m[0], m[1], m[2]) || 1;
  const yaw = Math.asin(Math.max(-1, Math.min(1, -r20 / scale))) * DEG;
  const pitch = Math.atan2(r21, r22) * DEG;
  const roll = Math.atan2(r10, r00) * DEG;
  if (!Number.isFinite(yaw + pitch + roll) || sy === 0) return null;
  return { yaw, pitch, roll };
}

/** Thresholds are relative to the neutral pose. Looking down needs a much larger and longer movement, because
    candidates look down at the keyboard all the time. */
export const LIMITS = { yaw: 28, up: 22, down: 38 };

export class Baseline {
  private samples: Pose[] = [];
  neutral: Pose | null = null;
  private need: number;
  constructor(need = 8) { this.need = need; }

  /** Feed frames with exactly one face. The first `need` near-frontal frames set the neutral pose (median, so one
      glance away during calibration does not skew it); afterwards it drifts slowly while the candidate is near neutral. */
  add(p: Pose): void {
    if (!this.neutral) {
      if (Math.abs(p.yaw) > 35 || Math.abs(p.pitch) > 35) return;   // not facing the screen: do not calibrate on it
      this.samples.push(p);
      if (this.samples.length >= this.need) {
        const med = (k: keyof Pose) => { const v = this.samples.map((s) => s[k]).sort((a, b) => a - b); return v[Math.floor(v.length / 2)]; };
        this.neutral = { yaw: med("yaw"), pitch: med("pitch"), roll: med("roll") };
        this.samples = [];
      }
      return;
    }
    const d = this.delta(p)!;
    if (Math.abs(d.yaw) < 8 && Math.abs(d.pitch) < 8) {
      const a = 0.02;   // ~50 frames to follow a change of posture or camera position
      this.neutral = { yaw: this.neutral.yaw + a * d.yaw, pitch: this.neutral.pitch + a * d.pitch, roll: this.neutral.roll + a * d.roll };
    }
  }

  delta(p: Pose): Pose | null {
    if (!this.neutral) return null;
    return { yaw: p.yaw - this.neutral.yaw, pitch: p.pitch - this.neutral.pitch, roll: p.roll - this.neutral.roll };
  }

  /** Direction away from the screen, or null when within limits or not calibrated yet. The camera image is not
      mirrored, so a face turned towards image right is the candidate turning to their left. */
  direction(p: Pose): Direction | null {
    const d = this.delta(p);
    if (!d) return null;
    if (d.yaw > LIMITS.yaw) return "left";
    if (d.yaw < -LIMITS.yaw) return "right";
    if (d.pitch < -LIMITS.up) return "up";
    if (d.pitch > LIMITS.down) return "down";
    return null;
  }
}
