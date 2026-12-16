"use client";

import React, { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Upload, Download, Search, AlertCircle, CheckCircle2 } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useInvalidateAllRaahi } from "@/hooks/useRaahi";
import type { DataQualityReport, OrderItem } from "@/types/raahi";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/primitives";

export default function OrdersPage() {
  const [search, setSearch] = useState("");
  const [payment, setPayment] = useState("all");
  const [addressType, setAddressType] = useState("all");
  const [highRiskOnly, setHighRiskOnly] = useState(false);
  const [page, setPage] = useState(1);
  const [selectedOrder, setSelectedOrder] = useState<OrderItem | null>(null);
  const [uploadErrors, setUploadErrors] = useState<
    Array<{ row_number: number | null; column: string; cause: string; remedy: string }>
  >([]);
  const [uploadSuccess, setUploadSuccess] = useState<string>("");
  const [dataQuality, setDataQuality] = useState<DataQualityReport | null>(null);
  const [uploading, setUploading] = useState(false);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const invalidate = useInvalidateAllRaahi();

  const { data, isLoading } = useQuery({
    queryKey: ["orders", search, payment, addressType, highRiskOnly, page],
    queryFn: () =>
      api.orders({
        search,
        payment,
        address_type: addressType,
        high_risk_only: highRiskOnly,
        page,
        page_size: 15,
        plan: "D",
      }),
  });

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setUploadErrors([]);
    setUploadSuccess("");
    setDataQuality(null);
    try {
      const res = await api.uploadOrdersCsv(file);
      setUploadSuccess(`Imported ${res.order_count} valid orders (Batch ${res.batch_id}, v${res.version_num}).`);
      if (res.data_quality_report) {
        setDataQuality(res.data_quality_report);
      }
      setPage(1);
      await invalidate();
    } catch (err) {
      if (err instanceof ApiError && err.payload && typeof err.payload === "object") {
        const d = (err.payload as { detail?: { errors?: Array<{ row_number: number | null; column: string; cause: string; remedy: string }> } }).detail;
        if (d?.errors) {
          setUploadErrors(d.errors);
        } else {
          setUploadErrors([{ row_number: null, column: "*", cause: err.message, remedy: "Check CSV format." }]);
        }
      } else {
        setUploadErrors([{ row_number: null, column: "*", cause: "Upload failed.", remedy: "Verify CSV file." }]);
      }
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const totalPages = Math.max(1, Math.ceil((data?.total ?? 0) / 15));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Orders Management</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Upload daily CSV batches with strict schema validation, search deliveries, and inspect windows.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            ref={fileRef}
            type="file"
            accept=".csv,text/csv"
            onChange={handleUpload}
            className="hidden"
            data-testid="csv-file-input"
          />
          <Button
            size="sm"
            variant="primary"
            onClick={() => fileRef.current?.click()}
            disabled={uploading}
          >
            <Upload className="h-3.5 w-3.5" />
            {uploading ? "Validating..." : "Upload Orders CSV"}
          </Button>
          <a href={api.templateUrl()} download>
            <Button size="sm" variant="outline">
              <Download className="h-3.5 w-3.5" />
              CSV Template
            </Button>
          </a>
          <a href={api.exportUrl("orders", "D")} download>
            <Button size="sm" variant="outline">
              <Download className="h-3.5 w-3.5" />
              Export Active CSV
            </Button>
          </a>
        </div>
      </div>

      {/* Real-World Dataset Schema Templates Strip */}
      <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600 bg-white border border-slate-200 rounded-md px-3 py-2">
        <span className="font-medium text-slate-800">Anonymised Real-Data Templates:</span>
        {(
          [
            ["orders", "orders_template.csv"],
            ["historical_attempts", "historical_attempts_template.csv"],
            ["riders", "riders_template.csv"],
            ["delivery_outcomes", "delivery_outcomes_template.csv"],
          ] as const
        ).map(([kind, label]) => (
          <a
            key={kind}
            href={api.realTemplateUrl(kind)}
            download
            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-teal-800 hover:bg-slate-100"
          >
            <Download className="h-3 w-3" /> {label}
          </a>
        ))}
      </div>

      {uploadSuccess && (
        <div className="rounded-md border border-teal-200 bg-teal-50 px-4 py-2.5 text-sm text-teal-900 flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{uploadSuccess}</span>
        </div>
      )}

      {dataQuality && (
        <Card data-testid="data-quality-report" className="border-teal-200 bg-white">
          <CardHeader className="py-2.5 flex flex-row flex-wrap items-center justify-between gap-2">
            <CardTitle>Post-Upload Data Quality Report ({dataQuality.filename})</CardTitle>
            <Badge variant="teal">{dataQuality.data_origin}</Badge>
          </CardHeader>
          <CardContent className="text-xs space-y-2">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 tabular-nums">
              <div>Rows: <b>{dataQuality.row_count}</b></div>
              <div>Unique Gates: <b>{dataQuality.unique_entrances}</b> ({dataQuality.avg_parcels_per_entrance}/gate)</div>
              <div>COD Share: <b>{dataQuality.cod_share_pct}%</b></div>
              <div>Incomplete Addr: <b>{dataQuality.address_incomplete_pct}%</b></div>
              <div>Cold-Start: <b>{dataQuality.cold_start_pct}%</b></div>
              <div>Unknown Pref: <b>{dataQuality.unknown_preferred_slot_pct}%</b></div>
              <div>Weight Range: <b>{dataQuality.weight_min_g}–{dataQuality.weight_max_g} g</b></div>
              <div>Window Span: <b>{dataQuality.window_span_ist}</b></div>
            </div>
            {dataQuality.warnings.length > 0 && (
              <div className="rounded bg-amber-50 border border-amber-200 px-3 py-1.5 text-amber-900">
                {dataQuality.warnings.join(" ")}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {uploadErrors.length > 0 && (
        <Card className="border-red-200 bg-red-50/40">
          <CardHeader className="border-red-200">
            <CardTitle className="text-red-800 flex items-center gap-2">
              <AlertCircle className="h-4 w-4" />
              CSV Validation Failed ({uploadErrors.length} issue(s)) — Previous Valid Batch Preserved
            </CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            <table className="w-full text-xs">
              <thead className="bg-red-100/60 text-red-900">
                <tr>
                  <th className="px-3 py-2 text-left">Row</th>
                  <th className="px-3 py-2 text-left">Column</th>
                  <th className="px-3 py-2 text-left">Cause</th>
                  <th className="px-3 py-2 text-left">Remedy</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-red-100">
                {uploadErrors.map((e, i) => (
                  <tr key={i}>
                    <td className="px-3 py-1.5 font-medium">{e.row_number ?? "File"}</td>
                    <td className="px-3 py-1.5 font-mono">{e.column}</td>
                    <td className="px-3 py-1.5">{e.cause}</td>
                    <td className="px-3 py-1.5 text-slate-700">{e.remedy}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      {/* Search & Filters */}
      <Card className="p-3">
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Search Order / Gate</label>
            <div className="relative">
              <Search className="h-4 w-4 text-slate-400 absolute left-2.5 top-2.5" />
              <input
                type="text"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Order or entrance ID..."
                className="w-full h-9 rounded-md border border-slate-300 bg-white pl-8 pr-3 text-sm"
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Payment</label>
            <select
              value={payment}
              onChange={(e) => {
                setPayment(e.target.value);
                setPage(1);
              }}
              className="w-full h-9 rounded-md border border-slate-300 bg-white px-2.5 text-sm"
            >
              <option value="all">All Payment Types</option>
              <option value="COD">COD</option>
              <option value="prepaid">Prepaid</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Address Type</label>
            <select
              value={addressType}
              onChange={(e) => {
                setAddressType(e.target.value);
                setPage(1);
              }}
              className="w-full h-9 rounded-md border border-slate-300 bg-white px-2.5 text-sm"
            >
              <option value="all">All Address Types</option>
              <option value="home">Home</option>
              <option value="office">Office</option>
            </select>
          </div>
          <label className="flex items-center gap-2 h-9 px-2 text-sm text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={highRiskOnly}
              onChange={(e) => {
                setHighRiskOnly(e.target.checked);
                setPage(1);
              }}
              className="rounded border-slate-300"
            />
            High-risk orders only
          </label>
        </div>
      </Card>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <Card className="xl:col-span-8">
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle>Active Orders ({data?.total ?? 0})</CardTitle>
            <div className="flex items-center gap-2 text-xs text-slate-600">
              <Button
                size="sm"
                variant="outline"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                Prev
              </Button>
              <span>
                Page {page} / {totalPages}
              </span>
              <Button
                size="sm"
                variant="outline"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </Button>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                  <tr>
                    <th className="px-3 py-2 text-left">Order</th>
                    <th className="px-3 py-2 text-left">Gate</th>
                    <th className="px-3 py-2 text-right">Wt (g)</th>
                    <th className="px-3 py-2 text-left">Promise (IST)</th>
                    <th className="px-3 py-2 text-left">Payment</th>
                    <th className="px-3 py-2 text-left">Rider / ETA</th>
                    <th className="px-3 py-2 text-right">Risk</th>
                    <th className="px-3 py-2 text-left">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {isLoading && (
                    <tr>
                      <td colSpan={8} className="px-3 py-6 text-center text-slate-500">
                        Loading orders...
                      </td>
                    </tr>
                  )}
                  {(data?.items ?? []).map((o) => (
                    <tr
                      key={o.order_id}
                      onClick={() => setSelectedOrder(o)}
                      className={`cursor-pointer hover:bg-slate-50 ${
                        selectedOrder?.order_id === o.order_id ? "bg-teal-50/50" : ""
                      }`}
                    >
                      <td className="px-3 py-2 font-semibold text-slate-900">{o.order_id}</td>
                      <td className="px-3 py-2 text-slate-600">{o.entrance_id}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{o.weight_g}</td>
                      <td className="px-3 py-2 tabular-nums">
                        {o.window_start_ist}–{o.window_end_ist}
                        {o.has_confirmation && (
                          <Badge variant="teal" className="ml-1">
                            Conf
                          </Badge>
                        )}
                      </td>
                      <td className="px-3 py-2">
                        <Badge variant={o.payment === "COD" ? "amber" : "neutral"}>
                          {o.payment}
                        </Badge>
                      </td>
                      <td className="px-3 py-2 text-slate-700">
                        {o.assigned_rider ? `${o.assigned_rider} · ${o.eta_ist}` : "Unassigned"}
                      </td>
                      <td className="px-3 py-2 text-right tabular-nums">
                        {o.failure_prob !== null ? `${(o.failure_prob * 100).toFixed(1)}%` : "—"}
                      </td>
                      <td className="px-3 py-2">
                        <Badge
                          variant={
                            o.delivery_status === "delivered"
                              ? "teal"
                              : o.delivery_status === "failed"
                              ? "red"
                              : "neutral"
                          }
                        >
                          {o.delivery_status}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>

        <Card className="xl:col-span-4">
          <CardHeader>
            <CardTitle>Order Details</CardTitle>
          </CardHeader>
          <CardContent>
            {!selectedOrder ? (
              <p className="text-xs text-slate-500">
                Select any row from the table to inspect coordinates, customer history, promised vs confirmed windows, and risk details.
              </p>
            ) : (
              <dl className="space-y-2 text-xs">
                <div className="flex justify-between py-1 border-b border-slate-100">
                  <dt className="text-slate-500">Order ID</dt>
                  <dd className="font-semibold text-slate-900">{selectedOrder.order_id}</dd>
                </div>
                <div className="flex justify-between py-1 border-b border-slate-100">
                  <dt className="text-slate-500">Entrance &amp; Coords</dt>
                  <dd className="font-mono">
                    {selectedOrder.entrance_id} ({selectedOrder.lat.toFixed(4)}, {selectedOrder.lon.toFixed(4)})
                  </dd>
                </div>
                <div className="flex justify-between py-1 border-b border-slate-100">
                  <dt className="text-slate-500">Promised Window</dt>
                  <dd>{selectedOrder.window_start_ist}–{selectedOrder.window_end_ist} IST</dd>
                </div>
                <div className="flex justify-between py-1 border-b border-slate-100">
                  <dt className="text-slate-500">Effective Window</dt>
                  <dd>{selectedOrder.effective_start_ist}–{selectedOrder.effective_end_ist} IST</dd>
                </div>
                <div className="flex justify-between py-1 border-b border-slate-100">
                  <dt className="text-slate-500">Address Quality</dt>
                  <dd>
                    {selectedOrder.address_type} ·{" "}
                    {selectedOrder.address_complete === 1 ? "Complete" : "Incomplete"}
                  </dd>
                </div>
                <div className="flex justify-between py-1 border-b border-slate-100">
                  <dt className="text-slate-500">Prior History (F / A)</dt>
                  <dd>
                    {selectedOrder.prior_failures} / {selectedOrder.prior_attempts} (pref:{" "}
                    {selectedOrder.preferred_slot})
                  </dd>
                </div>
                <div className="flex justify-between py-1 border-b border-slate-100">
                  <dt className="text-slate-500">Assigned Stop</dt>
                  <dd>
                    {selectedOrder.assigned_rider ?? "Unassigned"} ·{" "}
                    {selectedOrder.assigned_visit_id ?? "—"} ({selectedOrder.eta_ist ?? "—"} IST)
                  </dd>
                </div>
                <div className="flex justify-between py-1">
                  <dt className="text-slate-500">Predicted Failure Risk</dt>
                  <dd className="font-semibold text-amber-700">
                    {selectedOrder.failure_prob !== null
                      ? `${(selectedOrder.failure_prob * 100).toFixed(1)}%`
                      : "Unavailable"}
                  </dd>
                </div>
              </dl>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
