from database.models import BasketLine, Product


def price_basket(items: list[BasketLine], catalog: list[Product]) -> dict:
    products = {product.id: product for product in catalog}
    quantities: dict[str, int] = {}
    for item in items:
        if item.product_id not in products:
            raise ValueError("The basket contains an unregistered product.")
        quantities[item.product_id] = quantities.get(item.product_id, 0) + item.quantity
        if quantities[item.product_id] > 99:
            raise ValueError("The maximum quantity per product is 99.")
    lines = []
    for product_id, quantity in quantities.items():
        product = products[product_id]
        lines.append({
            "product_id": product.id, "name": product.name, "quantity": quantity,
            "unit_price_jpy": product.price_jpy,
            "jan_code": product.jan_code, "tax_category": product.tax_category,
            "category": product.category,
            "subtotal_jpy": product.price_jpy * quantity,
        })
    return {"items": lines, "currency": "JPY", "tax_included": True,
            "total_jpy": sum(line["subtotal_jpy"] for line in lines)}
