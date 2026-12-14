# RealityCheck 2.0 — Official Dataset Profile Report

- **Generated (UTC):** `2026-12-12T05:46:14.482856+00:00`
- **Team:** Infinity Matrix
- **Competition:** ZENITH'26 — RT-03 / R3 (Saffron Retail Group)

## 1. Catalogue Overview

| Metric | Value |
|---|---|
| Total Products (`catalogue.csv`) | **5,000** |
| Unique Product IDs | **5,000** |
| CSV vs JSONL Exact Equivalence | **`True`** (0 diffs) |
| Distinct Categories | **10** |
| Distinct Sub-categories | **91** |
| Distinct Brands | **51** |
| Rated Products | **4,634** |
| Unrated (`rating = null`, `review_count = 0`) | **366** |
| Duplicate Title Groups | **25** (50 SKUs) |
| Multi-Variant Product Line Groups | **1,562** (3,784 SKUs) |

## 2. Stock Status Distribution

| Stock Status | Count | Share | Orderable |
|---|---|---|---|
| `in_stock` | 3,882 | 77.64% | Yes |
| `low_stock` | 534 | 10.68% | Yes |
| `out_of_stock` | 584 | 11.68% | No (Policy 2.5) |

## 3. Category Distribution

| Category | Product Count | Share |
|---|---|---|
| Apparel | 900 | 18.00% |
| Home & Kitchen | 650 | 13.00% |
| Beauty & Personal Care | 550 | 11.00% |
| Footwear | 550 | 11.00% |
| Electronics Accessories | 450 | 9.00% |
| Sports & Fitness | 450 | 9.00% |
| Bags & Luggage | 400 | 8.00% |
| Small Appliances | 350 | 7.00% |
| Stationery & Office | 350 | 7.00% |
| Toys & Games | 350 | 7.00% |

## 4. Top 20 Sub-categories & Brands

### Top 20 Sub-categories

| Sub-category | Count |
|---|---|
| T-Shirts | 151 |
| Running Shoes | 126 |
| Kurtis | 118 |
| Kurtas | 107 |
| Shirts | 107 |
| Backpacks | 100 |
| Sneakers | 88 |
| Face Wash | 86 |
| Jeans | 86 |
| Water Bottles | 86 |
| Yoga Mats | 82 |
| Walking Shoes | 80 |
| Wireless Earbuds | 78 |
| Track Pants | 75 |
| Dumbbells | 72 |
| Bedsheets | 71 |
| Pressure Cookers | 71 |
| Shampoo | 71 |
| Trolley Bags | 71 |
| Notebooks | 69 |

### Top 20 Brands (out of 51)

| Brand | Count |
|---|---|
| Kitchora | 228 |
| Threadcraft | 188 |
| Northline | 166 |
| Kesariya | 158 |
| Tanvika | 148 |
| Rasoiya | 138 |
| Sanchayo | 137 |
| Trailnest | 135 |
| Saanjh | 127 |
| Ironnest | 121 |
| Runvex | 115 |
| Urbanloom | 113 |
| Sootli | 110 |
| Kadambh | 109 |
| Herbique | 108 |
| Chargit | 107 |
| Gharkraft | 105 |
| Trekora | 100 |
| Groomex | 99 |
| Stepzo | 99 |

## 5. Price, MRP, Discount & Rating Distributions

| Metric | Min | P25 | Median (P50) | Mean | P75 | P95 | Max |
|---|---|---|---|---|---|---|---|
| Selling Price (`price_inr`, ₹) | 29 | 439 | 779 | 1120.16 | 1399 | 3139.5 | 13499 |
| MRP (`mrp_inr`, ₹) | 49 | 599 | 1099 | 1475.11 | 1899 | 3899 | 13599 |
| Discount (`mrp_inr - price_inr`, ₹) | 0 | 20 | 200 | 354.95 | 460 | 1250 | 5820 |
| Rating (rated items, n=4,634) | 1.4 | 3.7 | 4 | 4.03 | 4.4 | 4.9 | 5 |

- **Discounted Products (`price_inr < mrp_inr`):** 3,758
- **Full-Price Products (`price_inr == mrp_inr`):** 1,242

## 6. Structured Attributes Profile

- **Distinct Attribute Keys:** 158
- **Total Populated Attribute Key-Value Pairs:** 25,143
- **Value Types:** `{"bool": 2352, "float": 367, "int": 5384, "list": 1418, "str": 15622}`
- **Value States:** `{"boolean_false": 1000, "boolean_true": 1352, "known_string": 15622, "non_empty_list": 1418, "numeric_nonzero": 5751}`

### Top 25 Most Frequent Attribute Keys

| Attribute Key | Products With Key | Value Types |
|---|---|---|
| `colour` | 3,699 | `str`:3699 |
| `material` | 2,577 | `str`:2577 |
| `gender` | 1,643 | `str`:1643 |
| `sizes` | 1,418 | `list`:1418 |
| `warranty_months` | 1,007 | `int`:1007 |
| `pattern` | 711 | `str`:711 |
| `upper_material` | 550 | `str`:550 |
| `sole_material` | 510 | `str`:510 |
| `pack_of` | 496 | `int`:496 |
| `sleeve` | 483 | `str`:483 |
| `fit` | 445 | `str`:445 |
| `closure` | 398 | `str`:398 |
| `wattage_w` | 393 | `int`:393 |
| `occasion` | 390 | `str`:390 |
| `volume_ml` | 378 | `int`:378 |
| `care` | 341 | `str`:341 |
| `age_group` | 337 | `str`:337 |
| `capacity_l` | 335 | `float`:78, `int`:257 |
| `key_ingredient` | 264 | `str`:264 |
| `weight_g` | 230 | `float`:36, `int`:194 |
| `pieces` | 229 | `int`:229 |
| `water_resistant` | 202 | `bool`:202 |
| `skin_type` | 193 | `str`:193 |
| `induction_compatible` | 178 | `bool`:178 |
| `diameter_cm` | 164 | `int`:164 |

## 7. Duplicate Titles & Product Variant Groups

- **Duplicate Title Groups:** 25 groups covering 50 distinct SKUs (preserved as separate variants, never merged).
- **Identifiable Product Lines:** 5,000 / 5,000 products.
- **Multi-Variant Product Line Groups:** 1,562 groups (1,172 vary in price, 687 vary in stock status).

### Sample Duplicate Title Groups

| Title | SKU Count | Product IDs | Distinguishing Attributes |
|---|---|---|---|
| Gharkraft ZenMini Opal Glass Dinner Set - 40 Pieces | 2 | `SKU-CQ0Y35K4`, `SKU-NN6JPKFG` | `colour` |
| Glowveda AeroFlex Mint Lip Balm 4.5 g | 2 | `SKU-5XK0ZM5U`, `SKU-DP8CC10Q` | `pack_of` |
| Glowveda GlideGo Cherry Lip Balm 4.5 g | 2 | `SKU-03TFZ2E5`, `SKU-VE054I60` | `pack_of` |
| Glowveda HaloEdge Unflavoured Lip Balm 4.5 g | 2 | `SKU-1E64OH1J`, `SKU-E9ZMC1KZ` | `pack_of` |
| Glowveda QuillNeo Cherry Lip Balm 4.5 g | 2 | `SKU-J2DT827P`, `SKU-XACXJAN6` | `pack_of` |
| Groomex FrostFusion Mint Lip Balm 4.5 g | 2 | `SKU-GT2GYOXX`, `SKU-HZ4FH0CG` | `pack_of` |
| Herbique RippleBolt Strawberry Lip Balm 4.5 g | 2 | `SKU-C15FBHJA`, `SKU-NWA2Y81R` | `pack_of` |
| Herbique UrbanPro Mint Lip Balm 4.5 g | 2 | `SKU-DIG58GW0`, `SKU-HYYKRIKT` | `pack_of` |
| Kitchora AmberGo Melamine Dinner Set - 40 Pieces | 2 | `SKU-JICWSLG0`, `SKU-P7MGVCOQ` | `colour` |
| Kitchora DuneWave Opal Glass Dinner Set - 24 Pieces | 2 | `SKU-8VI8CH7N`, `SKU-SOFJGB7E` | `colour` |

## 8. Store Policy (`policy.md`)

- **Document Title:** Saffron Retail Group — Online Store Policies
- **Policy Version:** `1 October 2026`
- **Parent Sections:** **8**
- **Subsections:** **30**
- **Total addressable section records:** **38**

## 9. Official Question Datasets

| Split | Questions | Conversations | Single-Turn Convs | Multi-Turn Convs | Turns in Multi-Turn |
|---|---|---|---|---|---|
| Development (`questions_dev.csv`) | 40 | 38 | 36 | 2 | 4 |
| Test (`questions_test.csv`) | 150 | 137 | 129 | 8 | 21 |
