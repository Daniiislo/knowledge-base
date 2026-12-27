# Kế hoạch trang xem source map

Trạng thái: chủ dự án đã duyệt ngày 2026-12-27. Kế hoạch này thực hiện [spec trang xem source map](../specs/2026-12-27-source-map-view.vi.md). [Bản tiếng Anh](2026-12-27-source-map-view.md) là bản chuẩn.

| File | Thay đổi |
| --- | --- |
| `tools/source_map/view.py` | Chuyển map và các file nguồn chưa đổi thành dữ liệu của trang, rồi ghi trang. |
| `tools/source_map/view.html` | Trang: ba kiểu xem, tìm kiếm và khung code. Không dùng thư viện. |
| `tools/source_map/__main__.py` | Lệnh `view`. |
| `tests/test_source_map_view.py` | Kiểm tra qua lệnh `build` và `view`. |

1. Viết test chưa đạt cho tên, nơi sở hữu, vị trí, hàm không tên, file bị loại, file đã đổi, đường dẫn không an toàn, nội dung có hại và cả hai ngôn ngữ của nhãn. Dùng bộ đọc TypeScript có sẵn và dữ kiện C# giả.
2. Viết lệnh cho tới khi test đạt.
3. Mở trang cho một repo Go và một repo TypeScript. So số lời gọi với map và dùng từng kiểu xem ở khung rộng và hẹp, nền sáng và nền tối.
4. Chạy bộ test có sẵn và so với mốc đã ghi.

Việc chia nhóm, sắp vị trí và tô màu chữ nằm trong trang, vì chúng chỉ ảnh hưởng tới hiển thị. Những gì có thể sai về code thì nằm trong Python, nơi test kiểm tra được.

## Rủi ro

| Rủi ro | Cách xử lý |
| --- | --- |
| Quy tắc thụt lề chọn sai hàm bao quanh. | Nêu rõ tỷ lệ đã đo. Giữ đúng dòng của mọi lời gọi. |
| Repo lớn tạo ra trang lớn. | Mỗi file chỉ lưu một lần. Giới hạn quét hiện có cũng giới hạn kích thước trang. |
| Trang bị chia sẻ nhầm và lộ mã nguồn. | Từ chối ghi vào bên trong repo và nêu rõ nội dung trong phần trợ giúp của lệnh. |

## Điểm dừng hiện tại

- Đã xong. 12 test mới đạt trên macOS arm64 với Python 3.13. Bộ test có sẵn cho cùng kết quả với mốc đã ghi: 382 đạt, 71 bỏ qua, cùng 6 lỗi và 3 lỗi nạp file.
- Repo Go riêng tư, không tính file test: 4.185 hàm và 8.681 lời gọi, bằng số trong map. Mọi vị trí lời gọi đều đúng là tên được gọi.
- Repo TypeScript và React riêng tư, không tính file test: 6.035 hàm và 7.600 lời gọi, bằng số trong map. Có 17 lời gọi không được đánh dấu tên, vì map trỏ tới đối tượng đứng trước tên. Dòng của chúng vẫn được hiện.
- Kiểm tra bằng trình duyệt Chromium tích hợp: 240 mạng ba tầng không có ô nào đè nhau và không có lỗi. Hình toàn bộ không có thư mục nào đè nhau. Từng kiểu xem đã được dùng ở 1360 và 493 pixel, nền sáng và nền tối.
- C#: chỉ có dữ kiện giả và một dự án giả.
- Sửa sau review: lời gọi của một hàm tới chính nó, số lời gọi không phân giải được nằm ngoài mọi hàm, và các tầng bị thiếu phía sau interface. Đã kiểm tra bằng một map giả trong Chromium không giao diện trên Windows. Toàn bộ test trên Windows với Python 3.14: chạy 631 test, 559 đạt, 72 bỏ qua. File chỉ có lời gọi không phân giải được nay cũng được vẽ, nên số hàm ở trên là số trước thay đổi này. Chưa đo lại các repo riêng tư.
- Chưa chạy: trình duyệt khác, map C# thật và kiểm tra plugin đã cài.
- Việc tiếp theo: chủ dự án xem diff.
