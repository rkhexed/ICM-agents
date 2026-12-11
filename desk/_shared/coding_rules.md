# Coding rules - how to pick a GL account

These override vendor history. History is often wrong; the rules are not.

1. Freight, delivery and fuel surcharge lines (sku `FREIGHT` or `FUEL`) are always 6410.
2. A single item with a unit price over $2,500 is equipment: 1500, never an expense account.
3. Service labor and trip charges are 6720.
4. Otherwise take the top candidate when its basis is `same_sku`.
5. When the basis is `vendor_any_sku`, the candidates are only this vendor's usual accounts: pick the chart account whose "Use for" fits the line's description, and mark confidence low if none clearly fits.
