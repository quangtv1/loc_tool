"""Danh mục từ dùng để nhận diện văn bản. Sửa ở đây hoặc trong tu_dien.json ở thư mục dữ liệu."""
import os

from .common import app_dir, read_json

V = {
    'loai': ['CÔNG VĂN', 'CÔNG ĐIỆN', 'NGHỊ ĐỊNH', 'THÔNG TƯ', 'THÔNG TƯ LIÊN TỊCH', 'QUYẾT ĐỊNH', 'QUYẾT NGHỊ', 'NGHỊ QUYẾT',
             'CHỈ THỊ', 'THÔNG BÁO', 'BÁO CÁO', 'TỜ TRÌNH', 'KẾ HOẠCH', 'KẾT LUẬN', 'BIÊN BẢN', 'BIÊN NHẬN', 'HỢP ĐỒNG',
             'THỎA THUẬN', 'CAM KẾT', 'BẢN CAM KẾT', 'HÓA ĐƠN', 'BẢNG KÊ', 'BẢN KÊ', 'DANH SÁCH', 'PHIẾU', 'ĐƠN', 'ĐỀ NGHỊ',
             'YÊU CẦU', 'GIẤY ĐỀ NGHỊ', 'BẢN ĐỀ NGHỊ', 'GIẤY MỜI', 'GIẤY GIỚI THIỆU', 'GIẤY ỦY QUYỀN', 'GIẤY TRIỆU TẬP',
             'GIẤY XÁC NHẬN', 'XÁC NHẬN', 'GIẤY BIÊN NHẬN', 'GIẤY CHỨNG NHẬN', 'GIẤY CHỨNG NHẬN NGƯỜI BÀO CHỮA', 'BẢN ÁN',
             'CÁO TRẠNG', 'LỆNH', 'VI BẰNG', 'LUẬN CỨ', 'BẢN LUẬN CỨ', 'BẢN BÀO CHỮA', 'BẢN BẢO VỆ', 'QUAN ĐIỂM', 'BẢN KHAI',
             'TỜ KHAI', 'BẢN TỰ KHAI', 'TƯỜNG TRÌNH', 'BẢN TƯỜNG TRÌNH', 'BẢN TRÌNH BÀY', 'BẢN GIẢI TRÌNH', 'BẢN NHẬN XÉT',
             'LÝ LỊCH', 'TRÍCH LỤC', 'TRÍCH SAO', 'BẢN SAO', 'CĂN CƯỚC', 'CHỨNG MINH'],
    'can_so': ['CÔNG VĂN', 'CÔNG ĐIỆN', 'NGHỊ ĐỊNH', 'THÔNG TƯ', 'THÔNG TƯ LIÊN TỊCH', 'QUYẾT ĐỊNH', 'NGHỊ QUYẾT', 'CHỈ THỊ',
               'THÔNG BÁO', 'BÁO CÁO', 'TỜ TRÌNH', 'KẾ HOẠCH', 'GIẤY MỜI', 'GIẤY GIỚI THIỆU', 'GIẤY CHỨNG NHẬN', 'GIẤY TRIỆU TẬP'],
    'dung': ['KÍNH GỬI', 'CĂN CỨ', 'HÔM NAY', 'TÔI', 'GIÁM ĐỐC', 'CHỦ TỊCH', 'VIỆN TRƯỞNG', 'CHÁNH ÁN', 'BỘ TRƯỞNG', 'THỦ TƯỚNG',
             'HIỆU TRƯỞNG', 'TRƯỞNG PHÒNG', 'NHÂN DANH', 'TÒA ÁN', 'CÔNG AN', 'ỦY BAN', 'CỘNG HÒA', 'ĐỘC LẬP', 'SỐ'],
    'co_quan': ['TÒA ÁN', 'SỞ', 'TRUNG TÂM', 'UBND', 'ỦY BAN', 'CÔNG AN', 'VIỆN', 'PHÒNG', 'CHI NHÁNH', 'BỘ', 'CỤC', 'TỔNG CỤC',
                'HUYỆN', 'TỈNH', 'XÃ', 'THÀNH PHỐ', 'CƠ QUAN', 'ĐOÀN', 'HỘI', 'VĂN PHÒNG', 'BAN', 'THỦ TƯỚNG', 'CHÍNH PHỦ',
                'QUỐC HỘI', 'ĐẢNG'],
    'ky': ['KÝ GHI RÕ HỌ TÊN', 'KÝ VÀ GHI RÕ HỌ TÊN', 'KÝ TÊN ĐÓNG DẤU', 'KÝ TÊN', 'NGƯỜI LÀM ĐƠN', 'NGƯỜI ĐỀ NGHỊ', 'NGƯỜI LẬP',
           'NGƯỜI KHAI', 'NGƯỜI NHẬN', 'NGƯỜI GIAO', 'NGƯỜI YÊU CẦU', 'NGƯỜI VIẾT ĐƠN', 'ĐẠI DIỆN', 'TM', 'KT', 'TL', 'TUQ', 'Q',
           'GIÁM ĐỐC', 'PHÓ GIÁM ĐỐC', 'CHỦ TỊCH', 'PHÓ CHỦ TỊCH', 'BỘ TRƯỞNG', 'THỨ TRƯỞNG', 'THỦ TƯỚNG', 'PHÓ THỦ TƯỚNG',
           'VIỆN TRƯỞNG', 'CHÁNH ÁN', 'THẨM PHÁN', 'CHÁNH VĂN PHÒNG', 'CỤC TRƯỞNG', 'TRƯỞNG PHÒNG', 'THỦ TRƯỞNG', 'HIỆU TRƯỞNG',
           'TRƯỞNG BAN', 'LUẬT SƯ', 'THƯ KÝ'],
}
V.update({k: v for k, v in (read_json(os.path.join(app_dir(), 'tu_dien.json'), {}) or {}).items() if k in V and v})
