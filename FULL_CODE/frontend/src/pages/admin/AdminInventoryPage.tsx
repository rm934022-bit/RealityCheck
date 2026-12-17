import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckSquare, Search, Square } from "lucide-react";
import { api } from "@/api/client";
import type { StockStatus } from "@/api/types";
import { formatInr, formatStockLabel } from "@/lib/utils";
import { useUIStore } from "@/store/useUIStore";

export default function AdminInventoryPage() {
  const qc = useQueryClient();
  const { showToast } = useUIStore();

  const [q, setQ] = useState("");
  const [stockFilter, setStockFilter] = useState<StockStatus | "">("");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkReason, setBulkReason] = useState("");

  const listQ = useQuery({
    queryKey: ["admin-inventory", q, stockFilter],
    queryFn: ({ signal }) =>
      api.admin.listProducts(
        {
          limit: 40,
          offset: 0,
          q: q.trim() || undefined,
          stock_status: stockFilter || undefined,
        },
        signal,
      ),
  });

  const singleStockMut = useMutation({
    mutationFn: ({ pid, stock_status }: { pid: string; stock_status: StockStatus }) =>
      api.admin.updateStock(pid, { stock_status }),
    onSuccess: (res) => {
      void qc.invalidateQueries();
      showToast(
        `${res.product?.product_id ?? ""} -> ${formatStockLabel(res.product?.stock_status ?? "in_stock")} (synced rev ${res.sync_status.revision})`,
        "success",
      );
    },
    onError: (err) => showToast(err instanceof Error ? err.message : "Stock update failed", "warning"),
  });

  const bulkMut = useMutation({
    mutationFn: (stock_status: StockStatus) =>
      api.admin.bulkUpdateStock({
        product_ids: selectedIds,
        stock_status,
        reason: bulkReason.trim() || undefined,
      }),
    onSuccess: (res, stock_status) => {
      setSelectedIds([]);
      setBulkReason("");
      void qc.invalidateQueries();
      showToast(
        `Bulk updated ${res.updated_count} SKUs to ${formatStockLabel(stock_status)} (rev ${res.sync_status.revision})`,
        "success",
      );
    },
    onError: (err) => showToast(err instanceof Error ? err.message : "Bulk update failed", "warning"),
  });

  const items = listQ.data?.items ?? [];
  const allVisibleSelected = items.length > 0 && items.every((p) => selectedIds.includes(p.product_id));

  const toggleId = (pid: string) => {
    setSelectedIds((cur) => (cur.includes(pid) ? cur.filter((x) => x !== pid) : [...cur, pid]));
  };

  const toggleAllVisible = () => {
    if (allVisibleSelected) {
      const vis = new Set(items.map((p) => p.product_id));
      setSelectedIds((cur) => cur.filter((x) => !vis.has(x)));
    } else {
      setSelectedIds((cur) => Array.from(new Set([...cur, ...items.map((p) => p.product_id)])));
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="rc-page-heading text-[var(--text-primary)]">Sandbox Inventory Availability</h1>
        <p className="mt-1 rc-supporting-text text-[var(--text-secondary)]">
          Manage official availability statuses (in_stock, low_stock, out_of_stock). Out-of-stock SKUs are excluded from available-item recommendations while remaining inspectable by SKU.
        </p>
      </div>

      {/* Filter & Bulk Action Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4">
        <div className="flex flex-wrap items-center gap-2.5 flex-1 min-w-[240px]">
          <div className="relative flex-1 min-w-[200px] max-w-xs">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-[var(--text-muted)]" />
            <input
              type="search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Filter SKU, title, or brand…"
              aria-label="Filter inventory products"
              className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] pl-8 pr-3 py-1.5 text-xs"
            />
          </div>
          <select
            aria-label="Filter inventory status"
            value={stockFilter}
            onChange={(e) => setStockFilter(e.target.value as StockStatus | "")}
            className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-1.5 text-xs"
          >
            <option value="">All Stock Statuses</option>
            <option value="in_stock">In Stock</option>
            <option value="low_stock">Low Stock</option>
            <option value="out_of_stock">Out of Stock</option>
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <input
            type="text"
            value={bulkReason}
            onChange={(e) => setBulkReason(e.target.value)}
            placeholder="Optional audit note"
            aria-label="Bulk stock reason note"
            className="w-40 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-2.5 py-1.5 text-xs"
          />
          <span className="text-[var(--text-secondary)] font-medium">{selectedIds.length} selected:</span>
          {(["in_stock", "low_stock", "out_of_stock"] as StockStatus[]).map((st) => (
            <button
              key={st}
              type="button"
              disabled={selectedIds.length === 0 || bulkMut.isPending}
              onClick={() => bulkMut.mutate(st)}
              className="rc-pressable rounded-lg border border-[var(--border-strong)] bg-[var(--bg-secondary)] px-2.5 py-1.5 font-medium hover:border-[var(--accent)] disabled:opacity-40"
            >
              Set {formatStockLabel(st)}
            </button>
          ))}
        </div>
      </div>

      {/* Inventory Table */}
      <div className="overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--bg-card)] shadow-[var(--shadow-subtle)]">
        <table className="w-full min-w-[780px] text-left text-xs">
          <thead className="border-b border-[var(--border)] bg-[var(--bg-secondary)] text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
            <tr>
              <th className="px-3.5 py-2.5 w-10">
                <button type="button" onClick={toggleAllVisible} aria-label="Toggle select all visible rows">
                  {allVisibleSelected ? <CheckSquare className="h-4 w-4 text-[var(--accent)]" /> : <Square className="h-4 w-4" />}
                </button>
              </th>
              <th className="px-3.5 py-2.5">Product ID</th>
              <th className="px-3.5 py-2.5">Title</th>
              <th className="px-3.5 py-2.5">Brand</th>
              <th className="px-3.5 py-2.5 text-right">Price</th>
              <th className="px-3.5 py-2.5">Current Status</th>
              <th className="px-3.5 py-2.5 text-right">Quick Update</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border)]">
            {items.map((p) => {
              const checked = selectedIds.includes(p.product_id);
              return (
                <tr key={p.product_id} className="hover:bg-[var(--bg-secondary)]/45">
                  <td className="px-3.5 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleId(p.product_id)}
                      aria-label={`Select ${p.product_id}`}
                    >
                      {checked ? <CheckSquare className="h-4 w-4 text-[var(--accent)]" /> : <Square className="h-4 w-4" />}
                    </button>
                  </td>
                  <td className="px-3.5 py-2.5 font-mono-code font-semibold text-[var(--accent)]">{p.product_id}</td>
                  <td className="px-3.5 py-2.5 max-w-[280px] truncate font-medium">{p.title}</td>
                  <td className="px-3.5 py-2.5 text-[var(--text-secondary)]">{p.brand}</td>
                  <td className="px-3.5 py-2.5 text-right tabular-nums">{formatInr(p.price_inr)}</td>
                  <td className="px-3.5 py-2.5 font-medium">{formatStockLabel(p.stock_status)}</td>
                  <td className="px-3.5 py-2.5 text-right">
                    <select
                      aria-label={`Stock status for ${p.product_id}`}
                      value={p.stock_status}
                      disabled={singleStockMut.isPending}
                      onChange={(e) =>
                        singleStockMut.mutate({
                          pid: p.product_id,
                          stock_status: e.target.value as StockStatus,
                        })
                      }
                      className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-2.5 py-1 text-xs"
                    >
                      <option value="in_stock">in_stock</option>
                      <option value="low_stock">low_stock</option>
                      <option value="out_of_stock">out_of_stock</option>
                    </select>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
