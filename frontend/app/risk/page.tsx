"use client";

import React, { useState } from "react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from "recharts";
import { ShieldAlert, RotateCcw, CheckCircle2 } from "lucide-react";
import {
  useInvalidateAllRaahi,
  useRiskPredictions,
  useSnapshots,
} from "@/hooks/useRaahi";
import { api, ApiError } from "@/lib/api";
import { formatInr } from "@/lib/utils";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/primitives";

export default function FailurePredictionPage() {
  const { data: risk } = useRiskPredictions("D");
  const { data: snapshots } = useSnapshots();
  const invalidate = useInvalidateAllRaahi();

  const [selectedOrderId, setSelectedOrderId] = useState<string>("");
  const [confStart, setConfStart] = useState<string>("16:00");
  const [confEnd, setConfEnd] = useState<string>("18:00");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const queue = risk?.review_queue ?? [];
  const activeOid = selectedOrderId || queue[0]?.order_id || risk?.parcel_scores[0]?.order_id || "";

  const handleSelectFromQueue = (oid: string, windowIst: string) => {
    setSelectedOrderId(oid);
    if (windowIst && windowIst.includes("–")) {
      const [s, e] = windowIst.split("–");
      setConfStart(s);
      setConfEnd(e);
    }
  };

  const handleConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOid) return;
    setBusy(true);
    setMsg(null);
    try {
      const res = await api.confirmAvailability(activeOid, confStart, confEnd);
      setMsg({
        type: "ok",
        text: `Confirmed ${res.order_id} (${res.confirmed_start_ist}–${res.confirmed_end_ist} IST) & saved snapshot v${res.version_num}.`,
      });
      await invalidate();
    } catch (err) {
      setMsg({
        type: "err",
        text: err instanceof ApiError ? err.message : "Failed to confirm slot.",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleRestore = async (snapId: string) => {
    setBusy(true);
    setMsg(null);
    try {
      const res = await api.restoreSnapshot(snapId);
      setMsg({
        type: "ok",
        text: `Restored snapshot v${res.restored_version} (saved as v${res.new_version_num}).`,
      });
      await invalidate();
    } catch (err) {
      setMsg({
        type: "err",
        text: err instanceof ApiError ? err.message : "Snapshot restore failed.",
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">First-Attempt Failure Prediction</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Model: <code className="font-mono">{risk?.model_version ?? "loading"}</code> · Review
            threshold: {Math.round((risk?.review_threshold ?? 0.4) * 100)}% · Descriptive logistic
            associations (orders are never auto-cancelled).
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="amber">
            <ShieldAlert className="h-3 w-3" /> {risk?.high_risk_count ?? 0} High-Risk Parcels
          </Badge>
          <Badge variant="neutral">Expected Failures: {risk?.expected_failures ?? 0}</Badge>
        </div>
      </div>

      {msg && (
        <div
          className={`rounded-md border px-4 py-2.5 text-sm flex items-center gap-2 ${
            msg.type === "ok"
              ? "border-teal-200 bg-teal-50 text-teal-900"
              : "border-red-200 bg-red-50 text-red-800"
          }`}
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{msg.text}</span>
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Risk Distribution Chart */}
        <Card className="xl:col-span-5">
          <CardHeader>
            <CardTitle>Risk Probability Distribution (Plan D ETAs)</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="h-[250px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={risk?.distribution ?? []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="band" tick={{ fontSize: 12 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="count" fill="#0F4C81" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        {/* Simulated Confirmation + Snapshot Undo */}
        <Card className="xl:col-span-7">
          <CardHeader>
            <CardTitle>Simulated Customer Confirmation &amp; Snapshot Undo</CardTitle>
          </CardHeader>
          <CardContent className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <form onSubmit={handleConfirm} className="space-y-3">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Order ID</label>
                <select
                  value={activeOid}
                  onChange={(e) => setSelectedOrderId(e.target.value)}
                  className="w-full h-9 rounded-md border border-slate-300 bg-white px-2.5 text-sm"
                >
                  {(risk?.parcel_scores ?? []).map((p) => (
                    <option key={p.order_id} value={p.order_id}>
                      {p.order_id} ({p.entrance_id}) · {(p.failure_prob * 100).toFixed(1)}% ({p.promised_window_ist})
                    </option>
                  ))}
                </select>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Confirmed Start (IST)
                  </label>
                  <input
                    type="text"
                    value={confStart}
                    onChange={(e) => setConfStart(e.target.value)}
                    placeholder="16:00"
                    className="w-full h-9 rounded-md border border-slate-300 px-2.5 text-sm font-mono"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Confirmed End (IST)
                  </label>
                  <input
                    type="text"
                    value={confEnd}
                    onChange={(e) => setConfEnd(e.target.value)}
                    placeholder="18:00"
                    className="w-full h-9 rounded-md border border-slate-300 px-2.5 text-sm font-mono"
                  />
                </div>
              </div>
              <Button type="submit" variant="primary" size="md" disabled={busy} className="w-full">
                {busy ? "Replanning..." : "Confirm Availability & Replan All Stops"}
              </Button>
              <p className="text-[11px] text-slate-500">
                Requires non-empty intersection with the promised window; simulated contact cost is charged once per confirmed order.
              </p>
            </form>

            <div className="space-y-2">
              <div className="text-xs font-medium text-slate-700">Saved Snapshots (Restore / Undo)</div>
              <div className="max-h-48 overflow-y-auto space-y-1.5 pr-1">
                {(snapshots?.snapshots ?? []).map((s) => (
                  <div
                    key={s.snapshot_id}
                    className="flex items-center justify-between gap-2 rounded border border-slate-200 px-2.5 py-1.5 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="font-medium text-slate-900 truncate">
                        v{s.version_num} · {s.trigger_reason}
                      </div>
                      <div className="text-[11px] text-slate-500">
                        Contacts: {s.contact_count} · {s.created_at_ist}
                      </div>
                    </div>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={busy || s.snapshot_id === snapshots?.active_snapshot_id}
                      onClick={() => handleRestore(s.snapshot_id)}
                    >
                      <RotateCcw className="h-3 w-3" />
                      Restore
                    </Button>
                  </div>
                ))}
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* High-Risk Review Queue */}
      <Card>
        <CardHeader>
          <CardTitle>High-Risk Review Queue (Sorted by Expected Avoidable Retry Cost)</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                <tr>
                  <th className="px-3 py-2 text-left">Order</th>
                  <th className="px-3 py-2 text-left">ETA (Slot)</th>
                  <th className="px-3 py-2 text-right">Current P(fail)</th>
                  <th className="px-3 py-2 text-left">Suggested Action</th>
                  <th className="px-3 py-2 text-right">Alt P(fail)</th>
                  <th className="px-3 py-2 text-right">Avoidable Retry</th>
                  <th className="px-3 py-2 text-left">Feature Explanations</th>
                  <th className="px-3 py-2 text-left">Fit / Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {queue.map((q) => (
                  <tr key={q.order_id} className="hover:bg-slate-50">
                    <td className="px-3 py-2 font-semibold text-slate-900">
                      {q.order_id} <span className="text-slate-400">({q.entrance_id})</span>
                    </td>
                    <td className="px-3 py-2">
                      {q.current_eta_ist} ({q.current_slot})
                    </td>
                    <td className="px-3 py-2 text-right font-semibold text-amber-700 tabular-nums">
                      {(q.current_prob * 100).toFixed(1)}%
                    </td>
                    <td className="px-3 py-2">
                      {q.suggested_slot ? (
                        <span className="font-medium text-teal-800">
                          Shift to {q.suggested_slot} ({q.suggested_window_ist})
                        </span>
                      ) : (
                        <span className="text-slate-400">No better slot</span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">
                      {q.suggested_slot ? `${(q.suggested_prob * 100).toFixed(1)}%` : "—"}
                    </td>
                    <td className="px-3 py-2 text-right font-semibold text-teal-700 tabular-nums">
                      {formatInr(q.avoidable_retry_rs)}
                    </td>
                    <td className="px-3 py-2 text-slate-600 max-w-xs">
                      {q.top_factors.join("; ")}
                    </td>
                    <td className="px-3 py-2">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => handleSelectFromQueue(q.order_id, q.suggested_window_ist)}
                      >
                        Load
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      {/* All Parcel Probabilities & Alternative Slot Probabilities */}
      <Card>
        <CardHeader>
          <CardTitle>All Parcel Slot Risk Scores (Morning / Afternoon / Evening)</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          <div className="overflow-x-auto max-h-96">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 sticky top-0">
                <tr>
                  <th className="px-3 py-2 text-left">Order</th>
                  <th className="px-3 py-2 text-left">Payment / Type</th>
                  <th className="px-3 py-2 text-left">ETA (Slot)</th>
                  <th className="px-3 py-2 text-right">Current P(fail)</th>
                  <th className="px-3 py-2 text-right">Morning</th>
                  <th className="px-3 py-2 text-right">Afternoon</th>
                  <th className="px-3 py-2 text-right">Evening</th>
                  <th className="px-3 py-2 text-left">Top Factors</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(risk?.parcel_scores ?? []).map((p) => (
                  <tr key={p.order_id} className="hover:bg-slate-50">
                    <td className="px-3 py-1.5 font-medium">{p.order_id}</td>
                    <td className="px-3 py-1.5 text-slate-600">
                      {p.payment} · {p.address_type}
                    </td>
                    <td className="px-3 py-1.5">
                      {p.eta_ist} ({p.slot})
                    </td>
                    <td className="px-3 py-1.5 text-right font-semibold tabular-nums">
                      <Badge variant={p.high_risk ? "amber" : "neutral"}>
                        {(p.failure_prob * 100).toFixed(1)}%
                      </Badge>
                    </td>
                    <td className="px-3 py-1.5 text-right tabular-nums">
                      {((p.slot_probs.morning ?? 0) * 100).toFixed(1)}%
                    </td>
                    <td className="px-3 py-1.5 text-right tabular-nums">
                      {((p.slot_probs.afternoon ?? 0) * 100).toFixed(1)}%
                    </td>
                    <td className="px-3 py-1.5 text-right tabular-nums">
                      {((p.slot_probs.evening ?? 0) * 100).toFixed(1)}%
                    </td>
                    <td className="px-3 py-1.5 text-slate-600">{p.top_factors.join("; ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
