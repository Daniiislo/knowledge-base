# Kết quả kiểm định điều hướng script package.json v1

[Bản tiếng Anh](2026-12-17-package-json-navigation-v1.md) · [Đặc tả](../specs/2026-12-17-package-json-navigation-v1.vi.md) · [Kế hoạch](../plans/2026-12-17-package-json-navigation-v1.vi.md)

## Fixture CLI

Đạt 2/2 trong [module test tập trung](../../tests/test_package_json_navigation.py). Fixture CLI tạo 23 khai báo script và đúng cả sáu tham chiếu: ba tới script đã khai báo, ba tới file Node được Git theo dõi. 17 quan sát khác không được suy đích. Các lần build cho output giống từng byte. Đã kiểm cột byte gốc có BOM/CRLF/Unicode, key trùng sau giải mã và JSON lỗi, giới hạn package/phạm vi quét, cú pháp shell bị chặn, giới hạn đọc file quá lớn và việc không mở JSON không liên quan. Graph không có lệnh thô, giá trị dependency hay giá trị cấu hình mẫu.

Output fixture nhiều định dạng cũ giống từng byte so với `41ef2da`: SHA-256 `2e32c45308aa253876582f77feb71b6c43415ad4fb30f95ebe60fc1ffd47952b`.

## Đối chiếu Graphify

Chạy Graphify **0.9.130** local với `extract --code-only --no-cluster` trên cùng fixture. Graphify ghi quan hệ chứa key manifest cùng một cạnh import và một khai báo dependency, có cả dữ kiện lexical từ một số manifest lỗi hoặc trùng key. Không có sáu cạnh script tới đích cụ thể đang đo ở đây. Adapter của mình cố ý hẹp hơn: từ chối manifest không hợp lệ và không phân tích hay xuất giá trị dependency/version. Đây là so sánh fixture và phiên bản, không phải đánh giá toàn bộ khả năng phân tích manifest.

## Kiểm chứng mã thật công khai

Dùng CLI trên đúng `package.json` và ba file đích Git trong [Axios](https://github.com/axios/axios/tree/b2cb45d5a533a5465c99559b16987e4d5fc08cbc), xác minh **4/4** đích:

| Key trong manifest và dòng | Đích |
| --- | --- |
| `test:build:version`, 45 | `bin/check-build-version.js` |
| `start`, 46 | `sandbox/server.js` |
| `prepublishOnly`, 49 | Script manifest `test:build:version` |
| `examples`, 52 | `examples/server.js` |

Không chạy script. Không có file skip hoặc chẩn đoán, graph lặp lại giống từng byte. Cạnh từ script tên `prepublishOnly` chỉ ghi tham chiếu đã khai báo, không suy khi nào npm gọi lifecycle hook này.

## Review độc lập và regression

Regression cuối đạt **108/108** test trong 29,031 giây. Review độc lập kết luận đạt: bảy cạnh chính xác trong fixture riêng, bốn đích Axios chính xác và 11 ca an toàn. Output lặp lại giống từng byte, không mở JSON thông thường, không thực thi hay xuất câu lệnh.

## Giới hạn

Chỉ kiểm CLI điều hướng, không mở JSON khác, không suy lệnh shell/câu lệnh ngoài hỗ trợ. Không phân tích lifecycle runtime, cấu hình dependency, giá trị câu lệnh hay hành vi trên host plugin.
