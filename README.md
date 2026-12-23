# HoSoPDF 1.0.1

Công cụ xử lý hồ sơ PDF, chạy hoàn toàn trên máy, không cần license.
Chức năng: đếm trang, tách và xoá trang trắng, OCR nhận diện loại và số hiệu văn bản để tách và đặt tên, tạo PDF 2 lớp, sắp xếp và đổi tên file hàng loạt có hoàn tác.

Dự án độc lập, không liên kết với ThaneToolAIO hay tác giả của phần mềm đó, và không chứa mã, giao diện hay mô hình của phần mềm đó.

- `hosopdf/core`: xử lý, không phụ thuộc giao diện. `hosopdf/ui`: giao diện PySide6.
- Chạy từ mã: `pip install -r requirements.txt` rồi `python run.py`
- Test: `python -m pytest tests`
- Đóng gói (Windows): `pyinstaller HoSoPDF.spec`
- Kiểm tra bản đóng gói: `HoSoPDF.exe --kiem-tra ket_qua.txt`
- Dữ liệu người dùng: `%LOCALAPPDATA%\HoSoPDF`. Danh mục từ sửa bằng `tu_dien.json` ở đó (các khoá trong `core/vocab.py`).

## Giấy phép

Mã nguồn dự án: AGPL-3.0 (xem `LICENSE`), theo yêu cầu của thư viện PyMuPDF.
Thành phần kèm theo: Tesseract và mô hình `vie`, `vie_fast` (Apache-2.0), Noto Serif (OFL). Các giấy phép ở `resources/giay_phep`.
