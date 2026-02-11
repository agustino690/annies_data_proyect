/* =========================================================
   05_report_queries.sql
   Queries finales para entregar en el challenge
   ========================================================= */

USE AnnieMagicNumbers;
GO

/* 1) Top 10 productos por profit ($) */
SELECT TOP 10
    brand,
    description,
    size,
    revenue,
    cogs,
    profit_dollars,
    margin_pct
FROM an.vw_product_profitability
ORDER BY profit_dollars DESC;
GO

/* 1b) Top 10 productos por margin (%) con filtro mínimo de revenue */
SELECT TOP 10
    brand,
    description,
    size,
    revenue,
    cogs,
    profit_dollars,
    margin_pct
FROM an.vw_product_profitability
WHERE revenue >= 1000
ORDER BY margin_pct DESC;
GO

/* 2) Top 10 marcas por profit ($) */
SELECT TOP 10
    brand,
    revenue,
    cogs,
    profit_dollars,
    margin_pct
FROM an.vw_brand_profitability
ORDER BY profit_dollars DESC;
GO

/* 2b) Top 10 marcas por margin (%) con filtro mínimo de revenue */
SELECT TOP 10
    brand,
    revenue,
    cogs,
    profit_dollars,
    margin_pct
FROM an.vw_brand_profitability
WHERE revenue >= 5000
ORDER BY margin_pct DESC;
GO

/* 3) Qué marcas / productos dropear por pérdida */
SELECT
    entity_level,
    brand,
    entity_name,
    revenue,
    profit_dollars,
    margin_pct
FROM an.vw_drop_candidates
ORDER BY profit_dollars ASC;
GO
