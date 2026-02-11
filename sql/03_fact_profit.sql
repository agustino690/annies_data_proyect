/* =========================================================
   03_fact_profit.sql
   Hecho analítico con revenue, cogs, profit, margin
   ========================================================= */

USE AnnieMagicNumbers;
GO

IF OBJECT_ID('an.fact_sales_profit', 'U') IS NOT NULL DROP TABLE an.fact_sales_profit;
GO

CREATE TABLE an.fact_sales_profit (
    fact_id                  BIGINT IDENTITY(1,1) PRIMARY KEY,
    sales_date               DATE          NULL,
    product_id               INT           NOT NULL,
    brand_id                 INT           NOT NULL,
    vendor_id                INT           NULL,

    sales_qty                DECIMAL(18,6) NULL,
    unit_sell_price          DECIMAL(18,6) NULL,
    sales_dollars            DECIMAL(18,6) NULL,

    unit_cost                DECIMAL(18,6) NULL,
    cogs_dollars             DECIMAL(18,6) NULL,
    profit_dollars           DECIMAL(18,6) NULL,
    margin_pct               DECIMAL(18,6) NULL,

    cost_source              NVARCHAR(50)  NULL,
    load_ts                  DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),

    CONSTRAINT FK_fact_product FOREIGN KEY (product_id) REFERENCES an.dim_product(product_id),
    CONSTRAINT FK_fact_brand   FOREIGN KEY (brand_id)   REFERENCES an.dim_brand(brand_id),
    CONSTRAINT FK_fact_vendor  FOREIGN KEY (vendor_id)  REFERENCES an.dim_vendor(vendor_id)
);
GO

/* Índices útiles */
CREATE INDEX IX_fact_sales_date ON an.fact_sales_profit(sales_date);
CREATE INDEX IX_fact_product_id ON an.fact_sales_profit(product_id);
CREATE INDEX IX_fact_brand_id   ON an.fact_sales_profit(brand_id);
GO

/************************************************************
 Regla de costo:
 1) purchase_prices.purchase_price
 2) purchase_prices.price
 3) purchases.purchase_price (promedio por product+vendor)
 4) 0 (si no hay costo)
************************************************************/

;WITH pp AS (
    SELECT
        brand,
        description,
        size,
        vendor_no,
        MAX(NULLIF(purchase_price, 0)) AS purchase_price_max,
        MAX(NULLIF(price, 0))          AS fallback_price_max
    FROM an.stg_purchase_prices
    GROUP BY brand, description, size, vendor_no
),
purch AS (
    SELECT
        brand,
        description,
        size,
        vendor_no,
        AVG(NULLIF(purchase_price, 0)) AS avg_purchase_price
    FROM an.stg_purchases
    GROUP BY brand, description, size, vendor_no
),
base AS (
    SELECT
        s.sales_date,
        dp.product_id,
        db.brand_id,
        dv.vendor_id,

        s.sales_quantity AS sales_qty,
        s.sales_price    AS unit_sell_price,
        s.sales_dollars,

        COALESCE(
            pp.purchase_price_max,
            pp.fallback_price_max,
            purch.avg_purchase_price,
            0
        ) AS unit_cost,

        CASE
            WHEN pp.purchase_price_max IS NOT NULL THEN 'purchase_prices.purchase_price'
            WHEN pp.fallback_price_max IS NOT NULL THEN 'purchase_prices.price'
            WHEN purch.avg_purchase_price IS NOT NULL THEN 'purchases.avg_purchase_price'
            ELSE 'default_zero'
        END AS cost_source
    FROM an.stg_sales s
    INNER JOIN an.dim_product dp
        ON dp.brand = s.brand
       AND dp.description = s.description
       AND ISNULL(dp.size,'') = ISNULL(s.size,'')

    INNER JOIN an.dim_brand db
        ON db.brand = s.brand

    LEFT JOIN an.dim_vendor dv
        ON dv.vendor_no = s.vendor_no

    LEFT JOIN pp
        ON pp.brand = s.brand
       AND pp.description = s.description
       AND ISNULL(pp.size,'') = ISNULL(s.size,'')
       AND ISNULL(pp.vendor_no,'') = ISNULL(s.vendor_no,'')

    LEFT JOIN purch
        ON purch.brand = s.brand
       AND purch.description = s.description
       AND ISNULL(purch.size,'') = ISNULL(s.size,'')
       AND ISNULL(purch.vendor_no,'') = ISNULL(s.vendor_no,'')
)
INSERT INTO an.fact_sales_profit (
    sales_date,
    product_id,
    brand_id,
    vendor_id,
    sales_qty,
    unit_sell_price,
    sales_dollars,
    unit_cost,
    cogs_dollars,
    profit_dollars,
    margin_pct,
    cost_source
)
SELECT
    sales_date,
    product_id,
    brand_id,
    vendor_id,
    sales_qty,
    unit_sell_price,
    sales_dollars,
    unit_cost,
    (ISNULL(sales_qty,0) * ISNULL(unit_cost,0)) AS cogs_dollars,
    (ISNULL(sales_dollars,0) - (ISNULL(sales_qty,0) * ISNULL(unit_cost,0))) AS profit_dollars,
    CASE
        WHEN ISNULL(sales_dollars,0) = 0 THEN NULL
        ELSE (ISNULL(sales_dollars,0) - (ISNULL(sales_qty,0) * ISNULL(unit_cost,0))) / NULLIF(sales_dollars,0)
    END AS margin_pct,
    cost_source
FROM base;
GO
