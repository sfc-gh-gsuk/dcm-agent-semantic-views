DEFINE SEMANTIC VIEW DCM_DEMO.SALES_AI{{env_suffix}}.SALES_SV
	tables (
		DCM_DEMO.SALES_AI{{env_suffix}}.SALES primary key (ORDER_ID) with synonyms=('orders','transactions') comment='One row per order'
	)
	facts (
		SALES.REVENUE_FACT as sales.REVENUE,
		SALES.UNITS_FACT as sales.UNITS
	)
	dimensions (
		SALES.ORDER_DATE as sales.ORDER_DATE comment='Date the order was placed',
		SALES.PRODUCT as sales.PRODUCT with synonyms=('item','sku'),
		SALES.REGION as sales.REGION with synonyms=('territory')
	)
	metrics (
		SALES.AVERAGE_REVENUE as avg(REVENUE_FACT),
		SALES.ORDER_COUNT as COUNT(sales.ORDER_ID),
		SALES.TOTAL_REVENUE as SUM(sales.REVENUE_FACT) comment='Total revenue in USD',
		SALES.TOTAL_UNITS as SUM(sales.UNITS_FACT) comment='number of total units'
	)
	comment='Demo sales semantic view managed by DCM'
	ai_sql_generation 'always use CTEs for readability.'
	ai_verified_queries (
		REVENUE_BY_REGION AS ( 
QUESTION 'What is total revenue by region?' 
ONBOARDING_QUESTION true
SQL 'SELECT * FROM SEMANTIC_VIEW(DCM_DEMO.SALES_AI{{env_suffix}}.SALES_SV METRICS sales.TOTAL_REVENUE DIMENSIONS sales.REGION) ORDER BY total_revenue DESC')
	)
	with extension (CA='{"tables":[{"name":"SALES","dimensions":[{"name":"ORDER_DATE"},{"name":"PRODUCT"},{"name":"REGION"}],"facts":[{"name":"REVENUE_FACT"},{"name":"UNITS_FACT"}],"metrics":[{"name":"AVERAGE_REVENUE"},{"name":"ORDER_COUNT"},{"name":"TOTAL_REVENUE"},{"name":"TOTAL_UNITS"}]}]}');
