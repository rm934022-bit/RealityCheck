import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus, Save, Trash2 } from "lucide-react";
import { ApiError, api } from "@/api/client";
import type { AdminAttributeSchemaItem, StockStatus } from "@/api/types";
import { formatAttributeLabel } from "@/lib/utils";
import { useUIStore } from "@/store/useUIStore";

type AttrValueState = Record<string, unknown>;

export default function AdminProductFormPage() {
  const { id } = useParams<{ id?: string }>();
  const isEdit = Boolean(id);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { showToast } = useUIStore();

  const [productId, setProductId] = useState("");
  const [title, setTitle] = useState("");
  const [brand, setBrand] = useState("");
  const [category, setCategory] = useState("");
  const [subCategory, setSubCategory] = useState("");
  const [description, setDescription] = useState("");
  const [priceInr, setPriceInr] = useState("999");
  const [mrpInr, setMrpInr] = useState("1499");
  const [stockStatus, setStockStatus] = useState<StockStatus>("in_stock");
  const [rating, setRating] = useState("");
  const [reviewCount, setReviewCount] = useState("0");
  const [attributes, setAttributes] = useState<AttrValueState>({});
  const [attrToAdd, setAttrToAdd] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const schemaQ = useQuery({
    queryKey: ["admin-schema"],
    queryFn: ({ signal }) => api.admin.getSchema(signal),
  });

  const existingQ = useQuery({
    queryKey: ["admin-product", id],
    queryFn: ({ signal }) => api.admin.getProduct(id!, signal),
    enabled: isEdit && Boolean(id),
  });

  useEffect(() => {
    if (!isEdit && schemaQ.data && !category) {
      const firstCat = schemaQ.data.categories[0] ?? "";
      setCategory(firstCat);
      setSubCategory((schemaQ.data.sub_categories_by_category[firstCat] ?? [])[0] ?? "");
    }
  }, [isEdit, schemaQ.data, category]);

  useEffect(() => {
    if (isEdit && existingQ.data) {
      const p = existingQ.data;
      setProductId(p.product_id);
      setTitle(p.title);
      setBrand(p.brand);
      setCategory(p.category);
      setSubCategory(p.sub_category);
      setDescription(p.description);
      setPriceInr(String(p.price_inr));
      setMrpInr(String(p.mrp_inr));
      setStockStatus(p.stock_status);
      setRating(p.rating !== null ? String(p.rating) : "");
      setReviewCount(String(p.review_count));
      setAttributes(p.attributes ?? {});
    }
  }, [isEdit, existingQ.data]);

  const subCats = useMemo(
    () => (category && schemaQ.data ? schemaQ.data.sub_categories_by_category[category] ?? [] : []),
    [category, schemaQ.data],
  );

  const attrSpecMap = useMemo(() => {
    const m = new Map<string, AdminAttributeSchemaItem>();
    for (const a of schemaQ.data?.attributes ?? []) {
      m.set(a.key, a);
    }
    return m;
  }, [schemaQ.data]);

  // Applicable category/subcategory attributes sorted cleanly
  const suggestedAttrSpecs = useMemo(() => {
    const all = schemaQ.data?.attributes ?? [];
    return all
      .filter((a) => {
        if (subCategory && a.applicable_sub_categories.includes(subCategory)) return true;
        if (category && a.applicable_categories.includes(category)) return true;
        return false;
      })
      .sort((a, b) => b.populated_count - a.populated_count);
  }, [schemaQ.data, category, subCategory]);

  const availableAddableAttrs = useMemo(
    () => suggestedAttrSpecs.filter((a) => !(a.key in attributes)),
    [suggestedAttrSpecs, attributes],
  );

  const saveMut = useMutation({
    mutationFn: async () => {
      const pNum = Number(priceInr);
      const mNum = Number(mrpInr);
      const rcNum = Number(reviewCount);
      if (!Number.isInteger(pNum) || pNum <= 0) {
        throw new Error("Selling price must be a positive whole integer.");
      }
      if (!Number.isInteger(mNum) || mNum < pNum) {
        throw new Error("MRP must be a whole integer greater than or equal to selling price.");
      }
      if (!Number.isInteger(rcNum) || rcNum < 0) {
        throw new Error("Review count must be a non-negative integer.");
      }
      const parsedRating = rating.trim() ? Number(rating.trim()) : null;
      if (parsedRating !== null && (Number.isNaN(parsedRating) || parsedRating < 1 || parsedRating > 5)) {
        throw new Error("Rating must be blank (unknown) or between 1.0 and 5.0.");
      }
      if (parsedRating !== null && rcNum === 0) {
        throw new Error("Cannot set a customer rating when review count is 0.");
      }

      // Preserve typed attributes & keep omitted/empty values absent (never coerce missing to false/zero)
      const cleanedAttrs: Record<string, unknown> = {};
      for (const [ak, rawVal] of Object.entries(attributes)) {
        if (rawVal === undefined || rawVal === null || rawVal === "") continue;
        cleanedAttrs[ak] = rawVal;
      }

      if (isEdit && id) {
        return api.admin.updateProduct(id, {
          title: title.trim(),
          brand: brand.trim(),
          category,
          sub_category: subCategory,
          description: description.trim(),
          attributes: cleanedAttrs,
          price_inr: pNum,
          mrp_inr: mNum,
          stock_status: stockStatus,
          rating: parsedRating,
          review_count: rcNum,
        });
      }
      return api.admin.createProduct({
        product_id: productId.trim() ? productId.trim().toUpperCase() : null,
        title: title.trim(),
        brand: brand.trim(),
        category,
        sub_category: subCategory,
        description: description.trim(),
        attributes: cleanedAttrs,
        price_inr: pNum,
        mrp_inr: mNum,
        stock_status: stockStatus,
        rating: parsedRating,
        review_count: rcNum,
      });
    },
    onSuccess: (res) => {
      setFormError(null);
      void qc.invalidateQueries();
      const targetPid = res.product?.product_id ?? id ?? "";
      showToast(
        `${isEdit ? "Updated" : "Created"} ${targetPid} · Synced (rev ${res.sync_status.revision} in ${res.sync_status.last_sync_duration_ms} ms)`,
        "success",
      );
      navigate("/admin/catalogue");
    },
    onError: (err) => {
      setFormError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : "Validation failed.");
    },
  });

  if (isEdit && existingQ.isLoading) {
    return <div className="py-10 text-sm text-[var(--text-secondary)]">Loading sandbox product…</div>;
  }

  if (isEdit && (existingQ.isError || !existingQ.data)) {
    return (
      <div className="rounded-xl border border-[var(--danger)]/35 bg-[var(--danger-bg)] p-4 text-sm text-[var(--danger)]">
        Product {id} not found in the sandbox catalogue.
      </div>
    );
  }

  const renderAttributeControl = (key: string, val: unknown) => {
    const spec = attrSpecMap.get(key);
    const vtypes = spec?.value_types ?? [typeof val === "boolean" ? "bool" : typeof val === "number" ? "float" : Array.isArray(val) ? "list" : "str"];
    const primaryType = vtypes.includes("bool")
      ? "bool"
      : vtypes.includes("list")
        ? "list"
        : vtypes.includes("int") || vtypes.includes("float")
          ? "num"
          : "str";

    return (
      <div key={key} className="grid gap-2 sm:grid-cols-12 items-center rounded-xl border border-[var(--border)] bg-[var(--bg-main)] p-3">
        <div className="sm:col-span-4 min-w-0">
          <p className="text-xs font-medium text-[var(--text-primary)] truncate">
            {formatAttributeLabel(key)}
            {spec?.observed_unit ? <span className="ml-1 text-[var(--text-secondary)]">({spec.observed_unit})</span> : null}
          </p>
          <p className="font-mono-code text-[11px] text-[var(--text-muted)]">
            {key} · {vtypes.join("/")}
          </p>
        </div>

        <div className="sm:col-span-7">
          {primaryType === "bool" ? (
            <select
              aria-label={key}
              value={val === true ? "true" : val === false ? "false" : ""}
              onChange={(e) => {
                const v = e.target.value;
                setAttributes((cur) => {
                  const next = { ...cur };
                  if (v === "") delete next[key];
                  else next[key] = v === "true";
                  return next;
                });
              }}
              className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1.5 text-xs"
            >
              <option value="">Not specified (unknown)</option>
              <option value="true">Yes (true)</option>
              <option value="false">No (false)</option>
            </select>
          ) : primaryType === "num" ? (
            <input
              type="number"
              step={vtypes.includes("float") ? "any" : "1"}
              aria-label={key}
              value={val === undefined || val === null ? "" : String(val)}
              onChange={(e) => {
                const raw = e.target.value;
                setAttributes((cur) => {
                  const next = { ...cur };
                  if (!raw.trim()) {
                    delete next[key];
                  } else {
                    next[key] = vtypes.includes("float") ? Number(raw) : parseInt(raw, 10);
                  }
                  return next;
                });
              }}
              placeholder="Leave blank if unknown"
              className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1.5 text-xs tabular-nums"
            />
          ) : primaryType === "list" ? (
            <input
              type="text"
              aria-label={key}
              value={Array.isArray(val) ? val.join(", ") : String(val ?? "")}
              onChange={(e) => {
                const raw = e.target.value;
                setAttributes((cur) => {
                  const parts = raw
                    .split(",")
                    .map((s) => s.trim())
                    .filter(Boolean);
                  const next = { ...cur };
                  if (parts.length === 0) delete next[key];
                  else next[key] = parts;
                  return next;
                });
              }}
              placeholder="Comma-separated items (e.g. S, M, L)"
              className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1.5 text-xs"
            />
          ) : (
            <input
              type="text"
              aria-label={key}
              value={val === undefined || val === null ? "" : String(val)}
              onChange={(e) => {
                const raw = e.target.value;
                setAttributes((cur) => {
                  const next = { ...cur };
                  if (!raw) delete next[key];
                  else next[key] = raw;
                  return next;
                });
              }}
              placeholder={spec?.sample_values?.[0] ? `e.g. ${String(spec.sample_values[0])}` : "Value"}
              className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1.5 text-xs"
            />
          )}
        </div>

        <div className="sm:col-span-1 text-right">
          <button
            type="button"
            onClick={() =>
              setAttributes((cur) => {
                const next = { ...cur };
                delete next[key];
                return next;
              })
            }
            aria-label={`Remove attribute ${key}`}
            className="rounded-lg p-1.5 text-[var(--text-secondary)] hover:bg-[var(--danger-bg)] hover:text-[var(--danger)]"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>
    );
  };

  return (
    <div className="max-w-4xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link
            to="/admin/catalogue"
            className="inline-flex items-center gap-1 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Catalogue
          </Link>
          <h1 className="mt-1 rc-page-heading text-[var(--text-primary)]">
            {isEdit ? `Edit Product · ${productId}` : "Add New Sandbox Product"}
          </h1>
        </div>
      </div>

      {formError && (
        <div role="alert" className="rounded-xl border border-[var(--danger)]/35 bg-[var(--danger-bg)] p-3.5 text-xs text-[var(--danger)]">
          {formError}
        </div>
      )}

      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          saveMut.mutate();
        }}
        className="space-y-6 rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-card)] p-6 shadow-[var(--shadow-subtle)]"
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <label htmlFor="prod-sku" className="block text-xs font-medium text-[var(--text-secondary)]">
              Product ID {isEdit ? "(Immutable)" : "(Optional — auto-generates collision-safe SKU if blank)"}
            </label>
            <input
              id="prod-sku"
              type="text"
              readOnly={isEdit}
              value={productId}
              onChange={(e) => setProductId(e.target.value)}
              placeholder="e.g. SKU-SBX90001"
              className={`w-full rounded-xl border border-[var(--border-strong)] px-3 py-2 font-mono-code text-xs ${
                isEdit ? "bg-[var(--bg-secondary)] text-[var(--text-secondary)]" : "bg-[var(--bg-main)]"
              }`}
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="prod-brand" className="block text-xs font-medium text-[var(--text-secondary)]">
              Brand *
            </label>
            <input
              id="prod-brand"
              type="text"
              required
              list="admin-brand-list"
              value={brand}
              onChange={(e) => setBrand(e.target.value)}
              className="w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-xs"
            />
            <datalist id="admin-brand-list">
              {(schemaQ.data?.brands ?? []).map((b) => (
                <option key={b} value={b} />
              ))}
            </datalist>
          </div>

          <div className="sm:col-span-2 space-y-1.5">
            <label htmlFor="prod-title" className="block text-xs font-medium text-[var(--text-secondary)]">
              Product Title *
            </label>
            <input
              id="prod-title"
              type="text"
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-sm"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="prod-category" className="block text-xs font-medium text-[var(--text-secondary)]">
              Category *
            </label>
            <select
              id="prod-category"
              required
              value={category}
              onChange={(e) => {
                const nextCat = e.target.value;
                setCategory(nextCat);
                const allowedSubs = schemaQ.data?.sub_categories_by_category[nextCat] ?? [];
                setSubCategory(allowedSubs[0] ?? "");
              }}
              className="w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-xs"
            >
              {(schemaQ.data?.categories ?? []).map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="prod-subcat" className="block text-xs font-medium text-[var(--text-secondary)]">
              Subcategory *
            </label>
            <select
              id="prod-subcat"
              required
              value={subCategory}
              onChange={(e) => setSubCategory(e.target.value)}
              className="w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-xs"
            >
              {subCats.map((sc) => (
                <option key={sc} value={sc}>
                  {sc}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="prod-price" className="block text-xs font-medium text-[var(--text-secondary)]">
              Selling Price (₹ integer &gt; 0) *
            </label>
            <input
              id="prod-price"
              type="number"
              min={1}
              step={1}
              required
              value={priceInr}
              onChange={(e) => setPriceInr(e.target.value)}
              className="w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-xs tabular-nums"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="prod-mrp" className="block text-xs font-medium text-[var(--text-secondary)]">
              MRP (₹ integer ≥ selling price) *
            </label>
            <input
              id="prod-mrp"
              type="number"
              min={1}
              step={1}
              required
              value={mrpInr}
              onChange={(e) => setMrpInr(e.target.value)}
              className="w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-xs tabular-nums"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="prod-stock" className="block text-xs font-medium text-[var(--text-secondary)]">
              Stock Availability Status *
            </label>
            <select
              id="prod-stock"
              value={stockStatus}
              onChange={(e) => setStockStatus(e.target.value as StockStatus)}
              className="w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-xs"
            >
              <option value="in_stock">in_stock (In stock)</option>
              <option value="low_stock">low_stock (Low stock)</option>
              <option value="out_of_stock">out_of_stock (Out of stock)</option>
            </select>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <label htmlFor="prod-rating" className="block text-xs font-medium text-[var(--text-secondary)]">
                Rating (1.0–5.0 or blank)
              </label>
              <input
                id="prod-rating"
                type="number"
                min={1}
                max={5}
                step={0.1}
                value={rating}
                onChange={(e) => setRating(e.target.value)}
                placeholder="Unknown"
                className="w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-xs tabular-nums"
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="prod-reviews" className="block text-xs font-medium text-[var(--text-secondary)]">
                Review Count
              </label>
              <input
                id="prod-reviews"
                type="number"
                min={0}
                step={1}
                required
                value={reviewCount}
                onChange={(e) => setReviewCount(e.target.value)}
                className="w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-xs tabular-nums"
              />
            </div>
          </div>

          <div className="sm:col-span-2 space-y-1.5">
            <label htmlFor="prod-desc" className="block text-xs font-medium text-[var(--text-secondary)]">
              Description *
            </label>
            <textarea
              id="prod-desc"
              rows={3}
              required
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-xs"
            />
          </div>
        </div>

        {/* Typed Category-Specific Attributes Section */}
        <div className="space-y-3 border-t border-[var(--border)] pt-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="rc-card-heading text-[var(--text-primary)]">Category-Specific Typed Attributes</h2>
              <p className="text-xs text-[var(--text-secondary)]">
                Missing attributes stay unknown (not coerced to false or zero).
              </p>
            </div>
            <div className="flex items-center gap-2">
              <select
                aria-label="Add typed attribute"
                value={attrToAdd}
                onChange={(e) => setAttrToAdd(e.target.value)}
                className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-2.5 py-1.5 text-xs"
              >
                <option value="">Select attribute to add…</option>
                {availableAddableAttrs.map((a) => (
                  <option key={a.key} value={a.key}>
                    {formatAttributeLabel(a.key)} ({a.value_types.join("/")})
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={!attrToAdd}
                onClick={() => {
                  if (!attrToAdd) return;
                  const spec = attrSpecMap.get(attrToAdd);
                  const initVal = spec?.value_types.includes("list") ? [] : "";
                  setAttributes((cur) => ({ ...cur, [attrToAdd]: initVal }));
                  setAttrToAdd("");
                }}
                className="rc-pressable inline-flex items-center gap-1 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-secondary)] px-3 py-1.5 text-xs font-medium disabled:opacity-40"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                Add Field
              </button>
            </div>
          </div>

          {Object.keys(attributes).length === 0 ? (
            <p className="rounded-xl border border-dashed border-[var(--border-strong)] p-4 text-xs text-[var(--text-secondary)]">
              No attributes set yet. Use "Add Field" above to populate typed category specifications.
            </p>
          ) : (
            <div className="space-y-2">
              {Object.entries(attributes).map(([k, v]) => renderAttributeControl(k, v))}
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-3 border-t border-[var(--border)] pt-4">
          <Link
            to="/admin/catalogue"
            className="rounded-xl border border-[var(--border-strong)] px-4 py-2 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          >
            Cancel
          </Link>
          <button
            type="submit"
            disabled={saveMut.isPending}
            className="rc-pressable inline-flex items-center gap-1.5 rounded-xl bg-[var(--accent)] px-5 py-2 text-xs font-medium text-white hover:bg-[var(--accent-hover)] disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" aria-hidden="true" />
            {saveMut.isPending ? "Saving & Synchronizing Indexes…" : isEdit ? "Save Changes & Sync Indexes" : "Create Product & Sync Indexes"}
          </button>
        </div>
      </form>
    </div>
  );
}
