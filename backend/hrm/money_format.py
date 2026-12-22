"""Định dạng tiền (đồng) kiểu Việt Nam: dấu chấm phân cách hàng nghìn — "13.000.000"."""
from decimal import Decimal, InvalidOperation


def format_vnd(value, empty: str = '') -> str:
    """13000000 / "13000000.00" / Decimal → "13.000.000" (làm tròn tới đồng). None / '' / không phải số → `empty`."""
    if value is None or value == '':
        return empty
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return empty
    if not number.is_finite():
        return empty
    return f'{number:,.0f}'.replace(',', '.')
