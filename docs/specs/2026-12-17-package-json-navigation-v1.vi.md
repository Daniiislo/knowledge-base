# Điều hướng script package.json v1

[Bản tiếng Anh](2026-12-17-package-json-navigation-v1.md) là bản chuẩn.

Chỉ lập chỉ mục tên file chính xác `package.json` trong phạm vi Git được phép. Các file JSON khác không được mở. Chỉ chấp nhận JSON UTF-8 hợp lệ, có giới hạn dung lượng, cho phép BOM. Từ chối dữ liệu lỗi hoặc key trùng sau khi giải mã, giữ dòng và cột byte gốc tính từ 1 cho key `scripts` trực tiếp. Không index giá trị khác hay xuất câu lệnh thô.

- Xuất tên script literal an toàn và lý do chưa nối, không chép câu lệnh. Nối dạng trọn câu `npm run <name>` tới script đã khai báo chính xác trong cùng manifest. Nối dạng trọn câu `node ./relative-path.js` (thêm `.mjs`, `.cjs`) tới file Git được phép chính xác trong cùng package. `package.json` lồng nhau được phép định ranh giới package riêng. Đây chỉ là tham chiếu tĩnh, không xác minh runtime.
- Chỉ chấp nhận dấu cách/tab ASCII phân tách token, tên và đường dẫn không dấu nháy theo phạm vi hẹp. Loại đường dẫn cha, drive/UNC/tuyệt đối, query, ký tự điều khiển đã giải mã, cú pháp env/shell, flag, argument và lệnh sinh động. Không mô phỏng hook/lifecycle npm, dependency, phân giải version hay script ở workspace khác.
- Không suy đích khi cú pháp không an toàn, thiếu đích, cấu trúc mơ hồ hoặc manifest lỗi. Giữ nguyên graph input cũ khi không có `package.json`.

Kiểm vị trí gốc chính xác (BOM/CRLF/tiền tố Unicode), cạnh và lý do trong fixture và review độc lập, output lặp lại từng byte, đối chiếu định dạng cũ, đối chiếu Graphify code-only và mã công khai cố định phiên bản. Không chạy lệnh manifest hay file đích.
