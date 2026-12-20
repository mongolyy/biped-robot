"""関節トルクと部品確定ゲートの比較（Issue #41、ADR-0009、要件 N04）。

``biped-t03`` が保存した結果（t03_<condition>.json）の関節トルク統計を、STS3215
7.4V 版のストール（19.5 kg·cm、ADR-0009 の決定）に対するゲート基準と比べる。

- RMS ≤ ストールの 1/3、ピーク ≤ ストールの 70%（ADR-0009、基準は暫定）。
- RMS は試行ごとの RMS の最大（rms_worst_episode_nm）で判定する。全試行を通した
  RMS も併記する。
- 判定に使うトルクは電流相当（``actuator_force − K_EMF·ω``、t03 の ``motor_torque``。
  ADR-0018）。``actuator_force``（t03 の ``torque``）は出力の飽和の指標として、
  ピークとストールに達したかを併記する。電流相当の無い旧形式の結果は
  ``actuator_force`` で判定し、そのことを表示する。
- 電流は ``トルク ÷ ストールトルク × ストール電流`` の線形近似で参考値だけを出す
  【推定】。ストール電流 2.5 A は Issue #41 の記載で、ADR-0009 の決定文には無い
  ため、電流は合否に使わない（試験仕様 T04 の判定基準 4）。
- シミュレーションの力の上限はストール ±1.912 N·m（ADR-0016）。``actuator_force`` の
  ピークがストールに達した関節は、出力が飽和している。

使い方:
    uv run biped-torque runs/<run_id>/t03_nominal.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

KGCM_TO_NM = 0.0980665
STALL_TORQUE_NM = 19.5 * KGCM_TO_NM
RMS_LIMIT_NM = STALL_TORQUE_NM / 3.0
PEAK_LIMIT_NM = STALL_TORQUE_NM * 0.7
# Issue #41 の記載。ADR-0009 の決定文に無いため参考値（合否に使わない）。
STALL_CURRENT_A_REFERENCE = 2.5
# actuator_force がストールに達したとみなす許容差 [N·m]（力の上限で切られた値）。
SATURATION_TOL_NM = 1e-6


def estimate_current_a(torque_nm: float) -> float:
    """線形近似の電流の参考値 [A]【推定】。"""
    return abs(torque_nm) / STALL_TORQUE_NM * STALL_CURRENT_A_REFERENCE


def gate_rows(
    torque: dict[str, dict], actuator_force: dict[str, dict] | None = None
) -> list[dict]:
    """関節ごとのゲート判定。actuator_force を与えると飽和の指標を加える。"""
    rows = []
    for joint, stats in torque.items():
        rms = float(stats["rms_worst_episode_nm"])
        peak = float(stats["peak_nm"])
        rms_all = float(stats["rms_nm"])
        if not all(math.isfinite(v) for v in (rms, peak, rms_all)):
            raise ValueError(f"non-finite torque statistics for {joint}")
        force_peak = None
        if actuator_force is not None:
            force_peak = float(actuator_force[joint]["peak_nm"])
            if not math.isfinite(force_peak):
                raise ValueError(f"non-finite actuator force for {joint}")
        rows.append(
            {
                "joint": joint,
                "rms_nm": rms,
                "rms_all_nm": rms_all,
                "peak_nm": peak,
                "rms_ratio": rms / STALL_TORQUE_NM,
                "peak_ratio": peak / STALL_TORQUE_NM,
                "rms_ok": rms <= RMS_LIMIT_NM,
                "peak_ok": peak <= PEAK_LIMIT_NM,
                "exceeds_stall": peak > STALL_TORQUE_NM,
                "current_rms_a_estimate": estimate_current_a(rms),
                "current_peak_a_estimate": estimate_current_a(peak),
                "force_peak_nm": force_peak,
                "saturated": (
                    None
                    if force_peak is None
                    else force_peak >= STALL_TORQUE_NM - SATURATION_TOL_NM
                ),
            }
        )
    return rows


def gate_passed(rows: list[dict]) -> bool:
    return bool(rows) and all(r["rms_ok"] and r["peak_ok"] for r in rows)


def format_table(rows: list[dict]) -> str:
    def mark(ok: bool) -> str:
        return "○" if ok else "×"

    def saturation(r: dict) -> str:
        if r["force_peak_nm"] is None:
            return "—"
        note = "（飽和）" if r["saturated"] else ""
        return f"{r['force_peak_nm']:.3f}{note}"

    lines = [
        (
            f"ストール {STALL_TORQUE_NM:.3f} N·m（7.4V 版 19.5 kg·cm）、"
            f"RMS 上限 {RMS_LIMIT_NM:.3f} N·m（1/3）、"
            f"ピーク上限 {PEAK_LIMIT_NM:.3f} N·m（70%）"
        ),
        "",
        (
            "| 関節 | RMS（試行の最大）[N·m] | RMS（全試行）[N·m] | RMS/ストール "
            "| RMS 判定 | ピーク [N·m] | ピーク/ストール | ピーク判定 "
            "| 電流 RMS・ピーク [A]【推定・参考】 "
            "| 出力（actuator_force）のピーク [N·m] |"
        ),
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        peak_note = "（ストール超）" if r["exceeds_stall"] else ""
        lines.append(
            f"| {r['joint']} | {r['rms_nm']:.3f} | {r['rms_all_nm']:.3f} "
            f"| {r['rms_ratio']:.0%} | {mark(r['rms_ok'])} "
            f"| {r['peak_nm']:.3f} | {r['peak_ratio']:.0%}{peak_note} "
            f"| {mark(r['peak_ok'])} "
            f"| {r['current_rms_a_estimate']:.2f}・{r['current_peak_a_estimate']:.2f} "
            f"| {saturation(r)} |"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare joint torque with the gate")
    parser.add_argument("t03_json", type=Path, help="t03_<condition>.json")
    args = parser.parse_args(argv)
    result = json.loads(args.t03_json.read_text(encoding="utf-8"))
    if "motor_torque" in result:
        rows = gate_rows(result["motor_torque"], result["torque"])
        metric = "電流相当（actuator_force − K_EMF·ω、ADR-0018）"
    else:
        rows = gate_rows(result["torque"])
        metric = "actuator_force（旧形式の結果。電流相当が無い。ADR-0018 以前）"
    print(f"condition: {result['condition']}  policy: {result.get('policy', 'ppo')}")
    print(f"判定に使うトルク: {metric}")
    print(format_table(rows))
    print()
    print(f"gate (torque only): {'pass' if gate_passed(rows) else 'fail'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
