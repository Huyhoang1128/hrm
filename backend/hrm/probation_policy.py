"""
Nhân viên có đang thử việc VÀO MỘT NGÀY cụ thể không.

Thử việc không được nghỉ phép. Xét theo NGÀY so với ngày hết thử việc, không theo loại hợp đồng hiện tại:
người đã qua ngày hết thử việc mà HCNS chưa kịp đổi loại hợp đồng thì ngày đó đã là chính thức.
"""
import datetime as _dt

from employee.models import PROBATION_CONTRACT_TYPES


def is_probation_on(employee, day: _dt.date) -> bool:
    """True nếu `day` còn trong thời gian thử việc của `employee`.

    Hợp đồng thử việc mà chưa có ngày hết thử việc thì coi như vẫn thử việc. Hợp đồng khác thử việc thì không
    bao giờ là thử việc.
    """
    if employee is None:
        return False
    contract_type = str(getattr(employee, 'contract_type', '') or '').strip().upper()
    if contract_type not in PROBATION_CONTRACT_TYPES:
        return False
    het_thu_viec = getattr(employee, 'probation_end_date', None)
    return het_thu_viec is None or day is None or day <= het_thu_viec
