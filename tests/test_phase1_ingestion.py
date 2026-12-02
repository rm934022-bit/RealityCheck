import csv
import json
from pathlib import Path

from backend.app.db.database import get_connection
from backend.app.ingestion.ingest import ingest_dataset


def test_dev_dataset_and_policy_ingestion(tmp_path: Path) -> None:
    db_file = tmp_path / "test_rc.db"
    summary = ingest_dataset(
        source_dir=Path("data/dev"),
        db_path=db_file,
        mapping_path=Path("data/schema_mapping.json"),
    )

    assert summary["status"] == "ok"
    assert summary["products_ingested"] >= 50
    assert summary["policies_ingested"] == 8
    assert summary["is_synthetic"] is True
    assert summary["is_demonstration_policy"] is True

    with get_connection(db_file) as conn:
        count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        assert count == summary["products_ingested"]

        shirt = conn.execute("SELECT * FROM products WHERE id = 'RC-APP-101'").fetchone()
        assert shirt is not None
        assert shirt["price_inr"] == 1299.0
        assert shirt["color"] == "Black"
        assert shirt["material"] == "Cotton"
        assert shirt["in_stock"] == 1

        fts_hits = conn.execute(
            "SELECT id FROM products_fts WHERE products_fts MATCH 'Oxford'"
        ).fetchall()
        assert any(r["id"] == "RC-APP-101" for r in fts_hits)


def test_csv_ingestion_with_alternate_headers(tmp_path: Path) -> None:
    source_dir = tmp_path / "official_like"
    source_dir.mkdir(parents=True, exist_ok=True)

    csv_path = source_dir / "catalogue.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "sku",
                "product_name",
                "desc",
                "main_category",
                "manufacturer",
                "selling_price",
                "qty",
                "stars",
                "colour",
                "fabric",
                "sizes",
                "custom_spec",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "sku": "OFF-1001",
                "product_name": "Heritage Indigo Cotton Shirt",
                "desc": "Soft indigo woven cotton shirt",
                "main_category": "Apparel",
                "manufacturer": "Heritage",
                "selling_price": "₹1,450",
                "qty": "5",
                "stars": "4.6",
                "colour": "Blue",
                "fabric": "Cotton",
                "sizes": "S,M,L",
                "custom_spec": "Pre-shrunk",
            }
        )

    md_path = source_dir / "policies.md"
    md_path.write_text(
        "## POL-RET-99: Official 10-Day Return Policy\nItems must be returned unused within 10 days.\n",
        encoding="utf-8",
    )

    db_file = tmp_path / "official_test.db"
    summary = ingest_dataset(
        source_dir=source_dir,
        db_path=db_file,
        mapping_path=Path("data/schema_mapping.json"),
    )
    assert summary["products_ingested"] == 1
    assert summary["policies_ingested"] == 1
    assert summary["is_synthetic"] is False
    assert summary["is_demonstration_policy"] is False

    with get_connection(db_file) as conn:
        row = conn.execute("SELECT * FROM products WHERE id = 'OFF-1001'").fetchone()
        assert row["title"] == "Heritage Indigo Cotton Shirt"
        assert row["price_inr"] == 1450.0
        assert row["in_stock"] == 1
        assert json.loads(row["size_options_json"]) == ["S", "M", "L"]
        assert json.loads(row["attributes_json"])["custom_spec"] == "Pre-shrunk"
