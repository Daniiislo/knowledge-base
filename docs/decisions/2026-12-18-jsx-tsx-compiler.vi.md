# TypeScript Compiler cho JSX và TSX

Trạng thái: đã gỡ đường JSX/TSX cũ và kiểm tra bản thử Windows tại máy.
[Bản tiếng Anh](2026-12-18-jsx-tsx-compiler.md) là bản chuẩn.

## Phạm vi phân tích

File JSX và TSX độc lập chỉ đi qua TypeScript Compiler API. Skill `init`
bản thử dùng gói JS/TS đã cài. CLI phát triển dùng profile
`jsx-tsx-compiler` và báo lỗi nếu thiếu. Trong cùng lượt quét, compiler
có thể đọc file JS/TS liên quan đã được duyệt. Các lượt quét JS/TS không
dùng compiler vẫn có reader cũ; grammar cho Vue và cho JSX nhúng trong
file JS vẫn được giữ.

Compiler chỉ nhận nội dung file Git nằm trong phạm vi và thư viện chuẩn
của gói compiler tin cậy. Không nạp package hoặc config của repo đích,
không chạy code, restore hay sinh JavaScript. Đích trong `.d.ts` có nhãn
`target_evidence: "declaration_only"`; graph không đoán file triển khai
dựa vào tên file.

## Tiêu chí độ phủ và regression

Không dùng tổng số node làm chuẩn. So đường dẫn, vị trí, loại khai báo và
đích; phân biệt đổi tên node hoặc owner với thiếu node thật. Kiểm trên
nhiều repo và fixture theo nhóm:

| Nhóm | Điều kiện |
| --- | --- |
| Khai báo và owner | Giữ hàm, component, kiểu, field và biến; default export và callback có owner phù hợp. |
| Import và lời gọi | Nối đúng đích compiler xác nhận trong phạm vi, kể cả tag JSX, re-export và file JS/TS liên quan. |
| Thiếu dữ kiện | Import thiếu, alias chưa cấu hình hoặc đích chỉ là khai báo không tạo cạnh triển khai do phỏng đoán. |
| Đóng gói | Chỉ quét bằng runtime đã cài; thiếu gói thì báo lỗi trước khi ghi graph. |

Đã so adapter cũ cố định, compiler và Graphify v0.9.130 chỉ đọc code trên
2.478 file JS/TS (621 TSX, 57 JSX), ở bốn phạm vi thuộc MUI v6.4.0
(`f9949a8889c7e69cac145ce56411298a234d2e49`), Next.js v15.3.0
(`b2ff04995be722a5c93225e16e1c7fcc8bb53f91`) và Excalidraw v0.18.1
(`a2ec2889babf7d2295469c6d90ebe77fae57df84`).

| Phạm vi | Điểm kiểm | Adapter cũ | Compiler | Graphify |
| --- | ---: | ---: | ---: | ---: |
| MUI material và utilities | 9 | 7 | 9 | 6 |
| Next client, shared và ví dụ | 12 | 7 | 12 | 12 |
| Fixture Next PPR (JSX) | 11 | 0 | 9 | 4 |
| Excalidraw app và thư viện | 12 | 7 | 12 | 6 |

Đây là kết quả trên điểm có đích đối chiếu đến file và dòng, không phải độ
chính xác toàn repo. Đã xử lý callback và default export bằng quy tắc AST
chung. Các node hàm vô danh còn không khớp tên ở MUI, Next TSX và Excalidraw
đều có hàm compiler trên cùng dòng; đó là dấu hiệu cần đối chiếu cách
đặt tên, không chứng minh từng node khớp một-một. Hai tag ở Next PPR vẫn
chưa nối vì chẩn đoán compiler. Alias và ngữ cảnh nhiều project chưa được
xử lý đầy đủ.

## Đóng gói

Bản thử Windows x64 ráp được gói C# riêng, JS/TS riêng hoặc cả hai. Gói
JS/TS mang Node và compiler, không cần Node trên PATH. Một bước setup nhẹ
có thể tận dụng runtime tin cậy đã có sau này; init không tự tải. Cài thử
từ marketplace local và chạy launcher không đồng nghĩa đã phát hành public
hay xác nhận gọi skill qua host đã đăng nhập.
