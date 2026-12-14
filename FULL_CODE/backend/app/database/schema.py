"""Authoritative SQLite schema and index definitions for RealityCheck 2.0."""

from __future__ import annotations

import sqlite3

SCHEMA_DDL: str = """
CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    title_lower TEXT NOT NULL,
    brand TEXT NOT NULL,
    brand_lower TEXT NOT NULL,
    product_line TEXT,
    product_line_lower TEXT,
    base_product_line TEXT,
    base_product_line_lower TEXT,
    category TEXT NOT NULL,
    category_lower TEXT NOT NULL,
    sub_category TEXT NOT NULL,
    sub_category_lower TEXT NOT NULL,
    description TEXT NOT NULL,
    attributes_json TEXT NOT NULL,
    price_inr INTEGER NOT NULL CHECK (price_inr > 0),
    mrp_inr INTEGER NOT NULL CHECK (mrp_inr >= price_inr),
    discount_inr INTEGER NOT NULL CHECK (discount_inr >= 0),
    stock_status TEXT NOT NULL CHECK (stock_status IN ('in_stock', 'low_stock', 'out_of_stock')),
    rating REAL CHECK (rating IS NULL OR (rating >= 1.0 AND rating <= 5.0)),
    review_count INTEGER NOT NULL CHECK (review_count >= 0)
);

CREATE TABLE IF NOT EXISTS product_attributes (
    product_id TEXT NOT NULL,
    attr_key TEXT NOT NULL,
    value_type TEXT NOT NULL CHECK (value_type IN ('null', 'bool', 'int', 'float', 'str', 'list')),
    value_state TEXT NOT NULL CHECK (value_state IN (
        'null', 'boolean_false', 'boolean_true', 'numeric_zero',
        'numeric_nonzero', 'empty_list', 'non_empty_list', 'empty_string', 'known_string'
    )),
    str_value TEXT,
    str_value_lower TEXT,
    int_value INTEGER,
    float_value REAL,
    bool_value INTEGER CHECK (bool_value IN (0, 1) OR bool_value IS NULL),
    json_value TEXT NOT NULL,
    PRIMARY KEY (product_id, attr_key),
    FOREIGN KEY (product_id) REFERENCES products(product_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS product_attribute_items (
    product_id TEXT NOT NULL,
    attr_key TEXT NOT NULL,
    item_index INTEGER NOT NULL CHECK (item_index >= 0),
    item_type TEXT NOT NULL CHECK (item_type IN ('null', 'bool', 'int', 'float', 'str')),
    str_value TEXT,
    str_value_lower TEXT,
    num_value REAL,
    bool_value INTEGER CHECK (bool_value IN (0, 1) OR bool_value IS NULL),
    PRIMARY KEY (product_id, attr_key, item_index),
    FOREIGN KEY (product_id, attr_key) REFERENCES product_attributes(product_id, attr_key) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS policy_sections (
    section_id TEXT PRIMARY KEY,
    parent_section_id TEXT,
    is_parent INTEGER NOT NULL CHECK (is_parent IN (0, 1)),
    title TEXT NOT NULL,
    heading_markdown TEXT NOT NULL,
    body_text TEXT NOT NULL,
    full_markdown TEXT NOT NULL,
    referenced_sections_json TEXT NOT NULL,
    mentioned_rupee_amounts_json TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    source_file TEXT NOT NULL,
    display_order INTEGER NOT NULL UNIQUE,
    FOREIGN KEY (parent_section_id) REFERENCES policy_sections(section_id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS dataset_metadata (
    meta_key TEXT PRIMARY KEY,
    meta_value TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);
"""

INDEX_DDL: str = """
CREATE INDEX IF NOT EXISTS idx_products_product_id ON products(product_id);
CREATE INDEX IF NOT EXISTS idx_products_title ON products(title);
CREATE INDEX IF NOT EXISTS idx_products_title_lower ON products(title_lower);
CREATE INDEX IF NOT EXISTS idx_products_brand ON products(brand);
CREATE INDEX IF NOT EXISTS idx_products_brand_lower ON products(brand_lower);
CREATE INDEX IF NOT EXISTS idx_products_product_line_lower ON products(product_line_lower, base_product_line_lower);
CREATE INDEX IF NOT EXISTS idx_products_category ON products(category);
CREATE INDEX IF NOT EXISTS idx_products_category_lower ON products(category_lower);
CREATE INDEX IF NOT EXISTS idx_products_sub_category ON products(sub_category);
CREATE INDEX IF NOT EXISTS idx_products_sub_category_lower ON products(sub_category_lower);
CREATE INDEX IF NOT EXISTS idx_products_price_inr ON products(price_inr);
CREATE INDEX IF NOT EXISTS idx_products_mrp_inr ON products(mrp_inr);
CREATE INDEX IF NOT EXISTS idx_products_stock_status ON products(stock_status);
CREATE INDEX IF NOT EXISTS idx_products_rating ON products(rating);
CREATE INDEX IF NOT EXISTS idx_products_review_count ON products(review_count);

CREATE INDEX IF NOT EXISTS idx_product_attrs_product_id ON product_attributes(product_id);
CREATE INDEX IF NOT EXISTS idx_product_attrs_key_str ON product_attributes(attr_key, value_type, str_value_lower);
CREATE INDEX IF NOT EXISTS idx_product_attrs_key_num ON product_attributes(attr_key, value_type, float_value);
CREATE INDEX IF NOT EXISTS idx_product_attrs_key_bool ON product_attributes(attr_key, value_type, bool_value);
CREATE INDEX IF NOT EXISTS idx_product_attrs_key_state ON product_attributes(attr_key, value_state);

CREATE INDEX IF NOT EXISTS idx_product_attr_items_key_str ON product_attribute_items(attr_key, str_value_lower);
CREATE INDEX IF NOT EXISTS idx_policy_parent_order ON policy_sections(parent_section_id, display_order);
"""


def initialize_schema(conn: sqlite3.Connection) -> None:
    """Create all tables with foreign keys enabled."""
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.executescript(SCHEMA_DDL)


def create_indexes(conn: sqlite3.Connection) -> None:
    """Create all lookup and filter indexes."""
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.executescript(INDEX_DDL)
